"""Persist the runtime entity projection for downstream analysis and export."""
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from paperwork.entities import load_entities  # noqa: E402
from paperwork.structures import sync_to_encode  # noqa: E402


def main() -> None:
    output_dir = ROOT / "data" / "science"
    output_dir.mkdir(parents=True, exist_ok=True)
    entities = sorted(load_entities("polymer", force_refresh=True), key=lambda item: str(item.get("entity_id", "")))
    to_encode_count = sync_to_encode(entities)
    output = output_dir / "entities_materialized.jsonl"
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        for entity in entities:
            handle.write(json.dumps(entity, ensure_ascii=False) + "\n")
    summary = {
        "schema_version": "1.0",
        "entity_type": "polymer",
        "entity_count": len(entities),
        "observation_count": sum(
            len(prop.get("observations", []))
            for entity in entities
            for prop in entity.get("properties", [])
        ),
        "material_family_count": len({
            entity.get("material_family_id")
            for entity in entities
            if entity.get("material_family_id")
        }),
        "output": str(output),
        "source": "runtime merge of entities.jsonl and canonical observations (HORATES plus curated literature)",
        "to_encode_count": to_encode_count,
    }
    (output_dir / "entities_materialized_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
