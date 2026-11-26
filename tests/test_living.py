"""living.json / cihi.json: the CMHC 2011→2021 crosswalk, the CIHI opt-in flag, and `package` never shipping CIHI data."""

import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from pipeline import package
from pipeline.build import housing_xwalk as hx
from pipeline.core import flags

WEB = Path(__file__).resolve().parents[1] / "web" / "data"
CIHI_MARKERS = ("physicians_per100k", "nurses_direct_care_per10k", "wait_pct_benchmark", "health_spending_per_capita")


class CrosswalkTest(unittest.TestCase):
    def test_explicit_matching(self):
        hm = {"rents": {"cmas": {"535": {"name": "Toronto, Ontario"}},
                        "cas": {"522": {"name": "Belleville, Ontario"}, "557": {"name": "Leamington, Ontario"}},
                        "csds": {"3524001": {"name": "Oakville, Ontario"},
                                 "1208001": {"name": "West Hants, Nova Scotia"},
                                 "3501011": {"name": "St. Andrews, Ontario", "dguid_note": "bare code"},
                                 "4806001": {"name": "Foothills No. 13, Alberta"}}}}
        cma21 = {"535": {"name": "Toronto"}, "522": {"name": "Belleville - Quinte West"}}
        csd21 = {"3524001": "Oakville", "1208003": "West Hants", "3501011": "South Stormont",
                 "4806001": "Foothills County"}
        xw = hx.crosswalk(hm, cma21, csd21)
        self.assertEqual(xw["cma"], {"535": "535", "522": "522"})
        self.assertEqual(xw["csd"], {"3524001": "3524001", "1208001": "1208003", "4806001": "4806001"})
        unmatched = {(u["tier"], u["code"]) for u in xw["unmatched"]}
        self.assertEqual(unmatched, {("cma/ca", "557"), ("csd", "3501011")})
        self.assertIn("1208001", xw["notes"])

    def test_cma_record_uses_crosswalk(self):
        hm = {"vacancy": {"cmas": {"535": {"name": "Toronto", "series": {"2025": 2.9}}}}}
        xw = {"cma": {"535": "535"}}
        self.assertEqual(hx.cma_record(hm, "vacancy", "535", xw)["series"]["2025"], 2.9)
        self.assertIsNone(hx.cma_record(hm, "vacancy", "999", xw))


class FlagTest(unittest.TestCase):
    def test_off_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(flags.cihi_enabled())
        with mock.patch.dict(os.environ, {flags.CIHI_ENV: "1"}):
            self.assertTrue(flags.cihi_enabled())
        with mock.patch.dict(os.environ, {flags.CIHI_ENV: "0"}):
            self.assertFalse(flags.cihi_enabled())


class PackageNoCihiTest(unittest.TestCase):
    """Even from a CIHI-flagged build, the package contains no CIHI data."""

    def test_package_contains_no_cihi_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            web = root / "web"
            (web / "data").mkdir(parents=True)
            (web / "index.html").write_text("<html></html>")
            (web / "data" / "world.json").write_text("{}")
            (web / "data" / "cities.json").write_text("[]")
            (web / "data" / "living.json").write_text(json.dumps({"version": 1, "cihi": True, "cities": {}}))
            (web / "data" / "cihi.json").write_text(json.dumps({
                "attribution": "Source: Canadian Institute for Health Information (CIHI).",
                "provinces": {"35": {m: {"total": {"2024": 1.0}} for m in CIHI_MARKERS}}}))
            (web / "data" / "sources.json").write_text(json.dumps([{"id": "ca_cihi", "title": "CIHI"},
                                                                   {"id": "ca_popest", "title": "Pop"}]))
            (root / "README.md").write_text("readme")
            with mock.patch.multiple(package, ROOT=root, WEB=web, DIST=root / "dist", SITE=root / "dist" / "canciv"):
                package.cmd_package()
            outer = zipfile.ZipFile(root / "canciv.zip")
            names = outer.namelist()
            self.assertFalse([n for n in names if n.endswith("cihi.json")], names)
            blobs = {n: outer.read(n) for n in names}
            inner = zipfile.ZipFile(root / "dist" / "canciv" / package.SOURCE_ZIP)
            self.assertFalse([n for n in inner.namelist() if n.endswith("cihi.json")])
            blobs.update({f"src:{n}": inner.read(n) for n in inner.namelist()})
            for n, b in blobs.items():
                for m in CIHI_MARKERS:
                    self.assertNotIn(m.encode(), b, f"{m} in {n}")
            living = json.loads(blobs["canciv/data/living.json"])
            self.assertIs(living["cihi"], False)
            self.assertEqual([s["id"] for s in json.loads(blobs["canciv/data/sources.json"])], ["ca_popest"])
            self.assertIs(json.loads(blobs["src:canciv/web/data/living.json"])["cihi"], False)


@unittest.skipUnless((WEB / "living.json").exists(), "living.json not built")
class LivingContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads((WEB / "living.json").read_text())

    def test_cihi_flag_matches_file(self):
        self.assertEqual(self.d["cihi"], (WEB / "cihi.json").exists())
        src = {s["id"] for s in json.loads((WEB / "sources.json").read_text())}
        if not self.d["cihi"]:
            self.assertNotIn("ca_cihi", src)
            raw = (WEB / "living.json").read_text()
            for m in CIHI_MARKERS:
                self.assertNotIn(m, raw)

    def test_values_copied_not_invented(self):
        oak = self.d["munis"]["3524001"]
        self.assertEqual(oak["low_income"]["2020"]["pct"], 8.6)  # 98-10-0103, spot-checked against WDS
        tor = self.d["cities"]["535"]
        self.assertEqual(tor["rent"]["series_2br"]["2025"], 2045)
        self.assertEqual(tor["crime"]["csi"]["2025"], 54.99)
        self.assertTrue(tor["health_region"]["approx"])
        for u, r in self.d["regions"].items():
            if r.get("finance"):
                self.assertEqual(r["finance"]["status"].get("2025"), "p")

    def test_crosswalk_unmatched_listed(self):
        self.assertTrue(all({"tier", "code", "name", "why"} <= set(u) for u in self.d["crosswalk"]["unmatched"]))

    def test_lenses_replace_core_need_proxy(self):
        ids = {l["id"] for l in json.loads((WEB / "lenses.json").read_text())["lenses"]}
        self.assertNotIn("poverty", ids)
        self.assertTrue({"low_income", "life_expectancy", "premature_mortality", "farm_area", "farm_type", "crime",
                         "rent_2br", "vacancy", "starts"} <= ids)


if __name__ == "__main__":
    unittest.main()
