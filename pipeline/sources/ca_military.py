"""Canadian Armed Forces bases/wings (points) + DND spending and personnel by province.

Canadian stand-in for mirta (points only) + dmdc/oldcc (state totals). DND publishes no open base geodata, so:
* bases: the ~31 installations named on DND's "CAF Footprint" page (+ 8 Wing Trenton, which the page omits), with
  coordinates taken from Wikidata (CC0) and checked in as pipeline/sources/data/ca_bases.csv (QIDs included).
  fetch() refreshes coordinates from the Wikidata SPARQL endpoint when reachable; the CSV is the fallback.
* provinces: the "Defence Economic Presence" figures on the same page, scraped from the HTML when canada.ca
  answers, otherwise read from the transcription in pipeline/sources/data/ca_dnd_footprint.csv.
"""

from __future__ import annotations

import csv
import html
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from ..core.fetch import _urlopen  # system CA bundle (TLS fix for canada.ca / wikidata under uv's Python)
from ..core.source import Source, SourceInfo
from ._ca_util import cite_vendored, record_file

DATA = Path(__file__).resolve().parent / "data"
BASES_CSV = DATA / "ca_bases.csv"
FOOTPRINT_CSV = DATA / "ca_dnd_footprint.csv"
PAGE = ("https://www.canada.ca/en/department-national-defence/corporate/reports-publications/proactive-disclosure/"
        "welcome-package-minister-national-defence/canadian-armed-forces/introduction-canadian-armed-forces/"
        "department-national-defence-canadian-armed-forces-footprint.html")
PAGE_DATE = "2025-10-20"
SPARQL = "https://query.wikidata.org/sparql?format=json&query="
UA = {"User-Agent": "canciv-pipeline/0.1 (https://github.com/karpathy/usaciv fork; stdlib urllib)"}
PROBE_TIMEOUT = 25

PRUID = {"newfoundland and labrador": "10", "prince edward island": "11", "nova scotia": "12", "new brunswick": "13",
         "quebec": "24", "ontario": "35", "manitoba": "46", "saskatchewan": "47", "alberta": "48",
         "british columbia": "59", "yukon": "60", "northwest territories": "61", "nunavut": "62"}
# "Yukon: $4 million, 21 personnel" / "British Columbia: 2,010 million, 11,338 personnel" (the $ is sometimes missing)
ROW = re.compile(r"(" + "|".join(sorted((n.title().replace(" And ", " and ") for n in PRUID), key=len, reverse=True))
                 + r"):\s*\$?\s*([\d,]+)\s*million,\s*([\d,]+)\s*personnel")


def _get(url: str, timeout: int = PROBE_TIMEOUT) -> bytes:
    with _urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def parse_footprint(text: str) -> dict[str, dict]:
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)))
    out = {}
    for name, money, people in ROW.findall(t):
        code = PRUID.get(name.strip().lower())
        if code and code not in out:
            out[code] = {"name": name.strip(), "spending_m": int(money.replace(",", "")),
                         "personnel": int(people.replace(",", ""))}
    return out


