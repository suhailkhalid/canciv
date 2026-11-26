"""Municipality tier: builder helpers and the web/data/municipalities.json + states.json contract."""

import json
import unittest
from pathlib import Path

from pipeline.build import municipalities as mb

WEB = Path(__file__).resolve().parents[1] / "web" / "data"


class HelperTest(unittest.TestCase):
    def test_yearly_keeps_nulls(self):
        months = ["2020-11", "2020-12", "2021-01", "2021-02"]
        self.assertEqual(mb.yearly(months, [5, None, None, None]), {"2020": 5, "2021": None})
        self.assertIsNone(mb.yearly(months, [None] * 4))
        self.assertIsNone(mb.yearly(months, None))

    def test_commute_transposed(self):
        geo = {"commuting": {"Total - Commuting duration": {"Walked": 10, "Bicycle": 2},
                             "Less than 15 minutes": {"Walked": 7}}}
        out = mb.commute_by_mode(geo)
        self.assertEqual(out["Walked"], {"Total - Commuting duration": 10, "Less than 15 minutes": 7})

    def test_profile_missing_tables_are_null(self):
        p = mb.profile({}, None)
        for k in ("age", "education", "commute", "housing", "immigrants", "visible_minority", "language_home",
                  "religion", "top_birth_countries"):
            self.assertIsNone(p[k], k)
        self.assertIsNone(p["income"]["median_household"])

    def test_top_by_province_orders_by_population(self):
        ms = [{"id": "3500003", "state": "ON", "population": 5}, {"id": "3500001", "state": "ON", "population": 9},
              {"id": "3500002", "state": "ON", "population": 9}]
        self.assertEqual(mb.top_by_province(ms, 2), {"ON": ["3500001", "3500002"]})


@unittest.skipUnless((WEB / "municipalities.json").exists(), "municipalities.json not built")
class ContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((WEB / "municipalities.json").read_text())
        cls.by = {m["id"]: m for m in cls.doc["municipalities"]}
        cls.states = {s["abbr"]: s for s in json.loads((WEB / "states.json").read_text())}

    def test_count_and_key_municipalities(self):
        self.assertEqual(len(self.by), 183)
        for csd, name in {"3524001": "Oakville", "3521005": "Mississauga", "3521010": "Brampton",
                          "5915004": "Surrey", "2465005": "Laval", "6204003": "Iqaluit"}.items():
            self.assertEqual(self.by[csd]["name"], name)

    def test_oakville_profile(self):
        o = self.by["3524001"]
        self.assertEqual(o["population"], 213759)
        self.assertEqual(o["cma"], "535")
        self.assertFalse(o["core"])
        self.assertEqual(o["median_income"], 128000)
        self.assertAlmostEqual(o["profile"]["immigrants"]["immigrant_share"], 0.4119, places=3)
        self.assertEqual(o["immigration"]["pr_yearly"]["2022"], 2115)
        self.assertIn("ESTIMATE", o["gdp_note"])

    def test_toronto_is_the_core_not_a_duplicate(self):
        self.assertTrue(self.by["3520005"]["core"])
        self.assertEqual(sum(1 for m in self.by.values() if m["cma"] == "535" and m["core"]), 1)

    def test_province_top10(self):
        on = [t["name"] for t in self.states["ON"]["top_municipalities"]]
        self.assertEqual(on, ["Toronto", "Ottawa", "Mississauga", "Brampton", "Hamilton", "London", "Markham",
                              "Vaughan", "Kitchener", "Windsor"])
        self.assertEqual(self.states["NU"]["top_municipalities"][0]["name"], "Iqaluit")
        for abbr, s in self.states.items():
            self.assertEqual(len(s["top_municipalities"]), 10, abbr)
            self.assertEqual([t["id"] for t in s["top_municipalities"]], self.doc["top_by_province"][abbr], abbr)

    def test_same_name_pairs_null_with_combined(self):
        for csd in ("5915046", "5915051"):
            imm = self.by[csd]["immigration"]
            self.assertIsNone(imm["pr_yearly"])
            self.assertEqual(sorted(imm["combined"]["members"]), ["5915046", "5915051"])
        self.assertNotEqual(self.by["5915046"]["name"], self.by["5915051"]["name"])

    def test_check_passes(self):
        levels = [lv for lv, _ in mb.check(WEB)]
        self.assertNotIn("FAIL", levels)
        self.assertIn("PASS", levels)

    def test_check_missing_file_is_note(self):
        self.assertEqual(mb.check(Path("/nonexistent"))[0][0], "NOTE")


if __name__ == "__main__":
    unittest.main()
