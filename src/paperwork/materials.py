"""Conservative, source-backed material-family alias resolution."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from .cli import WORKBENCH_ROOT


MATERIAL_FAMILIES_PATH = WORKBENCH_ROOT / "data" / "curation" / "material_families.json"


def normalize_material_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def load_material_families() -> list[dict]:
    if not MATERIAL_FAMILIES_PATH.exists():
        return []
    try:
        payload = json.loads(MATERIAL_FAMILIES_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return [item for item in payload.get("families", []) if isinstance(item, dict)]


def family_for_name(value: object, families: list[dict] | None = None) -> dict | None:
    key = normalize_material_name(value)
    if not key:
        return None
    for family in families or load_material_families():
        aliases = [family.get("canonical_name"), *(family.get("aliases") or [])]
        if key in {normalize_material_name(alias) for alias in aliases if alias}:
            return family
    return None
