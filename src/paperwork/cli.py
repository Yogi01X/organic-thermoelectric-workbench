from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import platform
import runpy
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


WORKBENCH_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = WORKBENCH_ROOT / "data" / "registry" / "source_manifest.jsonl"
RAW_DIR = WORKBENCH_ROOT / "data" / "raw"


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def cmd_doctor(_: argparse.Namespace) -> int:
    print(f"workbench_root: {WORKBENCH_ROOT}")
    print(f"python: {sys.executable}")
    print(f"python_version: {platform.python_version()}")
    print(f"registry_exists: {REGISTRY_PATH.exists()}")
    print(f"raw_dir_exists: {RAW_DIR.exists()}")
    print("status: ready")
    return 0


def ingest_file(
    path: str,
    *,
    paper_id: str | None = None,
    version_id: str | None = None,
    copy: bool = False,
    license: str | None = None,
    access_status: str = "local_file",
) -> tuple[str, dict]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)

    source_hash = sha256_file(source)
    source_id = f"src_{source_hash[:16]}"
    paper_id = paper_id or f"paper_{source_hash[:12]}"
    version_id = version_id or "v1"
    managed_path = None

    if copy:
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        target = RAW_DIR / f"{source_hash[:16]}_{source.name}"
        if not target.exists():
            shutil.copy2(source, target)
        managed_path = str(target)

    record = {
        "source_id": source_id,
        "paper_id": paper_id,
        "version_id": version_id,
        "source_path": str(source),
        "managed_path": managed_path,
        "file_name": source.name,
        "mime_type": mimetypes.guess_type(source.name)[0] or "application/octet-stream",
        "sha256": source_hash,
        "size_bytes": source.stat().st_size,
        "registered_at": now_iso(),
        "license": license,
        "access_status": access_status,
    }

    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if REGISTRY_PATH.exists():
        for line in REGISTRY_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                existing_record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if existing_record.get("source_id") == source_id:
                return "already_registered", existing_record
    with REGISTRY_PATH.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    status = "registered"
    return status, record


def cmd_ingest(args: argparse.Namespace) -> int:
    try:
        status, record = ingest_file(
            args.path,
            paper_id=args.paper_id,
            version_id=args.version_id,
            copy=args.copy,
            license=args.license,
            access_status=args.access_status,
        )
    except FileNotFoundError as exc:
        print(f"error: file not found: {exc}", file=sys.stderr)
        return 2

    print(json.dumps({"status": status, **record}, ensure_ascii=False, indent=2))
    return 0


def cmd_parse(args: argparse.Namespace) -> int:
    from .parser import parse_paper

    try:
        result = parse_paper(args.paper_id, args.version_id)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_import_bohr(args: argparse.Namespace) -> int:
    from .bohr import BohrImportError, import_registered_bohr_result

    try:
        result = import_registered_bohr_result(
            args.paper_id,
            args.version_id,
            Path(args.submission).expanduser().resolve(),
            Path(args.result).expanduser().resolve(),
            refresh_derived=args.refresh_derived,
        )
    except (FileNotFoundError, BohrImportError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    from .dashboard import run_server

    run_server(host=args.host, port=args.port)
    return 0


def _run_project_script(name: str) -> int:
    runpy.run_path(str(WORKBENCH_ROOT / "scripts" / name), run_name="__main__")
    return 0


def cmd_import_horates(_: argparse.Namespace) -> int:
    return _run_project_script("horates_to_observations.py")


def cmd_materialize_entities(_: argparse.Namespace) -> int:
    return _run_project_script("materialize_entities.py")


def cmd_validate_observations(_: argparse.Namespace) -> int:
    return _run_project_script("validate_observations.py")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="paperwork")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="Check the local workbench")
    doctor.set_defaults(func=cmd_doctor)

    ingest = subparsers.add_parser("ingest", help="Register a source file")
    ingest.add_argument("path")
    ingest.add_argument("--copy", action="store_true", help="Copy the file into data/raw")
    ingest.add_argument("--paper-id")
    ingest.add_argument("--version-id")
    ingest.add_argument("--license")
    ingest.add_argument("--access-status", default="local_file")
    ingest.set_defaults(func=cmd_ingest)

    parse = subparsers.add_parser("parse", help="Parse a registered PDF")
    parse.add_argument("paper_id")
    parse.add_argument("--version-id")
    parse.set_defaults(func=cmd_parse)

    import_bohr = subparsers.add_parser("import-bohr", help="Import saved Bohr responses without submitting a parse")
    import_bohr.add_argument("paper_id")
    import_bohr.add_argument("--version-id")
    import_bohr.add_argument("--submission", required=True, help="Saved submission JSON")
    import_bohr.add_argument("--result", required=True, help="Saved successful result JSON with objects and pages_dict")
    import_bohr.add_argument("--refresh-derived", action="store_true", help="Regenerate derived files after an importer fix; never overwrite raw responses")
    import_bohr.set_defaults(func=cmd_import_bohr)

    dashboard = subparsers.add_parser("dashboard", help="Run the local browser dashboard")
    dashboard.add_argument("--host", default="127.0.0.1")
    dashboard.add_argument("--port", type=int, default=8765)
    dashboard.set_defaults(func=cmd_dashboard)

    import_horates = subparsers.add_parser("import-horates", help="Import and quality-check HORATES observations")
    import_horates.set_defaults(func=cmd_import_horates)

    materialize = subparsers.add_parser("materialize-entities", help="Persist the merged entity projection")
    materialize.set_defaults(func=cmd_materialize_entities)

    validate = subparsers.add_parser("validate-observations", help="Validate observations against the JSON schema")
    validate.set_defaults(func=cmd_validate_observations)
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
