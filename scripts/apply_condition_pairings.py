"""Apply source-scoped condition pairs without changing published numbers.

The curation registry is deliberately narrower than DOI or workbook-row
matching. Only an explicit new pairing rule may introduce sample_condition_id.
Legacy PF arithmetic on Min 2023 is retained but marked inactive because it
joins independently reported extrema, not a sample-conditioned measurement.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OBSERVATIONS = ROOT / "data" / "science" / "horates_observations.jsonl"
REGISTRY = ROOT / "data" / "curation" / "dpp_condition_pairings.json"
REPORT = ROOT / "reports" / "condition_pairing_review.md"
IMMUTABLE_FIELDS = {
    "observation_id", "record_id", "property_id", "value", "value_raw", "unit",
    "sample", "condition", "source_anchor", "geometry", "method", "value_type",
}


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def source_dois(observation: dict) -> set[str]:
    values = list((observation.get("source") or {}).get("doi") or [])
    values += list((observation.get("source_anchor") or {}).get("doi") or [])
    return {str(value).lower() for value in values}


def scoped_dois(registry: dict) -> set[str]:
    return {entry["source_doi"].lower() for entry in registry["observations"]}


def retire_record_only_check(observation: dict, retirement: dict) -> None:
    """Keep the original arithmetic visible, but stop treating it as valid pairing."""
    for check in observation.get("physical_checks", []):
        if check.get("record_id") != retirement["record_id"]:
            continue
        check["active"] = False
        check["pairing_scope"] = "legacy_workbook_record_only"
        check["retirement_reason"] = retirement["reason"]
        check["curation_registry"] = "data/curation/dpp_condition_pairings.json"
    for item in observation.get("physical_check_refs", []):
        item["active"] = False
        item["retirement_reason"] = retirement["reason"]


def validate_digitized_evidence(registry: dict) -> dict:
    """Load the exact reviewed figure artifacts or abort before any file write."""
    specification = registry.get("digitized_evidence")
    if not specification:
        return {"links": {}, "full_matches": 0}
    paths = {}
    for key in ("audit_file", "joined_file"):
        path = (ROOT / specification[key]).resolve()
        path.relative_to(ROOT)
        if not path.is_file():
            raise FileNotFoundError(path)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        expected = specification[f"{key.removesuffix('_file')}_sha256"].lower()
        if actual != expected:
            raise ValueError(f"Reviewed digitized-evidence hash mismatch: {path}")
        paths[key] = path
    audit = json.loads(paths["audit_file"].read_text(encoding="utf-8"))
    with paths["joined_file"].open(encoding="utf-8", newline="") as handle:
        joined = list(csv.DictReader(handle))
    matching = audit["matching"]
    expected_count = specification["expected_full_match_count"]
    if audit["source"]["doi"].lower() != specification["source_doi"].lower():
        raise ValueError("Digitized-evidence DOI scope mismatch")
    if matching["matched_points"] != expected_count or len(joined) != expected_count:
        raise ValueError("Expected a complete reviewed figure match")
    if not matching["unique_ordered_full_match"] or not matching["coherent_for_condition_inference"]:
        raise ValueError("The reviewed cross-panel match is neither unique nor coherent")
    candidates = {(row["left_point_id"], row["right_point_id"]) for row in joined}
    expected_numeric_fields = (
        "sigma_left_S_per_cm", "sigma_right_S_per_cm", "seebeck_left_microV_per_K",
        "pf_right_microW_per_m_K2", "pf_calculated_microW_per_m_K2",
        "log10_sigma_difference", "log10_pf_difference",
    )
    links = {}
    registered_entries = {entry["observation_id"]: entry for entry in registry["observations"]}
    for observation_id, link in specification["links"].items():
        registered = registered_entries.get(observation_id)
        if registered is None or registered["property_id"] != link["property_id"]:
            raise ValueError(f"Figure evidence property mismatch: {observation_id}")
        if registered["pairing_status"] != "independent_extrema":
            raise ValueError(f"Figure-derived extrema linkage must not change an explicit condition assignment: {observation_id}")
        group_name = link["audit_group"]
        group = audit["reported_extrema_comparison"][group_name]
        if (group["left_point_id"], group["right_point_id"]) not in candidates:
            raise ValueError(f"Extremum candidate is not present in the joined audited path: {group_name}")
        calculated = group["sigma_left_S_per_cm"] * group["seebeck_left_microV_per_K"] ** 2 * 1e-4
        if not math.isclose(calculated, group["pf_calculated_microW_per_m_K2"], rel_tol=1e-12):
            raise ValueError(f"Digitized PF arithmetic failed: {group_name}")
        if abs(group["log10_sigma_difference"]) > matching["constraints"]["absolute_log10_sigma_tolerance"]:
            raise ValueError(f"Digitized sigma tolerance exceeded: {group_name}")
        if abs(group["log10_pf_difference"]) > matching["constraints"]["absolute_log10_pf_tolerance"]:
            raise ValueError(f"Digitized PF tolerance exceeded: {group_name}")
        links[observation_id] = {
            **link,
            "value_basis": "digitized_estimate_not_source_reported_raw_data",
            "point_ids": {"left": group["left_point_id"], "right": group["right_point_id"]},
            "digitized_values": {key: group[key] for key in expected_numeric_fields},
            "digitization_uncertainties_not_experimental_errors": {
                "sigma_relative": group["sigma_relative_uncertainty_estimated"],
                "seebeck_relative": group["seebeck_relative_uncertainty_estimated"],
                "pf_relative": group["pf_relative_uncertainty_estimated"],
                "pf_calc_worst_case_relative": group["pf_calc_worst_case_relative_uncertainty"],
            },
            "audit_file": specification["audit_file"],
            "audit_sha256": specification["audit_sha256"],
            "joined_file": specification["joined_file"],
            "joined_sha256": specification["joined_sha256"],
            "source_locator": specification["source_locator"],
            "condition_independent_extrema_status_retained": True,
            "doping_time_assigned": False,
            "physical_specimen_identity_claimed": False,
            "interpretation_limit": specification["interpretation_limit"],
        }
    return {"links": links, "full_matches": expected_count, "audit": audit}


def apply_entry(observation: dict, entry: dict) -> None:
    observation["sample_condition_id"] = entry["sample_condition_id"]
    observation["pairing_status"] = entry["pairing_status"]
    observation["pairing_evidence"] = copy.deepcopy(entry["pairing_evidence"])
    observation["pairing_evidence"]["value_role"] = entry["value_role"]
    observation["pairing_evidence"]["curation_registry"] = "data/curation/dpp_condition_pairings.json"
    observation["pairing_evidence"]["curated_on"] = "2026-11-24"
    # sample_id remains the original descriptor. A nominal preparation condition
    # does not establish that different measurements used the same specimen.
    for flag in ["pf_cross_extrema_pairing_excluded", "pf_pairing_condition_incomplete", "pf_independent_extremum"]:
        if flag in observation.get("quality_flags", []):
            observation["quality_flags"].remove(flag)
    if entry["pairing_status"] == "independent_extrema":
        observation.setdefault("quality_flags", []).append("pf_cross_extrema_pairing_excluded")
        if entry["property_id"] == "power_factor":
            observation["quality_flags"].append("pf_independent_extremum")
    elif entry["pairing_status"] == "condition_incomplete":
        observation.setdefault("quality_flags", []).append("pf_pairing_condition_incomplete")
    if observation.get("quality_status") != "verified":
        observation["quality_status"] = "partial"

    # Preserve the previous disputed-value metadata exactly. Add a structured
    # interpretation update instead of rewriting its historical verdict.
    if entry["observation_id"] == "horates_obs_bbd0258243c356bf":
        review = observation.get("value_review")
        if review is not None:
            review["condition_context_resolution"] = {
                "status": "earlier_joint_extrema_inference_not_retained",
                "source_condition": "DPPDTT after FeCl3 doping for 10 s",
                "effect": "The approximately 400 microV/K value is retained for that explicit state. The earlier value_error_confirmed_seebeck verdict and its evidence text remain as audit history, but arithmetic involving unpaired maxima is no longer accepted as proof that this value is numerically erroneous.",
                "curation_registry": "data/curation/dpp_condition_pairings.json",
            }
            review.setdefault("historical_verdict", review.get("verdict"))


def update_quality_reports(observations: list[dict], retired_pf_checks: int) -> None:
    report_path = ROOT / "reports" / "horates_quality_report.json"
    if not report_path.exists():
        return
    summary = json.loads(report_path.read_text(encoding="utf-8"))
    flag_counts = Counter(flag for o in observations for flag in o.get("quality_flags", []))
    summary["record_count"] = len({o.get("record_id") for o in observations if o.get("record_id")})
    summary["observation_count"] = len(observations)
    summary["numeric_observation_count"] = sum(isinstance(o.get("value"), (int, float)) for o in observations)
    summary["doi_linked_observation_count"] = sum(bool((o.get("source") or {}).get("doi")) for o in observations)
    summary["source_id_linked_observation_count"] = sum(bool((o.get("source_anchor") or {}).get("source_id")) for o in observations)
    summary["zotero_linked_observation_count"] = sum(bool((o.get("source") or {}).get("zotero_sources")) for o in observations)
    summary["parse_kinds"] = dict(Counter(o.get("value_parse_kind", "unknown") for o in observations))
    summary["quality_flags"] = dict(flag_counts)
    summary["quality_statuses"] = dict(Counter(o["quality_status"] for o in observations))
    summary["inconsistent_pf_count"] = flag_counts.get("pf_consistency_failed", 0)
    summary["suspect_unit_factor_count"] = flag_counts.get("pf_suspect_unit_factor_1000", 0)
    summary["resolved_via_literature_correction_count"] = flag_counts.get("resolved_via_literature_correction", 0)
    # physical_pair_count includes checks made from sigma/S pairs. A PF check
    # that existed on a full sigma/S/PF group is also one object there.
    if summary.get("physical_pair_count") is not None:
        summary["physical_pair_count"] = max(0, summary["physical_pair_count"] - retired_pf_checks)
    if summary.get("pf_comparison_count") is not None:
        summary["pf_comparison_count"] = max(0, summary["pf_comparison_count"] - retired_pf_checks)
    summary["condition_pairing_registry"] = "data/curation/dpp_condition_pairings.json"
    summary["condition_pairing_retired_pf_checks"] = retired_pf_checks
    summary["condition_pairing_policy"] = "PF consistency requires explicit compatible sample-condition and pairing evidence."
    output = json.dumps(summary, ensure_ascii=False, indent=2)
    report_path.write_text(output, encoding="utf-8")
    (ROOT / "data" / "science" / "horates_import_summary.json").write_text(output, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Validate and summarize without changing canonical files")
    args = parser.parse_args()
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    observations = load_jsonl(OBSERVATIONS)
    original = copy.deepcopy(observations)
    ids = [o["observation_id"] for o in observations]
    if len(ids) != len(set(ids)):
        raise ValueError("Canonical observation IDs are not unique")
    by_id = {o["observation_id"]: o for o in observations}
    if set(by_id) & set(registry.keys() - {"scope", "observations"}) - {
        "schema_version", "curator", "curated_on", "status_definitions", "pairing_policy", "legacy_check_retirements", "digitized_evidence"
    }:
        raise ValueError("Unexpected registry fields or duplicate identities")
    entry_ids = [entry["observation_id"] for entry in registry["observations"]]
    if len(entry_ids) != len(set(entry_ids)):
        raise ValueError("Duplicate condition registry observation IDs")
    figure_evidence = validate_digitized_evidence(registry)
    unknown_figure_links = set(figure_evidence["links"]) - set(entry_ids)
    if unknown_figure_links:
        raise ValueError(f"Figure evidence refers to observations outside the condition registry: {sorted(unknown_figure_links)}")

    observed_dois = set().union(*(source_dois(o) for o in observations))
    missing_scopes = scoped_dois(registry) - observed_dois
    if missing_scopes:
        raise ValueError(f"Registry source DOI scopes not present: {sorted(missing_scopes)}")
    for entry in registry["observations"]:
        observation = by_id.get(entry["observation_id"])
        if observation is None:
            raise ValueError(f"Missing curated observation: {entry['observation_id']}")
        if observation["property_id"] != entry["property_id"]:
            raise ValueError(f"Property mismatch: {entry['observation_id']}")
        if entry["source_doi"].lower() not in source_dois(observation):
            raise ValueError(f"Scope mismatch: {entry['observation_id']}")
        if not math.isclose(observation["value"], entry["expected_value"], rel_tol=0.0, abs_tol=1e-10):
            raise ValueError(f"Published value differs from curation expectation: {entry['observation_id']}")

    for retirement in registry["legacy_check_retirements"]:
        matching = [o for o in observations if o.get("record_id") == retirement["record_id"]]
        if {o["observation_id"] for o in matching} != set(retirement["pf_observation_ids"]):
            raise ValueError(f"Legacy-check scope mismatch: {retirement['record_id']}")
        for observation in matching:
            retire_record_only_check(observation, retirement)
        pf = by_id[retirement["pf_observation_id"]]
        had_active_failure = bool(pf.get("physical_checks")) and "pf_consistency_failed" in pf.get("quality_flags", [])
        flags = pf.setdefault("quality_flags", [])
        if "pf_consistency_failed" in flags:
            flags.remove("pf_consistency_failed")
        pf["pairing_review"] = {
            "retired_record_only_pf_check": True,
            "retired_active_flag": "pf_consistency_failed" if had_active_failure else pf.get("pairing_review", {}).get("retired_active_flag"),
            "original_arithmetic_retained": True,
            "reason": retirement["reason"],
        }
        if pf.get("quality_status") != "verified":
            pf["quality_status"] = "partial"
    for entry in registry["observations"]:
        apply_entry(by_id[entry["observation_id"]], entry)
    for observation_id, evidence in figure_evidence["links"].items():
        by_id[observation_id]["pairing_evidence"]["digitized_figure_support"] = evidence

    before = {o["observation_id"]: o for o in original}
    for observation in observations:
        old = before[observation["observation_id"]]
        if observation["observation_id"] not in entry_ids and observation != old:
            raise ValueError(f"Out-of-scope mutation: {observation['observation_id']}")
        for key in IMMUTABLE_FIELDS:
            if observation.get(key) != old.get(key):
                raise ValueError(f"Immutable field changed: {observation['observation_id']}:{key}")
    assert len(observations) == len(original)

    statuses = Counter(entry["pairing_status"] for entry in registry["observations"])
    retired = len(registry["legacy_check_retirements"])
    lines = [
        "# Condition-aware pairing review", "",
        "This stage changes curation metadata, not reported numerical values. A shared nominal condition is not proof of a shared physical specimen.", "",
        f"- Canonical observations: **{len(observations)}**",
        f"- Observations with explicit scope-checked condition/pairing metadata: **{len(entry_ids)}**",
        f"- Pairing statuses: **{dict(statuses)}**",
        f"- Retired legacy record-only PF checks: **{retired}**",
        f"- Observations changed in this run: **{sum(a != b for a, b in zip(observations, original))}**", "",
        "## Protected data", "",
        "Observation IDs, property IDs, reported values, value_raw, units, samples, legacy conditions and source anchors are checked for equality before writing. The Min arithmetic check remains in `physical_checks` with `active=false`; its published values and earlier value-dispute review remain recoverable.", "",
        "## Reviewer guidance", "",
        "Do not interpret `pf_cross_extrema_pairing_excluded` as a declaration that the reported optimum is wrong. It indicates that the optimum must not be treated as one of three simultaneously measured values. `condition_incomplete` similarly blocks unsupported cross-property assembly rather than replacing published values with PF arithmetic.",
    ]
    if figure_evidence["links"]:
        comparison = figure_evidence["audit"]["reported_extrema_comparison"]
        sigma_max = comparison["sigma_190_candidate"]
        pf_max = comparison["pf_351_5_candidate"]
        lines.extend([
            "## Min Figure 1d digitization", "",
            f"The independent calibrated extractions have a unique complete ordered {figure_evidence['full_matches']}-point match. Figure-derived estimates place the PF-maximum candidate at rank 08 (sigma = {pf_max['sigma_left_S_per_cm']:.2f} S/cm, S = {pf_max['seebeck_left_microV_per_K']:.2f} microV/K, calculated PF = {pf_max['pf_calculated_microW_per_m_K2']:.2f} microW/m/K^2), distinct from the conductivity-maximum candidate at rank 10 (sigma = {sigma_max['sigma_left_S_per_cm']:.2f} S/cm, S = {sigma_max['seebeck_left_microV_per_K']:.2f} microV/K, calculated PF = {sigma_max['pf_calculated_microW_per_m_K2']:.2f} microW/m/K^2).",
            "These values and the 6%/4%/6%/14% budgets are digitization-derived estimates, not authors' raw measurements or experimental error bars. Their artifacts and SHA-256 values are bound into the two observations' pairing_evidence records. The independent-extrema status remains, no doping time has been inferred, and no reported numeric value was overwritten.",
        ])
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = {
        "dry_run": args.dry_run,
        "observations": len(observations),
        "condition_metadata_observations": len(entry_ids),
        "pairing_statuses": dict(statuses),
        "retired_legacy_pf_checks": retired,
        "changed_in_this_run": sum(a != b for a, b in zip(observations, original)),
        "numeric_values_changed": 0,
        "digitized_full_match_points": figure_evidence["full_matches"],
        "digitized_evidence_observations": len(figure_evidence["links"]),
    }
    if not args.dry_run:
        if any(a != b for a, b in zip(observations, original)):
            backup_dir = ROOT / "data" / "curation" / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"horates_observations.pre_condition_pairing.{datetime.now():%Y%m%d-%H%M%S}.jsonl"
            shutil.copy2(OBSERVATIONS, backup)
            result["backup"] = str(backup.relative_to(ROOT))
        OBSERVATIONS.write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in observations), encoding="utf-8")
        update_quality_reports(observations, retired)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
