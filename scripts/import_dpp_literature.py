#!/usr/bin/env python
"""Merge curated DPP literature observations into the canonical observation store.

This is a separate curation channel, not a second HORATES import. Existing
HORATES records are preserved byte-for-record; records identified by
``dataset == DPP_LITERATURE`` are deterministically regenerated from
``data/curation/dpp_literature_records.json``. This makes updates idempotent and
prevents the DOI-linked papers already in HORATES from being duplicated.

Usage:
  python scripts/import_dpp_literature.py --dry-run
  python scripts/import_dpp_literature.py
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from horates_to_observations import temperature_kelvins  # noqa: E402
from paperwork.quality import observation_flags, pair_consistency, needs_review  # noqa: E402

INPUT = ROOT / "data" / "curation" / "dpp_literature_records.json"
OBSERVATIONS = ROOT / "data" / "science" / "horates_observations.jsonl"
REPORT = ROOT / "reports" / "dpp_literature_import_report.json"
SCHEMA = ROOT / "schemas" / "observation.schema.json"
DATASET = "DPP_LITERATURE"
LOCAL_EXTRACTS = {
    "10.1038/srep44704": "data/raw/dpp_literature/source_extracts/10.1038_srep44704.md",
    "10.1002/aelm.202000249": "data/raw/dpp_literature/source_extracts/10.1002_aelm.202000249.md",
    "10.31635/ccschem.021.202101070": "data/raw/dpp_literature/source_extracts/10.31635_ccschem.021.202101070.md",
    "10.1021/acs.chemmater.5c02923": "data/raw/dpp_literature/source_extracts/10.1021_acs.chemmater.5c02923.md",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def materialize(record: dict) -> list[dict]:
    output = []
    for item in record["observations"]:
        value = float(item["value"])
        uncertainty = item.get("uncertainty")
        uncertainty = None if uncertainty is None else float(uncertainty)
        raw_temperature = item.get("temperature_raw")
        # Thermal history is not a measurement temperature. Keep narrative
        # annealing conditions in temperature_raw but do not pretend it is a
        # numeric measurement temperature for PF pairing.
        if raw_temperature and "anneal" not in str(raw_temperature).lower():
            kelvins = temperature_kelvins(raw_temperature)
        else:
            kelvins = []
        observation_id = hashlib.sha1(f"{record['record_id']}::DPP::{item['property_id']}".encode()).hexdigest()[:16]
        doi = record["source"]["doi"]
        anchor = dict(record["source_anchor"])
        anchor["doi"] = doi
        if len(doi) == 1 and doi[0].lower() in LOCAL_EXTRACTS:
            local_extract = ROOT / LOCAL_EXTRACTS[doi[0].lower()]
            if not local_extract.is_file():
                raise FileNotFoundError(f"missing archived source extract: {local_extract}")
            anchor["local_source_extract"] = LOCAL_EXTRACTS[doi[0].lower()]
        parsed = {
            "kind": "scalar_with_uncertainty" if uncertainty is not None else "scalar",
            "value": value,
            "flags": [],
        }
        flags = observation_flags(item["property_id"], parsed)
        result = {
            "observation_id": f"dpp_obs_{observation_id}",
            "schema_version": "1.0",
            "dataset": DATASET,
            "record_id": record["record_id"],
            "dataset_type": record.get("dataset_type"),
            "sample": {
                "polymer": record["material"],
                "form": record.get("condition", {}).get("form_of_sample"),
                "orientation": record.get("condition", {}).get("orientation"),
                "structure_entity_id": record.get("structure_entity_id"),
            },
            "property_id": item["property_id"],
            "property": item["property_id"],
            "property_label_in_source": item.get("property_label_in_source"),
            "geometry": item.get("geometry", "in_plane" if "in-plane" in str(item.get("method_raw", "")).lower() else "unspecified"),
            "value_raw": item["value_raw"],
            "value": value,
            "uncertainty": uncertainty,
            "value_low": value - uncertainty if uncertainty is not None else None,
            "value_high": value + uncertainty if uncertainty is not None else None,
            "value_parse_kind": parsed["kind"],
            "value_cleaned": item["value_raw"],
            "value_parse_flags": [],
            "unit": item["unit"],
            "temperature_raw": raw_temperature,
            "temperature_kelvins": kelvins,
            "method_raw": item.get("method_raw"),
            "determination_method": item.get("determination_method"),
            "value_basis": item.get("value_basis", "reported_in_paper"),
            "condition": record.get("condition", {}),
            "value_type": "reported",
            "legacy_value_type": "reported_numeric",
            "quality_status": "needs_review" if needs_review(flags) else "unverified",
            "quality_flags": flags,
            "physical_checks": [],
            "physical_check_refs": [],
            "review_status": "curated_from_primary_literature",
            "source": record["source"],
            "source_anchor": anchor,
        }
        output.append(result)
    return output


def validate_new_records(records: list[dict]) -> list[str]:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = []
    for record in records:
        errors.extend(f"{record['observation_id']}: {error.message}" for error in validator.iter_errors(record))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="validate and report without writing the observation store")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    payload = json.loads(INPUT.read_text(encoding="utf-8"))
    curated = [observation for record in payload["records"] for observation in materialize(record)]
    keys = [(item["record_id"], item["property_id"]) for item in curated]
    duplicate_keys = [key for key, count in collections.Counter(keys).items() if count > 1]
    if duplicate_keys:
        raise SystemExit(f"duplicate curated record/property keys: {duplicate_keys}")
    errors = validate_new_records(curated)
    if errors:
        print("\n".join(errors[:20]), file=sys.stderr)
        raise SystemExit(f"{len(errors)} schema error(s); nothing written")

    existing = [json.loads(line) for line in OBSERVATIONS.read_text(encoding="utf-8").splitlines() if line.strip()]
    retained = [item for item in existing if item.get("dataset") != DATASET]
    colliding_ids = {item["observation_id"] for item in retained}.intersection(item["observation_id"] for item in curated)
    if colliding_ids:
        raise SystemExit(f"curated observation IDs collide with retained records: {sorted(colliding_ids)}")

    # Apply PF consistency checks only within new curated records. Different
    # concentrations, polarities, and main-text/SI optima have different
    # record_ids, so they are never illegitimately paired.
    curated_by_record: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    for item in curated:
        curated_by_record[item["record_id"]][item["property_id"]] = item
    for properties in curated_by_record.values():
        pf = properties.get("power_factor")
        if pf is None:
            continue
        check = pair_consistency(properties.get("electrical_conductivity"), properties.get("seebeck_coefficient"), pf)
        if check is None:
            continue
        pf["physical_checks"].append(check)
        if check.get("consistent") is True:
            pf["quality_flags"].append("pf_consistent_with_sigma_seebeck")
        elif check.get("consistent") is False:
            pf["quality_flags"].append("pf_consistency_failed")
            pf["quality_status"] = "needs_review"

    merged = retained + curated
    report = {
        "schema_version": "1.0",
        "checked_at": utc_now(),
        "dry_run": args.dry_run,
        "input": str(INPUT),
        "input_sha256": hashlib.sha256(INPUT.read_bytes()).hexdigest(),
        "curated_source_records": len(payload["records"]),
        "curated_observations": len(curated),
        "retained_observations": len(retained),
        "replaced_previous_dpp_literature_observations": len(existing) - len(retained),
        "total_observations": len(merged),
        "papers": sorted({doi for item in curated for doi in item["source"]["doi"]}),
        "properties": dict(collections.Counter(item["property_id"] for item in curated)),
        "observation_ids": [item["observation_id"] for item in curated],
        "quality_statuses": dict(collections.Counter(item["quality_status"] for item in merged)),
    }
    if not args.dry_run:
        temporary = OBSERVATIONS.with_suffix(".jsonl.tmp")
        temporary.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in merged), encoding="utf-8")
        temporary.replace(OBSERVATIONS)
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
