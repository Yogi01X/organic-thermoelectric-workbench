"""Rebuild the science layer in the correct order.

The workbook import is deterministic and wipes derived state, so the curation
channel must always run right after it:

    import  ->  merge curated literature  ->  apply literature-verified corrections  ->  apply condition pairs  ->  validate  ->  materialize

Run:  python scripts/rebuild_science_layer.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STEPS = [
    ["scripts/horates_to_observations.py"],
    ["scripts/import_dpp_literature.py"],
    ["scripts/apply_value_corrections.py"],
    ["scripts/apply_condition_pairings.py"],
    ["scripts/validate_observations.py"],
    ["scripts/materialize_entities.py"],
]


def main() -> int:
    for step in STEPS:
        cmd = [sys.executable, *step]
        print(f">>> {' '.join(cmd)}", flush=True)
        result = subprocess.run(cmd, cwd=ROOT)
        if result.returncode != 0:
            print(f"FAILED: {step[0]} (exit {result.returncode})", file=sys.stderr)
            return result.returncode
    print("science layer rebuilt: import -> corrections -> condition pairs -> validate -> materialize")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
