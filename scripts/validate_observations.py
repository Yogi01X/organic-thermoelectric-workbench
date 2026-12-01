"""Validate the canonical observation JSONL against the repository schema."""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    schema = json.loads((ROOT / "schemas" / "observation.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    path = ROOT / "data" / "science" / "horates_observations.jsonl"
    errors: list[tuple[int, list[str]]] = []
    count = 0
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        count += 1
        record = json.loads(line)
        found = sorted(validator.iter_errors(record), key=lambda error: list(error.path))
        if found:
            errors.append((line_number, [error.message for error in found[:3]]))
    if errors:
        for line_number, messages in errors[:20]:
            print(f"line {line_number}: {'; '.join(messages)}")
        raise SystemExit(f"{len(errors)} invalid observation record(s) out of {count}")
    print(json.dumps({"records": count, "invalid": 0, "schema": str(ROOT / 'schemas' / 'observation.schema.json')}, indent=2))


if __name__ == "__main__":
    main()
