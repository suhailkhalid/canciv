"""Civics codex (web/data/codex.json): schema, length, cross-refs, coverage of UI terms and verified links."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODEX = json.loads((ROOT / "web/data/codex.json").read_text())
ENTRIES = CODEX["entries"]
BY_ID = {e["id"]: e for e in ENTRIES}
PARAMS = json.loads((ROOT / "web/data/sim/params.json").read_text())
GLOSSARY = json.loads((ROOT / "web/data/sim/glossary.json").read_text())
KEYS = {"id", "title", "category", "summary", "body", "related", "links", "level", "unlock_hint"}
TERMS = {t.lower() for e in ENTRIES for t in e.get("terms", [])}


def words(e):
    return len((e["summary"] + " " + e["body"]).split())


class CodexSchema(unittest.TestCase):
    def test_count_and_unique(self):
        self.assertGreaterEqual(len(ENTRIES), 80)
        self.assertLessEqual(len(ENTRIES), 120)
        self.assertEqual(len(BY_ID), len(ENTRIES), "duplicate ids")

    def test_fields(self):
        cats = {c["id"] for c in CODEX["categories"]}
        for e in ENTRIES:
            with self.subTest(e["id"]):
                self.assertLessEqual(KEYS, e.keys())
                self.assertRegex(e["id"], r"^[a-z0-9-]+$")
                self.assertIn(e["category"], cats)
                self.assertIn(e["level"], (1, 2, 3, 4))
                self.assertTrue(e["summary"] and e["body"] and e["unlock_hint"])
                self.assertLessEqual(words(e), 120)
                self.assertTrue(e["links"], "needs a Learn more link")
                for l in e["links"]:
                    self.assertTrue(l["label"])
                    self.assertTrue(l["url"].startswith("https://"), l["url"])

    def test_related_resolve(self):
        for e in ENTRIES:
            for r in e["related"]:
                self.assertIn(r, BY_ID, f"{e['id']} -> {r}")
                self.assertNotEqual(r, e["id"])

    def test_progressive_levels(self):
        levels = {e["level"] for e in ENTRIES}
        self.assertTrue({1, 2, 3} <= levels)
        self.assertGreaterEqual(sum(e["level"] == 1 for e in ENTRIES), 10)

    def test_canadian_spelling_and_tone(self):
        us = re.compile(r"\b(labor|center|favor|neighbor|defense|program(?:me)?s? fee|color)\b", re.I)
        loaded = re.compile(r"\b(disastrous|reckless|radical|corrupt|failed government|woke)\b", re.I)
        for e in ENTRIES:
            text = e["title"] + " " + e["summary"] + " " + e["body"]
            self.assertIsNone(us.search(text), f"{e['id']}: US spelling")
            self.assertIsNone(loaded.search(text), f"{e['id']}: loaded language")


class CodexCoverage(unittest.TestCase):
    def test_every_mechanic_has_entry(self):
        mech = {e.get("mechanic") for e in ENTRIES}
        for m in GLOSSARY["mechanics"]:
            self.assertIn(m["id"], mech)
            self.assertIn("mech-" + m["id"], BY_ID)

    def test_every_lever_and_indicator_label(self):
        items = [*PARAMS["levers"]["pm"], *PARAMS["levers"]["mayor"], *PARAMS["indicators"]["pm"], *PARAMS["indicators"]["mayor"]]
        for it in items:
            with self.subTest(it["id"]):
                self.assertTrue(it["id"].lower() in TERMS or it["label"].lower() in TERMS, f"{it['id']} {it['label']!r}")
            if it.get("mechanic"):
                self.assertIn("mech-" + it["mechanic"], BY_ID)

    def test_status_chips_and_ui_words(self):
        for t in ["sourced", "assumed", "baseline", "illustrative", "simulated", "δ", "p10", "p90", "monte carlo", "why?",
                  "cma", "csd", "cd", "preset"]:
            self.assertIn(t, TERMS, t)

    def test_brief_topics(self):
        need = ["bill-to-law", "senate", "royal-assent", "coming-into-force", "regulation", "order-in-council",
                "provincial-lawmaking", "provincial-naming", "bylaw", "official-plan", "zoning", "mtsa-toa",
                "development-charges", "strong-mayor", "notwithstanding", "budget", "municipal-budget", "estimates",
                "levels-plan", "transfers", "pbo", "who-housing", "who-immigration", "qc-accord", "who-health",
                "who-trade", "who-justice", "who-transit", "who-education", "observed", "forecast-official",
                "model-estimate", "assumption", "illustrative", "census-vs-estimates", "geo-levels",
                "nominal-vs-real", "per-capita", "uncertainty"]
        for n in need:
            self.assertIn(n, BY_ID)

    def test_links_verified(self):
        doc = (ROOT / "docs/research/codex_sources.md").read_text()
        verified = set(re.findall(r"^\| 200 \|[^|]*\|[^|]*\| (\S+) \|$", doc, re.M))
        for e in ENTRIES:
            for l in e["links"]:
                self.assertIn(l["url"], verified, f"{e['id']}: unverified {l['url']}")


if __name__ == "__main__":
    unittest.main()
