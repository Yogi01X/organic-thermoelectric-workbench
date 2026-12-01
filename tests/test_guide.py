import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paperwork.dashboard import dashboard_page, page, workbench_page
from paperwork.guide_view import GUIDE_ROOT, SCENE_IDS, guide_asset, guide_page, load_guide_manifest
from paperwork.polymer_view import _entity_choices, polymer_page
from paperwork.structure_view import structure_page
from paperwork.structures import structure_source_label


class GuideTests(unittest.TestCase):
    def test_four_real_scenes_have_bounded_targets_and_local_assets(self):
        manifest = load_guide_manifest()
        self.assertEqual(tuple(scene["id"] for scene in manifest["scenes"]), SCENE_IDS)
        for scene in manifest["scenes"]:
            self.assertTrue((GUIDE_ROOT / scene["image"]).is_file(), scene["image"])
            if scene.get("before_image"):
                self.assertTrue((GUIDE_ROOT / scene["before_image"]).is_file(), scene["before_image"])
            self.assertTrue(scene["live_url"].startswith("/"))
            target = scene["target"]
            self.assertGreaterEqual(target["x"] - target["width"] / 2, 0)
            self.assertLessEqual(target["x"] + target["width"] / 2, 100)
            self.assertGreaterEqual(target["y"] - target["height"] / 2, 0)
            self.assertLessEqual(target["y"] + target["height"] / 2, 100)

    def test_guide_has_controls_mindmap_and_review_boundary(self):
        body = guide_page()
        for label in ("Play tour", "Previous", "Next", "guide-cursor", "mindmap.png", "Human approval"):
            self.assertIn(label, body)
        self.assertEqual(body.count("class='chapter'"), 4)
        self.assertIn("does not change records or review states", body)
        self.assertNotIn("example-measurements.csv", body)
        script = (GUIDE_ROOT / "guide.js").read_text(encoding="utf-8")
        self.assertIn("cursor.animate", script)
        self.assertIn("prefers-reduced-motion", script)
        self.assertIn("staticMode", script)
        self.assertIn("before_image", script)
        self.assertIn("scrollIntoView", script)
        self.assertIn("pause()", script)

    def test_asset_reader_rejects_traversal_and_unlisted_files(self):
        overview, content_type = guide_asset("workbench-overview.svg")
        self.assertEqual(content_type, "image/svg+xml; charset=utf-8")
        self.assertIn(b"<svg", overview)
        for name in ("../scenes.json", "scenes.json", "..%2Fdata", "paper.pdf"):
            with self.subTest(name=name), self.assertRaises(FileNotFoundError):
                guide_asset(name)

    def test_verified_structure_label_is_not_pending(self):
        verified = structure_source_label("expert_curated", "verified")
        pending = structure_source_label("expert_curated", "pending_literature_verification")
        rejected = structure_source_label("expert_curated", "rejected")
        self.assertIn("literature verified", verified)
        self.assertNotIn("pending", verified)
        self.assertIn("verification pending", pending)
        self.assertIn("rejected", rejected)

    def test_structure_filter_does_not_fall_back_to_another_material(self):
        records = [
            {"entity_id": "material:selected", "canonical_name": "Selected", "kind": "polymer", "source_type": "expert_curated", "review_status": "verified"},
            {"entity_id": "material:other", "canonical_name": "Other", "kind": "polymer", "source_type": "expert_curated", "review_status": "pending_literature_verification"},
        ]
        with patch("paperwork.structure_view.load_registry", return_value={"structures": records, "to_encode": []}), patch("paperwork.structure_view.depiction_for", return_value=None):
            body = structure_page("material:selected")
            missing = structure_page("material:missing")
        self.assertEqual(body.count("selected-card"), 1)
        self.assertIn("material:selected", body)
        self.assertNotIn("material:other", body)
        self.assertIn("literature verified", body)
        self.assertIn("No exact structure record matches", missing)
        self.assertNotIn("material:other", missing)

    def test_polymer_filter_includes_aliases(self):
        entity = {"entity_id": "material:test", "canonical_name": "Test polymer", "abbreviation": "TP", "aliases": ["Example DPP"]}
        choices = _entity_choices([entity], "material:test")
        self.assertIn("Example DPP", choices)
        self.assertIn("data-search=", choices)
        complete = dict(entity, properties=[], review_tasks=[], linked_papers=[], linked_dopants=[], structure={})
        with patch("paperwork.polymer_view.load_entities", return_value=[complete]), patch("paperwork.polymer_view.depiction_for", return_value=None), patch("paperwork.polymer_view.find_structure_record", return_value=None):
            body = polymer_page("material:test")
        self.assertIn('id="entity-search"', body)
        self.assertIn("updateEntityFilter", body)

    def test_source_library_is_compact_and_keeps_show_all(self):
        body = page()
        self.assertIn("Traceable literature-to-data pipeline", body)
        self.assertIn('id="sourceFile"', body)
        self.assertIn("/api/source-upload", body)
        self.assertIn("Show all", body)
        self.assertNotIn('<figure class="overview-figure">', body)
        self.assertLess(len(body), 100_000)

    def test_workbench_overview_has_ordered_categories_and_live_links(self):
        body = workbench_page()
        for label in ("Introduction", "Workbench functions", "Add a paper or new data", "Machine learning: from verified data to testable predictions", "Ultimate goal"):
            self.assertIn(label, body)
        ordered_sections = ('id="introduction"', 'id="functions"', 'id="add-data"', 'id="machine-learning"')
        positions = [body.index(marker) for marker in ordered_sections]
        self.assertEqual(positions, sorted(positions))
        for href in ("/polymers", "/structures", "/properties", "/quality", "/api/properties", "/dashboard"):
            self.assertIn(href, body)
        for category in ("Overview", "Add &amp; read", "Curate &amp; verify", "Explore &amp; reuse", "ML outlook"):
            self.assertIn(category, body)
        self.assertIn("no ML predictor is currently deployed", body)
        self.assertIn('class="bohr-button"', body)
        self.assertIn("Acknowledgement: Bohr platform", body)
        self.assertIn('rel="noopener noreferrer"', body)
        self.assertIn("leakage-aware evaluation", body)
        self.assertEqual(body.count("class='chapter'"), 4)
        self.assertNotIn("data-explorer-frame", body)

    def test_data_dashboard_remains_available(self):
        body = dashboard_page()
        for label in ("A traceable workbench for materials research", "Search", "Manage", "Read", "Compute", "Draw", "Transport and thermoelectric overview", "Science QA"):
            self.assertIn(label, body)
        for href in ("/polymers", "/structures", "/properties", "/quality", "/api/properties"):
            self.assertIn(href, body)
        self.assertIn("does not create a second dataset", body)


if __name__ == "__main__":
    unittest.main()
