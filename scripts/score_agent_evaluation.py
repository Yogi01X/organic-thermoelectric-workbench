"""Score controlled Workbench/agent runs without discarding failed runs.

Input is one CSV row per run. No PDF, private path or model output is uploaded.
The bootstrap resamples tasks, not repeated runs, to avoid pseudoreplication.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

ARMS = ("workbench", "blank_agent", "simple_prompt", "public_skill")
REQUIRED_FIELDS = (
    "run_id", "task_id", "arm", "replicate", "status", "expected_record_count",
    "evidence_valid_record_count", "critical_unit_error_count", "unsupported_pairing_count",
    "unsupported_inference_count", "completion_seconds", "human_correction_seconds",
    "output_path", "notes",
)


def _nonnegative_int(row: dict[str, str], key: str) -> int:
    value = int(row[key])
    if value < 0:
        raise ValueError(f"{key} must be nonnegative for {row['run_id']}")
    return value


def load_runs(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = set(REQUIRED_FIELDS) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing CSV fields: {sorted(missing)}")
        rows = list(reader)
    if not rows:
        raise ValueError("No evaluation runs are recorded")
    seen = set()
    runs = []
    for row in rows:
        if row["run_id"] in seen:
            raise ValueError(f"Duplicate run_id: {row['run_id']}")
        seen.add(row["run_id"])
        if row["arm"] not in ARMS:
            raise ValueError(f"Unknown arm {row['arm']!r} for {row['run_id']}")
        expected = _nonnegative_int(row, "expected_record_count")
        valid = _nonnegative_int(row, "evidence_valid_record_count")
        if expected == 0 or valid > expected:
            raise ValueError(f"Invalid evidence counts for {row['run_id']}")
        replicate = _nonnegative_int(row, "replicate")
        if replicate < 1:
            raise ValueError(f"replicate starts at 1 for {row['run_id']}")
        for key in ("critical_unit_error_count", "unsupported_pairing_count", "unsupported_inference_count"):
            _nonnegative_int(row, key)
        completion = float(row["completion_seconds"])
        correction = float(row["human_correction_seconds"])
        if completion < 0 or correction < 0 or not math.isfinite(completion) or not math.isfinite(correction):
            raise ValueError(f"Invalid timing for {row['run_id']}")
        unsupported = int(row["unsupported_pairing_count"]) + int(row["unsupported_inference_count"])
        task_success = int(row["status"] == "completed" and valid == expected and unsupported == 0)
        runs.append(
            {
                **row,
                "replicate": replicate,
                "expected": expected,
                "valid": valid,
                "record_rate": valid / expected,
                "task_success": task_success,
                "completion": completion,
                "correction": correction,
            }
        )
    return runs


def summarize(runs: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for run in runs:
        grouped[run["arm"]].append(run)
    summaries = []
    for arm in ARMS:
        items = grouped.get(arm, [])
        if not items:
            continue
        summaries.append(
            {
                "arm": arm,
                "run_count": len(items),
                "task_count": len({item["task_id"] for item in items}),
                "task_success_rate": sum(item["task_success"] for item in items) / len(items),
                "record_valid_rate": sum(item["valid"] for item in items) / sum(item["expected"] for item in items),
                "median_human_correction_seconds": statistics.median(item["correction"] for item in items),
                "critical_unit_errors": sum(int(item["critical_unit_error_count"]) for item in items),
                "unsupported_pairings": sum(int(item["unsupported_pairing_count"]) for item in items),
                "unsupported_inferences": sum(int(item["unsupported_inference_count"]) for item in items),
                "failed_or_incomplete_runs": sum(item["status"] != "completed" for item in items),
            }
        )
    return summaries


def _task_metric(runs: list[dict], arm: str, metric: str) -> dict[str, float]:
    grouped = defaultdict(list)
    for run in runs:
        if run["arm"] == arm:
            grouped[run["task_id"]].append(run[metric])
    result = {}
    for task_id, values in grouped.items():
        result[task_id] = statistics.median(values) if metric == "correction" else statistics.mean(values)
    return result


def compare_arms(runs: list[dict], reference: str, repetitions: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    comparisons = []
    for arm in ARMS:
        if arm == reference:
            continue
        for metric in ("task_success", "record_rate", "correction"):
            left = _task_metric(runs, arm, metric)
            right = _task_metric(runs, reference, metric)
            tasks = sorted(set(left) & set(right))
            if not tasks:
                continue
            differences = [left[task] - right[task] for task in tasks]
            observed = statistics.mean(differences)
            boot = []
            for _ in range(repetitions):
                sampled = [tasks[rng.randrange(len(tasks))] for _ in tasks]
                boot.append(statistics.mean(left[task] - right[task] for task in sampled))
            boot.sort()
            low = boot[max(0, math.floor(0.025 * (len(boot) - 1)))]
            high = boot[min(len(boot) - 1, math.ceil(0.975 * (len(boot) - 1)))]
            comparisons.append(
                {
                    "arm": arm,
                    "reference": reference,
                    "metric": metric,
                    "paired_task_count": len(tasks),
                    "mean_task_difference_arm_minus_reference": observed,
                    "cluster_bootstrap_95_low": low,
                    "cluster_bootstrap_95_high": high,
                    "bootstrap_repetitions": repetitions,
                    "seed": seed,
                }
            )
    return comparisons


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fieldnames or (list(rows[0]) if rows else None)
    if fields is None:
        raise ValueError(f"No rows to write: {path}")
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, help="Run-level CSV following evaluation/run_results.csv")
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--reference", choices=ARMS, default="blank_agent")
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261130)
    args = parser.parse_args()
    if args.bootstrap < 100:
        parser.error("--bootstrap must be at least 100")
    runs = load_runs(args.runs)
    summaries = summarize(runs)
    comparisons = compare_arms(runs, args.reference, args.bootstrap, args.seed)
    _write_csv(args.output_dir / "summary.csv", summaries)
    _write_csv(
        args.output_dir / "comparisons.csv",
        comparisons,
        fieldnames=[
            "arm", "reference", "metric", "paired_task_count",
            "mean_task_difference_arm_minus_reference", "cluster_bootstrap_95_low",
            "cluster_bootstrap_95_high", "bootstrap_repetitions", "seed",
        ],
    )
    print(json.dumps({"run_count": len(runs), "arms": [row["arm"] for row in summaries], "output_dir": str(args.output_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
