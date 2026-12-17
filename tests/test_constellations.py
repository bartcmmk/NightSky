from __future__ import annotations

import json
import unittest
from pathlib import Path

from nightsky_tool.catalog import SkyCatalog


DATA = Path(__file__).resolve().parents[1] / "nightsky_tool" / "data" / "constellations.json"


class ConstellationDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.constellations = json.loads(DATA.read_text(encoding="utf-8"))["constellations"]
        cls.catalog = SkyCatalog.bundled_real()

    def test_all_88_iau_constellations_present(self) -> None:
        self.assertEqual(len(self.constellations), 88)
        abbreviations = {item["abbreviation"] for item in self.constellations}
        for expected in ["Ori", "UMa", "Cas", "Cru", "Sco", "Cyg"]:
            self.assertIn(expected, abbreviations)

    def test_every_line_star_is_in_the_catalog(self) -> None:
        for constellation in self.constellations:
            for line in constellation["lines"]:
                self.assertGreaterEqual(len(line), 2)
                for star_id in line:
                    self.assertIsNotNone(self.catalog.get(star_id), f"{constellation['name']}: {star_id}")

    def test_orion_contains_its_famous_stars(self) -> None:
        orion = next(item for item in self.constellations if item["abbreviation"] == "Ori")
        names = {self.catalog.get(star_id).name for star_id in orion["stars"]}
        for star in ["Betelgeuse", "Rigel", "Bellatrix", "Alnitak", "Alnilam", "Mintaka"]:
            self.assertIn(star, names)


if __name__ == "__main__":
    unittest.main()
