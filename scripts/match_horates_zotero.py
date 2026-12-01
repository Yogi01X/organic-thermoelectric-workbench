from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "data" / "registry" / "horates_doi_manifest.json"
BIB_PATH = ROOT / "data" / "registry" / "zotero_all.bib"
OUT_PATH = ROOT / "data" / "registry" / "horates_zotero_matches.json"


def unescape(value: str) -> str:
    return value.replace(r"\:", ":").replace(r"\&", "&").replace(r"\_", "_").replace(r"\%", "%")


def bib_entries(text: str) -> list[dict]:
    chunks = text.split("\n\n@")
    entries: list[dict] = []
    for index, chunk in enumerate(chunks):
        block = chunk if index == 0 else "@" + chunk
        if not block.lstrip().startswith("@"):
            continue
        key_match = re.search(r"^@[^{]+\{([^,]+),", block)
        doi_match = re.search(r"(?im)^\s*doi\s*=\s*\{([^}]*)\}", block)
        title_match = re.search(r"(?im)^\s*title\s*=\s*\{(.*?)\},?\s*$", block)
        file_match = re.search(r"(?im)^\s*file\s*=\s*\{(.*?)\},?\s*$", block, re.S)
        if not key_match or not doi_match:
            continue
        files = []
        if file_match:
            for candidate in file_match.group(1).split(";"):
                candidate = unescape(candidate.strip())
                path_match = re.search(r"([A-Za-z]:[\\/].*)", candidate)
                path = path_match.group(1) if path_match else candidate
                path = path.split(":application/pdf", 1)[0].split(":text/html", 1)[0]
                if path.lower().endswith((".pdf", ".html", ".htm")):
                    files.append(path)
        entries.append(
            {
                "bibtex_key": key_match.group(1).strip(),
                "doi": doi_match.group(1).strip().lower(),
                "title": title_match.group(1).strip() if title_match else None,
                "files": files,
            }
        )
    return entries


def main() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = bib_entries(BIB_PATH.read_text(encoding="utf-8"))
    by_doi: dict[str, list[dict]] = {}
    for entry in entries:
        by_doi.setdefault(entry["doi"], []).append(entry)

    matches = []
    for item in manifest["dois"]:
        doi = item["doi"].lower()
        enriched_candidates = []
        for original in by_doi.get(doi, []):
            candidate = dict(original)
            candidate = dict(candidate)
            candidate["existing_files"] = [path for path in candidate["files"] if Path(path).is_file()]
            candidate["missing_files"] = [path for path in candidate["files"] if not Path(path).is_file()]
            enriched_candidates.append(candidate)
        matches.append({**item, "zotero_matches": enriched_candidates})

    output = {
        "dataset": "HORATES",
        "zotero_bib": str(BIB_PATH),
        "unique_doi_count": len(matches),
        "matched_doi_count": sum(bool(item["zotero_matches"]) for item in matches),
        "matched_with_existing_pdf_count": sum(
            any(candidate["existing_files"] for candidate in item["zotero_matches"])
            for item in matches
        ),
        "unmatched_dois": [item["doi"] for item in matches if not item["zotero_matches"]],
        "matches": matches,
    }
    OUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: output[key] for key in ("unique_doi_count", "matched_doi_count", "matched_with_existing_pdf_count")}, indent=2))
    print(json.dumps({"unmatched_dois": output["unmatched_dois"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
