"""Validate and pre-render curated material/dopant structures.

This is an offline build step.  The dashboard consumes the resulting SVG
strings and therefore does not need RDKit installed at runtime.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from paperwork.structures import DEPICTIONS_PATH, STRUCTURES_PATH, load_registry  # noqa: E402


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _svg_for(mol, width: int = 440, height: int = 280) -> str:
    from rdkit.Chem import rdDepictor
    from rdkit.Chem.Draw import rdMolDraw2D

    rdDepictor.Compute2DCoords(mol)
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    drawer.drawOptions().addAtomIndices = False
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    return drawer.GetDrawingText()


def main() -> int:
    try:
        from rdkit import Chem
    except ImportError as exc:  # pragma: no cover - environment diagnostic
        print(f"RDKit unavailable: {exc}", file=sys.stderr)
        return 2

    registry = load_registry()
    records = [item for item in registry.get("structures", []) if isinstance(item, dict)]
    depiction_records: dict[str, dict] = {}
    invalid: list[tuple[str, str]] = []
    for record in records:
        entity_id = str(record.get("entity_id", ""))
        smiles = record.get("smiles")
        item = {
            "entity_id": entity_id,
            "canonical_name": record.get("canonical_name"),
            "source_type": record.get("source_type"),
            "review_status": record.get("review_status"),
            "provenance": record.get("provenance", {}),
            "valid": False,
            "canonical_smiles": None,
            "svg": None,
        }
        if smiles in (None, ""):
            depiction_records[entity_id] = item
            continue
        mol = Chem.MolFromSmiles(str(smiles))
        if mol is None:
            invalid.append((entity_id, str(smiles)))
            item["error"] = "RDKit MolFromSmiles returned None"
            depiction_records[entity_id] = item
            continue
        canonical = Chem.MolToSmiles(mol, canonical=True)
        record["canonical_smiles"] = canonical
        item["valid"] = True
        item["canonical_smiles"] = canonical
        item["svg"] = _svg_for(mol)
        depiction_records[entity_id] = item

    # Canonical SMILES is a derived field, but is persisted in the registry so
    # exports do not need RDKit to reconstruct it.
    STRUCTURES_PATH.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    DEPICTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "rdkit": "offline build; runtime does not import RDKit",
        "records": depiction_records,
    }
    DEPICTIONS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for entity_id, smiles in invalid:
        print(f"INVALID {entity_id}: {smiles}")
    print(f"Rendered {sum(bool(item.get('svg')) for item in depiction_records.values())}/{len(records)} structure(s)")
    print(f"Wrote {DEPICTIONS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
