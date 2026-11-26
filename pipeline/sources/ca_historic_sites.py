"""National Historic Sites of Canada with coordinates, from Wikidata (CC0).

Canadian analogue of nrhp_nhl.py. Parks Canada publishes no open point file for the ~1,000 designated sites (the
Federal Heritage Designations CSV has names and towns only), so the practical source is Wikidata: items with heritage
designation (P1435) = National Historic Site of Canada (Q1568567) and a coordinate (P625). The SPARQL answer is
cached in data/raw like any other download; re-fetch with --force to refresh.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from ..core.source import Source, SourceInfo

ENDPOINT = "https://query.wikidata.org/sparql"
# Wikidata's User-Agent policy requires a descriptive agent with a contact/URL.
HEADERS = {"Accept": "application/sparql-results+json",
           "User-Agent": "canciv/0.1 (Canada civ-map open data pipeline; https://github.com/karpathy/usaciv fork) python-urllib"}
QUERY = """
SELECT ?s ?sLabel ?frLabel ?coord ?start ?whs WHERE {
  ?s p:P1435 ?st . ?st ps:P1435 wd:Q1568567 .
  OPTIONAL { ?st pq:P580 ?start }
  ?s wdt:P625 ?coord .
  OPTIONAL { ?s wdt:P1435 ?whs . FILTER(?whs = wd:Q9259) }
  OPTIONAL { ?s rdfs:label ?frLabel . FILTER(LANG(?frLabel) = "fr") }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,fr". }
}"""
FILE = "nhs_wikidata.json"
_PT = re.compile(r"Point\(([-\d.eE]+) ([-\d.eE]+)\)")


class CAHistoricSites(Source):
    info = SourceInfo(
        id="ca_historic_sites",
        title="National Historic Sites of Canada (Wikidata items with coordinates)",
        publisher="Wikidata contributors (designations by the Historic Sites and Monuments Board of Canada / Parks Canada)",
        homepage="https://www.wikidata.org/wiki/Q1568567",
        license="CC0 1.0 (Wikidata)",
        description="Every Wikidata item designated a National Historic Site of Canada that has a coordinate, with its "
        "designation date and whether it is also a UNESCO World Heritage Site. "
        "Wikidata is community-edited: coverage of the ~1,000 designated places and coordinates are not "
        "authoritative, and a site with several coordinates is placed at the first. There is no popularity measure "
        "here (Wikidata's operator property is too sparse to flag Parks Canada-run sites); Parks Canada attendance exists "
        "only for the ~80 sites it operates and is joined to them by name (see Parks Canada).",
        used_for=["Wonders: historic sites (positions; attendance from ca_parks)"],
    )

    def fetch(self, force=False):
        url = ENDPOINT + "?" + urllib.parse.urlencode({"query": QUERY, "format": "json"})
        path = self.download(url, FILE, force=force, headers=HEADERS)
        try:
            n = len(json.loads(path.read_text(encoding="utf-8"))["results"]["bindings"])
        except (ValueError, KeyError):
            n = 0
        if n < 500:
            self.discard(FILE)
            raise RuntimeError(f"Wikidata returned only {n} rows (timeout or error page)")

    def process(self):
        rows = json.loads((self.raw_dir / FILE).read_text(encoding="utf-8"))["results"]["bindings"]
        sites: dict[str, dict] = {}
        for b in rows:
            qid = b["s"]["value"].rsplit("/", 1)[-1]
            m = _PT.match(b["coord"]["value"])
            if not m:
                continue
            start = b.get("start", {}).get("value", "")[:4]
            s = sites.get(qid)
            if s is None:
                s = sites[qid] = {"qid": qid, "name": b.get("sLabel", {}).get("value", qid),
                                  "name_fr": b.get("frLabel", {}).get("value"),
                                  "lon": round(float(m.group(1)), 5), "lat": round(float(m.group(2)), 5),
                                  "designated": None, "world_heritage": False}
            if start.isdigit() and (s["designated"] is None or start < s["designated"]):
                s["designated"] = start
            s["world_heritage"] |= "whs" in b
        # keep Canada-ish coordinates only (some items carry a wrong-hemisphere coordinate)
        bad = [q for q, s in sites.items() if not (-142 <= s["lon"] <= -52 and 41 <= s["lat"] <= 84)]
        for q in bad:
            sites.pop(q)
        whs = sum(s["world_heritage"] for s in sites.values())
        print(f"    {len(sites)} National Historic Sites with coordinates ({whs} also UNESCO WHS);"
              f" {len(bad)} dropped for out-of-Canada coordinates")
        return {"vintage": "Wikidata query (cached " + self._retrieved() + ")", "_files": [FILE],
                "dropped_out_of_bounds": bad, "sites": dict(sorted(sites.items()))}

    def _retrieved(self) -> str:
        from ..core.fetch import read_manifest
        return (read_manifest(self.id).get(FILE, {}).get("retrieved") or "?")[:10]
