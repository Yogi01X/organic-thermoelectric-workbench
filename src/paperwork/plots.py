from __future__ import annotations

import json

from .cli import WORKBENCH_ROOT


PLOTS_PATH = WORKBENCH_ROOT / "data" / "science" / "plots.jsonl"


def load_plots() -> list[dict]:
    if not PLOTS_PATH.exists():
        return []
    plots: list[dict] = []
    for line in PLOTS_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                plots.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return plots
