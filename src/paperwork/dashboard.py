from __future__ import annotations

import html
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from .cli import REGISTRY_PATH, WORKBENCH_ROOT, ingest_file, now_iso
from .entities import load_entities
from .guide_view import guide_asset, guide_page
from .overview_view import overview_page
from .parser import parse_paper
from .polymer_view import polymer_page
from .plots import load_plots
from .property_view import property_page, property_payload
from .structures import load_registry, update_review_status
from .uploads import UploadError, UploadTooLarge, register_pdf_upload
from .structure_view import structure_page


def animated_architecture() -> bytes:
    svg = (WORKBENCH_ROOT / "docs" / "architecture.svg").read_bytes()
    delays = " ".join(
        f"#workflow-stage-{stage} {{ animation-delay: {(stage - 1) * 350}ms; }}"
        for stage in range(1, 6)
    )
    style = f"""<style>
        @media (prefers-reduced-motion: no-preference) {{
            [id^="workflow-stage-"] {{ animation: stage-reveal 850ms ease-out; }}
            {delays}
            @keyframes stage-reveal {{ 0%, 100% {{ opacity: 1; }} 35% {{ opacity: .25; }} }}
        }}
    </style>""".encode("utf-8")
    return svg.replace(b"</svg>", style + b"</svg>", 1)


def local_demo_html(path: Path) -> bytes:
    template = path.read_text(encoding="utf-8")
    live_navigation = """
    <nav class="live-nav" aria-label="Open the live workbench">
      <a href="/workbench">Workbench overview</a>
      <a href="/">Source Library</a>
      <a href="/polymers">Polymer Registry</a>
      <a href="/structures">Structure Registry</a>
      <a href="/properties">Property Matrix</a>
      <a href="/quality">Science QA</a>
      <a href="/api/properties">Property JSON</a>
    </nav>"""
    template = template.replace("<!-- local-workbench-nav -->", live_navigation, 1)
    if not (WORKBENCH_ROOT / "docs" / "database-preview.svg").is_file():
        return template.encode("utf-8")
    gallery = """
    <section class="demo explore-section database-gallery" id="database-plots" aria-labelledby="gallery-title">
      <h2 id="gallery-title">Explore the HORATES database</h2>
      <p>Three views of the same local snapshot of imported literature records.</p>
      <figure>
        <img src="/demo/database-preview.svg" alt="Conductivity–Seebeck scatter by source workbook, power-factor histogram, and observation counts by property"
             width="183" height="102" loading="lazy">
        <figcaption>Transport pairs share a workbook record, measurement geometry and a single explicit temperature.
          The histogram includes positive reported power factors in equivalent units, grouped in logarithmic bins.
          Coverage counts finite reported values across five primary properties. The snapshot includes records pending review.</figcaption>
      </figure>
      <p><a href="/demo/database-preview.svg">Full-size SVG</a> · <a href="/demo/database-preview.pdf">Vector PDF</a> ·
        <a href="/properties">Inspect points and source links in the Property Matrix</a></p>
    </section>"""
    template = template.replace("<!-- local-gallery-nav -->", '<a href="#database-plots">Database plots</a>', 1)
    return template.replace("<!-- local-database-gallery -->", gallery, 1).encode("utf-8")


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


def load_qa() -> list[dict]:
    path = WORKBENCH_ROOT / "data" / "qa" / "qa_queue.jsonl"
    if not path.exists():
        return []
    result: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                result.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return result


def load_source_issues() -> list[dict]:
    path = WORKBENCH_ROOT / "data" / "curation" / "source_issues.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    issues = payload.get("issues", []) if isinstance(payload, dict) else []
    return issues if isinstance(issues, list) else []


def load_quality_report() -> dict:
    """Load the latest derived science-layer quality report, if available."""
    path = WORKBENCH_ROOT / "reports" / "horates_quality_report.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _english_review_text(value: object) -> str:
    """Translate legacy system-generated QA labels without touching paper text."""
    text = "" if value is None else str(value)
    replacements = (
        ("确认论文身份和元数据", "Confirm paper identity and metadata"),
        ("文件名：", "File: "),
        ("；标题和作者来自 PDF metadata。", "; title and authors come from PDF metadata."),
        ("确认全文文本是否完整", "Confirm full-text extraction"),
        ("页提取到文本；需要抽查公式、上下标和特殊符号。", " page(s) contain extracted text; spot-check equations, subscripts, superscripts, and special symbols."),
        ("抽查页面视觉布局和图注", "Spot-check page layout and captions"),
        ("建议抽查第 1 页和含图片对象的第 4 页，确认图注、分栏和上下标没有错位。", "Spot-check page 1 and a page containing image objects to confirm captions, columns, and subscripts/superscripts are aligned."),
        ("检查图片对象并决定是否数字化", "Inspect image objects and decide what to digitize"),
        ("检测到 ", "Detected "),
        (" 个图片对象；需判断哪些是图表、照片或示意图。", " image object(s); decide which are plots, photographs, or schematics."),
        ("确认是否存在表格并启动表格提取", "Check for tables and start table extraction"),
        ("当前 PDF parser 尚未提取表格；请根据页面视觉结果确认是否需要 Docling/TableFormer。", "The current PDF parser has not extracted tables; use the page view to decide whether Docling/TableFormer is needed."),
        ("检查公式和单位是否需要人工修复", "Check whether equations and units need manual repair"),
        ("公式尚未解码；重点检查变量、上下标、希腊字母和单位。", "Equations have not been decoded; check variables, subscripts, superscripts, Greek letters, and units."),
    )
    for source, target in replacements:
        text = text.replace(source, target)
    return text


def document_directory_for(record: dict, parser: str | None = None) -> Path:
    base = (
        WORKBENCH_ROOT
        / "data"
        / "normalized"
        / str(record.get("paper_id"))
        / str(record.get("version_id"))
    )
    if parser not in {None, "bohr"}:
        raise ValueError(f"unsupported parser view: {parser}")
    bohr = base / "bohr"
    if parser == "bohr":
        return bohr
    if (base / "document.json").exists():
        return base
    return bohr if (bohr / "document.json").exists() else base


def document_for(record: dict, parser: str | None = None) -> dict | None:
    path = document_directory_for(record, parser) / "document.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def document_bundle_for(record: dict, parser: str | None = None) -> dict | None:
    document = document_for(record, parser)
    if document is None:
        return None
    base = document_directory_for(record, parser)
    bundle = {"document": document, "pages": [], "figures": [], "markdown_pages": [], "tables": [], "risk_flags": []}
    for key, filename in (
        ("pages", "pages.json"),
        ("figures", "figures.json"),
        ("markdown_pages", "markdown_pages.json"),
        ("tables", "tables.json"),
        ("risk_flags", "risk_flags.json"),
    ):
        path = base / filename
        if path.exists():
            try:
                bundle[key] = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                bundle[key] = []
    return bundle


def source_context_for(source_id: str, page_number: int | None = None, parser: str | None = None) -> dict:
    record = next((item for item in load_records() if item.get("source_id") == source_id), None)
    if record is None:
        raise FileNotFoundError(f"source not registered: {source_id}")
    bundle = document_bundle_for(record, parser)
    if bundle is None:
        raise FileNotFoundError(f"source not parsed: {source_id}")
    pages = bundle.get("pages", [])
    if not pages:
        raise FileNotFoundError(f"no normalized pages for source: {source_id}")
    if page_number is None:
        page_number = 1
    selected = next((item for item in pages if item.get("page") == page_number), None)
    if selected is None:
        raise ValueError(f"page not found for source: {source_id}/{page_number}")
    figures = [item for item in bundle.get("figures", []) if item.get("page") == page_number]
    return {
        "record": {
            "source_id": record.get("source_id"),
            "paper_id": record.get("paper_id"),
            "version_id": record.get("version_id"),
            "file_name": record.get("file_name"),
            "sha256": record.get("sha256"),
            "source_path": record.get("source_path"),
        },
        "document": bundle.get("document", {}),
        "page": selected,
        "figures": figures,
    }


def source_page_image_for(source_id: str, page_number: int) -> bytes:
    record = next((item for item in load_records() if item.get("source_id") == source_id), None)
    if record is None:
        raise FileNotFoundError(f"source not registered: {source_id}")
    source_path = Path(record.get("managed_path") or record.get("source_path", ""))
    if not source_path.is_file():
        raise FileNotFoundError(f"source file not found: {source_path}")
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    document = fitz.open(source_path)
    try:
        if page_number < 1 or page_number > document.page_count:
            raise ValueError(f"page not found for source: {source_id}/{page_number}")
        page = document.load_page(page_number - 1)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(1.35, 1.35), alpha=False)
        return pixmap.tobytes("png")
    finally:
        document.close()


def source_page_svg_for(source_id: str, page_number: int) -> bytes:
    record = next((item for item in load_records() if item.get("source_id") == source_id), None)
    if record is None:
        raise FileNotFoundError(f"source not registered: {source_id}")
    source_path = Path(record.get("managed_path") or record.get("source_path", ""))
    if not source_path.is_file():
        raise FileNotFoundError(f"source file not found: {source_path}")
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    document = fitz.open(source_path)
    try:
        if page_number < 1 or page_number > document.page_count:
            raise ValueError(f"page not found for source: {source_id}/{page_number}")
        page = document.load_page(page_number - 1)
        return page.get_svg_image(text_as_path=False).encode("utf-8")
    finally:
        document.close()


def source_asset_for(source_id: str, page_number: int, image_index: int) -> tuple[bytes, str]:
    record = next((item for item in load_records() if item.get("source_id") == source_id), None)
    if record is None:
        raise FileNotFoundError(f"source not registered: {source_id}")
    source_path = Path(record.get("managed_path") or record.get("source_path", ""))
    if not source_path.is_file():
        raise FileNotFoundError(f"source file not found: {source_path}")
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    document = fitz.open(source_path)
    try:
        if page_number < 1 or page_number > document.page_count:
            raise ValueError(f"page not found for source: {source_id}/{page_number}")
        page = document.load_page(page_number - 1)
        images = page.get_images(full=True)
        if image_index < 1 or image_index > len(images):
            raise ValueError(f"image not found for source: {source_id}/{page_number}/{image_index}")
        extracted = document.extract_image(images[image_index - 1][0])
        extension = str(extracted.get("ext", "png")).lower()
        content_type = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "svg": "image/svg+xml",
        }.get(extension, "application/octet-stream")
        return bytes(extracted["image"]), content_type
    finally:
        document.close()


