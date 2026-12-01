from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOWNLOAD_ROOT = ROOT / "data" / "raw" / "horates_downloaded"
OUT_PATH = ROOT / "data" / "registry" / "horates_external_source_manifest.jsonl"
HORATES_RECORDS = ROOT / "data" / "registry" / "horates_records.jsonl"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def doi_from_dir(path: Path) -> str:
    return path.name.replace("_", "/", 1)


def safe_slug(doi: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", doi.lower()).strip("_")[:72]


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from paperwork.cli import ingest_file
    from paperwork.parser import parse_paper

    existing: dict[str, dict] = {}
    if OUT_PATH.exists():
        for line in OUT_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                existing[record["source_id"]] = record

    doi_records: dict[str, list[str]] = {}
    if HORATES_RECORDS.exists():
        for line in HORATES_RECORDS.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            for doi in record.get("dois", []):
                doi_records.setdefault(doi, []).append(record["record_id"])

    pdfs = sorted(DOWNLOAD_ROOT.glob("*/*.pdf"))
    results = []
    for index, source in enumerate(pdfs, start=1):
        doi = doi_from_dir(source.parent)
        digest = sha256_file(source)
        paper_id = f"horates_{safe_slug(doi)}"
        version_id = f"oa_{digest[:10]}"
        try:
            ingest_status, source_record = ingest_file(
                str(source),
                paper_id=paper_id,
                version_id=version_id,
                copy=True,
                access_status="oa_download",
            )
            enriched = {
                **source_record,
                "dataset": "HORATES",
                "doi": doi,
                "horates_record_ids": sorted(set(doi_records.get(doi, []))),
                "download_source": "auto-paper-download:OpenAlex/Unpaywall/Crossref",
                "ingest_status": ingest_status,
            }
            existing[source_record["source_id"]] = enriched
            parsed = parse_paper(paper_id, version_id)
            result = {
                "status": "parsed",
                "source_id": source_record["source_id"],
                "paper_id": paper_id,
                "version_id": version_id,
                "pages": parsed["document"]["page_count"],
                "markdown_pages": parsed["document"]["markdown_page_count"],
                "markdown_images": parsed["document"]["markdown_image_count"],
                "doi": doi,
                "file": str(source),
            }
            results.append(result)
            print(json.dumps({"progress": f"{index}/{len(pdfs)}", **result}, ensure_ascii=False), flush=True)
        except Exception as exc:
            result = {"status": "failed", "doi": doi, "file": str(source), "error": repr(exc)}
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), file=sys.stderr, flush=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8", newline="\n") as handle:
        for record in existing.values():
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    summary = {
        "candidate_pdf_count": len(pdfs),
        "parsed_count": sum(result.get("status") == "parsed" for result in results),
        "failed_count": sum(result.get("status") == "failed" for result in results),
        "manifest": str(OUT_PATH),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
