import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from paperwork.bohr import BohrImportError, build_bohr_bundle, detect_scientific_text_risks, import_bohr_result


class BohrImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.pdf = self.root / "paper.pdf"
        self.pdf.write_bytes(b"synthetic test PDF bytes, not a scientific source")
        self.sha256 = hashlib.sha256(self.pdf.read_bytes()).hexdigest()
        self.md5 = hashlib.md5(self.pdf.read_bytes()).hexdigest()
        self.source = {
            "paper_id": "paper_test",
            "version_id": "v1",
            "source_id": "src_test",
            "source_path": str(self.pdf),
            "managed_path": None,
            "sha256": self.sha256,
        }
        self.submission = {
            "ok": True,
            "data": {"token": "token-test", "page_count": 1, "md5": self.md5},
        }
        self.result = {
            "ok": True,
            "data": {
                "token": "token-test",
                "status": "success",
                "md5": self.md5,
                "total_page": 1,
                "proc_page": 1,
                "result_schema_version": 1,
                "amount_fen": 5,
                "charged_amount": "0.05",
                "billing_status": "paid",
                "objects": [
                    {
                        "class": "tablecaption",
                        "page": 0,
                        "str": "\\begin{tablecaption}\nTable X. Synthetic caption\n\\end{tablecaption}\n",
                        "float_xyxy": [0.1, 0.1, 0.8, 0.14],
                    },
                    {
                        "class": "table",
                        "page": 0,
                        "str": "\\begin{table}\n| sample | value |\n|:--|--:|\n| A | 1.0 |\n\\end{table}\n",
                        "float_xyxy": [0.1, 0.15, 0.8, 0.25],
                    },
                    {
                        "class": "paragraph",
                        "page": 0,
                        "str": (
                            "FeClz was used. The film thicknesses were approximately 2 m. "
                            "The Seebeck coefficient was 60.6 V K−1 and the power factor was 51.8 W m−1 K−1."
                        ),
                        "float_xyxy": [0.1, 0.3, 0.8, 0.5],
                    },
                ],
                "pages_dict": [
                    [
                        {
                            "page": 0,
                            "block": 7,
                            "type": "table",
                            "text": "synthetic table block",
                            "bbox": {"x1": 0.1, "y1": 0.15, "x2": 0.8, "y2": 0.25},
                            "conf": 0.99,
                            "order": 0,
                        }
                    ]
                ],
            },
        }
        self.submission_path = self.root / "submission.json"
        self.result_path = self.root / "result.json"
        self.submission_path.write_text(json.dumps(self.submission), encoding="utf-8")
        self.result_path.write_text(json.dumps(self.result), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_bundle_preserves_anchors_tables_and_review_boundary(self):
        bundle = build_bohr_bundle(self.source, self.submission, self.result)
        self.assertEqual(bundle["document"]["review_status"], "pending_source_review")
        self.assertEqual(bundle["document"]["source_sha256"], self.sha256)
        self.assertEqual(bundle["objects"][1]["source_anchor"]["page_index"], 0)
        self.assertEqual(bundle["objects"][1]["source_anchor"]["pdf_page"], 1)
        self.assertEqual(bundle["objects"][1]["source_anchor"]["bbox_coordinate_system"], "normalized_xyxy")
        self.assertEqual(bundle["pages"][0]["blocks"][0]["upstream_block"], 7)
        self.assertEqual(len(bundle["tables"]), 1)
        table = bundle["tables"][0]
        self.assertEqual(table["caption"], "Table X. Synthetic caption")
        self.assertTrue(table["markdown"].startswith("| sample | value |"))
        self.assertNotIn("\\begin{table}", table["markdown"])
        self.assertEqual(table["review_status"], "pending_source_review")
        codes = {item["code"] for item in bundle["risks"]}
        self.assertEqual(
            codes,
            {"chemical_subscript_suspect", "thickness_unit_requires_review", "seebeck_prefix_requires_review", "power_factor_prefix_requires_review"},
        )
        self.assertTrue(all(item["status"] == "pending_source_review" for item in bundle["risks"]))

    def test_risk_flags_use_normalized_source_anchor_page(self):
        flags = detect_scientific_text_risks([
            {"object_id": "object-1", "text": "FeClz", "source_anchor": {"page_index": 8}}
        ])
        self.assertEqual(flags[0]["page"], 9)

    def test_dotted_units_tables_and_scaling_exponents_are_flagged(self):
        flags = detect_scientific_text_risks([
            {"object_id": "table-1", "parser_class": "table", "text": "| S [V K-1] |", "source_anchor": {"page_index": 5}},
            {"object_id": "paragraph-1", "text": "The power factor reached 35 W.m−1.K−2 with a2σ α σ0.s.", "source_anchor": {"page_index": 4}},
        ])
        by_id = {}
        for flag in flags:
            by_id.setdefault(flag["object_id"], set()).add(flag["code"])
        self.assertEqual(by_id["table-1"], {"seebeck_prefix_requires_review"})
        self.assertEqual(by_id["paragraph-1"], {"power_factor_prefix_requires_review", "scaling_exponent_requires_review"})
        self.assertEqual({flag["page"] for flag in flags}, {5, 6})

    def test_token_mismatch_and_incomplete_results_are_rejected(self):
        mismatched = copy.deepcopy(self.result)
        mismatched["data"]["token"] = "another-token"
        with self.assertRaisesRegex(BohrImportError, "tokens differ"):
            build_bohr_bundle(self.source, self.submission, mismatched)
        incomplete = copy.deepcopy(self.result)
        incomplete["data"]["proc_page"] = 0
        with self.assertRaisesRegex(BohrImportError, "incomplete"):
            build_bohr_bundle(self.source, self.submission, incomplete)
        unsuccessful = copy.deepcopy(self.result)
        unsuccessful["data"]["status"] = "processing"
        with self.assertRaisesRegex(BohrImportError, "not successful"):
            build_bohr_bundle(self.source, self.submission, unsuccessful)

    def test_import_is_local_idempotent_and_refuses_conflicting_history(self):
        output = self.root / "normalized" / "bohr"
        queue = self.root / "qa" / "queue.jsonl"
        detail = self.root / "qa" / "detail.json"
        first = import_bohr_result(self.source, self.submission_path, self.result_path, output, qa_queue_path=queue, qa_detail_path=detail)
        self.assertEqual(first["status"], "imported_pending_source_review")
        self.assertEqual(first["table_count"], 1)
        self.assertEqual(first["risk_flag_count"], 4)
        self.assertTrue((output / "tables" / "bohr_table_pdf1_1.md").is_file())
        self.assertEqual((output / "submission.json").read_bytes(), self.submission_path.read_bytes())
        self.assertEqual((output / "result.json").read_bytes(), self.result_path.read_bytes())
        second = import_bohr_result(self.source, self.submission_path, self.result_path, output, qa_queue_path=queue, qa_detail_path=detail)
        self.assertEqual(second["object_count"], 3)
        self.assertEqual(len(queue.read_text(encoding="utf-8").splitlines()), 1)
        self.result_path.write_text(json.dumps(self.result, indent=2), encoding="utf-8")
        with self.assertRaisesRegex(BohrImportError, "refusing to overwrite"):
            import_bohr_result(self.source, self.submission_path, self.result_path, output)

    def test_refresh_updates_only_derived_files(self):
        output = self.root / "refresh"
        import_bohr_result(self.source, self.submission_path, self.result_path, output)
        derived = output / "objects.json"
        derived.write_text("stale derived output", encoding="utf-8")
        import_bohr_result(self.source, self.submission_path, self.result_path, output, refresh_derived=True)
        self.assertNotEqual(derived.read_text(encoding="utf-8"), "stale derived output")
        self.result_path.write_text(json.dumps(self.result, indent=2), encoding="utf-8")
        with self.assertRaisesRegex(BohrImportError, "refusing to overwrite"):
            import_bohr_result(self.source, self.submission_path, self.result_path, output, refresh_derived=True)

    def test_import_rejects_changed_source_and_wrong_upstream_md5(self):
        wrong_source = dict(self.source, sha256="0" * 64)
        with self.assertRaisesRegex(BohrImportError, "SHA-256"):
            import_bohr_result(wrong_source, self.submission_path, self.result_path, self.root / "out-a")
        wrong_md5 = copy.deepcopy(self.submission)
        wrong_md5["data"]["md5"] = "0" * 32
        self.submission_path.write_text(json.dumps(wrong_md5), encoding="utf-8")
        with self.assertRaisesRegex(BohrImportError, "MD5 values differ"):
            import_bohr_result(self.source, self.submission_path, self.result_path, self.root / "out-b")


if __name__ == "__main__":
    unittest.main()
