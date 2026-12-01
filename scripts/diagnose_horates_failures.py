from __future__ import annotations

import json
from pathlib import Path

import pymupdf as fitz


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "data" / "registry" / "horates_zotero_source_manifest.jsonl"


def probe(path: Path) -> dict:
    try:
        document = fitz.open(path)
        result = {"ok": True, "pages": document.page_count, "metadata": bool(document.metadata)}
        document.close()
        return result
    except Exception as exc:
        return {"ok": False, "error": repr(exc)}


def main() -> None:
    rows = [json.loads(line) for line in REGISTRY.read_text(encoding="utf-8").splitlines() if line.strip()]
    failures = []
    for record in rows:
        normalized = ROOT / "data" / "normalized" / record["paper_id"] / record["version_id"] / "document.json"
        if normalized.exists():
            continue
        managed = Path(record.get("managed_path") or record["source_path"])
        original = Path(record["source_path"])
        failures.append(
            {
                "source_id": record["source_id"],
                "doi": record.get("dois"),
                "name": record["file_name"],
                "managed_path": str(managed),
                "exists": managed.exists(),
                "size_bytes": managed.stat().st_size if managed.exists() else None,
                "original_probe": probe(original),
                "managed_probe": probe(managed),
            }
        )
    output = ROOT / "data" / "qa" / "horates_parse_failures.json"
    output.write_text(json.dumps({"count": len(failures), "items": failures}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"count": len(failures), "output": str(output), "original_ok": sum(item["original_probe"]["ok"] for item in failures), "managed_ok": sum(item["managed_probe"]["ok"] for item in failures)}, indent=2))
    print(json.dumps(failures, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
