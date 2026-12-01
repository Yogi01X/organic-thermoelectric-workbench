from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATCHES_PATH = ROOT / "data" / "registry" / "horates_zotero_matches.json"
OUT_PATH = ROOT / "data" / "registry" / "horates_zotero_source_manifest.jsonl"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_slug(doi: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", doi.lower()).strip("_")[:72]


def role_for(path: Path) -> str:
    name = path.name.lower()
    if any(marker in name for marker in ("sup", "support", "supplement", "si_", "_si")):
        return "supplementary_information"
    return "main_article_or_attachment"


def main() -> int:
    from paperwork.cli import ingest_file
    from paperwork.parser import parse_paper

    payload = json.loads(MATCHES_PATH.read_text(encoding="utf-8"))
    path_info: dict[str, dict] = {}
    for item in payload["matches"]:
        item_paths: list[str] = []
        for candidate in item["zotero_matches"]:
            for file_path in candidate["existing_files"]:
                item_paths.append(file_path)
                key = str(Path(file_path).resolve()).lower()
                info = path_info.setdefault(
                    key,
                    {
                        "path": str(Path(file_path).resolve()),
                        "dois": [],
                        "bibtex_keys": [],
                        "titles": [],
                        "record_ids": [],
                    },
                )
                doi = candidate["doi"]
                if doi not in info["dois"]:
                    info["dois"].append(doi)
                if candidate.get("bibtex_key") and candidate["bibtex_key"] not in info["bibtex_keys"]:
                    info["bibtex_keys"].append(candidate["bibtex_key"])
                if candidate.get("title") and candidate["title"] not in info["titles"]:
                    info["titles"].append(candidate["title"])
        for record_id in item.get("occurrences", []):
            for file_path in item_paths:
                path_info[str(Path(file_path).resolve()).lower()]["record_ids"].append(record_id)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, dict] = {}
    if OUT_PATH.exists():
        for line in OUT_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                existing[record["source_id"]] = record

    results = []
    for index, info in enumerate(sorted(path_info.values(), key=lambda item: item["path"].lower()), start=1):
        source = Path(info["path"])
        if not source.is_file():
            results.append({"status": "missing", "path": str(source), "dois": info["dois"]})
            continue
        if source.suffix.lower() != ".pdf":
            results.append({"status": "skipped_non_pdf", "path": str(source), "dois": info["dois"]})
            continue
        digest = sha256_file(source)
        doi = info["dois"][0]
        paper_id = f"horates_{safe_slug(doi)}"
        version_id = f"zotero_{digest[:10]}"
        try:
            ingest_status, source_record = ingest_file(
                str(source),
                paper_id=paper_id,
                version_id=version_id,
                copy=True,
                access_status="zotero_local",
            )
            source_id = source_record["source_id"]
            enriched = {
                **source_record,
                "dataset": "HORATES",
                "dois": info["dois"],
                "zotero_bibtex_keys": info["bibtex_keys"],
                "zotero_titles": info["titles"],
                "horates_record_ids": sorted(set(info["record_ids"])),
                "attachment_role": role_for(source),
                "ingest_status": ingest_status,
            }
            existing[source_id] = enriched
            parsed = parse_paper(paper_id, version_id)
            result = {
                "status": "parsed",
                "source_id": source_id,
                "paper_id": paper_id,
                "version_id": version_id,
                "pages": parsed["document"]["page_count"],
                "markdown_pages": parsed["document"]["markdown_page_count"],
                "markdown_images": parsed["document"]["markdown_image_count"],
                "dois": info["dois"],
                "file": source.name,
            }
            results.append(result)
            print(json.dumps({"progress": f"{index}/{len(path_info)}", **result}, ensure_ascii=False), flush=True)
        except Exception as exc:  # keep the batch moving and report the exact failure
            result = {"status": "failed", "path": str(source), "dois": info["dois"], "error": repr(exc)}
            results.append(result)
            print(json.dumps({"progress": f"{index}/{len(path_info)}", **result}, ensure_ascii=False), file=sys.stderr, flush=True)

    with OUT_PATH.open("w", encoding="utf-8", newline="\n") as handle:
        for record in existing.values():
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    summary = {
        "candidate_pdf_count": len(path_info),
        "parsed_count": sum(result.get("status") == "parsed" for result in results),
        "failed_count": sum(result.get("status") == "failed" for result in results),
        "missing_count": sum(result.get("status") == "missing" for result in results),
        "manifest": str(OUT_PATH),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed_count"] == 0 and summary["missing_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
