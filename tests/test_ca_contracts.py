"""Data contracts for the Canadian build (web/data + data/interim). Skipped when the data has not been built.

Run after `python -m pipeline build`. These pin the headline invariants the app relies on.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web" / "data"
INTERIM = ROOT / "data" / "interim"
ABBR = {"10": "NL", "11": "PE", "12": "NS", "13": "NB", "24": "QC", "35": "ON", "46": "MB", "47": "SK", "48": "AB",
        "59": "BC", "60": "YT", "61": "NT", "62": "NU"}
PRUIDS = set(ABBR)


def _load(p: Path):
    if not p.exists():
        raise unittest.SkipTest(f"{p.relative_to(ROOT)} not built")
    return json.loads(p.read_text())


def _interim(name):
    return _load(INTERIM / f"{name}.json")["data"]


class GeographyContract(unittest.TestCase):
    def test_13_provinces(self):
        states = _load(WEB / "states.json")
        self.assertEqual({s["fips"] for s in states}, PRUIDS)

    def test_293_census_divisions(self):
        c = _load(WEB / "counties.json")
        self.assertEqual(len(c["rows"]), 293)
        gi, si = c["columns"].index("geoid"), c["columns"].index("state")
        for r in c["rows"]:
            self.assertRegex(r[gi], r"^\d{4}$")
            self.assertEqual(ABBR[r[gi][:2]], r[si])

    def test_152_cities(self):
        cities = _load(WEB / "cities.json")
        self.assertEqual(len(cities), 152)
        self.assertEqual(len({c["id"] for c in cities}), 152)
        for c in cities:
            self.assertTrue(set(c["states"]) <= set(ABBR.values()), c["name"])


class PopulationContract(unittest.TestCase):
    def test_province_sum_equals_canada_2025(self):
        pop = _interim("ca_popest")
        canada = pop["checks"]["canada_2025"]
        states = _load(WEB / "states.json")
        self.assertEqual(sum(s["population"] for s in states), canada)
        nation = _load(WEB / "nation.json")
        self.assertEqual(nation.get("year"), 2025)

    def test_cd_sum_equals_canada_2021(self):
        pop = _interim("ca_popest")
        self.assertEqual(pop["checks"]["cd_sum_2021"], pop["checks"]["canada_2021"])


class GdpContract(unittest.TestCase):
    def test_province_gdp_matches_control_totals(self):
        gdp = _interim("ca_gdp_prov")
        states = {s["fips"]: s for s in _load(WEB / "states.json")}
        for pr in PRUIDS:
            control = gdp["nominal_est"][pr]["T001"]
            self.assertAlmostEqual(states[pr]["gdp"] / control, 1.0, delta=0.01, msg=pr)

    def test_national_gdp_in_plausible_range(self):
        total = sum(s["gdp"] for s in _load(WEB / "states.json"))
        self.assertTrue(2.5e12 < total < 3.5e12, total)  # CAD, basic prices, 2024 (estimate)

    def test_cities_gdp_not_above_province(self):
        states = {s["abbr"]: s["gdp"] for s in _load(WEB / "states.json")}
        by_pr = {}
        for c in _load(WEB / "cities.json"):
            if c.get("gdp") and len(c["states"]) == 1:
                by_pr[c["states"][0]] = by_pr.get(c["states"][0], 0) + c["gdp"]
        for pr, v in by_pr.items():
            self.assertLessEqual(v, states[pr] * 1.001, pr)


class SourcesContract(unittest.TestCase):
    def test_every_source_cites_files(self):
        srcs = _load(WEB / "sources.json")
        missing = [s["id"] for s in srcs if not s["files"]]
        self.assertEqual(missing, [])
        self.assertFalse([s["id"] for s in srcs if not s["id"].startswith(("ca_", "etopo", "natural_earth"))])


class CheckContract(unittest.TestCase):
    def test_check_has_no_failures(self):
        _load(WEB / "states.json")
        from pipeline import check
        rep = check.run(quiet=True)
        self.assertFalse(rep.failed)


if __name__ == "__main__":
    unittest.main()
