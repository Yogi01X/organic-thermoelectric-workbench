import unittest
import sys
from pathlib import Path

from paperwork.materials import family_for_name
from paperwork.structures import resolve_dopants

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from horates_to_observations import temperature_kelvins


class StructureLayerTests(unittest.TestCase):
    def test_multi_temperature_is_preserved(self):
        values = temperature_kelvins("373 K (293 K)")
        self.assertEqual(values, [373.0, 293.0])

    def test_room_temperature_without_numeric_value_is_unknown(self):
        self.assertEqual(temperature_kelvins("room temperature"), [])

    def test_curated_family_alias_is_explicit(self):
        family = family_for_name("Oriented regioregular P3HT")
        self.assertIsNotNone(family)
        self.assertEqual(family["family_id"], "material-family:curated:p3ht")

    def test_dopant_resolution_keeps_registry_provenance(self):
        matches = resolve_dopants("FeCl3")
        self.assertTrue(any(item["entity_id"] == "dopant:fecl3" for item in matches))
        self.assertTrue(all(item["source_type"] for item in matches))


if __name__ == "__main__":
    unittest.main()
