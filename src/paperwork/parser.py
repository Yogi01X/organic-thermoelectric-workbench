from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .cli import REGISTRY_PATH, WORKBENCH_ROOT, now_iso


def load_records() -> list[dict]:
    if not REGISTRY_PATH.exists():
        return []
    records: list[dict] = []
    for line in REGISTRY_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def find_record(paper_id: str, version_id: str | None = None) -> dict:
    candidates = [r for r in load_records() if r.get("paper_id") == paper_id]
    if version_id:
        candidates = [r for r in candidates if r.get("version_id") == version_id]
    if not candidates:
        raise FileNotFoundError(f"paper not registered: {paper_id}/{version_id or '*'}")
    return candidates[-1]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _upsert_jsonl(path: Path, key: str, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    replaced = False
    for index, existing in enumerate(records):
        if existing.get(key) == record.get(key):
            records[index] = record
            replaced = True
            break
    if not replaced:
        records.append(record)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for item in records:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def parse_paper(paper_id: str, version_id: str | None = None) -> dict:
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError("PyMuPDF is required for the PDF parser") from exc

    source_record = find_record(paper_id, version_id)
    source_path = Path(source_record.get("managed_path") or source_record["source_path"])
    if not source_path.is_file():
        raise FileNotFoundError(f"source file not found: {source_path}")
    if source_path.suffix.lower() != ".pdf":
        raise ValueError(f"the first parser supports PDF only: {source_path.name}")

    version_id = source_record["version_id"]
    output_dir = WORKBENCH_ROOT / "data" / "normalized" / paper_id / version_id
    doc = fitz.open(source_path)
    pages: list[dict] = []
    blocks: list[dict] = []
    figures: list[dict] = []
    nonempty_pages = 0
    for page_index in range(doc.page_count):
        page = doc.load_page(page_index)
        text = page.get_text("text") or ""
        text = text.strip()
        if text:
            nonempty_pages += 1
        page_number = page_index + 1
        page_record = {
            "page_id": f"{paper_id}:{version_id}:page-{page_number}",
            "paper_id": paper_id,
            "version_id": version_id,
            "page": page_number,
            "text": text,
            "char_count": len(text),
            "source_anchor": {
                "source_id": source_record["source_id"],
                "page": page_number,
                "bbox": [0, 0, page.rect.width, page.rect.height],
            },
        }
        pages.append(page_record)
        blocks.append(
            {
                "block_id": f"{paper_id}:{version_id}:block-page-{page_number}",
                "block_type": "page_text",
                "text": text,
                "section_path": [],
                "source_anchor": page_record["source_anchor"],
            }
        )
        for image_index, image in enumerate(page.get_images(full=True), start=1):
            figures.append(
                {
                    "figure_id": f"{paper_id}:{version_id}:image-{page_number}-{image_index}",
                    "paper_id": paper_id,
                    "version_id": version_id,
                    "page": page_number,
                    "image_index": image_index,
                    "xref": image[0],
                    "status": "detected_pending_review",
                    "source_anchor": page_record["source_anchor"],
                }
            )
    metadata = dict(doc.metadata or {})
    page_count = doc.page_count
    markdown_pages: list[dict] = []
    markdown_parser_error: str | None = None
    markdown_parser_name = "not_installed"
    markdown_assets = output_dir / "markdown_assets"
    try:
        import pymupdf4llm

        markdown_assets.mkdir(parents=True, exist_ok=True)
        for stale_asset in markdown_assets.glob("*.png"):
            stale_asset.unlink(missing_ok=True)
        parser_name = "PyMuPDF4LLM"
        try:
            markdown_chunks = pymupdf4llm.to_markdown(
                doc,
                page_chunks=True,
                write_images=True,
                image_path=str(markdown_assets),
                image_format="png",
            )
        except Exception as exc:
            markdown_parser_error = f"image-aware Markdown extraction failed: {type(exc).__name__}: {exc}"
            parser_name = "PyMuPDF4LLM-text-only"
            try:
                markdown_chunks = pymupdf4llm.to_markdown(doc, page_chunks=True, write_images=False)
            except Exception as text_exc:
                markdown_parser_error += f"; text-only retry failed: {type(text_exc).__name__}: {text_exc}"
                parser_name = "PyMuPDF-text-fallback"
                markdown_chunks = [
                    {"text": page_record["text"], "page_boxes": []}
                    for page_record in pages
                ]
        markdown_parser_name = parser_name
        for page_number, chunk in enumerate(markdown_chunks, start=1):
            image_files = sorted(
                path.name
                for path in markdown_assets.glob(f"{source_path.name}-{page_number:04d}-*.png")
            )
            markdown_pages.append(
                {
                    "paper_id": paper_id,
                    "version_id": version_id,
                    "page": page_number,
                    "markdown": str(chunk.get("text", "")),
                    "page_boxes": chunk.get("page_boxes", []),
                    "image_files": image_files,
                    "parser": parser_name,
                    "source_anchor": {
                        "source_id": source_record["source_id"],
                        "page": page_number,
                    },
                }
            )
    except ImportError:
        markdown_pages = []
        markdown_parser_error = "pymupdf4llm is not installed"
    doc.close()

    document = {
        "paper_id": paper_id,
        "version_id": version_id,
        "source_id": source_record["source_id"],
        "source_path": str(source_path),
        "parser": "PyMuPDF",
        "parsed_at": now_iso(),
        "metadata": metadata,
        "page_count": page_count,
        "nonempty_pages": nonempty_pages,
        "image_count": len(figures),
        "table_count": 0,
        "tables_status": "not_yet_extracted",
        "formula_status": "not_yet_decoded",
        "markdown_parser": markdown_parser_name,
        "markdown_parser_error": markdown_parser_error,
        "markdown_page_count": len(markdown_pages),
        "markdown_image_count": sum(len(item.get("image_files", [])) for item in markdown_pages),
    }
    _write_json(output_dir / "document.json", document)
    _write_json(output_dir / "pages.json", pages)
    _write_json(output_dir / "figures.json", figures)
    _write_json(output_dir / "markdown_pages.json", markdown_pages)
    with (output_dir / "blocks.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for block in blocks:
            handle.write(json.dumps(block, ensure_ascii=False) + "\n")

    qa = {
        "qa_id": f"qa_{paper_id}_{version_id}",
        "paper_id": paper_id,
        "version_id": version_id,
        "created_at": now_iso(),
        "status": "needs_review",
        "checks": {
            "page_count": page_count,
            "nonempty_pages": nonempty_pages,
            "image_count": len(figures),
            "table_count": 0,
            "tables": "pending",
            "formulas": "pending",
            "visual_page_check": "pending",
        },
        "tasks": [
            {
                "task_id": f"qa_{paper_id}_{version_id}:metadata",
                "category": "metadata",
                "title": "Confirm paper identity and metadata",
                "evidence": f"File: {source_path.name}; title and authors come from PDF metadata.",
                "status": "open",
            },
            {
                "task_id": f"qa_{paper_id}_{version_id}:text",
                "category": "text",
                "title": "Confirm full-text extraction",
                "evidence": f"Text was extracted from {nonempty_pages}/{page_count} pages; spot-check equations, subscripts, superscripts, and special symbols.",
                "status": "open",
            },
            {
                "task_id": f"qa_{paper_id}_{version_id}:visual",
                "category": "visual",
                "title": "Spot-check page layout and captions",
                "evidence": f"Spot-check page 1 and a page containing image objects to confirm captions, columns, and subscripts/superscripts are aligned.",
                "status": "open",
            },
            {
                "task_id": f"qa_{paper_id}_{version_id}:figures",
                "category": "figures",
                "title": "Inspect image objects and decide what to digitize",
                "evidence": f"Detected {len(figures)} image object(s); decide which are plots, photographs, or schematics.",
                "status": "open" if figures else "not_applicable",
            },
            {
                "task_id": f"qa_{paper_id}_{version_id}:tables",
                "category": "tables",
                "title": "Check for tables and start table extraction",
                "evidence": "The current PDF parser has not extracted tables; use the page view to decide whether Docling/TableFormer is needed.",
                "status": "open",
            },
            {
                "task_id": f"qa_{paper_id}_{version_id}:formulas",
                "category": "formulas",
                "title": "Check whether equations and units need manual repair",
                "evidence": "Equations have not been decoded; check variables, subscripts, superscripts, Greek letters, and units.",
                "status": "open",
            },
        ],
        "notes": ["PDF text and image inventory created; tables and formulas require specialized extraction."],
    }
    qa_path = WORKBENCH_ROOT / "data" / "qa" / "qa_queue.jsonl"
    _upsert_jsonl(qa_path, "qa_id", qa)
    _write_json(WORKBENCH_ROOT / "data" / "qa" / f"{paper_id}_{version_id}.json", qa)
    return {"document": document, "qa": qa, "output_dir": str(output_dir)}
