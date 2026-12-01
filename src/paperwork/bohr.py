from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .cli import WORKBENCH_ROOT, now_iso, sha256_file
from .parser import find_record


class BohrImportError(ValueError):
    """Raised when saved Bohr responses cannot be bound to a local source."""


def _data(payload: dict[str, Any], label: str) -> dict[str, Any]:
    if payload.get("ok") is False:
        raise BohrImportError(f"{label} is an error response")
    value = payload.get("data", payload)
    if not isinstance(value, dict):
        raise BohrImportError(f"{label} does not contain an object payload")
    return value


def _token(payload: dict[str, Any], label: str) -> str:
    token = payload.get("token")
    if not isinstance(token, str) or not token.strip():
        raise BohrImportError(f"{label} lacks a parse token")
    return token


def md5_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_saved_responses(submission: dict[str, Any], result: dict[str, Any]) -> tuple[dict, dict]:
    submitted = _data(submission, "submission")
    parsed = _data(result, "result")
    if _token(submitted, "submission") != _token(parsed, "result"):
        raise BohrImportError("submission and result tokens differ")
    if parsed.get("status") != "success":
        raise BohrImportError(f"Bohr result is not successful: {parsed.get('status')!r}")
    page_count = submitted.get("page_count")
    if page_count is not None and page_count != parsed.get("total_page"):
        raise BohrImportError("submission and result page counts differ")
    if parsed.get("proc_page") != parsed.get("total_page"):
        raise BohrImportError("Bohr result is incomplete")
    if not isinstance(parsed.get("objects"), list) or not isinstance(parsed.get("pages_dict"), list):
        raise BohrImportError("Bohr result must contain objects and pages_dict")
    submitted_md5 = submitted.get("md5")
    result_md5 = parsed.get("md5")
    if submitted_md5 and result_md5 and submitted_md5 != result_md5:
        raise BohrImportError("submission and result MD5 values differ")
    return submitted, parsed


def _strip_environment(text: str, name: str) -> str:
    return re.sub(rf"^\\begin\{{{re.escape(name)}\}}\s*|\s*\\end\{{{re.escape(name)}\}}$", "", text.strip())


def _anchor(source_id: str, page_index: int, bbox: Any) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "page_index": page_index,
        "page": page_index + 1,
        "pdf_page": page_index + 1,
        "bbox": bbox,
        "bbox_coordinate_system": "normalized_xyxy" if bbox is not None else None,
    }


def _nearest_caption(objects: list[dict[str, Any]], table: dict[str, Any]) -> dict[str, Any] | None:
    bbox = table.get("float_xyxy") or []
    table_top = bbox[1] if len(bbox) == 4 else None
    candidates = []
    for item in objects:
        if item.get("class") != "tablecaption" or item.get("page") != table.get("page"):
            continue
        caption_bbox = item.get("float_xyxy") or []
        caption_bottom = caption_bbox[3] if len(caption_bbox) == 4 else None
        distance = table_top - caption_bottom if table_top is not None and caption_bottom is not None else 0.0
        candidates.append((abs(distance), item))
    return min(candidates, key=lambda pair: pair[0])[1] if candidates else None


