"""Validate committed evaluation contracts without reading local PDFs or results."""
from __future__ import annotations

import csv
import json
import re
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALUATION = ROOT / "evaluation"
EXPECTED_RUN_FIELDS = [
    "run_id", "task_id", "arm", "replicate", "status", "expected_record_count",
    "evidence_valid_record_count", "critical_unit_error_count", "unsupported_pairing_count",
    "unsupported_inference_count", "completion_seconds", "human_correction_seconds", "output_path", "notes",
]


def validate() -> list[str]:
    errors = []
    tasks = json.loads((EVALUATION / "tasks.json").read_text(encoding="utf-8"))
    task_items = tasks.get("tasks", [])
    if tasks.get("current_task_count") != len(task_items):
        errors.append("current_task_count does not match tasks")
    if tasks.get("planned_task_count") != 12:
        errors.append("The controlled plan must retain twelve tasks")
    if len(task_items) > tasks["planned_task_count"]:
        errors.append("More tasks than planned_task_count")
    identifiers = [item.get("task_id") for item in task_items]
    if len(set(identifiers)) != len(identifiers) or any(not item for item in identifiers):
        errors.append("Task IDs must be non-empty and unique")
    if not {"p3ht-source-condition-audit", "dpp-figure-peak-audit"} <= set(identifiers):
        errors.append("Required P3HT and DPP audit tasks are missing")
    if tasks.get("external_user_invites") is not False:
        errors.append("External-user invitations must remain disabled in this phase")

    pilot = json.loads((EVALUATION / "parser_pilot.json").read_text(encoding="utf-8"))
    documents = pilot.get("documents", [])
    if pilot.get("paper_count") != len({item.get("paper_id") for item in documents}):
        errors.append("Parser-pilot paper_count mismatch")
    aggregates = {
        "document_count": len(documents),
        "page_count": sum(int(item.get("pages", 0)) for item in documents),
        "object_count": sum(int(item.get("bohr_objects", 0)) for item in documents),
        "table_count": sum(int(item.get("bohr_tables", 0)) for item in documents),
        "risk_flag_count": sum(int(item.get("risk_flags", 0)) for item in documents),
    }
    for key, actual in aggregates.items():
        if pilot.get(key) != actual:
            errors.append(f"Parser-pilot {key} mismatch: {pilot.get(key)} != {actual}")
    charged = sum((Decimal(str(item.get("charged_amount_cny", "0"))) for item in documents), Decimal("0"))
    if Decimal(str(pilot.get("charged_amount_sum_cny"))) != charged:
        errors.append("Parser-pilot charged_amount_sum_cny mismatch")
    run_ids = [item.get("parse_run_id") for item in documents]
    if len(set(run_ids)) != len(run_ids) or any(not re.fullmatch(r"pilot-\d{2}", str(run_id)) for run_id in run_ids):
        errors.append("Parser-pilot run identifiers must be unique")
    for item in documents:
        if "bohr_token" in item:
            errors.append("Parser-pilot documents must use public run identifiers")
        if not re.fullmatch(r"[0-9a-f]{64}", str(item.get("source_sha256"))):
            errors.append(f"Invalid source SHA-256 for {item.get('paper_id')}")
        if item.get("review_status") != "pending_source_review":
            errors.append(f"Parser output promoted beyond review for {item.get('paper_id')}")
    if pilot.get("manual_correction_time") is not None or pilot.get("manual_correction_time_status") != "not_measured":
        errors.append("Unmeasured manual correction time must remain null")
    if pilot.get("scanned_document_count") != 0 or "not tested" not in pilot.get("coverage_limitation", ""):
        errors.append("Scanned-document coverage must be disclosed as untested")

    with (EVALUATION / "run_results.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != EXPECTED_RUN_FIELDS:
            errors.append("run_results.csv header does not match the scoring contract")
        if list(reader):
            errors.append("The committed run_results.csv is a template and must not contain unreviewed runs")
    for path in EVALUATION.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".md", ".csv"}:
            text = path.read_text(encoding="utf-8")
            if re.search(r"\b[A-Za-z]:[\\/]|OneDrive|/Users/|/home/", text):
                errors.append(f"Private local path in {path.relative_to(ROOT)}")
    return errors


def main() -> int:
    errors = validate()
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    tasks = json.loads((EVALUATION / "tasks.json").read_text(encoding="utf-8"))
    pilot = json.loads((EVALUATION / "parser_pilot.json").read_text(encoding="utf-8"))
    print(
        f"Validated evaluation contracts: {tasks['current_task_count']}/{tasks['planned_task_count']} tasks; "
        f"{pilot['paper_count']} papers, {pilot['document_count']} documents, {pilot['page_count']} pages; "
        "no controlled Agent runs claimed."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
