"""Prepare a conservative, source-anchored structure extraction work queue.

This command registers candidates only.  It never writes a SMILES or marks a
literature structure as verified.  A later ChemScraper/DECIMER run can attach
an image crop and a proposed SMILES to each queue item for manual review.
"""
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NORMALIZED = ROOT / "data" / "normalized"
MANIFEST = ROOT / "data" / "registry" / "horates_zotero_source_manifest.jsonl"
OUTPUT = ROOT / "data" / "curation" / "literature_structure_extraction_queue.json"


def _manifest_rows() -> list[dict]:
    rows = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if "main" in str(row.get("attachment_role", "")).lower():
                rows.append(row)
    return rows


def _normalized_candidates(paper_id: str, version_id: str) -> tuple[Path, list[dict]] | None:
    root = NORMALIZED / paper_id / version_id
    figure_path = root / "figures.json"
    if not figure_path.exists():
        # Keep this tolerant of a shortened Zotero version directory.
        roots = sorted((NORMALIZED / paper_id).glob("*/figures.json")) if (NORMALIZED / paper_id).exists() else []
        figure_path = roots[0] if roots else None
    if figure_path is None or not figure_path.exists():
        return None
    try:
        figures = json.loads(figure_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(figures, list) or not figures:
        return None
    return figure_path.parent, [item for item in figures if isinstance(item, dict)]


def main() -> None:
    queue = []
    seen_papers: set[str] = set()
    for row in _manifest_rows():
        paper_id = str(row.get("paper_id") or "")
        if not paper_id or paper_id in seen_papers:
            continue
        candidate = _normalized_candidates(paper_id, str(row.get("version_id") or ""))
        if candidate is None:
            continue
        normalized_path, figures = candidate
        seen_papers.add(paper_id)
        queue.append(
            {
                "queue_id": f"structure_extract:{paper_id}",
                "paper_id": paper_id,
                "version_id": row.get("version_id"),
                "source_id": row.get("source_id"),
                "managed_pdf": row.get("managed_path"),
                "normalized_path": str(normalized_path),
                "candidate_methods": ["chemscraper", "decimer-segmentation", "decimer-image-transformer"],
                "preferred_targets": ["small_molecule_dopants", "monomers"],
                "polymer_repeat_unit_policy": "manual_expert_encoding; OSR proposals require human review",
                "source_type": "literature_extracted",
                "review_status": "pending_literature_verification",
                "status": "pending_manual_extraction",
                "figure_count": len(figures),
                "figure_candidates": [
                    {
                        "figure_id": item.get("figure_id"),
                        "pdf_page": item.get("page"),
                        "bbox": (item.get("source_anchor") or {}).get("bbox"),
                        "source_anchor": {
                            "paper_id": paper_id,
                            "version_id": row.get("version_id"),
                            "figure": item.get("figure_id"),
                            "pdf_page": item.get("page"),
                            "bbox": (item.get("source_anchor") or {}).get("bbox"),
                        },
                    }
                    for item in figures[:12]
                ],
            }
        )
        if len(queue) >= 5:
            break

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "purpose": "Five born-digital HORATES PDFs queued for structure figure extraction; no proposed structure is asserted yet.",
        "records": queue,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"records": len(queue), "output": str(OUTPUT)}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
