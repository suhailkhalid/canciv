"""Play mode (simulator) tests: params provenance, atlas isolation, and the Node engine suite (tests/sim/*.test.mjs)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
SIM = WEB / "data" / "sim"


@unittest.skipUnless((SIM / "params.json").exists(), "web/data/sim not built")
class SimParams(unittest.TestCase):
    def test_every_coefficient_cited_and_flagged(self):
        reg = json.loads((SIM / "params.json").read_text())
        for p in reg["params"] + reg["mayor_params"]:
            self.assertIn(p["status"], ("SOURCED", "ASSUMED"), p["id"])
            self.assertTrue(p["url"], p["id"])
            lo, hi = p["range"]
            self.assertTrue(lo <= p["value"] <= hi, p["id"])
        self.assertEqual(len(reg["levers"]["pm"]), 8)
        self.assertEqual(len([p for p in reg["presets"]]), 8)  # + P2 world presets boc_hike100, oil10

    def test_glossary_attribution(self):
        g = json.loads((SIM / "glossary.json").read_text())
        self.assertEqual(g["license"], "CC-BY-4.0")
        self.assertEqual(g["dataset_sha256"], "f9ac0d88ac86202e2f48efd28caea7807f09bbde00cfb9ae99b2bea5ab38106e")
        self.assertIn("SimGrammar contributors", g["attribution"])

    def test_no_cihi_in_sim(self):
        for f in SIM.glob("*.json"):
            self.assertNotIn("cihi", f.read_text().lower(), f.name)


class AtlasIsolation(unittest.TestCase):
    """§0: the atlas stays the default and loads no sim code or data until Play is entered."""

    def test_atlas_does_not_import_sim(self):
        for f in [WEB / "index.html", WEB / "js" / "main.js", *(WEB / "js").glob("*.js"), *(WEB / "js" / "ui").glob("*.js"),
                  *(WEB / "js" / "app").glob("*.js"), *(WEB / "js" / "render").glob("*.js")]:
            self.assertNotRegex(f.read_text(), r"sim/(engine|ui)\.js|data/sim/", f.name)

    def test_play_stub_lazy_loads(self):
        src = (WEB / "js" / "ext" / "play" / "index.js").read_text()
        self.assertNotRegex(src, r"^\s*import\s", "the stub must not statically import the sim")
        self.assertIn('import("../../sim/ui.js")', src)

    def test_sim_never_writes_atlas_state(self):
        src = (WEB / "js" / "sim" / "ui.js").read_text() + (WEB / "js" / "sim" / "engine.js").read_text()
        self.assertIsNone(re.search(r"app\.data(\.\w+)?\s*=[^=]", src))
        self.assertIsNone(re.search(r"hash\.register\(", (WEB / "js" / "sim" / "ui.js").read_text()))


@unittest.skipUnless(shutil.which("node") and (SIM / "params.json").exists(), "node or sim data missing")
class SimEngine(unittest.TestCase):
    def test_node_suite(self):
        r = subprocess.run(["node", "--test", "tests/sim/"], cwd=ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
