from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "data" / "registry"
SCIENCE = ROOT / "data" / "science"
REPORTS = ROOT / "reports"
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from paperwork.quality import REVIEW_FLAGS, needs_review, observation_flags, pair_consistency  # noqa: E402
from paperwork.valueparse import parse  # noqa: E402

PROPERTY_SPECS = [
    ("Electrical Conductivity (in-plane)", "electrical_conductivity", "S cm⁻¹", "Method", "Temperature"),
    ("Electrical Conductivity (out-of-plane)", "electrical_conductivity", "S cm⁻¹", "Method__2", "Temperature__2"),
    ("Seebeck Coefficient (in-plane)", "seebeck_coefficient", "μV K⁻¹", "Method__3", "Temperature__3"),
    ("seebeck coefficient (in plane)", "seebeck_coefficient", "μV K⁻¹", "Method__3", "Temperature__3"),
    ("Seebeck Coefficient (out of plane)", "seebeck_coefficient", "μV K⁻¹", "Method__4", "Temperature__4"),
    ("Thermal conductivity (in-plane)", "thermal_conductivity", "W m⁻¹ K⁻¹", "Method__5", "Temperature__5"),
    ("Thermal conductivity (out-of-plane)", "thermal_conductivity", "W m⁻¹ K⁻¹", "Method__6", "Temperature__6"),
    ("Power factor", "power_factor", "μW m⁻¹ K⁻²", None, "Temperature__7"),
    ("Power factor__2", "power_factor", "μW m⁻¹ K⁻²", None, "Temperature__8"),
    ("ZT", "figure_of_merit", "dimensionless", None, "Temperature__9"),
]


def parse_number(raw: object) -> tuple[float | None, float | None]:
    """Compatibility wrapper retained for scripts importing the old helper."""
    parsed = parse(raw)
    return parsed["value"], parsed["uncertainty"]


def source_map() -> dict[str, list[dict]]:
    mapping: dict[str, list[dict]] = defaultdict(list)
    path = REGISTRY / "horates_zotero_source_manifest.jsonl"
    if not path.exists():
        return mapping
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        for doi in record.get("dois", []):
            mapping[str(doi).lower()].append(
                {
                    "source_id": record.get("source_id"),
                    "file_name": record.get("file_name"),
                    "sha256": record.get("sha256"),
                    "paper_id": record.get("paper_id"),
                    "version_id": record.get("version_id"),
                }
            )
    return mapping


def condition(record: dict) -> dict:
    values = record["values"]
    return {
        "polymer": values.get("Polymer"),
        "solvent_polymer": values.get("Solvent Polymer"),
        "processing_method_polymer": values.get("Processing Method Polymer"),
        "dopant": values.get("Dopant"),
        "solvent_dopant": values.get("Solvent Dopant"),
        "processing_method_solvent": values.get("Processing Method Solvent"),
        "additive_or_charge": values.get("Additive / Charge"),
        "doping_method": values.get("Doping Method"),
        "doping_sequence": values.get("Doping Sequence"),
        "dopant_per_polymer_monomer": values.get("Dopant per polymer monomer"),
        "form_of_sample": values.get("Form of sample"),
        "orientation": values.get("Orientation?"),
        "atmosphere_of_te_measurement": values.get("Atmosphere of  TE measurement"),
    }


def geometry_from_header(header: str) -> str:
    """Extract only the explicit measurement geometry from a workbook label."""
    lowered = str(header or "").lower().replace("–", "-")
    if "out-of-plane" in lowered or "out of plane" in lowered:
        return "out_of_plane"
    if "in-plane" in lowered or "in plane" in lowered:
        return "in_plane"
    if header in {"Power factor__2"}:
        return "out_of_plane"
    if header in {"Power factor"}:
        return "in_plane"
    return "unspecified"


