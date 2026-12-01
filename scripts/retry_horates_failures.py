from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FAILURES = ROOT / "data" / "qa" / "horates_parse_failures.json"
SOURCE_MANIFEST = ROOT / "data" / "registry" / "source_manifest.jsonl"


def main() -> int:
    from paperwork.parser import parse_paper

    failures = json.loads(FAILURES.read_text(encoding="utf-8"))["items"]
    registered = {
        record["source_id"]: record
        for record in (
            json.loads(line)
            for line in SOURCE_MANIFEST.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    results = []
    for index, item in enumerate(failures, start=1):
        if item["source_id"] == "src_f13d132858fa6c93" and (ROOT / "data/normalized/nmat3012/local-v1/document.json").exists():
            result = {"status": "already_processed_alias", "source_id": item["source_id"], "doi": item["doi"]}
            results.append(result)
            print(json.dumps({"progress": f"{index}/{len(failures)}", **result}, ensure_ascii=False), flush=True)
            continue
        record = registered.get(item["source_id"])
        if not record:
            result = {"status": "not_registered", "source_id": item["source_id"], "doi": item["doi"]}
            results.append(result)
            print(json.dumps({"progress": f"{index}/{len(failures)}", **result}, ensure_ascii=False), file=sys.stderr, flush=True)
            continue
        try:
            parsed = parse_paper(record["paper_id"], record["version_id"])
            result = {
                "status": "parsed_with_fallback_or_retry",
                "source_id": item["source_id"],
                "paper_id": record["paper_id"],
                "version_id": record["version_id"],
                "doi": item["doi"],
                "pages": parsed["document"]["page_count"],
                "markdown_pages": parsed["document"]["markdown_page_count"],
                "markdown_images": parsed["document"]["markdown_image_count"],
                "markdown_parser": parsed["document"]["markdown_parser"],
                "markdown_parser_error": parsed["document"].get("markdown_parser_error"),
            }
            results.append(result)
            print(json.dumps({"progress": f"{index}/{len(failures)}", **result}, ensure_ascii=False), flush=True)
        except Exception as exc:
            result = {"status": "failed_again", "source_id": item["source_id"], "doi": item["doi"], "error": repr(exc)}
            results.append(result)
            print(json.dumps({"progress": f"{index}/{len(failures)}", **result}, ensure_ascii=False), file=sys.stderr, flush=True)
    output = ROOT / "data" / "qa" / "horates_parse_retry_results.json"
    output.write_text(json.dumps({"count": len(results), "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        "count": len(results),
        "parsed": sum(item["status"] == "parsed_with_fallback_or_retry" for item in results),
        "already_processed_alias": sum(item["status"] == "already_processed_alias" for item in results),
        "failed_again": sum(item["status"] == "failed_again" for item in results),
        "output": str(output),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed_again"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
