"""Local-only PDF upload helpers for the Source Library.

Uploaded papers belong to the raw source layer. Registration and parsing do not
create approved observations or alter the curated science layer.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import unicodedata
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote
from uuid import uuid4

from .cli import WORKBENCH_ROOT, ingest_file


MAX_UPLOAD_BYTES = 100 * 1024 * 1024


class UploadError(ValueError):
    """An upload request that cannot be accepted safely."""


class UploadTooLarge(UploadError):
    """An upload exceeding the configured local-file limit."""


def _safe_pdf_name(raw_name: str) -> str:
    decoded = unquote(raw_name or "")
    basename = decoded.replace("\\", "/").rsplit("/", 1)[-1]
    if Path(basename).suffix.lower() != ".pdf":
        raise UploadError("Choose a PDF file. Other source types can be registered by local path.")
    ascii_stem = unicodedata.normalize("NFKD", Path(basename).stem).encode("ascii", "ignore").decode("ascii")
    safe_stem = re.sub(r"[^A-Za-z0-9._() -]+", "_", ascii_stem).strip(" .-_")[:96]
    return f"{safe_stem or 'paper'}.pdf"


def save_pdf_upload(stream: BinaryIO, filename: str, content_length: int, *, root: Path) -> Path:
    """Store one complete PDF atomically and return its content-addressed path.

    The caller supplies the exact request length. Incomplete files, non-PDF
    content and over-limit requests never become registered source records.
    """
    if isinstance(content_length, bool) or not isinstance(content_length, int) or content_length <= 0:
        raise UploadError("The PDF upload is empty or has no valid content length.")
    if content_length > MAX_UPLOAD_BYTES:
        raise UploadTooLarge("The PDF exceeds the 100 MB local-upload limit.")
    safe_name = _safe_pdf_name(filename)
    upload_dir = root / "data" / "raw" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    temporary = upload_dir / f".{uuid4().hex}.part"
    digest = hashlib.sha256()
    remaining = content_length
    try:
        with temporary.open("xb") as output:
            first_chunk = True
            while remaining:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise UploadError("The upload ended before the complete PDF was received.")
                if first_chunk:
                    if b"%PDF-" not in chunk[:1024]:
                        raise UploadError("The uploaded content is not a valid PDF source file.")
                    first_chunk = False
                output.write(chunk)
                digest.update(chunk)
                remaining -= len(chunk)
        target = upload_dir / f"{digest.hexdigest()[:16]}-{safe_name}"
        if target.exists():
            temporary.unlink()
        else:
            temporary.replace(target)
        return target
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def register_pdf_upload(stream: BinaryIO, filename: str, content_length: int, *, client_address: str) -> tuple[str, dict]:
    """Persist and register a PDF only for a browser on the local machine."""
    try:
        is_loopback = ipaddress.ip_address(client_address).is_loopback
    except ValueError as exc:
        raise UploadError("The upload client address is invalid.") from exc
    if not is_loopback:
        raise UploadError("PDF upload is available only from the local machine.")
    path = save_pdf_upload(stream, filename, content_length, root=WORKBENCH_ROOT)
    return ingest_file(str(path), copy=False, access_status="local_upload")
