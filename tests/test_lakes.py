"""lakes.json contract: shape, lake hexes, and values copied (not invented) from the water interims."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "data"
INTERIM = ROOT / "data" / "interim"


@unittest.skipUnless((WEB / "lakes.json").exists(), "lakes.json not built")
class LakesContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads((WEB / "lakes.json").read_text())
        cls.world = json.loads((WEB / "world.json").read_text())

    def test_check_passes(self):
        from pipeline.build import lakes
        self.assertFalse([m for lv, m in lakes.check(WEB) if lv == "FAIL"])

    def test_lake_cells_are_water_and_disjoint(self):
        seen = set()
        for l in self.d["levels"]["lakes"]:
            self.assertTrue(l["cells"], l["key"])
            for c in l["cells"]:
                self.assertGreater(self.world["water"][c], 0, (l["key"], c))
                self.assertNotIn(c, seen)
                seen.add(c)

    def test_published_values(self):
        L = {l["key"]: l for l in self.d["levels"]["lakes"]}
        y0 = int(L["ontario"]["start"][:4])
        at = lambda k, ym: L[k]["monthly"][(int(ym[:4]) - y0) * 12 + int(ym[5:]) - 1]
        self.assertEqual(at("ontario", "2019-06"), 75.91)        # all-time record (IJC/CHS)
        self.assertEqual(at("miHuron", "2013-01"), 175.57)       # record low (USACE)
        self.assertEqual(at("erie", "2019-06"), 175.14)
        self.assertEqual(L["superior"]["derived"]["record_high"], {"month": "1985-10", "level": 183.91})
        for l in L.values():
            self.assertIs(l["latest"]["provisional"], True)
        ice = self.d["ice"]
        i24 = ice["years"].index(2024)
        self.assertEqual(ice["lakes"]["bas"]["pct"][i24], 16.0)  # GLERL record-low 2024
        self.assertEqual(ice["lakes"]["eri"]["pct"][i24], 35.7)
        hab = {y["year"]: y["severity"] for y in self.d["hab"]["years"]}
        self.assertEqual((hab[2011], hab[2025]), (10, 2.4))
        self.assertEqual(self.d["aoc"]["totals"], {"aocs": 17, "buis": 121, "restored": 76,
                                                    "by_status": {"listed": 12, "in_recovery": 2, "restored": 3}})
        sw = {y["year"]: y for y in self.d["seaway"]["years"]}
        self.assertEqual((sw[2024]["mlo"], sw[2024]["welland"]), (29.8, 26.6))
        rv = {s["id"]: s for s in self.d["rivers"]["stations"]}
        self.assertTrue(rv["05UF007"]["regulated"] and rv["06FD001"]["regulated"])
        self.assertEqual(rv["03DF001"]["last"], "1978-09")
        self.assertEqual(rv["04HA001"]["annual"]["2015"], 983.1)

    def test_matches_interim(self):
        if not (INTERIM / "ca_water_levels.json").exists():
            raise unittest.SkipTest("needs data/interim (run `python -m pipeline fetch`)")
        src = json.loads((INTERIM / "ca_water_levels.json").read_text())["data"]["lakes"]
        for l in self.d["levels"]["lakes"]:
            months = src[l["key"]]["months"]
            self.assertEqual(sum(v is not None for v in l["monthly"]), sum(v is not None for v in months.values()))


if __name__ == "__main__":
    unittest.main()