def source_markdown_asset_for(source_id: str, filename: str) -> tuple[bytes, str]:
    record = next((item for item in load_records() if item.get("source_id") == source_id), None)
    if record is None:
        raise FileNotFoundError(f"source not registered: {source_id}")
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name:
        raise ValueError("invalid markdown asset name")
    path = (
        WORKBENCH_ROOT
        / "data"
        / "normalized"
        / str(record.get("paper_id"))
        / str(record.get("version_id"))
        / "markdown_assets"
        / safe_name
    )
    if not path.is_file():
        raise FileNotFoundError(f"markdown asset not found: {safe_name}")
    return path.read_bytes(), "image/png"


def _markdown_to_html(markdown_text: str, image_urls: list[tuple[str, str]]) -> str:
    text = markdown_text or ""
    for image_url, label in image_urls:
        replacement = (
            f"<figure class='markdown-figure'><img loading='lazy' src='{image_url}' "
            f"alt='{html.escape(label, quote=True)}'><figcaption>{html.escape(label)}</figcaption></figure>"
        )
        image_pattern = r"!\[[^\]]*\]\([^)]*\)"
        text, replacements = re.subn(image_pattern, replacement, text, count=1)
        if replacements:
            continue
        marker = r"<!-- Start of picture text -->.*?<!-- End of picture text -->"
        text, replacements = re.subn(marker, replacement, text, count=1, flags=re.DOTALL)
        if replacements == 0:
            text += "\n\n" + replacement
    try:
        from markdown_it import MarkdownIt

        return MarkdownIt("commonmark", {"html": True, "breaks": True}).render(text)
    except ImportError:
        chunks = [re.sub(r"\s+", " ", chunk).strip() for chunk in re.split(r"\n\s*\n", text)]
        return "".join(f"<p>{html.escape(chunk)}</p>" for chunk in chunks if chunk)


def source_html_for(source_id: str, parser: str | None = None) -> str:
    record = next((item for item in load_records() if item.get("source_id") == source_id), None)
    if record is None:
        raise FileNotFoundError(f"source not registered: {source_id}")
    bundle = document_bundle_for(record, parser)
    if bundle is None:
        raise FileNotFoundError(f"source not parsed: {source_id}")
    source_url_id = quote(source_id, safe="")
    document = bundle.get("document", {})
    parser_name = str(document.get("parser") or "local PDF parser")
    is_bohr = parser_name == "Bohr PDF parse"
    page_label = "Bohr semantic blocks · pending source review" if is_bohr else "Markdown-to-HTML reconstruction"
    review_banner = ""
    if is_bohr:
        review_banner = (
            "<div class='parser-review-note'><strong>Imported evidence, not verified data.</strong> "
            f"{html.escape(str(document.get('risk_flag_count', 0)))} advisory flags require comparison with the original pages. "
            "Do not promote values to verified observations from this view alone.</div>"
        )
    page_sections: list[str] = []
    markdown_by_page = {int(item.get("page", 0)): item for item in bundle.get("markdown_pages", [])}
    for page in bundle.get("pages", []):
        page_number = int(page.get("page", 0))
        markdown_page = markdown_by_page.get(page_number, {})
        page_figures = [item for item in bundle.get("figures", []) if item.get("page") == page_number]
        figure_note = ""
        if page_figures:
            figure_note = "<div class='doc-figure-note'>Embedded image objects: " + html.escape(
                "; ".join(str(item.get("figure_id", "")) for item in page_figures)
            ) + "</div>"
        markdown_asset_urls = []
        for filename in markdown_page.get("image_files", []):
            image_url = (
                f"/api/source-markdown-asset?source_id={source_url_id}"
                f"&name={quote(str(filename), safe='')}"
            )
            markdown_asset_urls.append((image_url, f"Extracted figure image · {filename}"))
        markdown_html = _markdown_to_html(str(markdown_page.get("markdown", "")), markdown_asset_urls)
        if not markdown_html.strip():
            raw_text = str(page.get("text", ""))
            chunks = []
            for chunk in re.split(r"\n\s*\n", raw_text):
                normalized = re.sub(r"\s+", " ", chunk).strip()
                if normalized:
                    chunks.append(f"<p>{html.escape(normalized)}</p>")
            markdown_html = "".join(chunks)
        image_url = f"/api/source-page-image?source_id={source_url_id}&page={page_number}"
        svg_url = f"/api/source-page-svg?source_id={source_url_id}&page={page_number}"
        page_content = markdown_html or '<p class="muted">No extracted text on this page.</p>'
        page_tables = [
            item for item in bundle.get("tables", [])
            if int((item.get("source_anchor") or {}).get("pdf_page", 0)) == page_number
        ]
        tables_html = "".join(
            "<section class='imported-table'><h4>Imported table · pending source review</h4>"
            f"<p><strong>{html.escape(str(item.get('caption') or item.get('table_id', 'Table')))}</strong></p>"
            f"<pre>{html.escape(str(item.get('markdown', '')))}</pre></section>"
            for item in page_tables
        )
        page_risks = [
            item for item in bundle.get("risk_flags", []) if int(item.get("page", 0)) == page_number
        ]
        risk_items = "".join(
            f"<li><code>{html.escape(str(item.get('code', '')))}</code> — "
            f"{html.escape(str(item.get('message', '')))}<br><span class='muted'>{html.escape(str(item.get('excerpt', '')))}</span></li>"
            for item in page_risks
        )
        risks_html = (
            f"<details class='parser-risks'><summary>{len(page_risks)} scientific-symbol review flags on this page</summary>"
            f"<ul>{risk_items}</ul></details>"
            if page_risks else ""
        )
        page_sections.append(
            f"<section class='doc-page' id='source-page-{page_number}' data-page='{page_number}'>"
            f"<div class='doc-page-label'>PDF page {page_number} · {html.escape(page_label)}</div>"
            f"<div class='doc-text'>{page_content}</div>"
            f"{tables_html}{risks_html}"
            f"{figure_note}<details class='visual-qa'><summary>Show original page render for visual QA</summary>"
            f"<figure class='doc-page-figure'><picture><source type='image/svg+xml' srcset='{svg_url}'>"
            f"<img loading='lazy' src='{image_url}' alt='Original rendered PDF page {page_number}'></picture>"
            f"<figcaption>Original PDF page render; used to verify the reconstruction and figure placement</figcaption></figure></details>"
            "</section>"
        )
    return (
        f"<article class='paper-html' data-source-id='{html.escape(source_id, quote=True)}'>"
        f"<header class='doc-header'><strong>{html.escape(str(record.get('file_name', '')))}</strong>"
        f"<span> · {html.escape(str(record.get('paper_id', '')))} / {html.escape(str(record.get('version_id', '')))}</span></header>"
        + review_banner
        + "".join(page_sections)
        + "</article>"
    )


def update_qa_task(paper_id: str, version_id: str, task_id: str, status: str) -> dict:
    if status not in {"open", "done", "not_applicable"}:
        raise ValueError(f"unsupported task status: {status}")
    qa_path = WORKBENCH_ROOT / "data" / "qa" / f"{paper_id}_{version_id}.json"
    if not qa_path.exists():
        raise FileNotFoundError("QA record not found")
    qa = json.loads(qa_path.read_text(encoding="utf-8"))
    task = next((item for item in qa.get("tasks", []) if item.get("task_id") == task_id), None)
    if task is None:
        raise KeyError(f"QA task not found: {task_id}")
    task["status"] = status
    task["reviewed_at"] = now_iso()
    qa["status"] = "needs_review" if any(item.get("status") == "open" for item in qa.get("tasks", [])) else "reviewed"
    qa_path.write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    queue_path = WORKBENCH_ROOT / "data" / "qa" / "qa_queue.jsonl"
    queue = [item for item in load_qa() if item.get("qa_id") != qa.get("qa_id")]
    queue.append(qa)
    queue_path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in queue), encoding="utf-8")
    return qa


def status_payload() -> dict:
    records = load_records()
    qa = load_qa()
    quality = load_quality_report()
    quality_flags = quality.get("quality_flags", {})
    quality_statuses = quality.get("quality_statuses", {})
    structure_registry = load_registry()
    structure_records = [item for item in structure_registry.get("structures", []) if isinstance(item, dict)]
    layers = {
        "raw": (WORKBENCH_ROOT / "data" / "raw").exists(),
        "normalized": (WORKBENCH_ROOT / "data" / "normalized").exists(),
        "science": (WORKBENCH_ROOT / "data" / "science").exists(),
        "qa": (WORKBENCH_ROOT / "data" / "qa").exists(),
        "index": (WORKBENCH_ROOT / "index").exists(),
    }
    return {
        "status": "ready",
        "root": str(WORKBENCH_ROOT),
        "registry_count": len(records),
        "parsed_count": sum(document_for(r) is not None for r in records),
        "qa_count": len(qa),
        "open_task_count": sum(
            task.get("status") == "open"
            for item in qa
            for task in item.get("tasks", [])
        ),
        "layers": layers,
        "science_observation_count": quality.get("observation_count", 0),
        "material_count": len(load_entities("polymer")),
        "science_quality_flag_count": sum(int(value or 0) for value in quality_flags.values()),
        "science_parse_failed_count": quality_flags.get("parse_failed", 0),
        "science_pf_inconsistent_count": quality.get("inconsistent_pf_count", 0),
        "science_unverified_count": quality_statuses.get("unverified", 0),
        "science_needs_review_count": quality_statuses.get("needs_review", 0),
        "structure_record_count": len(structure_records),
        "structure_encoded_count": sum(bool(item.get("smiles")) for item in structure_records),
        "structure_pending_count": sum(item.get("review_status") == "pending_literature_verification" for item in structure_records),
    }


def _json_response(handler: BaseHTTPRequestHandler, payload: object, status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _binary_response(handler: BaseHTTPRequestHandler, body: bytes, content_type: str, status: int = 200) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length) if length else b"{}"
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")
    return payload