def detect_scientific_text_risks(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return advisory review flags; never repair source text automatically."""
    flags: list[dict[str, Any]] = []
    for item in objects:
        text = str(item.get("str") or item.get("text") or "")
        anchor = item.get("source_anchor") or {}
        page_index = int(item.get("page", anchor.get("page_index", 0)))
        object_id = str(item.get("object_id") or "")
        parser_class = item.get("parser_class") or item.get("class")
        lower = text.lower()
        seebeck_context = "seebeck" in lower
        seebeck_table = parser_class == "table" and (
            re.search(r"\bS\s*\[\s*V\s*K", text, flags=re.I)
            or re.search(r"\(\s*V\s*K[^)]*\)\s*S", text, flags=re.I)
        )
        seebeck_number = re.search(r"\b\d+(?:\.\d+)?\s+V[·.•\s]*K", text, flags=re.I)
        power_context = "power factor" in lower or re.search(r"\bPF\b", text)
        power_number = re.search(r"\b\d+(?:\.\d+)?\s+W[·.•\s]*m\b", text, flags=re.I)
        power_table = parser_class == "table" and re.search(r"\bPF\b", text) and re.search(r"\(\s*W\s*m", text, flags=re.I)
        exponent_suspect = power_context and re.search(r"σ\d+\.s\b|α²o|α²2σ|a2σ", text, flags=re.I)
        checks = [
            ("chemical_subscript_suspect", re.search(r"\bFeClz\b", text, flags=re.I), "FeClz may be a misread FeCl3 subscript."),
            (
                "thickness_unit_requires_review",
                re.search(r"film thickness(?:es)?\b[^.\n]{0,180}?\b\d+(?:\.\d+)?\s*m\b", text, flags=re.I),
                "A film thickness expressed in metres requires comparison with the original page.",
            ),
            (
                "seebeck_prefix_requires_review",
                (seebeck_context and seebeck_number) or seebeck_table,
                "A Seebeck value or S column lacks a visible micro prefix; compare V K with the original page.",
            ),
            (
                "power_factor_prefix_requires_review",
                (power_context and power_number) or power_table,
                "A power-factor value or PF column lacks a visible micro prefix; compare W m with the original page.",
            ),
            (
                "scaling_exponent_requires_review",
                exponent_suspect,
                "A power-factor scaling relation contains a suspect exponent or Greek-symbol substitution.",
            ),
        ]
        for code, matched, message in checks:
            if matched:
                flags.append(
                    {
                        "code": code,
                        "object_id": object_id,
                        "page": page_index + 1,
                        "message": message,
                        "excerpt": text[:500],
                        "status": "pending_source_review",
                    }
                )
    return flags


def build_bohr_bundle(
    source_record: dict[str, Any],
    submission: dict[str, Any],
    result: dict[str, Any],
    *,
    imported_at: str | None = None,
) -> dict[str, Any]:
    submitted, parsed = validate_saved_responses(submission, result)
    paper_id = str(source_record["paper_id"])
    version_id = str(source_record["version_id"])
    source_id = str(source_record["source_id"])
    raw_objects = parsed["objects"]
    objects: list[dict[str, Any]] = []
    for index, item in enumerate(raw_objects):
        page_index = int(item.get("page", 0))
        object_id = f"{paper_id}:{version_id}:bohr-object-{index:04d}"
        objects.append(
            {
                "object_id": object_id,
                "paper_id": paper_id,
                "version_id": version_id,
                "parser_class": item.get("class"),
                "text": item.get("str") or "",
                "confidence": item.get("confidence"),
                "source_anchor": _anchor(source_id, page_index, item.get("float_xyxy")),
                "review_status": "pending_source_review",
            }
        )
    risks = detect_scientific_text_risks(objects)

    pages: list[dict[str, Any]] = []
    for fallback_index, raw_blocks in enumerate(parsed["pages_dict"]):
        if not isinstance(raw_blocks, list):
            raise BohrImportError("pages_dict entries must be arrays")
        blocks = []
        for block_index, item in enumerate(raw_blocks):
            page_index = int(item.get("page", fallback_index))
            bbox = item.get("bbox")
            blocks.append(
                {
                    "block_id": f"{paper_id}:{version_id}:bohr-block-{page_index:03d}-{block_index:04d}",
                    "upstream_block": item.get("block"),
                    "block_type": item.get("type"),
                    "text": item.get("text") or "",
                    "confidence": item.get("conf"),
                    "reading_order": item.get("order"),
                    "source_anchor": _anchor(source_id, page_index, bbox),
                    "review_status": "pending_source_review",
                }
            )
        page_index = int(raw_blocks[0].get("page", fallback_index)) if raw_blocks else fallback_index
        page_text = "\n\n".join(str(block["text"]) for block in blocks if block["text"])
        pages.append(
            {
                "page_id": f"{paper_id}:{version_id}:bohr-page-{page_index + 1}",
                "page_index": page_index,
                "page": page_index + 1,
                "text": page_text,
                "char_count": len(page_text),
                "blocks": blocks,
                "review_status": "pending_source_review",
            }
        )

    tables = []
    for object_index, item in enumerate(objects):
        if item.get("parser_class") != "table":
            continue
        anchor = item["source_anchor"]
        table_id = f"bohr_table_pdf{anchor['pdf_page']}_{len(tables) + 1}"
        raw_table = raw_objects[object_index]
        caption = _nearest_caption(raw_objects, raw_table)
        tables.append(
            {
                "table_id": table_id,
                "paper_id": paper_id,
                "version_id": version_id,
                "caption": _strip_environment(str(caption.get("str") or ""), "tablecaption") if caption else None,
                "markdown": _strip_environment(str(item["text"]), "table"),
                "source_anchor": anchor,
                "review_status": "pending_source_review",
            }
        )

    imported_at = imported_at or now_iso()
    document = {
        "paper_id": paper_id,
        "version_id": version_id,
        "source_id": source_id,
        "parser": "Bohr PDF parse",
        "token": parsed["token"],
        "result_schema_version": parsed.get("result_schema_version"),
        "source_hash_algorithm": "SHA-256",
        "source_sha256": source_record.get("sha256"),
        "source_md5": parsed.get("md5"),
        "imported_at": imported_at,
        "page_count": parsed.get("total_page"),
        "nonempty_pages": sum(bool(page["text"].strip()) for page in pages),
        "image_count": 0,
        "object_count": len(objects),
        "table_count": len(tables),
        "tables_status": "pending_source_review",
        "risk_flag_count": len(risks),
        "review_status": "pending_source_review",
        "billing": {
            "amount_fen": parsed.get("amount_fen"),
            "charged_amount": parsed.get("charged_amount"),
            "billing_status": parsed.get("billing_status"),
        },
        "upstream_timing_seconds": parsed.get("total"),
    }
    qa = {
        "qa_id": f"qa_{paper_id}_{version_id}_bohr",
        "paper_id": paper_id,
        "version_id": version_id,
        "source_id": source_id,
        "created_at": imported_at,
        "status": "needs_review",
        "parser": "Bohr PDF parse",
        "token": parsed["token"],
        "checks": {
            "source_sha256": "passed",
            "token_match": "passed",
            "page_completion": "passed",
            "tables": "pending",
            "scientific_symbols": "pending" if risks else "spot_check_required",
            "visual_page_check": "pending",
        },
        "risk_flag_count": len(risks),
        "tasks": [
            {
                "task_id": f"qa_{paper_id}_{version_id}_bohr:tables",
                "category": "tables",
                "title": "Compare every imported table with the original PDF page",
                "status": "open" if tables else "not_applicable",
            },
            {
                "task_id": f"qa_{paper_id}_{version_id}_bohr:symbols",
                "category": "scientific_symbols",
                "title": "Review units, signs, subscripts, superscripts and chemical formulae",
                "status": "open",
            },
            {
                "task_id": f"qa_{paper_id}_{version_id}_bohr:anchors",
                "category": "source_anchors",
                "title": "Spot-check page and bounding-box anchors against rendered pages",
                "status": "open",
            },
        ],
        "notes": ["Imported parser output is evidence for review, not a verified observation."],
    }
    return {"document": document, "objects": objects, "pages": pages, "tables": tables, "risks": risks, "qa": qa}


def _json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _prepare_writes(output_dir: Path, files: dict[str, bytes], *, refresh_derived: bool = False) -> None:
    for relative, content in files.items():
        target = output_dir / relative
        if target.exists() and target.read_bytes() != content:
            if not refresh_derived or relative in {"submission.json", "result.json"}:
                raise BohrImportError(f"refusing to overwrite a different historical artifact: {target}")


def _write_prepared(output_dir: Path, files: dict[str, bytes], *, refresh_derived: bool = False) -> None:
    for relative, content in files.items():
        target = output_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and (not refresh_derived or relative in {"submission.json", "result.json"}):
            continue
        target.write_bytes(content)


def _upsert_jsonl(path: Path, key: str, record: dict[str, Any]) -> None:
    records = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    for index, existing in enumerate(records):
        if existing.get(key) == record.get(key):
            records[index] = record
            break
    else:
        records.append(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records), encoding="utf-8", newline="\n")


def import_bohr_result(
    source_record: dict[str, Any],
    submission_path: Path,
    result_path: Path,
    output_dir: Path,
    *,
    qa_queue_path: Path | None = None,
    qa_detail_path: Path | None = None,
    refresh_derived: bool = False,
) -> dict[str, Any]:
    source_path = Path(source_record.get("managed_path") or source_record["source_path"])
    if not source_path.is_file():
        raise FileNotFoundError(f"source file not found: {source_path}")
    actual_sha256 = sha256_file(source_path)
    if actual_sha256 != source_record.get("sha256"):
        raise BohrImportError("registered source SHA-256 does not match the current PDF")
    submission_bytes = submission_path.read_bytes()
    result_bytes = result_path.read_bytes()
    submission = json.loads(submission_bytes)
    result = json.loads(result_bytes)
    existing_document_path = output_dir / "document.json"
    existing_imported_at = None
    if existing_document_path.exists():
        existing_imported_at = json.loads(existing_document_path.read_text(encoding="utf-8")).get("imported_at")
    bundle = build_bohr_bundle(source_record, submission, result, imported_at=existing_imported_at)
    expected_md5 = md5_file(source_path)
    response_md5 = bundle["document"].get("source_md5")
    if response_md5 and response_md5 != expected_md5:
        raise BohrImportError("Bohr MD5 does not match the registered PDF")

    files = {
        "submission.json": submission_bytes,
        "result.json": result_bytes,
        "document.json": _json_bytes(bundle["document"]),
        "objects.json": _json_bytes(bundle["objects"]),
        "pages.json": _json_bytes(bundle["pages"]),
        "tables.json": _json_bytes(bundle["tables"]),
        "risk_flags.json": _json_bytes(bundle["risks"]),
        "qa.json": _json_bytes(bundle["qa"]),
    }
    for table in bundle["tables"]:
        files[f"tables/{table['table_id']}.md"] = (table["markdown"] + "\n").encode("utf-8")
    _prepare_writes(output_dir, files, refresh_derived=refresh_derived)
    if qa_detail_path is not None:
        _prepare_writes(qa_detail_path.parent, {qa_detail_path.name: _json_bytes(bundle["qa"])}, refresh_derived=refresh_derived)
    _write_prepared(output_dir, files, refresh_derived=refresh_derived)
    if qa_queue_path is not None:
        _upsert_jsonl(qa_queue_path, "qa_id", bundle["qa"])
    if qa_detail_path is not None:
        _write_prepared(qa_detail_path.parent, {qa_detail_path.name: _json_bytes(bundle["qa"])}, refresh_derived=refresh_derived)
    return {
        "status": "imported_pending_source_review",
        "output_dir": str(output_dir),
        "paper_id": source_record["paper_id"],
        "version_id": source_record["version_id"],
        "page_count": bundle["document"]["page_count"],
        "object_count": bundle["document"]["object_count"],
        "table_count": bundle["document"]["table_count"],
        "risk_flag_count": bundle["document"]["risk_flag_count"],
    }


def import_registered_bohr_result(
    paper_id: str,
    version_id: str | None,
    submission_path: Path,
    result_path: Path,
    *,
    refresh_derived: bool = False,
) -> dict[str, Any]:
    source_record = find_record(paper_id, version_id)
    output_dir = WORKBENCH_ROOT / "data" / "normalized" / paper_id / source_record["version_id"] / "bohr"
    qa_queue_path = WORKBENCH_ROOT / "data" / "qa" / "qa_queue.jsonl"
    qa_detail_path = WORKBENCH_ROOT / "data" / "qa" / f"{paper_id}_{source_record['version_id']}_bohr.json"
    return import_bohr_result(
        source_record,
        submission_path,
        result_path,
        output_dir,
        qa_queue_path=qa_queue_path,
        qa_detail_path=qa_detail_path,
        refresh_derived=refresh_derived,
    )
