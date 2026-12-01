#!/usr/bin/env python
"""Import upstream-reviewed OECheck rows into a local, append-only QA sidecar.

The input is an eleven-field, strict UTF-8 JSONL export described by
``schemas/oecheck_reviewed_export.schema.json``. This importer does not execute
OECheck or plugins, use the network, authenticate upstream review, or modify
canonical observations. Exact record_id membership is the only supported link.

Usage:
    python scripts/import_oecheck_reviewed.py reviewed_export.jsonl --dry-run
    python scripts/import_oecheck_reviewed.py reviewed_export.jsonl
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas" / "oecheck_reviewed_export.schema.json"
DEFAULT_SIDECAR = ROOT / "data" / "qa" / "oecheck_reliability_reports.jsonl"
DEFAULT_OBSERVATIONS = ROOT / "data" / "science" / "horates_observations.jsonl"
INPUT_FIELDS = (
    "record_id",
    "source",
    "technique",
    "verdict",
    "reported",
    "estimates",
    "corrected",
    "check_ids",
    "package",
    "provenance",
    "review_status",
)
LINKAGE_FIELD = "linkage"


class OECheckImportError(ValueError):
    """An input, linkage, or history error that must abort the whole import."""


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number {value!r}")


def _object_without_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate object key {key!r}")
        result[key] = value
    return result


def _reject_nonfinite(value: Any, location: str = "$") -> None:
    """Reject overflowed and literal non-finite numbers at every nesting level."""
    if isinstance(value, float) and not math.isfinite(value):
        raise OECheckImportError(f"non-finite number at {location}")
    if isinstance(value, dict):
        for key, item in value.items():
            _reject_nonfinite(item, f"{location}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_nonfinite(item, f"{location}[{index}]")


def _read_jsonl(path: Path) -> list[Any]:
    """Read strict UTF-8 JSONL without silently skipping blank/malformed rows."""
    try:
        text = path.read_bytes().decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        raise OECheckImportError(f"{path}: not strict UTF-8: {error}") from error
    if not text:
        return []
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    rows: list[Any] = []
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            raise OECheckImportError(f"{path}: line {line_number}: blank JSONL row")
        try:
            row = json.loads(
                line,
                parse_constant=_reject_constant,
                object_pairs_hook=_object_without_duplicate_keys,
            )
        except (json.JSONDecodeError, ValueError) as error:
            raise OECheckImportError(f"{path}: line {line_number}: malformed JSON: {error}") from error
        try:
            _reject_nonfinite(row, f"line {line_number}")
        except OECheckImportError as error:
            raise OECheckImportError(f"{path}: {error}") from error
        rows.append(row)
    return rows


def _validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _canonical(value: Any) -> str:
    """Type-sensitive, object-order-independent JSON equality for history rows."""
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _original_fields(row: dict[str, Any]) -> dict[str, Any]:
    return {field: row[field] for field in INPUT_FIELDS}


def _validate_row(row: Any, validator: Draft202012Validator, context: str) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise OECheckImportError(f"{context}: expected a JSON object")
    errors = sorted(
        validator.iter_errors(row),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if errors:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error.absolute_path) or '$'}: {error.message}"
            for error in errors[:3]
        )
        raise OECheckImportError(f"{context}: schema validation failed: {details}")

    estimate_ids = [estimate["estimate_id"] for estimate in row["estimates"]]
    if len(estimate_ids) != len(set(estimate_ids)):
        raise OECheckImportError(f"{context}: duplicate estimate_id in row")

    # Check IDs also have uniqueItems in the schema. Keep this explicit check
    # next to the estimate-ID invariant so both identifiers fail closed here.
    check_ids = row["check_ids"]
    if len(check_ids) != len(set(check_ids)):
        raise OECheckImportError(f"{context}: duplicate check ID in row")

    corrected = row["corrected"]
    if row["review_status"] == "rejected" and corrected is not None:
        raise OECheckImportError(f"{context}: rejected review must have corrected=null")
    if corrected is not None:
        if row["review_status"] != "approved":
            raise OECheckImportError(f"{context}: correction requires an approved review")
        eligible = [estimate for estimate in row["estimates"] if estimate["eligible"] is True]
        corrected_json = _canonical(corrected)
        if not any(corrected_json == _canonical(estimate) for estimate in eligible):
            raise OECheckImportError(
                f"{context}: corrected must exactly match an eligible estimate in the same row"
            )
    return row


def _history_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        row["record_id"],
        row["package"]["name"],
        row["package"]["version"],
        row["provenance"]["ruleset_version"],
        row["provenance"]["input_sha256"],
    )


def _observation_record_ids(path: Path | None) -> set[str] | None:
    """Return only exact record IDs; absence disables linking without inference."""
    if path is None or not path.is_file():
        return None
    observations = _read_jsonl(path)
    record_ids: set[str] = set()
    for index, observation in enumerate(observations, 1):
        if not isinstance(observation, dict):
            raise OECheckImportError(f"{path}: line {index}: observation must be an object")
        record_id = observation.get("record_id")
        if isinstance(record_id, str):
            record_ids.add(record_id)
    return record_ids


def _linkage(row: dict[str, Any], record_ids: set[str] | None) -> dict[str, Any]:
    record_id = row["record_id"]
    if record_ids is None:
        status = "unlinked"
        reason = "observation_store_unavailable"
        matched_record_id = None
    elif record_id not in record_ids:
        status = "unlinked"
        reason = "record_id_not_found"
        matched_record_id = None
    else:
        status = "linked"
        reason = None
        matched_record_id = record_id
    linkage = {
        "status": status,
        "scope": "record_only",
        "matched_record_id": matched_record_id,
        "observation_link_established": False,
    }
    if reason is not None:
        linkage["reason"] = reason
    return linkage


def _sidecar_row(row: dict[str, Any], record_ids: set[str] | None) -> dict[str, Any]:
    result = copy.deepcopy(_original_fields(row))
    result[LINKAGE_FIELD] = _linkage(row, record_ids)
    return result


def _load_existing(path: Path, validator: Draft202012Validator) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    existing = _read_jsonl(path)
    known: dict[tuple[Any, ...], str] = {}
    for index, row in enumerate(existing, 1):
        if not isinstance(row, dict) or any(field not in row for field in INPUT_FIELDS):
            raise OECheckImportError(f"{path}: line {index}: incomplete sidecar history row")
        original = _validate_row(
            _original_fields(row), validator, f"{path}: line {index}"
        )
        key = _history_key(original)
        content = _canonical(original)
        if key in known:
            if known[key] != content:
                raise OECheckImportError(
                    f"{path}: line {index}: conflicting content under history key {key!r}"
                )
            raise OECheckImportError(f"{path}: line {index}: duplicate history key {key!r}")
        known[key] = content
    return existing


def _write_jsonl_atomically(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    """Serialize completely, fsync a sibling temporary, then replace one file."""
    payload = "".join(
        json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
        for row in rows
    ).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise


def import_reports(
    input_path: Path,
    sidecar_path: Path = DEFAULT_SIDECAR,
    observations_path: Path | None = DEFAULT_OBSERVATIONS,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate and merge an export, returning counters without changing observations.

    History identity is the required five-part key. Identical original eleven
    fields under an existing key are skipped; any other content under that key
    is a conflict. Derived linkage never rewrites an existing history row.
    """
    validator = _validator()
    resolved_sidecar = sidecar_path.resolve()
    if resolved_sidecar == input_path.resolve():
        raise OECheckImportError("sidecar must not overwrite the input export; nothing written")
    if resolved_sidecar == DEFAULT_OBSERVATIONS.resolve() or (
        observations_path is not None and resolved_sidecar == observations_path.resolve()
    ):
        raise OECheckImportError("sidecar must not overwrite canonical observations; nothing written")
    raw_rows = _read_jsonl(input_path)
    rows = [
        _validate_row(row, validator, f"{input_path}: line {line_number}")
        for line_number, row in enumerate(raw_rows, 1)
    ]

    # Read and validate every dependency before creating or replacing anything.
    existing = _load_existing(sidecar_path, validator)
    record_ids = _observation_record_ids(observations_path)
    merged = list(existing)
    known: dict[tuple[Any, ...], str] = {
        _history_key(row): _canonical(_original_fields(row)) for row in existing
    }
    appended = 0
    identical = 0
    linked = 0
    unlinked = 0
    for row in rows:
        key = _history_key(row)
        content = _canonical(_original_fields(row))
        if key in known:
            if known[key] != content:
                raise OECheckImportError(
                    f"conflicting content under history key {key!r}; nothing written"
                )
            identical += 1
        else:
            candidate = _sidecar_row(row, record_ids)
            merged.append(candidate)
            known[key] = content
            appended += 1
        if _linkage(row, record_ids)["status"] == "linked":
            linked += 1
        else:
            unlinked += 1

    if appended and not dry_run:
        _write_jsonl_atomically(sidecar_path, merged)
    return {
        "dry_run": dry_run,
        "input_rows": len(rows),
        "appended": appended if not dry_run else 0,
        "would_append": appended if dry_run else 0,
        "identical": identical,
        "linked_record_rows": linked,
        "unlinked_rows": unlinked,
        "history_rows": len(existing) + appended,
        "sidecar": str(sidecar_path),
        "observation_store": str(observations_path) if observations_path is not None else None,
        "observation_store_available": record_ids is not None,
        "canonical_observations_modified": False,
        "review_authenticated": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="upstream-reviewed eleven-field OECheck JSONL export")
    parser.add_argument("--sidecar", type=Path, default=DEFAULT_SIDECAR, help=argparse.SUPPRESS)
    parser.add_argument(
        "--observations",
        type=Path,
        default=DEFAULT_OBSERVATIONS,
        help="read-only exact record_id lookup (default: canonical local observation store)",
    )
    parser.add_argument("--dry-run", action="store_true", help="validate and summarize without writing")
    args = parser.parse_args(argv)
    try:
        summary = import_reports(
            args.input,
            sidecar_path=args.sidecar,
            observations_path=args.observations,
            dry_run=args.dry_run,
        )
    except (OECheckImportError, OSError) as error:
        parser.exit(1, f"OECheck import failed: {error}; sidecar and observations left unchanged\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
