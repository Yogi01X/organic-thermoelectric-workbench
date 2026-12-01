from __future__ import annotations

import unittest

from paperwork.property_view import _property_chart, property_page


class PropertyPresentationTests(unittest.TestCase):
    def test_static_property_plot_has_a_boxed_frame(self):
        group = {
            "property_id": "electrical_conductivity",
            "label": "Electrical conductivity",
            "observations": [{
                "entity": {"entity_id": "material:test", "canonical_name": "Test material", "linked_papers": []},
                "observation": {
                    "observation_id": "test-observation",
                    "record_id": "test-record",
                    "value": "12",
                    "unit": "S cm⁻¹",
                    "condition": "300 K",
                    "source_anchor": {"record_id": "test-record"},
                },
            }],
        }
        chart = _property_chart(group)
        self.assertIn("class='chart-frame'", chart)
        self.assertIn("class='chart-point'", chart)

    def test_interactive_property_plot_uses_boxed_nature_style_canvas(self):
        body = property_page()
        self.assertIn("class: 'interactive-frame'", body)
        self.assertIn(".interactive-frame", body)
        self.assertIn("background:#fff", body)
        self.assertIn('class: \'interactive-axis-label\'', body)
        self.assertNotIn('class: \'interactive-axis\'', body)


if __name__ == "__main__":
    unittest.main()
