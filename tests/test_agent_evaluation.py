import csv
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("score_agent_evaluation", ROOT / "scripts" / "score_agent_evaluation.py")
scoring = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scoring)


class AgentEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.rows = []
        for arm in ("workbench", "blank_agent"):
            for task_id in ("task-a", "task-b"):
                for replicate in (1, 2):
                    complete = arm == "workbench" or task_id == "task-a"
                    self.rows.append(
                        {
                            "run_id": f"{arm}-{task_id}-{replicate}",
                            "task_id": task_id,
                            "arm": arm,
                            "replicate": replicate,
                            "status": "completed" if complete else "failed",
                            "expected_record_count": 2,
                            "evidence_valid_record_count": 2 if complete else 1,
                            "critical_unit_error_count": 0 if complete else 1,
                            "unsupported_pairing_count": 0,
                            "unsupported_inference_count": 0 if complete else 1,
                            "completion_seconds": 10 if arm == "workbench" else 20,
                            "human_correction_seconds": 5 if arm == "workbench" else 20,
                            "output_path": "synthetic/output.json",
                            "notes": "synthetic scoring fixture",
                        }
                    )
        self.csv_path = self.root / "runs.csv"
        with self.csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=scoring.REQUIRED_FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)

    def tearDown(self):
        self.temp.cleanup()

    def test_summary_retains_failures_and_computes_absolute_rates(self):
        runs = scoring.load_runs(self.csv_path)
        summary = {row["arm"]: row for row in scoring.summarize(runs)}
        self.assertEqual(summary["workbench"]["task_success_rate"], 1.0)
        self.assertEqual(summary["workbench"]["record_valid_rate"], 1.0)
        self.assertEqual(summary["blank_agent"]["task_success_rate"], 0.5)
        self.assertEqual(summary["blank_agent"]["record_valid_rate"], 0.75)
        self.assertEqual(summary["blank_agent"]["failed_or_incomplete_runs"], 2)
        self.assertEqual(summary["blank_agent"]["critical_unit_errors"], 2)

    def test_cluster_bootstrap_is_paired_and_deterministic(self):
        runs = scoring.load_runs(self.csv_path)
        first = scoring.compare_arms(runs, "blank_agent", 100, 7)
        second = scoring.compare_arms(runs, "blank_agent", 100, 7)
        self.assertEqual(first, second)
        workbench_success = next(row for row in first if row["arm"] == "workbench" and row["metric"] == "task_success")
        self.assertEqual(workbench_success["paired_task_count"], 2)
        self.assertEqual(workbench_success["mean_task_difference_arm_minus_reference"], 0.5)
        correction = next(row for row in first if row["arm"] == "workbench" and row["metric"] == "correction")
        self.assertEqual(correction["mean_task_difference_arm_minus_reference"], -15)

    def test_invalid_or_duplicate_runs_fail_closed(self):
        self.rows.append(self.rows[0])
        with self.csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=scoring.REQUIRED_FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)
        with self.assertRaisesRegex(ValueError, "Duplicate run_id"):
            scoring.load_runs(self.csv_path)


if __name__ == "__main__":
    unittest.main()
