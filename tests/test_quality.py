import unittest
from unittest.mock import patch

from paperwork.dashboard import quality_page
from paperwork.quality import needs_review, observation_flags, pair_consistency, pf_calc_uw, transport_pair_status


class QualityTests(unittest.TestCase):
    def test_pf_conversion(self):
        self.assertAlmostEqual(pf_calc_uw(300, 40), 48.0)

    def test_pf_consistency(self):
        result = pair_consistency(
            {"value": 300},
            {"value": 40},
            {"value": 48},
        )
        self.assertTrue(result["consistent"])

    def test_pf_mismatch_is_flaggable(self):
        result = pair_consistency(
            {"value": 300},
            {"value": 40},
            {"value": 0.048},
        )
        self.assertFalse(result["consistent"])
        self.assertIn("suspect_unit_factor", result)
        self.assertTrue(result["suspect_unit_factor_1000"])

    def test_review_triage_and_unit_scale(self):
        self.assertFalse(needs_review([]))
        self.assertTrue(needs_review(["trailing_text"]))
        flags = observation_flags("thermal_conductivity", {"value": 150, "kind": "exact", "flags": []})
        self.assertIn("out_of_bounds", flags)
        self.assertIn("suspect_unit", flags)

    def test_quality_page_surfaces_source_conflicts_and_parser_review(self):
        issue = {
            "issue_id": "source-issue-test",
            "material": "P3HT",
            "severity": "critical",
            "problem": "Synthetic source mismatch requiring review",
            "review_status": "pending_source_review",
            "source_evidence": {"table_id": "Table S3", "printed_page": "S6"},
        }
        parser_qa = {
            "paper_id": "paper-test",
            "version_id": "v1",
            "parser": "Bohr PDF parse",
            "status": "needs_review",
            "risk_flag_count": 2,
            "tasks": [{"status": "open"}, {"status": "open"}],
        }
        with (
            patch("paperwork.dashboard.load_quality_report", return_value={}),
            patch("paperwork.dashboard.load_source_issues", return_value=[issue]),
            patch("paperwork.dashboard.load_qa", return_value=[parser_qa]),
        ):
            body = quality_page()
        for text in ("Source conflicts", "source-issue-test", "pending_source_review", "Parser review queues", "Bohr PDF parse"):
            self.assertIn(text, body)
        self.assertIn("<td>2</td>", body)

    def test_transport_pair_evidence_requires_two_curated_endpoints(self):
        measured = {"pairing_status": "paired", "sample_condition_id": "doping-a"}
        unrelated = {**measured, "sample_condition_id": "doping-b"}
        specimen = {**measured, "specimen_id": "film-a"}
        self.assertEqual(transport_pair_status(measured, {}), "record_only")
        self.assertEqual(transport_pair_status(measured, unrelated), "condition_mismatch")
        self.assertEqual(transport_pair_status(measured, specimen), "matched_nominal_condition")
        self.assertEqual(transport_pair_status(specimen, specimen), "same_specimen")
        self.assertEqual(transport_pair_status(measured, {"pairing_status": "condition_incomplete"}), "condition_incomplete")
        self.assertEqual(transport_pair_status(measured, {"pairing_status": "independent_extrema"}), "independent_extrema")


if __name__ == "__main__":
    unittest.main()
