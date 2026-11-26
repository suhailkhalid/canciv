"""Canadian Geographical Names (NRCan CGNDB) populated places + Census 2021 CSD populations.

Canada's analogue of the Census Gazetteer. Two files:

* CGNDB national CSV (one point per official name). Only "Populated Place" features are kept
  (cities, towns, villages, hamlets, reserves, unincorporated places...).
* StatCan 98-10-0002: population & dwelling counts for every census subdivision (municipality),
  2021 and 2016, land area. CSD codes give province (first 2 digits) and CD (first 4).

CGNDB has no CSD code, so places are linked to CSDs by (province, normalised name) only for
municipal feature types; the link is a convenience and may be ambiguous (flagged).
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile

from ..core.source import Source, SourceInfo
from . import _statcan as sc

CGN_URL = "https://ftp.cartes.canada.ca/pub/nrcan_rncan/vector/geobase_cgn_toponyme/prov_csv_eng/cgn_canada_csv_eng.zip"
CGN_FILE = "cgn_canada_csv_eng.zip"
CSD_PID = "98100002"

PROVINCES = {
    "Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12",
    "New Brunswick": "13", "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47",
    "Alberta": "48", "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62",
}
PR_ABBR = {"10": "NL", "11": "PE", "12": "NS", "13": "NB", "24": "QC", "35": "ON", "46": "MB", "47": "SK",
           "48": "AB", "59": "BC", "60": "YT", "61": "NT", "62": "NU"}
# Concise codes that are municipalities (link candidates to CSDs)
MUNI_CODES = {"CITY", "TOWN", "VILG", "MUN1", "MUN2", "HAM", "IR"}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\b(the|city of|town of|village of)\b", "", s).strip()


class CaGazetteer(Source):
    info = SourceInfo(
        id="ca_gazetteer",
        title="Canadian Geographical Names (populated places) and census subdivision populations 2021",
        publisher="Natural Resources Canada (CGNDB); Statistics Canada (table 98-10-0002)",
        homepage="https://natural-resources.canada.ca/earth-sciences/geography/geographical-names-board-canada",
        license="Open Government Licence – Canada (CGNDB); Statistics Canada Open Licence (98-10-0002)",
        description="Official names and coordinates of Canada's cities, towns, villages and other populated "
        "places, with the Census 2021 population, 2016 population and land area of every municipality "
        "(census subdivision). Census counts are enumerated, not estimates; the name-based link between a "
        "gazetteer point and a municipality is approximate.",
        used_for=["City locations", "Municipal population (2021 Census)"],
    )

    def fetch(self, force=False):
        p = self.download(CGN_URL, CGN_FILE, force=force, expect_binary=True)
        if not zipfile.is_zipfile(p):
            self.discard(CGN_FILE)
            raise RuntimeError("CGNDB: not a zip")
        sc.fetch_table(self, CSD_PID, force=force)

    def _cgn(self):
        with zipfile.ZipFile(self.raw_dir / CGN_FILE) as z:
            member = next(n for n in z.namelist() if n.endswith(".csv"))
            with z.open(member) as f:
                yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))

    def process(self):
        # --- CSDs (98-10-0002) ---
        csd: dict[str, dict] = {}
        provinces: dict[str, dict] = {}
        canada = None
        for header, r in sc.rows(self, CSD_PID):
            cols = sc.wide_columns(header)
            lvl, uid = sc.geo(r[2])
            rec = {
                "name": r[1],
                "pop2021": sc.num(r[cols["Population, 2021"]]),
                "pop2016": sc.num(r[cols["Population, 2016"]]),
                "dwellings2021": sc.num(r[cols["Total private dwellings, 2021"]]),
                "land_km2": sc.num(r[cols["Land area in square kilometres, 2021"]]),
            }
            if lvl == "canada":
                canada = rec
            elif lvl == "pr":
                provinces[uid] = rec
            elif lvl == "csd":
                rec["pruid"] = uid[:2]
                rec["cduid"] = uid[:4]
                csd[uid] = rec
        # --- CGN populated places ---
        by_key: dict[tuple, list[str]] = {}
        for uid, rec in csd.items():
            by_key.setdefault((rec["pruid"], norm(re.sub(r"\s*\(.*\)$", "", rec["name"]))), []).append(uid)
        places = []
        for r in self._cgn():
            if r["Generic Category"] != "Populated Place":
                continue
            pr = PROVINCES.get(r["Province - Territory"])
            try:
                lat, lon = round(float(r["Latitude"]), 5), round(float(r["Longitude"]), 5)
            except ValueError:
                continue
            p = {
                "id": r["CGNDB ID"],
                "name": r["Geographical Name"],
                "type": r["Generic Term"],
                "code": r["Concise Code"],
                "pruid": pr,
                "lat": lat,
                "lon": lon,
                "scale": sc.num(r["Relevance at Scale"]),
            }
            if r["Concise Code"] in MUNI_CODES and pr:
                cands = by_key.get((pr, norm(r["Geographical Name"])), [])
                if cands:
                    best = max(cands, key=lambda u: csd[u]["pop2021"] or 0)
                    p["csduid"] = best
                    p["pop2021"] = csd[best]["pop2021"]
                    if len(cands) > 1:
                        p["csd_ambiguous"] = True
            places.append(p)
        tot = sum(r["pop2021"] or 0 for r in csd.values())
        if not canada or canada["pop2021"] != 36991981 or abs(tot - 36991981) > 1000 or len(csd) < 5000:
            raise RuntimeError(f"98-10-0002 unexpected: canada={canada and canada['pop2021']} csd_sum={tot} n={len(csd)}")
        return {
            "vintage": "CGNDB (current) + Census 2021 (98-10-0002)",
            "canada": canada,
            "provinces": provinces,  # PRUID -> {name, pop2021, pop2016, dwellings2021, land_km2}
            "pr_abbr": PR_ABBR,
            "csd": csd,  # CSDUID -> {name, pruid, cduid, pop2021, pop2016, dwellings2021, land_km2}
            "places": places,  # CGN populated places (list)
            "_files": [CGN_FILE, sc.raw_file(self, CSD_PID)],
        }
