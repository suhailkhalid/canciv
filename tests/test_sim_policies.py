"""P1 policy objects: builder schema + sourced base rates + no research debris in user copy."""

import json
import unittest
from pathlib import Path

from pipeline.build import sim_policies as SP

WEB = Path(__file__).resolve().parents[1] / "web" / "data" / "sim"


class TestSimPolicies(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((WEB / "policies.json").read_text())

    def test_schema_valid(self):
        self.assertEqual(SP.validate(self.d), [])

    def test_built_file_matches_builder(self):
        self.assertEqual(self.d["policies"], json.loads(json.dumps(SP.policies())))
        self.assertEqual(self.d["base_rates"], json.loads(json.dumps(SP.base_rates())))

    def test_validate_catches_errors(self):
        bad = json.loads(json.dumps(self.d))
        bad["policies"][0]["stage"] = "tabled"
        bad["policies"][1]["lag_curve"] = {"0": 0.5}
        self.assertEqual(len(SP.validate(bad)), 2)

    def test_base_rates_sourced_and_monotone(self):
        for gov in ("majority", "minority"):
            m = self.d["base_rates"]["federal_gov_bill"][gov]["milestones"]
            ps = [m[k]["p"] for k in ("first_reading", "second_reading", "third_reading")]
            self.assertEqual(ps, sorted(ps), gov)  # odds rise as a bill advances
            for r in m.values():
                self.assertLessEqual(r["range"][0], r["p"])
                self.assertGreaterEqual(r["range"][1], r["p"])
        self.assertLess(self.d["base_rates"]["federal_gov_bill"]["minority"]["by_stage"]["introduced"]["p"],
                        self.d["base_rates"]["federal_gov_bill"]["majority"]["by_stage"]["introduced"]["p"])

    def test_no_verify_debris(self):
        for n in ("policies", "params"):
            txt = (WEB / f"{n}.json").read_text().lower()
            self.assertNotIn("[verify", txt, n)
            self.assertNotIn("[unverified", txt, n)

    def test_scorecard_has_promise_and_actual(self):
        ids = {s["id"] for s in self.d["scorecard"]}
        self.assertTrue({"levels", "ontario", "haf", "bch", "deficit"} <= ids)
        lv = next(s for s in self.d["scorecard"] if s["id"] == "levels")
        self.assertEqual(lv["actual"]["2024"], 483640)


if __name__ == "__main__":
    unittest.main()
