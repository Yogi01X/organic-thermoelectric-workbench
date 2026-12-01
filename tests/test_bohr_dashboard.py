import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paperwork import dashboard
from paperwork.bohr import build_bohr_bundle


class BohrDashboardTest(unittest.TestCase):
    def test_bohr_bundle_is_viewable_with_tables_and_review_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = {
                "source_id": "src-test",
                "paper_id": "paper-test",
                "version_id": "version-test",
                "file_name": "source.pdf",
                "sha256": "a" * 64,
                "source_path": "private/source.pdf",
            }
            manifest = root / "data" / "registry" / "source_manifest.jsonl"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps(record) + "\n", encoding="utf-8")
            submission = {"code": 0, "data": {"token": "token-1"}}
            result = {
                "code": 0,
                "data": {
                    "token": "token-1",
                    "status": "success",
                    "total_page": 1,
                    "proc_page": 1,
                    "objects": [
                        {"page": 0, "class": "tablecaption", "str": "Table 1 Thermoelectric properties", "float_xyxy": [0.1, 0.1, 0.9, 0.15]},
                        {"page": 0, "class": "table", "str": "\\begin{table}\n| S [V K-1] |\n| 53.1 |\n\\end{table}", "float_xyxy": [0.1, 0.2, 0.9, 0.5]},
                    ],
                    "pages_dict": [[{"page": 0, "block": 1, "type": "text", "text": "Table 1", "bbox": [1, 2, 3, 4]}]],
                },
            }
            bundle = build_bohr_bundle(record, submission, result)
            output = root / "data" / "normalized" / "paper-test" / "version-test" / "bohr"
            output.mkdir(parents=True)
            for key, filename in (
                ("document", "document.json"),
                ("pages", "pages.json"),
                ("tables", "tables.json"),
                ("risks", "risk_flags.json"),
            ):
                (output / filename).write_text(json.dumps(bundle[key]), encoding="utf-8")
            with patch.object(dashboard, "WORKBENCH_ROOT", root), patch.object(dashboard, "REGISTRY_PATH", manifest):
                document = dashboard.document_for(record)
                self.assertEqual(document["parser"], "Bohr PDF parse")
                self.assertEqual(document["nonempty_pages"], 1)
                loaded = dashboard.document_bundle_for(record)
                self.assertEqual(loaded["pages"][0]["text"], "Table 1")
                context = dashboard.source_context_for("src-test", 1)
                self.assertEqual(context["page"]["text"], "Table 1")
                rendered = dashboard.source_html_for("src-test")
                self.assertIn("Imported evidence, not verified data", rendered)
                self.assertIn("Imported table", rendered)
                self.assertIn("53.1", rendered)
                self.assertIn("seebeck_prefix_requires_review", rendered)
                self.assertIn("Show original page render for visual QA", rendered)
                standard = output.parent / "document.json"
                standard.write_text(json.dumps({"parser": "local", "page_count": 1}), encoding="utf-8")
                self.assertEqual(dashboard.document_for(record)["parser"], "local")
                explicit = dashboard.source_html_for("src-test", "bohr")
                self.assertIn("Imported evidence, not verified data", explicit)
                self.assertIn("53.1", explicit)
                with self.assertRaises(ValueError):
                    dashboard.document_for(record, "unknown")


if __name__ == "__main__":
    unittest.main()
