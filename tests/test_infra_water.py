"""Rail/road links never run into water unless flagged as a bridge (pipeline/build/infrastructure.py)."""

import json
import unittest
from collections import Counter
from pathlib import Path

from pipeline.build import infrastructure as I
from pipeline.core.hexgrid import HexGrid

WEB = Path(__file__).resolve().parents[1] / "web" / "data"


class FixWaterTest(unittest.TestCase):
    def setUp(self):
        self.g = HexGrid(10.0, 12, 12)
        self.row = [self.g.index(c, 5) for c in range(12)]

    def land_except(self, wet):
        return lambda c: c not in wet

    def test_stub_ending_in_water_is_trimmed(self):
        path = self.row[2:7]
        st = Counter()
        out = I.fix_water(self.g, path, self.land_except({self.row[5], self.row[6]}), st)
        self.assertEqual([p for p, _ in out], [self.row[2:5]])
        self.assertEqual(st["trimmed"], 1)

    def test_coastal_clip_rerouted_over_land(self):
        path = self.row[2:7]
        out = I.fix_water(self.g, path, self.land_except({self.row[4]}))
        (cells, br), = out
        self.assertNotIn(self.row[4], cells)
        self.assertFalse(br)
        for a, b in zip(cells, cells[1:]):
            self.assertIn(b, self.g.neighbours(a))

    def test_short_crossing_is_bridge_long_is_split(self):
        wet = {self.row[4]} | set(self.g.neighbours(self.row[4]))  # no land detour around it
        out = I.fix_water(self.g, self.row[1:8], self.land_except(wet - {self.row[3], self.row[5]}))
        (cells, br), = out
        self.assertIn(self.row[4], cells)
        self.assertEqual(len(br), 2)
        wet = {c for r in range(12) for c in (self.g.index(4, r), self.g.index(5, r), self.g.index(6, r))}
        out = I.fix_water(self.g, self.row[1:9], self.land_except(wet))
        self.assertEqual(len(out), 2)
        self.assertTrue(all(not br for _, br in out))


class OutputTest(unittest.TestCase):
    def test_no_non_bridge_link_touches_water(self):
        doc = json.loads((WEB / "infrastructure.json").read_text())
        water = json.loads((WEB / "world.json").read_text())["water"]
        for key in ("roads", "rail"):
            br = {tuple(l) for l in doc["bridges"][key]}
            wet = [l[:2] for l in doc[key] if (water[l[0]] or water[l[1]]) and tuple(l[:2]) not in br]
            self.assertEqual(wet, [], key)
        self.assertTrue(all(lv != "FAIL" for lv, _ in I.check(WEB)))


if __name__ == "__main__":
    unittest.main()