def method_key(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


_RT_TOKENS = {"", "rt", "room temperature", "room temp", "roomtemperature", "ambient", "amb"}

# σ, S and PF measured at clearly different temperatures must not be paired;
# anything within this window is treated as the same nominal temperature.
TEMPERATURE_PAIR_TOLERANCE_K = 15.0


def temperature_kelvins(value: object) -> list[float]:
    """Return all explicitly reported temperatures in kelvin.

    A cell such as ``373 K (293 K)`` is retained as two values.  It is never
    silently reduced to the first number; callers can decide whether the
    values identify one measurement or require review.
    """
    if value is None:
        return []
    text = str(value).strip().lower()
    if text in _RT_TOKENS or "room temp" in text:
        # A numeric parenthetical value can still be useful, e.g. room temp
        # (25 C), so only return early when no number is present.
        if not re.search(r"[-+]?\d+(?:\.\d+)?", text):
            return []
    matches = list(re.finditer(r"([-+]?\d+(?:\.\d+)?)\s*(?:°?\s*([kcf]))?", text, flags=re.I))
    values: list[float] = []
    for match in matches:
        number = float(match.group(1))
        unit = (match.group(2) or "").lower()
        if unit == "k" or (not unit and number > 200):
            kelvin = number
        elif unit == "f":
            kelvin = (number - 32.0) * 5.0 / 9.0 + 273.15
        elif unit == "c" or not unit:
            kelvin = number + 273.15
        else:
            continue
        if 0 < kelvin < 1000 and not any(abs(kelvin - item) < 1e-9 for item in values):
            values.append(kelvin)
    return values


def temperature_kelvin(value: object) -> float | None:
    """Compatibility helper returning the first explicit temperature."""
    values = temperature_kelvins(value)
    return values[0] if values else None


def same_measurement(left: dict, right: dict) -> bool:
    """Pair cross-property observations on geometry and temperature only.

    σ, S and PF are different measurements with inherently different methods
    (e.g. four-point probe vs steady-state Seebeck), so method_raw must never
    be compared across properties. Geometry must agree unless unspecified;
    temperatures must agree within TEMPERATURE_PAIR_TOLERANCE_K when both are
    numeric kelvin.
    """
    left_geometry = left.get("geometry", "unspecified")
    right_geometry = right.get("geometry", "unspecified")
    if left_geometry != "unspecified" and right_geometry != "unspecified" and left_geometry != right_geometry:
        return False
    left_temps = left.get("temperature_kelvins") or temperature_kelvins(left.get("temperature_raw"))
    right_temps = right.get("temperature_kelvins") or temperature_kelvins(right.get("temperature_raw"))
    # A cell containing multiple temperatures cannot identify which value was
    # used for this particular observation. Preserve it for review instead of
    # manufacturing a PF pairing from one coincidental match.
    if len(left_temps) > 1 or len(right_temps) > 1:
        return False
    if left_temps and right_temps and not any(
        abs(left_temp - right_temp) <= TEMPERATURE_PAIR_TOLERANCE_K
        for left_temp in left_temps
        for right_temp in right_temps
    ):
        return False
    return True


def material_key(observation: dict) -> str:
    value = (observation.get("sample", {}) or {}).get("polymer")
    value = value or (observation.get("condition", {}) or {}).get("polymer") or ""
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def main() -> None:
    records = [
        json.loads(line)
        for line in (REGISTRY / "horates_records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    sources = source_map()
    observations: list[dict] = []
    parse_kinds: Counter[str] = Counter()
    for record in records:
        values = record["values"]
        # Header aliases (e.g. "Seebeck Coefficient (in-plane)" and "seebeck
        # coefficient (in plane)") map the same record to the same property,
        # geometry, method and temperature columns.  Import each alias group
        # once; otherwise one workbook row is double-counted as two
        # observations.  Distinct geometries (in-plane vs out-of-plane) use
        # different method/temperature columns and therefore survive.
        seen_alias_groups: set = set()
        for header, property_id, unit, method_field, temperature_key in PROPERTY_SPECS:
            raw = values.get(header)
            if raw is None or str(raw).strip() in {"", "--", "NA", "N/A", "-"}:
                continue
            alias_key = (property_id, geometry_from_header(header), method_field, temperature_key)
            if alias_key in seen_alias_groups:
                continue
            seen_alias_groups.add(alias_key)
            parsed = parse(raw)
            number = parsed["value"]
            uncertainty = parsed["uncertainty"]
            parse_kinds[parsed["kind"]] += 1
            doi_values = record.get("dois") or []
            doi_sources: list[dict] = []
            for doi in doi_values:
                doi_sources.extend(sources.get(str(doi).lower(), []))
            source_id = next((item.get("source_id") for item in doi_sources if item.get("source_id")), None)
            observation_id = hashlib.sha1(f"{record['record_id']}::{header}".encode()).hexdigest()[:16]
            flags = observation_flags(property_id, parsed)
            temperature_values = temperature_kelvins(values.get(temperature_key))
            if len(temperature_values) > 1:
                flags.append("temperature_multiple_values")
            if property_id == "seebeck_coefficient" and record.get("dataset_type") == "p_type" and number is not None and number < 0:
                flags.append("negative_seebeck_p_type")
            quality_status = "failed" if parsed["kind"] in {"empty", "failed"} else ("needs_review" if needs_review(flags) else "unverified")
            observations.append(
                {
                    "observation_id": f"horates_obs_{observation_id}",
                    "schema_version": "1.0",
                    "dataset": "HORATES",
                    "record_id": record["record_id"],
                    "dataset_type": record["dataset_type"],
                    "sample": {
                        "polymer": values.get("Polymer"),
                        "form": values.get("Form of sample"),
                        "orientation": values.get("Orientation?"),
                    },
                    "property_id": property_id,
                    "property": property_id,
                    "property_label_in_source": header,
                    "geometry": geometry_from_header(header),
                    "value_raw": str(raw),
                    "value": number,
                    "uncertainty": uncertainty,
                    "value_low": parsed["low"],
                    "value_high": parsed["high"],
                    "value_parse_kind": parsed["kind"],
                    "value_cleaned": parsed["cleaned"],
                    "value_parse_flags": list(parsed["flags"]),
                    "unit": unit,
                    "temperature_raw": values.get(temperature_key),
                    "temperature_kelvins": temperature_values,
                    "method_raw": values.get(method_field) if method_field else None,
                    "condition": condition(record),
                    "value_type": "reported",
                    "legacy_value_type": "reported_numeric" if number is not None else "reported_text",
                    "quality_status": quality_status,
                    "quality_flags": flags,
                    "physical_checks": [],
                    "physical_check_refs": [],
                    "review_status": "imported_from_HORATES_workbook",
                    "source": {
                        "doi": doi_values,
                        "reference": record.get("reference"),
                        "workbook": record["workbook"],
                        "sheet": record["sheet"],
                        "row": record["row"],
                        "zotero_sources": doi_sources,
                    },
                    "source_anchor": {
                        "dataset": "HORATES",
                        "source_id": source_id,
                        "workbook": record["workbook"],
                        "sheet": record["sheet"],
                        "row": record["row"],
                        "doi": doi_values,
                        "coordinate_status": "source_registered_unlocated" if source_id else "workbook_row_only",
                    },
                }
            )

    # Compare reported PF with S²σ for observations sharing a HORATES record.
    # The reported values are never overwritten; mismatches become review flags.
    by_record: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for observation in observations:
        if observation.get("value") is not None:
            by_record[str(observation.get("record_id"))][str(observation.get("property_id"))].append(observation)
    physical_pair_count = 0
    pf_comparison_count = 0
    no_reported_pf_pair_count = 0
    inconsistent_pf_count = 0
    suspect_unit_factor_count = 0
    for properties in by_record.values():
        sigmas = properties.get("electrical_conductivity", [])
        seebecks = properties.get("seebeck_coefficient", [])
        pfs = properties.get("power_factor", [])
        for sigma in sigmas:
            for seebeck in seebecks:
                if not same_measurement(sigma, seebeck):
                    continue
                matching_pfs = [pf for pf in pfs if same_measurement(sigma, pf) and same_measurement(seebeck, pf)] or [None]
                for pf in matching_pfs:
                    check = pair_consistency(sigma, seebeck, pf)
                    if check is None:
                        continue
                    physical_pair_count += 1
                    if pf is None:
                        no_reported_pf_pair_count += 1
                    else:
                        pf_comparison_count += 1
                    check_id = hashlib.sha1(
                        f"{sigma.get('observation_id')}::{seebeck.get('observation_id')}::{(pf or {}).get('observation_id')}".encode()
                    ).hexdigest()[:16]
                    check["check_id"] = f"pf_check_{check_id}"
                    check["record_id"] = sigma.get("record_id")
                    check["pair_key"] = {
                        "geometry": sigma.get("geometry", "unspecified"),
                        "method": method_key(sigma.get("method_raw")) or method_key(seebeck.get("method_raw")),
                    }
                    if pf is not None:
                        pf.setdefault("physical_checks", []).append(check)
                        if check.get("consistent") is False:
                            inconsistent_pf_count += 1
                            if "pf_consistency_failed" not in pf["quality_flags"]:
                                pf["quality_flags"].append("pf_consistency_failed")
                            if check.get("suspect_unit_factor_1000"):
                                suspect_unit_factor_count += 1
                                if "pf_suspect_unit_factor_1000" not in pf["quality_flags"]:
                                    pf["quality_flags"].append("pf_suspect_unit_factor_1000")
                            pf["quality_status"] = "needs_review"
                        elif check.get("consistent") is True:
                            if "pf_consistent_with_sigma_seebeck" not in pf["quality_flags"]:
                                pf["quality_flags"].append("pf_consistent_with_sigma_seebeck")
                    for related, role in ((sigma, "conductivity"), (seebeck, "seebeck")):
                        related.setdefault("physical_check_refs", []).append(
                            {
                                "check_id": check["check_id"],
                                "role": role,
                                "paired_observation_id": (seebeck if role == "conductivity" else sigma).get("observation_id"),
                                "pf_observation_id": (pf or {}).get("observation_id"),
                            }
                        )

    # Mark duplicate candidates: same normalized material, property, geometry,
    # value, unit AND identical processing/doping condition. Value-only matches
    # with different conditions are distinct samples (e.g. different dopant
    # ratios), not duplicates — a value-only rule produced 13 false positives
    # out of 14 candidate groups on this dataset, and a cross-workbook-only
    # rule fired zero times. Condition identity is what makes a repeat a
    # duplicate. Geometry is part of the key so in-plane/out-of-plane variants
    # are not mistaken for one another.
    duplicate_groups: dict[tuple[str, str, str, float, str, str], list[dict]] = defaultdict(list)
    for observation in observations:
        if observation.get("value") is None:
            continue
        duplicate_groups[
            (
                material_key(observation),
                str(observation.get("property_id")),
                str(observation.get("geometry", "unspecified")),
                round(float(observation["value"]), 12),
                str(observation.get("unit") or ""),
                json.dumps(observation.get("condition", {}), sort_keys=True, ensure_ascii=False),
            )
        ].append(observation)
    duplicate_group_count = 0
    duplicate_observation_count = 0
    for group in duplicate_groups.values():
        if len(group) < 2:
            continue
        duplicate_group_count += 1
        duplicate_observation_count += len(group)
        for observation in group:
            if "duplicate_candidate" not in observation["quality_flags"]:
                observation["quality_flags"].append("duplicate_candidate")

    # A different anomaly: one record reporting the *same* value for two
    # different geometries (e.g. in-plane and out-of-plane Seebeck both
    # 26.0 µV/K).  Not an import duplicate — more likely a workbook copy error
    # or a genuine isotropic measurement; either way it needs human review.
    for properties in by_record.values():
        for property_id, prop_obs in properties.items():
            by_geometry: dict[tuple[str, float], list[dict]] = defaultdict(list)
            for observation in prop_obs:
                if observation.get("value") is None:
                    continue
                by_geometry[(str(round(float(observation["value"]), 12)))].append(observation)
            for same_value in by_geometry.values():
                geometries = {item.get("geometry", "unspecified") for item in same_value}
                if len(same_value) > 1 and len(geometries) > 1:
                    for observation in same_value:
                        if "same_value_across_geometry" not in observation["quality_flags"]:
                            observation["quality_flags"].append("same_value_across_geometry")

    # Recompute status after physical and duplicate flags are attached.
    for observation in observations:
        if observation.get("value_parse_kind") in {"empty", "failed"}:
            observation["quality_status"] = "failed"
        elif needs_review(observation.get("quality_flags")):
            observation["quality_status"] = "needs_review"
        else:
            observation["quality_status"] = "unverified"

    SCIENCE.mkdir(parents=True, exist_ok=True)
    output = SCIENCE / "horates_observations.jsonl"
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        for observation in observations:
            handle.write(json.dumps(observation, ensure_ascii=False) + "\n")
    flag_counts = Counter(flag for item in observations for flag in item.get("quality_flags", []))
    summary = {
        "schema_version": "1.0",
        "record_count": len(records),
        "observation_count": len(observations),
        "numeric_observation_count": sum(item["value"] is not None for item in observations),
        "doi_linked_observation_count": sum(bool(item["source"]["doi"]) for item in observations),
        "zotero_linked_observation_count": sum(bool(item["source"]["zotero_sources"]) for item in observations),
        "source_id_linked_observation_count": sum(bool(item["source_anchor"].get("source_id")) for item in observations),
        "parse_kinds": dict(parse_kinds),
        "quality_statuses": dict(Counter(item["quality_status"] for item in observations)),
        "quality_flags": dict(flag_counts),
        "physical_pair_count": physical_pair_count,
        "pf_comparison_count": pf_comparison_count,
        "no_reported_pf_pair_count": no_reported_pf_pair_count,
        "inconsistent_pf_count": inconsistent_pf_count,
        "suspect_unit_factor_count": suspect_unit_factor_count,
        "duplicate_group_count": duplicate_group_count,
        "duplicate_observation_count": duplicate_observation_count,
        "output": str(output),
    }
    # A compact actionable index makes the report usable as a work queue.
    review_items = []
    for observation in observations:
        actionable = sorted(set(observation.get("quality_flags", [])) & REVIEW_FLAGS)
        if not actionable:
            continue
        anchor = observation.get("source_anchor", {}) or {}
        review_items.append(
            {
                "observation_id": observation.get("observation_id"),
                "record_id": observation.get("record_id"),
                "property_id": observation.get("property_id"),
                "value_raw": observation.get("value_raw"),
                "value": observation.get("value"),
                "unit": observation.get("unit"),
                "quality_status": observation.get("quality_status"),
                "quality_flags": actionable,
                "source_anchor": anchor,
                "workbench_url": f"http://127.0.0.1:8765/quality?observation_id={observation.get('observation_id')}",
            }
        )
    summary["review_item_count"] = len(review_items)
    summary["review_items"] = review_items
    (SCIENCE / "horates_import_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "horates_quality_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    report_lines = [
        "# HORATES import and quality report",
        "",
        f"- Schema version: `{summary['schema_version']}`",
        f"- Workbook records: **{summary['record_count']}**",
        f"- Observations: **{summary['observation_count']}** ({summary['numeric_observation_count']} numeric)",
        f"- Quality statuses: `{summary['quality_statuses']}`",
        f"- Observations with registered source IDs: **{summary['source_id_linked_observation_count']}**",
        f"- PF pairs: **{summary['physical_pair_count']}**; reported PF comparisons: **{summary['pf_comparison_count']}**; no reported PF: **{summary['no_reported_pf_pair_count']}**",
        f"- Inconsistent PF comparisons: **{summary['inconsistent_pf_count']}**; suspected ×1000 unit factors: **{summary['suspect_unit_factor_count']}**",
        f"- Duplicate candidate groups: **{summary['duplicate_group_count']}** ({summary['duplicate_observation_count']} observations)",
        "",
        "## Parse kinds",
        "",
    ]
    report_lines.extend(f"- `{key}`: {value}" for key, value in sorted(parse_kinds.items()))
    report_lines.extend(["", "## Quality flags", ""])
    report_lines.extend(f"- `{key}`: {value}" for key, value in sorted(flag_counts.items()))
    report_lines.extend(["", "## Actionable review items", "", "| Observation | Record | Property | Raw value | Flags | Source | Workbench |", "|---|---|---|---|---|---|---|"])
    for item in review_items:
        anchor = item.get("source_anchor", {}) or {}
        source = f"{anchor.get('workbook', '')} / {anchor.get('sheet', '')} / row {anchor.get('row', '')}"
        report_lines.append(
            f"| `{item['observation_id']}` | `{item['record_id']}` | `{item['property_id']}` | `{item['value_raw']}` | `{', '.join(item['quality_flags'])}` | `{source}` | [open]({item['workbench_url']}) |"
        )
    report_lines.extend([
        "",
        "`value_raw` preserves the original workbook string. `value` is the re-parsed numeric value when parsing succeeds; any difference is recorded in `value_parse_flags`. Flags are review prompts and do not silently overwrite the original string or unit.",
    ])
    (REPORTS / "horates_quality_report.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    # Windows PowerShell may expose a legacy code page; keep the CLI summary
    # ASCII-safe while JSON files retain their UTF-8 content.
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