def page(show_all: bool = False) -> str:
    payload = status_payload()
    records = load_records()
    qa_records = load_qa()
    quality = load_quality_report()
    source_records = records if show_all else records[-25:]
    display_qa_records = qa_records if show_all else qa_records[-25:]
    review_sources = qa_records if show_all else list(reversed(qa_records))
    review_task_limit = None if show_all else 25
    rows = []
    parsed_rows = []
    review_rows = []
    for qa_item in review_sources:
        for task in qa_item.get("tasks", []):
            if task.get("status") == "open":
                if review_task_limit is not None and len(review_rows) >= review_task_limit:
                    break
                paper_value = html.escape(str(qa_item.get("paper_id", "")))
                version_value = html.escape(str(qa_item.get("version_id", "")))
                task_value = html.escape(str(task.get("task_id", "")))
                review_rows.append(
                    "<tr>"
                    f"<td><strong>{paper_value}</strong><br><span class='muted'>{version_value}</span></td>"
                    f"<td>{html.escape(_english_review_text(task.get('title', '')))}<br>"
                    f"<span class='muted'>{html.escape(_english_review_text(task.get('evidence', '')))}</span></td>"
                    f"<td><span class='tag'>{html.escape(str(task.get('category', '')))}</span></td>"
                    f"<td><button class='small' onclick=\"updateTask('{paper_value}','{version_value}','{task_value}','done')\">"
                    "Done</button> "
                    f"<button class='small secondary' onclick=\"updateTask('{paper_value}','{version_value}','{task_value}','not_applicable')\">"
                    "Not applicable</button></td>"
                    "</tr>"
                )
        if review_task_limit is not None and len(review_rows) >= review_task_limit:
            break
    for record in reversed(source_records):
        paper_id = html.escape(str(record.get("paper_id", "")))
        version_id = html.escape(str(record.get("version_id", "")))
        document = document_for(record)
        bohr_document = document_for(record, "bohr")
        source_value = html.escape(str(record.get("source_id", "")), quote=True)
        rows.append(
            "<tr>"
            f"<td><strong>{paper_id}</strong><br><span class='muted'>{version_id}</span></td>"
            f"<td>{html.escape(str(record.get('file_name', '')))}</td>"
            f"<td><code>{html.escape(str(record.get('sha256', ''))[:16])}…</code></td>"
            f"<td>{html.escape(str(record.get('access_status', '')))}</td>"
            f"<td><button class='small' onclick=\"parsePaper('{paper_id}','{version_id}')\">"
            f"{'Reparse' if document else 'Parse'}</button></td>"
            "</tr>"
        )
        if document:
            bohr_button = (
                f" <button class='small secondary' onclick=\"viewBohr('{source_value}')\">Bohr review</button>"
                if bohr_document else ""
            )
            parsed_rows.append(
                "<tr>"
                f"<td><strong>{paper_id}</strong><br><span class='muted'>{version_id}</span></td>"
                f"<td>{document.get('page_count', 0)}</td>"
                f"<td>{document.get('nonempty_pages', 0)}</td>"
                f"<td>{document.get('image_count', 0)}</td>"
                f"<td>{document.get('table_count', 0)} "
                f"<span class='muted'>({html.escape(str(document.get('tables_status', '')))} )</span></td>"
                f"<td><button class='small' onclick=\"viewDocument('{paper_id}','{version_id}')\">View</button>{bohr_button}</td>"
                "</tr>"
            )
    table = "".join(rows) or "<tr><td colspan='5' class='muted'>No papers registered yet.</td></tr>"
    parsed_table = "".join(parsed_rows) or "<tr><td colspan='6' class='muted'>No parsed documents yet.</td></tr>"
    review_table = "".join(review_rows) or "<tr><td colspan='4' class='muted'>No open human review tasks.</td></tr>"
    qa_table = "".join(
        "<tr>"
        f"<td>{html.escape(str(item.get('paper_id', '')))}</td>"
        f"<td>{html.escape(str(item.get('version_id', '')))}</td>"
        f"<td><span class='tag'>{html.escape(str(item.get('status', '')))}</span></td>"
        f"<td>{html.escape('; '.join(item.get('notes', [])))}</td>"
        "</tr>"
        for item in reversed(display_qa_records)
    ) or "<tr><td colspan='4' class='muted'>No QA records yet.</td></tr>"
    view_toggle = "<a href='/?all=1'>Show all</a>" if not show_all else "<a href='/'>Compact view</a>"
    source_scope = f"{len(source_records)} of {len(records)} shown" if not show_all else f"All {len(records)} sources"
    qa_scope = f"{len(display_qa_records)} of {len(qa_records)} shown" if not show_all else f"All {len(qa_records)} QA records"
    quality_flags = quality.get("quality_flags", {})
    quality_rows = "".join(
        f"<tr><td><code>{html.escape(str(flag))}</code></td><td>{int(count or 0)}</td>"
        f"<td><a href='/properties' style='color:#7dd3fc'>Inspect in Property Matrix</a></td></tr>"
        for flag, count in sorted(quality_flags.items(), key=lambda item: (-int(item[1] or 0), str(item[0])))
    ) or "<tr><td colspan='3' class='muted'>No science-layer quality report yet.</td></tr>"
    quality_panel = ""
    if quality:
        quality_panel = f"""
    <section class="panel">
      <div class="panel-head"><h2>Science-layer quality checks</h2><span class="muted">HORATES import · values preserved</span></div>
      <div class="quality-grid">
        <div class="quality-card"><span>Observations</span><strong>{int(quality.get('observation_count', 0) or 0)}</strong></div>
        <div class="quality-card"><span>Numeric</span><strong>{int(quality.get('numeric_observation_count', 0) or 0)}</strong></div>
        <div class="quality-card"><span>Unverified baseline</span><strong>{int(quality.get('quality_statuses', {}).get('unverified', 0) or 0)}</strong></div>
        <div class="quality-card warn"><span>Needs review</span><strong>{int(quality.get('quality_statuses', {}).get('needs_review', 0) or 0)}</strong></div>
        <div class="quality-card warn"><span>Parse failures</span><strong>{int(quality_flags.get('parse_failed', 0) or 0)}</strong></div>
        <div class="quality-card warn"><span>PF consistency cases</span><strong>{int(quality.get('inconsistent_pf_count', 0) or 0)}</strong></div>
      </div>
      <p class="next">These are review prompts, not silent corrections. Reported values, raw strings, units, conditions, and source coordinates remain available in the Property Matrix.</p>
      <div class="table-wrap" tabindex="0" role="region" aria-label="Science-layer quality checks"><table><caption class="sr-only">Science-layer quality checks</caption><thead><tr><th scope="col">Quality flag</th><th scope="col">Count</th><th scope="col">Next action</th></tr></thead><tbody>{quality_rows}</tbody></table></div>
    </section>"""
    layer_cards = "".join(
        f"<div class='layer'><span class='dot {'ok' if ready else 'pending'}'></span>"
        f"<span>{name}</span><small>{'ready' if ready else 'missing'}</small></div>"
        for name, ready in payload["layers"].items()
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Organic Thermoelectric Database</title>
  <style>
    :root {{ color-scheme: dark; --bg:#10151f; --panel:#171e2b; --line:#293448;
      --text:#e7edf6; --muted:#93a1b5; --accent:#7dd3fc; --green:#86efac; --amber:#fcd34d; --red:#fb7185; }}
    * {{ box-sizing:border-box; }} body {{ margin:0; background:linear-gradient(135deg,#0f172a,#111827);
      color:var(--text); font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }}
    .wrap {{ max-width:1240px; margin:0 auto; padding:34px 26px 54px; }}
    .skip-link {{ position:absolute; left:-9999px; top:12px; z-index:10; padding:9px 12px; border-radius:8px; background:var(--accent); color:#082032; font-weight:700; }}
    .skip-link:focus {{ left:18px; }}
    .sr-only {{ position:absolute; width:1px; height:1px; padding:0; margin:-1px; overflow:hidden; clip:rect(0,0,0,0); white-space:nowrap; border:0; }}
    :where(a,button,input):focus-visible {{ outline:3px solid var(--accent); outline-offset:3px; }}
    .top {{ display:flex; align-items:flex-start; justify-content:space-between; gap:20px; margin-bottom:28px; }}
    h1 {{ margin:0 0 6px; font-size:30px; letter-spacing:-.02em; }} h2 {{ font-size:18px; margin:0; }}
    .subtitle,.muted {{ color:var(--muted); }} .pill {{ border:1px solid #245b43; color:var(--green);
      background:#123022; border-radius:999px; padding:7px 12px; white-space:nowrap; }}
    .grid {{ display:grid; grid-template-columns:repeat(4,1fr); gap:14px; margin-bottom:20px; }}
    .eyebrow {{ color:var(--accent); font-size:11px; font-weight:700; letter-spacing:.1em; text-transform:uppercase; margin-bottom:5px; }}
    .button-link {{ display:inline-flex; align-items:center; min-height:44px; padding:9px 13px; border-radius:8px; background:var(--accent); color:#082032; font-weight:700; text-decoration:none; white-space:nowrap; }}
    .workflow-steps {{ display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; list-style:none; padding:0; margin:18px 0 0; }}
    .workflow-steps li {{ border-top:2px solid #31556d; padding:10px 4px 0; }}
    .workflow-steps strong {{ display:block; margin-top:4px; font-size:14px; }} .workflow-steps p {{ color:var(--muted); font-size:12px; margin:5px 0 0; }}
    .step-number {{ color:var(--accent); font:700 11px ui-monospace,monospace; letter-spacing:.08em; }}
    .view-grid {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; margin:18px 0; }}
    .view-grid a {{ display:flex; flex-direction:column; gap:5px; padding:14px; border:1px solid var(--line); border-radius:12px; background:var(--panel); color:var(--text); text-decoration:none; transition:border-color .18s,transform .18s; }}
    .view-grid a:hover {{ border-color:var(--accent); transform:translateY(-2px); }} .view-grid a[aria-current="page"] {{ border-color:#4b8ca9; background:#132c3d; }}
    .view-grid small {{ color:var(--muted); }} .step-chip {{ color:var(--green); border:1px solid #245b43; background:#123022; border-radius:999px; padding:5px 9px; font-size:12px; white-space:nowrap; }}
    .panel a,.review-note a {{ color:var(--accent); }}
    .panel a.button-link {{ color:#082032; }}
    .upload-form {{ grid-template-columns:minmax(0,1fr) auto; }} .upload-form .check {{ grid-column:1/-1; padding-bottom:0; }}
    .file-picker {{ color:var(--text); font-size:13px; }} .file-picker input {{ min-height:68px; padding:14px; border:1px dashed #52718d; cursor:pointer; }}
    .file-picker input::file-selector-button {{ margin-right:12px; padding:8px 12px; border:0; border-radius:7px; background:var(--accent); color:#082032; font-weight:700; cursor:pointer; }}
    .upload-note {{ margin:10px 0 0; color:var(--muted); font-size:12px; }} .path-registration {{ margin-top:12px; }} .path-registration summary {{ color:var(--accent); cursor:pointer; padding:7px 0; }} .path-registration form {{ margin-top:10px; }}
    .layer-summary {{ color:var(--accent); cursor:pointer; font-weight:600; }}
    .card,.panel {{ background:rgba(23,30,43,.9); border:1px solid var(--line); border-radius:15px; }}
    .card {{ padding:18px; }} .label {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.08em; }}
    .value {{ font-size:27px; margin-top:6px; }} .panel {{ padding:20px; margin-top:18px; }}
    .panel-head {{ display:flex; justify-content:space-between; align-items:center; gap:15px; margin-bottom:14px; }}
    button {{ color:#082032; background:var(--accent); border:0; border-radius:8px; padding:8px 12px; cursor:pointer; font-weight:600; }}
    button.small {{ padding:5px 9px; font-size:12px; }} button.secondary {{ background:#334155; color:var(--text); }}
    .table-wrap {{ max-width:100%; overflow:auto; border-radius:10px; }} table {{ width:100%; border-collapse:collapse; }} th,td {{ text-align:left; padding:12px 10px; border-top:1px solid var(--line); vertical-align:top; }}
    thead {{ position:sticky; inset-block-start:0; z-index:1; background:var(--panel); }}
    th {{ color:var(--muted); font-size:12px; font-weight:500; }} code {{ color:#c4b5fd; }}
    .layers {{ display:grid; grid-template-columns:repeat(5,1fr); gap:10px; }}
    .layer {{ padding:13px; border:1px solid var(--line); border-radius:10px; display:flex; align-items:center; gap:8px; }}
    .layer small {{ margin-left:auto; color:var(--muted); }} .dot {{ width:9px; height:9px; border-radius:50%; display:inline-block; }}
    .dot.ok {{ background:var(--green); box-shadow:0 0 9px #86efac; }} .dot.pending {{ background:var(--amber); }}
    .next {{ color:#cbd5e1; margin:0; }} .path {{ color:#a5b4fc; word-break:break-all; }}
    pre {{ white-space:pre-wrap; max-height:420px; overflow:auto; background:#0f172a; border:1px solid var(--line);
      border-radius:10px; padding:14px; color:#c4b5fd; font-size:12px; }}
    .json-view {{ white-space:pre-wrap; overflow-wrap:anywhere; font:12px/1.5 ui-monospace,monospace; color:#c4b5fd; }}
    .source-review {{ max-height:72vh; overflow:auto; }} .source-review .doc-page {{ margin:12px 0; padding:12px; border:1px solid var(--line); border-radius:10px; }}
    .source-review .doc-page-label {{ color:var(--accent); font-size:12px; }} .source-review .doc-text p {{ color:#dbeafe; }}
    .parser-review-note {{ margin:8px 0 12px; padding:10px; border:1px solid #a16207; border-radius:8px; background:#2b2110; color:#fde68a; }}
    .imported-table {{ margin:12px 0; }} .imported-table h4 {{ color:#fbbf24; }}
    .imported-table pre {{ max-height:none; white-space:pre-wrap; overflow-wrap:anywhere; }}
    .parser-risks {{ margin:10px 0; padding:8px 10px; border-left:3px solid #f59e0b; background:#211b12; }}
    .parser-risks summary {{ color:#fbbf24; cursor:pointer; }} .parser-risks li {{ margin:8px 0; }}
    .source-review .doc-page-figure img {{ display:block; width:100%; height:auto; background:white; }}
    form {{ display:grid; grid-template-columns:2fr 1fr 1fr auto auto; gap:10px; align-items:end; }}
    label {{ color:var(--muted); font-size:12px; display:flex; flex-direction:column; gap:5px; }}
    input {{ color:var(--text); background:#0f172a; border:1px solid var(--line); border-radius:8px; padding:9px; min-width:0; }}
    .check {{ flex-direction:row; align-items:center; padding-bottom:9px; }} .tag {{ color:var(--amber); }}
    .review-note {{ color:#fef3c7; }}
    .quality-grid {{ display:grid; grid-template-columns:repeat(6,1fr); gap:10px; margin:0 0 14px; }}
    .quality-card {{ border:1px solid var(--line); border-radius:10px; padding:12px; display:flex; flex-direction:column; gap:3px; }}
    .quality-card span {{ color:var(--muted); font-size:12px; }} .quality-card strong {{ font-size:24px; color:var(--green); }}
    .quality-card.warn strong {{ color:var(--amber); }}
    #message {{ margin-top:12px; color:var(--accent); min-height:20px; white-space:pre-wrap; }}
    .overview-figure {{ margin:0; padding:12px; background:#f7fafc; border:1px solid #c8d9e8; border-radius:12px; }}
    .overview-figure img {{ display:block; width:100%; height:auto; max-inline-size:100%; }}
    .overview-figure figcaption {{ color:#475569; font-size:12px; margin-top:8px; }}
    .overview-figure a {{ color:#07555a; }}
    .overview-figure a:focus-visible {{ outline-color:#07555a; }}
    @media(max-width:1000px) {{ .grid,.layers,.quality-grid {{ grid-template-columns:repeat(2,1fr); }} .workflow-steps,.view-grid {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} form {{ grid-template-columns:1fr 1fr; }} form.upload-form {{ grid-template-columns:1fr; }} .upload-form button {{ min-height:44px; }} .top {{ display:block; }} .pill {{ display:inline-block; margin-top:12px; }} }}
    @media(max-width:620px) {{ .workflow-steps {{ grid-template-columns:1fr; }} .workflow-steps li {{ display:flex; gap:12px; }} .panel-head {{ align-items:flex-start; flex-wrap:wrap; }} .wrap {{ padding:22px 16px 40px; }} }}
    @media(prefers-reduced-motion:reduce) {{ *,*::before,*::after {{ scroll-behavior:auto !important; animation-duration:.01ms !important; transition-duration:.01ms !important; }} }}
  </style>
</head>
<body>
  <a class="skip-link" href="#content">Skip to main content</a>
  <main id="content" class="wrap" tabindex="-1">
    <div class="top">
      <div><div class="eyebrow">Organic Thermoelectric Database</div><h1>Source Library</h1><div class="subtitle">Add literature, inspect source evidence, and keep every measurement traceable.</div>
        <nav aria-label="Workbench views" style="display:flex;flex-wrap:wrap;gap:8px 16px;margin-top:14px">
          <a href="/workbench" style="color:#7dd3fc">Overview</a>
          <a href="/" aria-current="page" style="color:#7dd3fc">Add &amp; read</a>
          <a href="/polymers" style="color:#7dd3fc">Curate &amp; verify</a>
          <a href="/properties" style="color:#7dd3fc">Explore &amp; reuse</a>
          <a href="/workbench#machine-learning" style="color:#7dd3fc">ML outlook</a>
        </nav>
      </div>
      <div class="pill">● local / ready</div>
    </div>
    <section class="panel workflow-panel" aria-labelledby="workflow-title">
      <div class="panel-head"><div><div class="eyebrow">Traceable literature-to-data pipeline</div><h2 id="workflow-title">From a paper to a reusable observation</h2></div><a class="button-link" href="/workbench#tour">Take the interactive tour</a></div>
      <ol class="workflow-steps">
        <li><span class="step-number">01</span><div><strong>Add literature</strong><p>Register a PDF or SI and its hash.</p></div></li>
        <li><span class="step-number">02</span><div><strong>Parse evidence</strong><p>Extract text, pages and figure locations.</p></div></li>
        <li><span class="step-number">03</span><div><strong>Curate records</strong><p>Link material, sample, conditions and values.</p></div></li>
        <li><span class="step-number">04</span><div><strong>Check and review</strong><p>Inspect units, arithmetic and source evidence.</p></div></li>
        <li><span class="step-number">05</span><div><strong>Compare and reuse</strong><p>Explore properties without losing provenance.</p></div></li>
      </ol>
    </section>
    <nav class="view-grid" aria-label="Main research functions">
      <a href="/" aria-current="page"><span class="step-number">01</span><strong>Source Library</strong><small>Register and parse papers</small></a>
      <a href="/polymers"><span class="step-number">02</span><strong>Polymer Registry</strong><small>Inspect identity and conditions</small></a>
      <a href="/structures"><span class="step-number">03</span><strong>Structure Registry</strong><small>Verify repeat units and dopants</small></a>
      <a href="/properties"><span class="step-number">04</span><strong>Property Matrix</strong><small>Filter, compare and trace values</small></a>
    </nav>
    <section class="grid" aria-label="Database summary">
      <div class="card"><div class="label">Registered sources</div><div class="value">{payload["registry_count"]}</div></div>
      <div class="card"><div class="label">Observations</div><div class="value">{payload["science_observation_count"]}</div></div>
      <div class="card"><div class="label">Polymer records</div><div class="value">{payload["material_count"]}</div></div>
      <div class="card"><div class="label">Structure records</div><div class="value">{payload["structure_record_count"]}</div></div>
    </section>
    <section class="panel add-paper" id="add-paper">
      <div class="panel-head"><div><div class="eyebrow">Available now · local only</div><h2>Add a paper</h2><p class="muted">Register the source, then extract page text and its figure inventory.</p></div><span class="step-chip">Source → evidence</span></div>
      <form class="upload-form" onsubmit="uploadSource(event)">
        <label class="file-picker">PDF or supplementary PDF<input id="sourceFile" type="file" accept=".pdf,application/pdf" aria-describedby="upload-note" required></label>
        <button id="uploadButton" type="submit">Add paper</button>
        <label class="check"><input id="parseUploadedSource" type="checkbox" checked> Parse after registration</label>
      </form>
      <p class="upload-note" id="upload-note">Up to 100 MB. The file stays on this computer. No measurements enter the curated dataset without source-aware review.</p>
      <details class="path-registration"><summary>Register an existing local path instead</summary>
        <form onsubmit="ingestSource(event)">
          <label>Local path<input id="sourcePath" placeholder="E:\\papers\\paper.pdf" required></label>
          <label>Paper ID<input id="paperId" placeholder="Auto-generated"></label>
          <label>Version<input id="versionId" value="v1"></label>
          <label class="check"><input id="copySource" type="checkbox"> Copy to raw layer</label>
          <button type="submit">Register path</button>
        </form>
      </details>
      <div id="message" role="status" aria-live="polite"></div>
    </section>
    <details class="panel">
      <summary class="layer-summary">Workbench layers and local storage</summary>
      <div class="layers" style="margin-top:14px">{layer_cards}</div>
      <p class="next">Current stage: register PDFs and parse text/image inventories. Tables, formulas, and precise plot digitization still need specialized extractors.</p>
      <p class="path">Root: {html.escape(payload["root"])}</p>
    </details>
    {quality_panel}
    <section class="panel">
      <div class="panel-head"><h2>Needs your review</h2><span class="review-note">{payload["open_task_count"]} open task(s) · {view_toggle}</span></div>
      <p class="next">These tasks require a paper-specific human decision. Mark each task done or not applicable to update its QA status.</p>
      <div class="table-wrap" tabindex="0" role="region" aria-label="Open human review tasks"><table><caption class="sr-only">Open human review tasks</caption><thead><tr><th scope="col">Paper / version</th><th scope="col">Review item</th><th scope="col">Category</th><th scope="col">Action</th></tr></thead>
      <tbody>{review_table}</tbody></table></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>Registered papers</h2><span class="muted">{source_scope} · SHA-256 tracked · {view_toggle}</span></div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="Registered papers"><table><caption class="sr-only">Registered papers</caption><thead><tr><th scope="col">Paper / version</th><th scope="col">File</th><th scope="col">Hash</th><th scope="col">Access</th><th scope="col">Action</th></tr></thead>
      <tbody>{table}</tbody></table></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>Parsed documents</h2><span class="muted">blocks / pages / image inventory</span></div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="Parsed documents"><table><caption class="sr-only">Parsed documents</caption><thead><tr><th scope="col">Paper / version</th><th scope="col">Pages</th><th scope="col">Text pages</th><th scope="col">Images</th><th scope="col">Tables</th><th scope="col">View</th></tr></thead>
      <tbody>{parsed_table}</tbody></table></div>
    </section>
    <section class="panel" id="viewerPanel" style="display:none">
      <div class="panel-head"><h2>Document preview</h2><button class="secondary" onclick="document.getElementById('viewerPanel').style.display='none'">Close</button></div>
      <div id="documentViewer" class="json-view"></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>QA queue</h2><span class="muted">{qa_scope} · {view_toggle}</span></div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="QA records"><table><caption class="sr-only">QA records</caption><thead><tr><th scope="col">Paper</th><th scope="col">Version</th><th scope="col">Status</th><th scope="col">Notes</th></tr></thead>
      <tbody>{qa_table}</tbody></table></div>
    </section>
  </main>
  <script>
    function showMessage(text, error=false) {{
      const el = document.getElementById('message'); el.textContent = text;
      el.style.color = error ? 'var(--red)' : 'var(--accent)';
    }}
    async function uploadSource(event) {{
      event.preventDefault();
      const fileInput = document.getElementById('sourceFile');
      const file = fileInput.files[0];
      const button = document.getElementById('uploadButton');
      if (!file) {{ showMessage('Choose a PDF first.', true); return; }}
      if (file.size > 100 * 1024 * 1024) {{ showMessage('The PDF exceeds the 100 MB local-upload limit.', true); return; }}
      button.disabled = true; button.textContent = 'Adding…';
      try {{
        showMessage('Uploading the PDF and calculating its source hash…');
        const uploadResponse = await fetch('/api/source-upload', {{method:'POST',
          headers:{{'Content-Type':'application/octet-stream','X-File-Name':encodeURIComponent(file.name)}}, body:file}});
        const uploadData = await uploadResponse.json();
        if (!uploadResponse.ok) {{ showMessage(uploadData.error || 'Upload failed', true); return; }}
        const record = uploadData.record;
        const identity = record.paper_id + ' / ' + record.version_id;
        if (document.getElementById('parseUploadedSource').checked) {{
          showMessage((uploadData.status === 'already_registered' ? 'PDF already registered. ' : 'Source registered. ') + 'Parsing text and figure inventory…');
          const parseResponse = await fetch('/api/parse', {{method:'POST', headers:{{'Content-Type':'application/json'}},
            body:JSON.stringify({{paper_id:record.paper_id, version_id:record.version_id}})}});
          const parseData = await parseResponse.json();
          if (!parseResponse.ok) {{ showMessage('The source was registered, but parsing failed: ' + (parseData.error || 'unknown error') + '. Refresh to see it in Registered papers.', true); return; }}
          showMessage('Added and parsed: ' + identity + '. Source pages are ready for review; no measurements were merged automatically.');
        }} else {{
          showMessage('Source registered: ' + identity + '. Parse it from Registered papers when ready. No measurements were merged automatically.');
        }}
        setTimeout(() => location.reload(), 2200);
      }} catch (error) {{
        showMessage(error.message || 'The upload could not be completed.', true);
      }} finally {{
        button.disabled = false; button.textContent = 'Add paper';
      }}
    }}
    async function ingestSource(event) {{
      event.preventDefault(); showMessage('Registering and calculating SHA-256…');
      const payload = {{path: document.getElementById('sourcePath').value,
        paper_id: document.getElementById('paperId').value || null,
        version_id: document.getElementById('versionId').value || 'v1',
        copy: document.getElementById('copySource').checked}};
      const response = await fetch('/api/ingest', {{method:'POST', headers:{{'Content-Type':'application/json'}},
        body:JSON.stringify(payload)}});
      const data = await response.json();
      if (!response.ok) {{ showMessage(data.error || 'Registration failed', true); return; }}
      showMessage('Registered: ' + data.record.paper_id + ' / ' + data.record.version_id);
      setTimeout(() => location.reload(), 700);
    }}
    async function parsePaper(paper_id, version_id) {{
      showMessage('Parsing ' + paper_id + '; please wait…');
      const response = await fetch('/api/parse', {{method:'POST', headers:{{'Content-Type':'application/json'}},
        body:JSON.stringify({{paper_id:paper_id, version_id:version_id}})}});
      const data = await response.json();
      if (!response.ok) {{ showMessage(data.error || 'Parsing failed', true); return; }}
      showMessage('Parsed: ' + data.document.page_count + ' page(s), ' + data.document.image_count + ' image object(s)');
      setTimeout(() => location.reload(), 900);
    }}
    async function viewDocument(paper_id, version_id) {{
      const panel = document.getElementById('viewerPanel');
      const viewer = document.getElementById('documentViewer');
      panel.style.display = 'block'; viewer.className = 'json-view'; viewer.textContent = 'Loading structured result…';
      const response = await fetch('/api/document?paper_id=' + encodeURIComponent(paper_id) + '&version_id=' + encodeURIComponent(version_id));
      const data = await response.json();
      viewer.textContent = response.ok ? JSON.stringify(data, null, 2) : (data.error || 'Read failed');
      panel.scrollIntoView({{behavior:'smooth'}});
    }}
    async function viewBohr(source_id) {{
      const panel = document.getElementById('viewerPanel');
      const viewer = document.getElementById('documentViewer');
      panel.style.display = 'block'; viewer.className = 'source-review'; viewer.textContent = 'Loading Bohr review…';
      const response = await fetch('/api/source-html?source_id=' + encodeURIComponent(source_id) + '&parser=bohr');
      if (response.ok) {{ viewer.innerHTML = await response.text(); }}
      else {{ const data = await response.json(); viewer.textContent = data.error || 'Bohr review unavailable'; }}
      panel.scrollIntoView({{behavior:'smooth'}});
    }}
    async function updateTask(paper_id, version_id, task_id, status) {{
      const response = await fetch('/api/qa/update', {{method:'POST', headers:{{'Content-Type':'application/json'}},
        body:JSON.stringify({{paper_id:paper_id, version_id:version_id, task_id:task_id, status:status}})}});
      const data = await response.json();
      if (!response.ok) {{ showMessage(data.error || 'QA update failed', true); return; }}
      location.reload();
    }}
  </script>
</body>
</html>"""


def dashboard_page() -> str:
    """Render the compact, data-rich analysis dashboard.

    This view is intentionally a navigation and analysis surface rather than a
    second dataset.  It reads the existing derived layers and links to the
    authoritative Polymer, Structure, Property, QA, and source views.
    """
    payload = status_payload()
    quality = load_quality_report()
    registry = load_registry()
    properties = property_payload().get("property_groups", [])
    property_counts = sorted(
        ((str(group.get("label", group.get("property_id", ""))), len(group.get("observations", []))) for group in properties),
        key=lambda item: (-item[1], item[0].lower()),
    )
    structure_records = [item for item in registry.get("structures", []) if isinstance(item, dict)]
    encoded_structures = sum(bool(item.get("smiles")) for item in structure_records)
    review_items = int(quality.get("review_item_count", payload.get("open_task_count", 0)) or 0)
    paired = int(quality.get("physical_pair_count", 0) or 0)
    pf_inconsistent = int(quality.get("inconsistent_pf_count", 0) or 0)
    parsed = int(payload.get("parsed_count", 0) or 0)
    sources = int(payload.get("registry_count", 0) or 0)
    observations = int(payload.get("science_observation_count", 0) or 0)
    materials = int(payload.get("material_count", 0) or 0)

    metric_cards = "".join(
        f"<a class='metric' href='{href}'><span class='metric-label'>{html.escape(label)}</span>"
        f"<strong>{html.escape(str(value))}</strong><span class='metric-note'>{html.escape(note)}</span></a>"
        for label, value, note, href in (
            ("Registered sources", sources, f"{parsed} parsed locally", "/"),
            ("Observations", observations, "raw and parsed values retained", "/properties"),
            ("σ–Seebeck pairs", paired, "same material + record", "/properties#sigma-seebeck"),
            ("PF inconsistencies", pf_inconsistent, "open science QA prompts", "/quality"),
            ("Materials", materials, "identity and conditions", "/polymers"),
            ("Encoded structures", encoded_structures, f"of {len(structure_records)} curated records", "/structures"),
        )
    )
    property_rows = "".join(
        f"<tr><th scope='row'>{html.escape(label)}</th><td>{count}</td><td><a href='/properties'>Open property matrix</a></td></tr>"
        for label, count in property_counts[:8]
    ) or "<tr><td colspan='3' class='muted'>No property groups are available yet.</td></tr>"
    workflow = "".join(
        f"<a class='workflow-step' href='{href}'><span class='workflow-index'>{index:02d}</span>"
        f"<strong>{html.escape(title)}</strong><span>{html.escape(description)}</span></a>"
        for index, title, description, href in (
            (1, "Search", "Find a material, paper, or source anchor.", "/polymers"),
            (2, "Manage", "Keep material, sample, condition, and structure separate.", "/structures"),
            (3, "Read", "Open reconstructed Markdown-to-HTML source evidence.", "/"),
            (4, "Compute", "Check σ–Seebeck–PF consistency without overwriting reports.", "/quality"),
            (5, "Draw", "Compare observations in interactive, source-linked plots.", "/properties"),
        )
    )
    quality_flags = quality.get("quality_flags", {}) if isinstance(quality, dict) else {}
    top_flags = sorted(((str(k), int(v or 0)) for k, v in quality_flags.items()), key=lambda item: (-item[1], item[0]))[:5]
    flag_rows = "".join(
        f"<li><span>{html.escape(flag)}</span><strong>{count}</strong></li>" for flag, count in top_flags
    ) or "<li><span>No QA flags recorded</span><strong>0</strong></li>"
    encoded_note = "Structure drawings are offline SVGs; source and review badges remain visible on every record."
    return f"""<!doctype html>
<html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Live data dashboard · Organic Thermoelectric Database</title>
<style>
:root {{ color-scheme:light; --ink:#102a43; --muted:#5f7184; --paper:#f4f8fb; --card:#ffffff; --line:#d5e1ea; --accent:#0b7285; --accent-2:#1769aa; --gold:#a16207; --red:#b42318; --shadow:0 14px 34px rgba(16,42,67,.08); }}
* {{ box-sizing:border-box; }} body {{ margin:0; background:radial-gradient(circle at 85% -10%,#dff5f4 0,transparent 36%),var(--paper); color:var(--ink); font:14px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; }}
a {{ color:var(--accent-2); }} :where(a,button):focus-visible {{ outline:3px solid #f59e0b; outline-offset:3px; }}
.wrap {{ max-width:1460px; margin:0 auto; padding:28px 26px 64px; }} .top {{ display:flex; justify-content:space-between; gap:24px; align-items:flex-start; margin-bottom:22px; }}
.eyebrow {{ color:var(--accent); text-transform:uppercase; letter-spacing:.12em; font-size:11px; font-weight:800; }} h1 {{ margin:5px 0 8px; font-size:34px; letter-spacing:-.03em; }} h2 {{ margin:0; font-size:19px; }} h3 {{ margin:0 0 5px; font-size:16px; }}
.subtitle {{ max-width:750px; color:var(--muted); font-size:15px; }} .status {{ white-space:nowrap; color:#166534; background:#ecfdf3; border:1px solid #a7f3d0; border-radius:999px; padding:8px 13px; font-weight:700; }}
.nav {{ display:flex; flex-wrap:wrap; gap:8px; margin:0 0 20px; }} .nav a {{ text-decoration:none; color:var(--ink); background:rgba(255,255,255,.78); border:1px solid var(--line); border-radius:8px; padding:7px 11px; }} .nav a:hover {{ border-color:var(--accent); color:var(--accent); }}
.hero,.panel {{ background:rgba(255,255,255,.88); border:1px solid var(--line); border-radius:16px; box-shadow:var(--shadow); }} .hero {{ padding:22px; margin-bottom:18px; }} .hero-head {{ display:flex; justify-content:space-between; gap:20px; align-items:flex-start; }} .hero-copy {{ max-width:760px; }}
.button {{ display:inline-flex; align-items:center; min-height:42px; padding:9px 14px; border-radius:9px; background:var(--accent); color:white; text-decoration:none; font-weight:750; white-space:nowrap; }} .button.secondary {{ background:#e6f3f4; color:#155e63; border:1px solid #b7dcdf; }}
.workflow {{ display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:10px; margin-top:20px; }} .workflow-step {{ display:flex; flex-direction:column; gap:5px; min-height:108px; padding:13px; border:1px solid var(--line); border-radius:12px; background:#fbfdff; text-decoration:none; color:var(--ink); transition:border-color .18s,transform .18s; }} .workflow-step:hover {{ border-color:var(--accent); transform:translateY(-2px); }} .workflow-index {{ color:var(--accent); font:800 11px ui-monospace,monospace; }} .workflow-step strong {{ font-size:15px; }} .workflow-step span:last-child {{ color:var(--muted); font-size:12px; }}
.metrics {{ display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:10px; margin:18px 0; }} .metric {{ display:flex; flex-direction:column; gap:3px; padding:15px; background:var(--card); border:1px solid var(--line); border-radius:13px; text-decoration:none; color:var(--ink); box-shadow:0 5px 16px rgba(16,42,67,.04); }} .metric:hover {{ border-color:var(--accent); }} .metric-label {{ color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.06em; }} .metric strong {{ font-size:27px; letter-spacing:-.03em; }} .metric-note {{ color:var(--muted); font-size:12px; }}
.grid {{ display:grid; grid-template-columns:minmax(0,1.25fr) minmax(340px,.75fr); gap:16px; }} .panel {{ padding:20px; margin-top:16px; }} .panel-head {{ display:flex; align-items:flex-start; justify-content:space-between; gap:12px; margin-bottom:14px; }} .muted {{ color:var(--muted); }} .small {{ color:var(--muted); font-size:12px; }}
.plot-card figure {{ margin:0; background:#f8fbfd; border:1px solid var(--line); border-radius:12px; padding:12px; }} .plot-card img {{ display:block; width:100%; height:auto; }} figcaption {{ margin-top:8px; color:var(--muted); font-size:12px; }} .plot-links {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:13px; }} .plot-links a {{ text-decoration:none; border:1px solid #b7dcdf; border-radius:8px; padding:7px 10px; background:#effafa; color:#155e63; }}
.function-grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; }} .function {{ padding:13px; border:1px solid var(--line); border-radius:11px; background:#fbfdff; }} .function strong {{ display:block; margin-bottom:4px; }} .function p {{ margin:0; color:var(--muted); font-size:12px; }} .function a {{ display:inline-block; margin-top:8px; font-size:12px; font-weight:700; }}
table {{ width:100%; border-collapse:collapse; }} th,td {{ padding:10px 8px; border-top:1px solid var(--line); text-align:left; vertical-align:top; }} th {{ color:var(--muted); font-size:12px; font-weight:650; }} .flag-list {{ list-style:none; padding:0; margin:0; display:grid; gap:7px; }} .flag-list li {{ display:flex; justify-content:space-between; gap:12px; border-bottom:1px dashed var(--line); padding:7px 0; }} .flag-list strong {{ color:var(--gold); }} .callout {{ border-left:4px solid var(--accent); background:#effafa; padding:12px 14px; border-radius:8px; color:#155e63; margin-top:14px; }}
.footer-note {{ margin-top:18px; color:var(--muted); font-size:12px; }}
@media (max-width:1100px) {{ .metrics {{ grid-template-columns:repeat(3,minmax(0,1fr)); }} .workflow {{ grid-template-columns:repeat(3,minmax(0,1fr)); }} }}
@media (max-width:760px) {{ .top,.hero-head,.panel-head {{ display:block; }} .status {{ display:inline-block; margin-top:14px; }} .workflow,.metrics,.grid,.function-grid {{ grid-template-columns:1fr; }} .wrap {{ padding:22px 16px 48px; }} h1 {{ font-size:29px; }} .button {{ margin-top:12px; }} }}
@media (prefers-reduced-motion:reduce) {{ *,*::before,*::after {{ animation-duration:.01ms !important; transition-duration:.01ms !important; scroll-behavior:auto !important; }} }}
</style></head><body><main class='wrap'>
<nav class='nav' aria-label='Workbench categories'>
  <a href='/workbench'>Overview</a><a href='/'>Add &amp; read</a><a href='/polymers'>Curate &amp; verify</a><a href='/properties' aria-current='page'>Explore &amp; reuse</a><a href='/workbench#machine-learning'>ML outlook</a>
</nav>
<header class='top'><div><div class='eyebrow'>Organic Thermoelectric Database</div><h1>A traceable workbench for materials research</h1><p class='subtitle'>Move from a paper and its figures to structured material identities, sample conditions, transport properties, quality checks, and source-linked comparisons—without turning an estimate into a fact.</p></div><div class='status'>● local snapshot · ready</div></header>
<section class='hero' aria-labelledby='workflow-title'><div class='hero-head'><div class='hero-copy'><div class='eyebrow'>Search · manage · read · compute · draw</div><h2 id='workflow-title'>One connected research loop</h2><p class='muted'>This is the same workbench idea described in the shared Bohrium/Kimi review, implemented on the current project data layer. Each step links to the existing authoritative view.</p></div><div><a class='button' href='/properties'>Open live Property Matrix</a><a class='button secondary' href='/workbench#tour'>See the guided demo</a></div></div><div class='workflow'>{workflow}</div></section>
<section class='metrics' aria-label='Database snapshot'>{metric_cards}</section>
<div class='grid'>
  <section class='panel plot-card' aria-labelledby='plot-title'><div class='panel-head'><div><div class='eyebrow'>Data-driven analysis</div><h2 id='plot-title'>Transport and thermoelectric overview</h2><p class='small'>A lightweight preview of the current snapshot. Use the live matrix for zoom, filtering, paper-level highlighting, and source navigation.</p></div><a href='/properties'>Open plots →</a></div><figure><img src='/demo/database-preview.svg' alt='Conductivity versus Seebeck, power-factor distribution, and property coverage from the current database snapshot'><figcaption>Current snapshot preview. Reported and digitized values remain distinct; the live plot opens the exact observation and its provenance.</figcaption></figure><div class='plot-links'><a href='/properties#sigma-seebeck'>σ–Seebeck pairs</a><a href='/quality'>PF consistency QA</a><a href='/api/properties'>Property JSON</a></div></section>
  <section class='panel' aria-labelledby='functions-title'><div class='panel-head'><div><div class='eyebrow'>What you can do now</div><h2 id='functions-title'>Research functions</h2></div></div><div class='function-grid'>
    <article class='function'><strong>Source evidence</strong><p>Register PDFs, preserve SHA-256, parse pages and figure inventories, then open reconstructed HTML evidence.</p><a href='/'>Open Source Library</a></article>
    <article class='function'><strong>Material identity</strong><p>Inspect aliases, material families, conditions, linked dopants, geometry, and all observations.</p><a href='/polymers'>Open Polymer Registry</a></article>
    <article class='function'><strong>Structure layer</strong><p>See repeat-unit and dopant depictions with source type, review state, and an explicit to-encode queue.</p><a href='/structures'>Open Structure Registry</a></article>
    <article class='function'><strong>Human review</strong><p>Keep parse flags, PF checks, units, temperature ambiguity, and source coordinates visible for decisions.</p><a href='/quality'>Open Science QA</a></article>
  </div><div class='callout'>{html.escape(encoded_note)}</div></section>
</div>
<div class='grid'>
  <section class='panel' aria-labelledby='coverage-title'><div class='panel-head'><div><div class='eyebrow'>Property coverage</div><h2 id='coverage-title'>What is currently queryable</h2></div><span class='small'>{len(property_counts)} property groups</span></div><div style='overflow:auto'><table><thead><tr><th scope='col'>Property</th><th scope='col'>Observations</th><th scope='col'>Next view</th></tr></thead><tbody>{property_rows}</tbody></table></div></section>
  <section class='panel' aria-labelledby='qa-title'><div class='panel-head'><div><div class='eyebrow'>Quality gates</div><h2 id='qa-title'>Where human attention is needed</h2></div><a href='/quality'>Open queue →</a></div><p class='muted'>The flags are prompts, not silent corrections. Original strings, parsed values, conditions, and anchors remain available.</p><ul class='flag-list'>{flag_rows}</ul><p class='footer-note'>{review_items} review item(s) in the latest science-layer report · {quality.get('quality_statuses', {}).get('verified', 0) or 0} verified · {quality.get('quality_statuses', {}).get('needs_review', 0) or 0} needs review.</p></section>
</div>
<p class='footer-note'>The live data dashboard is a compact analysis surface; it does not create a second dataset. The existing Property Matrix, Polymer Registry, Structure Registry, Science QA, and source evidence views remain the system of record for inspection.</p>
</main></body></html>"""


def workbench_page() -> str:
    """Render the categorized, task-oriented Workbench introduction."""
    return overview_page()


def benchmark_asset(name: str) -> tuple[bytes, str]:
    """Serve the shared benchmark and local audit overlays by explicit name."""
    directory = WORKBENCH_ROOT / "docs" / "explorer" / "benchmark"
    overlays = WORKBENCH_ROOT / "data" / "processed" / "dpp_digitization" / "qa"
    paths = {
        "index.html": (directory / "index.html", "text/html; charset=utf-8"),
        "benchmark.css": (directory / "benchmark.css", "text/css; charset=utf-8"),
        "benchmark.js": (directory / "benchmark.js", "text/javascript; charset=utf-8"),
        "seebeck-overlay.png": (overlays / "min_figure1d_left_split_centers.png", "image/png"),
        "power-factor-overlay.png": (overlays / "min_figure1d_right_split_centers.png", "image/png"),
    }
    if name not in paths:
        raise FileNotFoundError(name)
    path, content_type = paths[name]
    content = path.read_bytes()
    if name == "index.html":
        figure_html = "".join(
            f'<figure><figcaption>{label}</figcaption><img src="./{image}" alt="{label} with digitized marker centers overlaid" loading="lazy"></figure>'
            for image, label in (("seebeck-overlay.png", "Original Seebeck plot"), ("power-factor-overlay.png", "Original power-factor plot"))
            if paths[image][0].is_file()
        )
        local = (
            f'<details class="overlay"><summary>Compare digitized markers with the original figure</summary><div class="plots">{figure_html}</div></details>'
            if figure_html else ""
        )
        local += '<p><a href="/properties#sigma-seebeck">Open Property Matrix</a> · <a href="/workbench">Workbench overview</a></p>'
        content = content.replace(b"<!-- LOCAL_EVIDENCE -->", local.encode("utf-8"))
    return content, content_type


def quality_page(observation_id: str | None = None) -> str:
    """Render an actionable, source-coordinate-aware science QA queue."""
    report = load_quality_report()
    items = report.get("review_items", []) if isinstance(report, dict) else []
    selected = next((item for item in items if item.get("observation_id") == observation_id), None)
    rows = []
    for item in items:
        item_id = str(item.get("observation_id", ""))
        anchor = item.get("source_anchor", {}) or {}
        source = f"{anchor.get('workbook', '')} / {anchor.get('sheet', '')} / row {anchor.get('row', '')}"
        href = f"/properties?observation_id={quote(item_id)}" if item.get("value") is not None else f"/quality?observation_id={quote(item_id)}"
        selected_class = " selected" if item_id == observation_id else ""
        flags_html = "".join(
            f"<span class='flag'>{html.escape(str(flag))}</span>"
            for flag in item.get("quality_flags", [])
        )
        rows.append(
            f"<tr class='{selected_class.strip()}' id='qa-{html.escape(item_id)}'>"
            f"<td><a href='/quality?observation_id={quote(item_id)}'><code>{html.escape(item_id)}</code></a></td>"
            f"<td><code>{html.escape(str(item.get('record_id', '')))}</code></td>"
            f"<td>{html.escape(str(item.get('property_id', '')))}</td>"
            f"<td><strong>{html.escape(str(item.get('value_raw', '')))}</strong><br><span class='muted'>parsed: {html.escape(str(item.get('value', '')))} {html.escape(str(item.get('unit', '')))}</span></td>"
            f"<td>{flags_html}</td>"
            f"<td>{html.escape(source)}<br><a href='{href}'>Open linked view</a></td>"
            "</tr>"
        )
    selected_html = ""
    if selected:
        anchor = selected.get("source_anchor", {}) or {}
        selected_html = (
            "<div class='selected-card'><strong>Selected observation</strong> "
            f"<code>{html.escape(str(selected.get('observation_id', '')))}</code><br>"
            f"Raw value: <strong>{html.escape(str(selected.get('value_raw', '')))}</strong> · "
            f"status: <span class='flag'>{html.escape(str(selected.get('quality_status', '')))}</span><br>"
            f"Source coordinate: {html.escape(str(anchor.get('workbook', '')))} / {html.escape(str(anchor.get('sheet', '')))} / row {html.escape(str(anchor.get('row', '')))}"
            "</div>"
        )
    table = "".join(rows) or "<tr><td colspan='6' class='muted'>No actionable science-layer items.</td></tr>"
    flags = report.get("quality_flags", {}) if isinstance(report, dict) else {}
    source_issues = load_source_issues()
    issue_rows = []
    for issue in source_issues:
        evidence = issue.get("source_evidence", {}) or {}
        locator = " / ".join(str(value) for value in (evidence.get("table_id"), evidence.get("printed_page")) if value)
        issue_rows.append(
            "<tr>"
            f"<td><code>{html.escape(str(issue.get('issue_id', '')))}</code></td>"
            f"<td>{html.escape(str(issue.get('material', '')))}</td>"
            f"<td><span class='flag'>{html.escape(str(issue.get('severity', '')))}</span></td>"
            f"<td>{html.escape(str(issue.get('problem', '')))}<br><span class='muted'>{html.escape(locator)}</span></td>"
            f"<td>{html.escape(str(issue.get('review_status', '')))}</td>"
            "</tr>"
        )
    source_issue_section = (
        "<section class='panel'><h2>Source conflicts</h2><div class='table-wrap'><table>"
        "<thead><tr><th>Issue</th><th>Material</th><th>Severity</th><th>Problem / evidence</th><th>Review</th></tr></thead><tbody>"
        + ("".join(issue_rows) or "<tr><td colspan='5' class='muted'>No curated source conflicts.</td></tr>")
        + "</tbody></table></div></section>"
    )
    parser_queues = load_qa()
    parser_rows = []
    for qa in parser_queues:
        open_tasks = sum(task.get("status") == "open" for task in qa.get("tasks", []))
        parser_rows.append(
            "<tr>"
            f"<td><code>{html.escape(str(qa.get('paper_id', '')))}</code><br><span class='muted'>{html.escape(str(qa.get('version_id', '')))}</span></td>"
            f"<td>{html.escape(str(qa.get('parser', 'PyMuPDF')))}</td>"
            f"<td>{html.escape(str(qa.get('status', '')))}</td>"
            f"<td>{open_tasks}</td>"
            f"<td>{int(qa.get('risk_flag_count', 0) or 0)}</td>"
            "</tr>"
        )
    parser_qa_section = (
        "<section class='panel'><h2>Parser review queues</h2><div class='table-wrap'><table>"
        "<thead><tr><th>Paper / version</th><th>Parser</th><th>Status</th><th>Open tasks</th><th>Scientific-symbol flags</th></tr></thead><tbody>"
        + ("".join(parser_rows) or "<tr><td colspan='5' class='muted'>No parser review queues.</td></tr>")
        + "</tbody></table></div></section>"
    )
    return f"""<!doctype html>
<html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>Science QA · Organic Thermoelectric Database</title>
<style>
:root {{ color-scheme:dark; --panel:#172033; --line:#2a3850; --text:#e7edf6; --muted:#94a3b8; --accent:#7dd3fc; --amber:#fcd34d; }}
* {{ box-sizing:border-box; }} body {{ margin:0; background:linear-gradient(135deg,#0b1220,#111827); color:var(--text); font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }}
.wrap {{ max-width:1500px; margin:0 auto; padding:30px 26px 60px; }} nav {{ display:flex; gap:10px; margin-bottom:24px; flex-wrap:wrap; }} nav a {{ color:var(--accent); border:1px solid var(--line); border-radius:8px; padding:7px 11px; text-decoration:none; }}
h1 {{ margin:0 0 6px; }} .muted {{ color:var(--muted); }} .panel {{ background:rgba(23,32,51,.92); border:1px solid var(--line); border-radius:15px; padding:20px; margin-top:18px; }}
.summary {{ display:flex; gap:12px; flex-wrap:wrap; margin-top:18px; }} .card {{ border:1px solid var(--line); border-radius:10px; padding:12px 15px; min-width:150px; }} .card span {{ color:var(--muted); display:block; font-size:12px; }} .card strong {{ font-size:24px; }}
.selected-card {{ border-left:3px solid var(--amber); background:#30260d; padding:12px 14px; margin:14px 0; }} table {{ width:100%; border-collapse:collapse; min-width:1100px; }} th,td {{ text-align:left; vertical-align:top; padding:10px 9px; border-top:1px solid var(--line); }} th {{ color:var(--muted); font-size:12px; font-weight:500; }} tr.selected {{ background:#214b69; }} a {{ color:var(--accent); }} code {{ color:#c4b5fd; }} .flag {{ display:inline-block; color:#fef3c7; background:#4a3510; border:1px solid #735d16; border-radius:999px; padding:2px 6px; margin:2px 3px 2px 0; font-size:11px; }}
.table-wrap {{ overflow:auto; }}
</style></head><body><main class='wrap'>
<nav aria-label='Workbench categories'><a href='/workbench'>Overview</a><a href='/'>Add &amp; read</a><a href='/polymers' aria-current='page'>Curate &amp; verify</a><a href='/properties'>Explore &amp; reuse</a><a href='/workbench#machine-learning'>ML outlook</a></nav>
<h1>Science-layer QA</h1><div class='muted'>Actionable review items from the latest HORATES import. Original strings and coordinates are preserved.</div>
<div class='summary'><div class='card'><span>Review items</span><strong>{len(items)}</strong></div><div class='card'><span>Failed parses</span><strong>{int(flags.get('parse_failed', 0) or 0)}</strong></div><div class='card'><span>PF inconsistencies</span><strong>{int(report.get('inconsistent_pf_count', 0) or 0)}</strong></div><div class='card'><span>Suspected ×1000 factors</span><strong>{int(report.get('suspect_unit_factor_count', 0) or 0)}</strong></div><div class='card'><span>Source conflicts</span><strong>{len(source_issues)}</strong></div><div class='card'><span>Parser queues</span><strong>{len(parser_queues)}</strong></div></div>
{selected_html}
{source_issue_section}
{parser_qa_section}
<section class='panel'><div class='table-wrap'><table><thead><tr><th>Observation</th><th>Record</th><th>Property</th><th>Raw / parsed</th><th>Flags</th><th>Source / linked view</th></tr></thead><tbody>{table}</tbody></table></div></section>
</main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            _json_response(self, status_payload())
        elif parsed.path == "/api/registry":
            _json_response(self, load_records())
        elif parsed.path == "/api/entities":
            _json_response(self, load_entities())
        elif parsed.path == "/api/properties":
            _json_response(self, property_payload())
        elif parsed.path == "/api/plots":
            _json_response(self, load_plots())
        elif parsed.path == "/api/qa":
            _json_response(self, load_qa())
        elif parsed.path == "/api/quality":
            _json_response(self, load_quality_report())
        elif parsed.path == "/api/structures":
            _json_response(self, load_registry())
        elif parsed.path == "/api/document":
            query = parse_qs(parsed.query)
            paper_id = query.get("paper_id", [""])[0]
            version_id = query.get("version_id", [None])[0]
            parser = query.get("parser", [None])[0]
            try:
                record = next(
                    r for r in load_records()
                    if r.get("paper_id") == paper_id
                    and (version_id is None or r.get("version_id") == version_id)
                )
                document = document_for(record, parser)
                if document is None:
                    raise FileNotFoundError("document not parsed")
                _json_response(self, document_bundle_for(record, parser))
            except (StopIteration, FileNotFoundError, ValueError) as exc:
                _json_response(self, {"error": str(exc)}, 404)
        elif parsed.path == "/api/source-context":
            query = parse_qs(parsed.query)
            source_id = query.get("source_id", [""])[0]
            raw_page = query.get("page", [None])[0]
            parser = query.get("parser", [None])[0]
            try:
                page_number = int(raw_page) if raw_page else None
                _json_response(self, source_context_for(source_id, page_number, parser))
            except (FileNotFoundError, ValueError) as exc:
                _json_response(self, {"error": str(exc)}, 404)
        elif parsed.path == "/api/source-page-image":
            query = parse_qs(parsed.query)
            source_id = query.get("source_id", [""])[0]
            raw_page = query.get("page", [""])[0]
            try:
                body = source_page_image_for(source_id, int(raw_page))
                _binary_response(self, body, "image/png")
            except (FileNotFoundError, ValueError) as exc:
                _json_response(self, {"error": str(exc)}, 404)
        elif parsed.path == "/api/source-page-svg":
            query = parse_qs(parsed.query)
            source_id = query.get("source_id", [""])[0]
            raw_page = query.get("page", [""])[0]
            try:
                body = source_page_svg_for(source_id, int(raw_page))
                _binary_response(self, body, "image/svg+xml; charset=utf-8")
            except (FileNotFoundError, ValueError) as exc:
                _json_response(self, {"error": str(exc)}, 404)
        elif parsed.path == "/api/source-asset":
            query = parse_qs(parsed.query)
            source_id = query.get("source_id", [""])[0]
            raw_page = query.get("page", [""])[0]
            raw_image = query.get("image_index", [""])[0]
            try:
                body, content_type = source_asset_for(source_id, int(raw_page), int(raw_image))
                _binary_response(self, body, content_type)
            except (FileNotFoundError, ValueError) as exc:
                _json_response(self, {"error": str(exc)}, 404)
        elif parsed.path == "/api/source-markdown-asset":
            query = parse_qs(parsed.query)
            source_id = query.get("source_id", [""])[0]
            filename = query.get("name", [""])[0]
            try:
                body, content_type = source_markdown_asset_for(source_id, filename)
                _binary_response(self, body, content_type)
            except (FileNotFoundError, ValueError) as exc:
                _json_response(self, {"error": str(exc)}, 404)
        elif parsed.path == "/api/source-html":
            query = parse_qs(parsed.query)
            source_id = query.get("source_id", [""])[0]
            parser = query.get("parser", [None])[0]
            try:
                body = source_html_for(source_id, parser).encode("utf-8")
                _binary_response(self, body, "text/html; charset=utf-8")
            except (FileNotFoundError, ValueError) as exc:
                _json_response(self, {"error": str(exc)}, 404)
        elif parsed.path == "/benchmark":
            self.send_response(308)
            self.send_header("Location", "/benchmark/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif parsed.path.startswith("/benchmark/"):
            try:
                body, content_type = benchmark_asset(parsed.path.removeprefix("/benchmark/") or "index.html")
                _binary_response(self, body, content_type)
            except FileNotFoundError:
                _json_response(self, {"error": "Benchmark resource not available"}, 404)
        elif parsed.path == "/demo":
            self.send_response(308)
            self.send_header("Location", "/demo/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif parsed.path == "/demo/":
            self.send_response(308)
            self.send_header("Location", "/guide/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        elif parsed.path == "/demo/example-measurements.csv":
            path = WORKBENCH_ROOT / "docs" / "demo" / "example-measurements.csv"
            if path.is_file():
                _binary_response(self, path.read_bytes(), "text/csv; charset=utf-8")
            else:
                _json_response(self, {"error": "The legacy synthetic fixture is not available"}, 404)
            return
        elif parsed.path in {"/demo/database-preview.svg", "/demo/database-preview.pdf"}:
            path = WORKBENCH_ROOT / "docs" / Path(parsed.path).name
            if path.is_file():
                content_type = "application/pdf" if path.suffix == ".pdf" else "image/svg+xml; charset=utf-8"
                _binary_response(self, path.read_bytes(), content_type)
            else:
                _json_response(self, {"error": "Database preview is unavailable"}, 404)
        elif parsed.path in ("/guide", "/guide/"):
            body = guide_page().encode("utf-8")
            _binary_response(self, body, "text/html; charset=utf-8")
            return
        elif parsed.path.startswith("/guide/assets/"):
            asset, content_type = guide_asset(unquote(parsed.path[len("/guide/assets/"):]))
            _binary_response(self, asset, content_type)
            return
        elif parsed.path == "/assets/architecture.svg":
            path = WORKBENCH_ROOT / "docs" / "architecture.svg"
            if not path.is_file():
                _json_response(self, {"error": "architecture asset not found"}, 404)
            else:
                motion = parse_qs(parsed.query).get("motion") == ["1"]
                body = animated_architecture() if motion else path.read_bytes()
                _binary_response(self, body, "image/svg+xml; charset=utf-8")
        elif parsed.path == "/polymers":
            query = parse_qs(parsed.query)
            entity_id = query.get("entity_id", [None])[0]
            body = polymer_page(entity_id=entity_id).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/structures":
            query = parse_qs(parsed.query)
            entity_id = query.get("entity_id", [None])[0]
            body = structure_page(entity_id=entity_id).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/properties":
            query = parse_qs(parsed.query)
            observation_id = query.get("observation_id", [None])[0]
            body = property_page(observation_id=observation_id).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/quality":
            query = parse_qs(parsed.query)
            observation_id = query.get("observation_id", [None])[0]
            body = quality_page(observation_id=observation_id).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path in {"/dashboard", "/dashboard/"}:
            body = dashboard_page().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path in {"/workbench", "/workbench/"}:
            body = workbench_page().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        else:
            show_all = parse_qs(parsed.query).get("all") == ["1"]
            body = page(show_all=show_all).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        route = urlparse(self.path).path
        try:
            if route == "/api/source-upload":
                content_length = int(self.headers.get("Content-Length", "0"))
                status, record = register_pdf_upload(
                    self.rfile,
                    self.headers.get("X-File-Name", ""),
                    content_length,
                    client_address=self.client_address[0],
                )
                _json_response(self, {"status": status, "record": record})
                return
            payload = _read_json_body(self)
            if route == "/api/ingest":
                status, record = ingest_file(
                    str(payload.get("path", "")),
                    paper_id=payload.get("paper_id") or None,
                    version_id=payload.get("version_id") or "v1",
                    copy=bool(payload.get("copy", False)),
                )
                _json_response(self, {"status": status, "record": record})
            elif route == "/api/parse":
                result = parse_paper(str(payload["paper_id"]), payload.get("version_id"))
                _json_response(self, result)
            elif route == "/api/qa/update":
                result = update_qa_task(
                    str(payload["paper_id"]),
                    str(payload["version_id"]),
                    str(payload["task_id"]),
                    str(payload["status"]),
                )
                _json_response(self, result)
            elif route == "/api/structure/review":
                result = update_review_status(
                    str(payload.get("entity_id", "")),
                    str(payload.get("status", "")),
                    note=payload.get("note"),
                )
                _json_response(self, {"status": "updated", "record": result})
            else:
                _json_response(self, {"error": "unknown endpoint"}, 404)
        except UploadTooLarge as exc:
            _json_response(self, {"error": str(exc)}, 413)
        except (FileNotFoundError, RuntimeError, ValueError, KeyError, json.JSONDecodeError) as exc:
            _json_response(self, {"error": str(exc)}, 400)

    def log_message(self, format: str, *args: object) -> None:
        return


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Organic Thermoelectric Database running at http://{host}:{port}")
    print(f"Root: {WORKBENCH_ROOT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Organic Thermoelectric Database")
    finally:
        server.server_close()
