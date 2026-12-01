from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import openpyxl


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "horates"
REGISTRY_DIR = ROOT / "data" / "registry"
DOI_RE = re.compile(r"(?:https?://doi\.org/|doi:\s*)?(10\.\d{4,9}/[-._;()/:A-Z0-9]+)", re.I)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def text(value: object) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def unique_headers(row: list[object]) -> list[str]:
    seen: dict[str, int] = defaultdict(int)
    headers: list[str] = []
    for index, value in enumerate(row, start=1):
        base = text(value) or f"unnamed_{index}"
        seen[base] += 1
        headers.append(base if seen[base] == 1 else f"{base}__{seen[base]}")
    return headers


def extract_dois(value: object) -> list[str]:
    if value is None:
        return []
    found = []
    for match in DOI_RE.findall(str(value)):
        doi = match.rstrip(".,;)")
        if doi.lower() not in {item.lower() for item in found}:
            found.append(doi)
    return found


def inspect_workbook(path: Path) -> tuple[list[dict], dict]:
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=False)
    records: list[dict] = []
    for sheet in workbook.worksheets:
        rows = sheet.iter_rows(values_only=True)
        header_row_number = None
        headers: list[str] = []
        buffered: list[tuple[int, tuple[object, ...]]] = []
        for row_number, row in enumerate(rows, start=1):
            values = list(row)
            if header_row_number is None and "Polymer" in values and "DOI" in values:
                header_row_number = row_number
                headers = unique_headers(values)
                continue
            if header_row_number is not None:
                buffered.append((row_number, row))
        if header_row_number is None:
            continue
        dataset_type = "n_type" if "N-type" in path.name else "p_type"
        for row_number, row in buffered:
            values = {headers[index]: text(row[index]) if index < len(row) else None for index in range(len(headers))}
            if not any(value is not None for value in values.values()):
                continue
            dois = extract_dois(values.get("DOI"))
            reference = values.get("Reference")
            records.append(
                {
                    "record_id": f"horates:{dataset_type}:{sheet.title}:{row_number}",
                    "dataset": "HORATES",
                    "dataset_type": dataset_type,
                    "workbook": path.name,
                    "sheet": sheet.title,
                    "row": row_number,
                    "dois": dois,
                    "reference": reference,
                    "polymer": values.get("Polymer"),
                    "values": values,
                }
            )
    workbook.close()
    return records, {"file": path.name, "sha256": sha256(path), "size_bytes": path.stat().st_size}


def main() -> None:
    all_records: list[dict] = []
    source_files: list[dict] = []
    for path in sorted(RAW_DIR.glob("*.xlsx")):
        records, source = inspect_workbook(path)
        all_records.extend(records)
        source_files.append(source | {"record_count": len(records)})

    doi_occurrences: dict[str, list[str]] = defaultdict(list)
    doi_refs: dict[str, list[str]] = defaultdict(list)
    for record in all_records:
        for doi in record["dois"]:
            key = doi.lower()
            doi_occurrences[key].append(record["record_id"])
            if record.get("reference") and record["reference"] not in doi_refs[key]:
                doi_refs[key].append(record["reference"])

    doi_manifest = {
        "dataset": "HORATES",
        "source_record": "https://doi.org/10.5281/zenodo.14866868",
        "source_files": source_files,
        "record_count": len(all_records),
        "unique_doi_count": len(doi_occurrences),
        "records_with_doi_count": sum(bool(record["dois"]) for record in all_records),
        "records_without_doi_count": sum(not record["dois"] for record in all_records),
        "dois": [
            {"doi": doi, "occurrences": occurrences, "references": doi_refs[doi]}
            for doi, occurrences in sorted(doi_occurrences.items())
        ],
        "records_without_doi": [record for record in all_records if not record["dois"]],
    }
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)
    with (REGISTRY_DIR / "horates_records.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for record in all_records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    (REGISTRY_DIR / "horates_doi_manifest.json").write_text(
        json.dumps(doi_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({key: doi_manifest[key] for key in ("record_count", "unique_doi_count", "records_with_doi_count", "records_without_doi_count")}, indent=2))
    print(json.dumps({"source_files": source_files}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
