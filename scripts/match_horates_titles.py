from __future__ import annotations

import json
import re
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "data" / "registry"


def normalize(text: str | None) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text).lower()
    text = re.sub(r"[{}]", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def fetch(doi: str) -> dict:
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
    request = urllib.request.Request(url, headers={"User-Agent": "paper-workbench/0.1 (mailto:researcher@example.invalid)"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        message = payload.get("message", {})
        return {"doi": doi, "title": (message.get("title") or [None])[0], "author": message.get("author", [])[:3], "ok": True}
    except Exception as exc:
        return {"doi": doi, "title": None, "ok": False, "error": repr(exc)}


def parse_bib_titles(text: str) -> list[dict]:
    entries = []
    for index, chunk in enumerate(text.split("\n\n@")):
        block = chunk if index == 0 else "@" + chunk
        key_match = re.search(r"^@[^{]+\{([^,]+),", block)
        title_match = re.search(r"(?im)^\s*title\s*=\s*\{(.*?)\},?\s*$", block)
        if key_match and title_match:
            entries.append({"bibtex_key": key_match.group(1).strip(), "title": title_match.group(1).strip()})
    return entries


def main() -> None:
    match = json.loads((REGISTRY / "horates_zotero_matches.json").read_text(encoding="utf-8"))
    dois = [item["doi"] for item in match["matches"] if not item["zotero_matches"]]
    metadata = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(fetch, doi): doi for doi in dois}
        for future in as_completed(futures):
            metadata.append(future.result())
    bib = parse_bib_titles((REGISTRY / "zotero_all.bib").read_text(encoding="utf-8"))
    normalized_bib = [(entry, normalize(entry["title"])) for entry in bib]
    candidates = []
    for item in sorted(metadata, key=lambda x: x["doi"]):
        title = item.get("title")
        scored = []
        if title:
            target = normalize(title)
            for entry, candidate_title in normalized_bib:
                score = SequenceMatcher(None, target, candidate_title).ratio()
                if score >= 0.72:
                    scored.append({"score": round(score, 4), **entry})
            scored.sort(key=lambda x: (-x["score"], x["bibtex_key"]))
        candidates.append({**item, "zotero_title_candidates": scored[:5]})
    output = REGISTRY / "horates_unmatched_title_candidates.json"
    output.write_text(json.dumps({"count": len(candidates), "items": candidates}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"doi_count": len(candidates), "crossref_ok": sum(item.get("ok") for item in candidates), "candidate_hits_ge_0_9": sum(bool(item["zotero_title_candidates"] and item["zotero_title_candidates"][0]["score"] >= 0.9) for item in candidates), "output": str(output)}, ensure_ascii=False, indent=2))
    print(json.dumps([{"doi": item["doi"], "title": item.get("title"), "top": item["zotero_title_candidates"][:1]} for item in candidates], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