class CaMilitary(Source):
    info = SourceInfo(
        id="ca_military",
        title="Canadian Armed Forces bases and wings; Defence spending and personnel by province",
        publisher="Department of National Defence (CAF Footprint, Minister's welcome package); base coordinates "
        "from Wikidata",
        homepage=PAGE,
        license="Open Government Licence – Canada (DND page, Canada.ca terms); Wikidata coordinates CC0",
        description="About 32 main Regular Force bases, wings and northern forward operating locations (Navy, Army, "
        "Air Force) as listed by DND, each placed at its Wikidata coordinate (HMCS Cabot, which has none, is put at "
        "St. John's: an approximation). Per province and territory: National Defence spending (personnel, operations "
        "and maintenance, capital, grants and contributions; millions of dollars) and military personnel, as "
        "published on the DND footprint page dated 2025-10-20. DND does not state the fiscal year (probably "
        "2023-24). No base boundaries, areas or per-base headcounts are public; Reserve armouries and Ranger patrols "
        "(3,000+ communities) are not included.",
        used_for=["Military layer: bases on the map", "Military advisor: personnel and defence spending by province"],
    )

    def fetch(self, force=False):
        if self.offline:
            return
        # Wikidata coordinate refresh (optional; CSV already holds verified coordinates).
        qids = [r["qid"] for r in csv.DictReader(BASES_CSV.open(encoding="utf-8")) if r["qid"]]
        q = ("SELECT ?item ?coord WHERE { VALUES ?item { " + " ".join(f"wd:{q}" for q in dict.fromkeys(qids))
             + " } ?item wdt:P625 ?coord }")
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        for url, rel in ((SPARQL + urllib.parse.quote(q), "wikidata_coords.json"), (PAGE, "footprint.html")):
            p = self.raw_dir / rel
            if p.exists() and not force:
                continue
            try:
                p.write_bytes(_get(url))
                record_file(self, rel, url)
            except Exception as e:  # noqa: BLE001 – canada.ca often times out from scripts; fall back to CSVs
                print(f"      {rel}: {e} – using checked-in snapshot")

    def process(self):
        coords = {}
        wd = self.raw_dir / "wikidata_coords.json"
        if wd.exists():
            try:
                for b in json.loads(wd.read_text())["results"]["bindings"]:
                    m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", b["coord"]["value"])
                    qid = b["item"]["value"].rsplit("/", 1)[-1]
                    if m and qid not in coords:
                        coords[qid] = (round(float(m.group(1)), 5), round(float(m.group(2)), 5))
            except (ValueError, KeyError):
                coords = {}
        bases = []
        for r in csv.DictReader(BASES_CSV.open(encoding="utf-8")):
            lon, lat = float(r["lon"]), float(r["lat"])
            src = r["coord_source"]
            if r["qid"] in coords and src == "wikidata":
                lon, lat = coords[r["qid"]]
            bases.append({"name": r["name"], "dnd_name": r["dnd_name"] or None, "component": r["branch"],
                          "state": r["pruid"], "qid": r["qid"], "lat": lat, "lon": lon,
                          "approximate": src != "wikidata", "on_dnd_list": bool(r["dnd_name"]),
                          "note": r["note"] or None})
        page = self.raw_dir / "footprint.html"
        provinces = parse_footprint(page.read_text(encoding="utf-8", errors="replace")) if page.exists() else {}
        scraped = len(provinces) == 13
        snap = {r["pruid"]: r for r in csv.DictReader(FOOTPRINT_CSV.open(encoding="utf-8"))}
        if not scraped:
            provinces = {k: {"name": r["province"], "spending_m": int(r["spending_m_cad"]),
                             "personnel": int(r["personnel"])} for k, r in snap.items()}
        for k, v in provinces.items():
            ps = snap.get(k, {}).get("public_servants")
            v["dnd_public_servants"] = int(ps) if ps else None
        total = {"spending_m": sum(v["spending_m"] for v in provinces.values()),
                 "personnel": sum(v["personnel"] for v in provinces.values()),
                 "ncr_public_servants": 13156}
        files = [cite_vendored(self, BASES_CSV, ["https://www.wikidata.org/", PAGE], "2026-11-25"),
                 cite_vendored(self, FOOTPRINT_CSV, [PAGE], PAGE_DATE)]
        from ..core.fetch import read_manifest
        man = read_manifest(self.id)
        for used, rel, url in ((bool(coords), "wikidata_coords.json", SPARQL + "<base QIDs>"),
                               (scraped, "footprint.html", PAGE)):
            if used:
                files.append(rel if rel in man else record_file(self, rel, url))
        print(f"    {len(bases)} bases ({sum(b['approximate'] for b in bases)} approximate); provinces "
              f"{'scraped' if scraped else 'from snapshot'}: ${total['spending_m']:,}M, {total['personnel']:,} personnel")
        return {"vintage": f"DND CAF Footprint page ({PAGE_DATE}; fiscal year not stated, likely 2023-24)",
                "_files": files, "page_date": PAGE_DATE,
                "provinces_source": "scraped" if scraped else "snapshot", "bases": bases, "provinces": provinces,
                "total": total}
