"""Wonders of Canada: national parks, UNESCO World Heritage Sites, research universities and the most-visited
Parks Canada historic sites, each picked by a published rule (the rule text is in the file and in every wonder).

* national_park: national parks, park reserves and marine conservation areas with a 3-year average Parks Canada
  attendance of at least 1,000,000, topped up to the 10 most-attended (ca_parks).
* world_heritage: every UNESCO World Heritage Site in Canada (Wikidata, P1435 = Q9259), components of another
  listed site left out (Burgess Shale is part of the Rocky Mountain Parks; Kingston Fortifications of Rideau Canal).
* research_university: the 10 U15 members with the most Tri-Agency (NSERC + SSHRC + CIHR) award dollars
  (ca_universities).
* landmark: the 10 most-attended Parks Canada National Historic Sites (3-year average), leaving out sites another
  rule already holds and at most one per CMA/CA (ca_parks.places + ca_historic_sites for positions).

Writes web/data/wonders.json (loaded eagerly; a few tens of kB).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "ca_boundaries", "ca_parks", "ca_historic_sites", "ca_universities", "cities.json"]
PRODUCES = ["wonders.json"]
SOURCES = ["ca_parks", "ca_historic_sites", "ca_universities"]

PARK_MIN_AVG, N_PARKS, N_UNIVERSITIES, N_LANDMARKS = 1_000_000, 10, 10, 10
PARK_TYPES = {"National Park", "National Park Reserve", "National Marine Conservation Area",
              "National Marine Conservation Area Reserve", "National Marine Park"}

# UNESCO World Heritage Sites in Canada, from a Wikidata SPARQL query (CC0; P1435 = Q9259, P17 = Q16; queried
# 2026-11-25; position = the item's P625, inscription year = the P580 qualifier). The interim ca_historic_sites only
# carries the WHS that are also National Historic Sites, so the full list is kept here with the query that made it.
# (qid, name, short, lon, lat, inscribed, UNESCO category)
WHS_QUERY = ("SELECT ?i ?coord ?start WHERE { ?i wdt:P1435 wd:Q9259; wdt:P17 wd:Q16. OPTIONAL{?i wdt:P625 ?coord} "
             "OPTIONAL{?i p:P1435 ?s. ?s ps:P1435 wd:Q9259; pq:P580 ?start} }")
WHS = [
    ("Q72895", "Canadian Rocky Mountain Parks", "Canadian Rockies", -116.4797, 51.4247, 1984, "natural"),
    ("Q189113", "L'Anse aux Meadows", "L'Anse aux Meadows", -55.5312, 51.5953, 1978, "cultural"),
    ("Q240832", "SGang Gwaay (Ninstints)", "SGang Gwaay", -131.2175, 52.0989, 1981, "cultural"),
    ("Q257598", "Gros Morne National Park", "Gros Morne", -57.7381, 49.6894, 1987, "natural"),
    ("Q289466", "Dinosaur Provincial Park", "Dinosaur Park", -111.485, 50.7617, 1979, "natural"),
    ("Q391338", "Wood Buffalo National Park", "Wood Buffalo", -112.983, 59.3833, 1983, "natural"),
    ("Q391391", "Nahanni National Park Reserve", "Nahanni", -125.852, 61.5971, 1978, "natural"),
    ("Q604604", "Kluane / Wrangell–St. Elias / Glacier Bay / Tatshenshini-Alsek", "Kluane", -138.5, 60.75, 1979,
     "natural"),
    ("Q631128", "Miguasha National Park", "Miguasha", -66.3694, 48.1106, 1999, "natural"),
    ("Q683110", "Head-Smashed-In Buffalo Jump", "Head-Smashed-In", -113.625, 49.7494, 1981, "cultural"),
    ("Q828212", "Waterton Glacier International Peace Park", "Waterton–Glacier", -113.9042, 48.9961, 1995, "natural"),
    ("Q1100749", "Landscape of Grand Pré", "Grand-Pré", -64.3092, 45.1089, 2012, "cultural"),
    ("Q1439433", "Joggins Fossil Cliffs", "Joggins", -64.4181, 45.7519, 2008, "natural"),
    ("Q2114279", "Historic District of Old Québec", "Old Québec", -71.2106, 46.8094, 1985, "cultural"),
    ("Q3238270", "Red Bay Basque Whaling Station", "Red Bay", -56.4295, 51.7269, 2013, "cultural"),
    ("Q3301928", "Mistaken Point", "Mistaken Point", -53.1903, 46.6319, 2016, "natural"),
    ("Q7194595", "Pimachiowin Aki", "Pimachiowin Aki", -95.0, 51.0, 2018, "mixed"),
    ("Q8038519", "Writing-on-Stone / Áísínai'pi", "Writing-on-Stone", -111.617, 49.0819, 2019, "cultural"),
    ("Q18087815", "Rideau Canal", "Rideau Canal", -75.7651, 44.9944, 2007, "cultural"),
    ("Q28833066", "Old Town Lunenburg", "Lunenburg", -64.3092, 44.3761, 1995, "cultural"),
    ("Q65118617", "Tr'ondëk-Klondike", "Tr'ondëk-Klondike", -139.0, 64.0, 2023, "cultural"),
    ("Q122707293", "Anticosti", "Anticosti", -63.2453, 49.5386, 2023, "natural"),
]
# Wikidata items that are components of a listed site, not separate inscriptions.
WHS_COMPONENTS = {"Q852085": "Burgess Shale (part of the Canadian Rocky Mountain Parks)",
                  "Q18085382": "Kingston Fortifications (part of the Rideau Canal inscription)"}
# Kluane: Wikidata's point sits on the Alaska border; a point inside Kluane National Park is used instead.

# Parks Canada attendance place → short label and a hand-entered position (lon, lat) where Wikidata names the site
# differently or not at all.
PLACE_FIX = {
    "Halifax Citadel National Historic Site": ("Halifax Citadel", (-63.5806, 44.6475)),
    "Green Gables Heritage Place": ("Green Gables", (-63.3836, 46.4908)),
    "Klondike National Historic Sites": ("Klondike (Dawson)", (-139.4306, 64.0603)),
    "Fort Rodd Hill/Fisgard Lighthouse National Historic Sites": ("Fort Rodd Hill", (-123.4504, 48.4323)),
}
# Attendance places that are a World Heritage Site or part of one (the WHS rule holds them).
PLACE_IN_WHS = {"Fortifications of Québec National Historic Site": "Q2114279",
                "Rideau Canal National Historic Site": "Q18087815",
                "L'Anse aux Meadows National Historic Site": "Q189113",
                "Grand-Pré National Historic Site": "Q1100749",
                "Red Bay National Historic Site": "Q3238270",
                "SGang Gwaay National Historic Site": "Q240832",
                "Dawson Historical Complex National Historic Site": "Q65118617"}

UNIV_SHORT = {"University of Toronto": "U of T", "University of British Columbia": "UBC", "McGill University": "McGill",
              "University of Alberta": "U of A", "University of Calgary": "U of C", "McMaster University": "McMaster",
              "Université de Montréal": "U de Montréal", "Laval University": "Laval", "Université Laval": "Laval", "University of Ottawa": "uOttawa",
              "University of Waterloo": "Waterloo", "University of Western Ontario": "Western",
              "Dalhousie University": "Dalhousie", "Queen's University": "Queen's", "University of Manitoba": "Manitoba",
              "University of Saskatchewan": "Saskatchewan"}
UNIV_NAME = {"Laval University": "Université Laval", "University of Western Ontario": "Western University"}


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"national historic sites?|heritage place|\(.*?\)", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _park_short(name: str) -> str:
    for suf in (" National Park Reserve of Canada", " National Park of Canada", " National Marine Conservation Area",
                " National Marine Park of Canada", " National Park Reserve", " National Park"):
        if suf in name:
            return name.split(suf)[0]
    return name


def _rules(fys: list[str], n_over: int) -> list[dict]:
    fy = f"FY{fys[0]}–FY{fys[-1]}"
    return [
        {"id": "national_park", "kind": "natural", "kinds": ["natural", "coastal"], "years": fys,
         "text": f"Parks Canada national parks, park reserves and marine conservation areas whose average attendance "
                 f"over the last 3 fiscal years ({fy}; 'unable to report' years left out, not counted as zero) is at "
                 f"least {PARK_MIN_AVG:,}. Only {n_over} reach that, so the list is topped up to the {N_PARKS} "
                 "most-attended. Attendance is Parks Canada's person-visit count. Mount Revelstoke and Glacier report "
                 "together; this project splits that count by park area (an estimate). Gros Morne reported no "
                 "attendance in these years and cannot rank (it is a World Heritage wonder)."},
        {"id": "world_heritage", "kind": "natural", "kinds": ["natural", "monument"],
         "text": "Every UNESCO World Heritage Site in Canada, as listed on Wikidata (heritage designation Q9259, "
                 "country Canada), one wonder per inscription: Wikidata items that are components of another "
                 "inscription (Burgess Shale, Kingston Fortifications) are left out. Natural and mixed sites are "
                 "drawn as natural wonders, cultural sites as monuments. Ranked by year of inscription. Positions "
                 "are Wikidata's point (Kluane: inside the Canadian park). Sites shared with the US are shown on "
                 "their Canadian side."},
        {"id": "research_university", "kind": "university", "kinds": ["university"],
         "text": f"The {N_UNIVERSITIES} members of the U15 Group of Canadian Research Universities with the most "
                 "Tri-Agency award dollars (NSERC + SSHRC + CIHR payments, plus the tri-agency programmes SSHRC "
                 "administers such as the Research Support Fund, Canada Research Chairs and CFREF, shown separately; "
                 "MIXED fiscal years: the latest open year of each agency). "
                 "This is a proxy for research size, not total research spending. CIHR pays many grants "
                 "directly to affiliated hospitals and research institutes (UHN, SickKids, RI-MUHC, CHUM…), which "
                 "are not credited to the university, so medical-doctoral universities are understated."},
        {"id": "landmark", "kind": "landmark", "kinds": ["landmark"], "years": fys,
         "text": f"The {N_LANDMARKS} Parks Canada National Historic Sites with the highest average attendance over "
                 f"{fy}, leaving out sites another rule already holds (inside a park wonder, or part of a World "
                 "Heritage Site such as the Fortifications of Québec and the Rideau Canal), at most one per "
                 "census metropolitan area or agglomeration. Positions from Wikidata, a few entered by hand."},
    ]


class Loc:
    """lon/lat → x, y, land cell, census division, CMA/CA id and province abbr on the Canadian grid."""

    def __init__(self, world: dict, bounds: dict, city_ids: set):
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner, self.world = world["owner"], world
        self.abbr = {p["pruid"]: p["abbr"] for p in bounds["provinces"]}
        keep = set(world["counties"])
        self.cd_ids, shapes = [], []
        for cd in bounds["cds"]:
            if cd["cduid"] in keep:
                self.cd_ids.append(cd["cduid"])
                shapes.append(Shape([[self.proj(lon, lat) for lon, lat in r] for r in cd["rings"]]))
        self.cd_index = ShapeIndex(shapes, 100.0)
        self.city_ids = city_ids
        self.centres = [self.grid.center(*self.grid.col_row(c)) for c in range(len(self.owner))]

    def land_cell(self, x, y, rings=2) -> int:
        g = self.grid
        cell = g.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = [n for c in frontier for n in g.neighbours(c) if n not in seen]
            seen.update(ring)
            land = [n for n in ring if self.owner[n] >= 0]
            if land:
                return min(land, key=lambda n: (self.centres[n][0] - x) ** 2 + (self.centres[n][1] - y) ** 2)
            frontier = ring
        return -1

    def place(self, lon, lat, rings=2):
        x, y = self.proj(lon, lat)
        cell = self.land_cell(x, y, rings)
        if cell < 0:
            return None
        k = self.cd_index.locate(x, y)
        cd = self.cd_ids[k] if k >= 0 else None
        if cd is None and self.world["county"][cell] >= 0:
            cd = self.world["counties"][self.world["county"][cell]]
        ci = self.world["cma"][cell]
        cma = self.world["cmas"][ci] if ci is not None and ci >= 0 else None
        if isinstance(cma, dict):
            cma = cma.get("cmauid")
        state = self.abbr.get(cd[:2]) if cd else self.abbr.get(self.world["states"][self.owner[cell]])
        return {"x": round(x, 1), "y": round(y, 1), "lon": round(lon, 5), "lat": round(lat, 5), "cell": cell, "county": cd,
                "cbsa": cma if cma in self.city_ids else None, "state": state}

    def covered(self, rings) -> list[int] | None:
        if not rings:
            return None
        out = set()
        for r in rings:
            s = Shape([[self.proj(lon, lat) for lon, lat in r]])
            x0, y0, x1, y1 = s.bbox
            for c, (cx, cy) in enumerate(self.centres):
                if self.owner[c] >= 0 and x0 <= cx <= x1 and y0 <= cy <= y1 and s.contains(cx, cy):
                    out.add(c)
        return sorted(out) or None


def parks(loc: Loc, pk: dict, fys: list[str]):
    cands = sorted(((p["avg3"], key, p) for key, p in pk["parks"].items()
                    if p.get("avg3") and p.get("type") in PARK_TYPES), key=lambda t: -t[0])
    n_over = sum(1 for a, _, _ in cands if a >= PARK_MIN_AVG)
    out = []
    for avg, key, p in cands:
        if len(out) >= max(N_PARKS, n_over):
            break
        pos = loc.place(p["lon"], p["lat"])
        if not pos:
            continue
        m = {"visits": avg, "avg_years": fys, "attendance": p["attendance"], "area_km2": p.get("area_km2"),
             "unit_type": p["type"]}
        if p.get("attendance_split_by_area"):
            m["note"] = ("Estimate: Parks Canada reports Mount Revelstoke and Glacier together; this project splits "
                         "the count by park area.")
        out.append({"id": f"pc-{key.replace(' ', '-')}", "name": p["name"], "short": _park_short(p["name"]),
                    "kind": "coastal" if "Marine" in p["type"] else "natural", "rule": "national_park",
                    "rank": len(out) + 1, "metrics": m, **pos, "cells": loc.covered(p.get("rings")),
                    "curated": False})
    return out, n_over


def world_heritage(loc: Loc):
    out = []
    for qid, name, short, lon, lat, year, cat in sorted(WHS, key=lambda t: (t[5], t[1])):
        pos = loc.place(lon, lat, rings=3)
        if not pos:
            continue
        out.append({"id": f"whs-{qid}", "name": name, "short": short,
                    "kind": "monument" if cat == "cultural" else "natural", "rule": "world_heritage",
                    "rank": len(out) + 1, "metrics": {"inscribed": year, "category": cat, "wikidata": qid},
                    **pos, "cells": None, "curated": False})
    return out


def universities(loc: Loc, uni: dict):
    u15 = sorted((i for i in uni["institutions"].values() if i.get("u15") and i.get("triagency_cad")),
                 key=lambda i: -i["triagency_cad"])
    ag = uni["agencies"]
    out = []
    for i in u15:
        pos = loc.place(i["lon"], i["lat"])
        if not pos:
            continue
        out.append({"id": f"univ-{i['qid']}", "name": UNIV_NAME.get(i["name"], i["name"]),
                    "short": UNIV_SHORT.get(i["name"], i["name"]), "kind": "university",
                    "rule": "research_university", "rank": len(out) + 1,
                    "metrics": {"triagency_cad": i["triagency_cad"], "nserc_cad": i.get("nserc_cad"),
                                "sshrc_cad": i.get("sshrc_cad"), "cihr_cad": i.get("cihr_cad"),
                                "tips_cad": i.get("tips_cad"),
                                "triagency_rank": i.get("triagency_rank"), "u15": True,
                                "fiscal_years": {k: ag[k]["fiscal_year"] for k in ag},
                                "note": "CIHR grants paid to affiliated hospitals are not credited to the university."},
                    **pos, "cells": None, "curated": False})
        if len(out) == N_UNIVERSITIES:
            break
    return out


def landmarks(loc: Loc, pk: dict, sites: dict, park_wonders: list, fys: list[str]):
    by_fold = {}
    for s in sites.values():
        by_fold.setdefault(_fold(s["name"]), s)
    park_cells = {c for w in park_wonders for c in (w.get("cells") or [w["cell"]])}
    cands = sorted(((p["avg3"], name) for name, p in pk["places"].items()
                    if p["type"] == "historic_site" and p.get("avg3")), reverse=True)
    out, used_cma, skipped = [], set(), []
    for avg, name in cands:
        if len(out) == N_LANDMARKS:
            break
        if name in PLACE_IN_WHS:
            skipped.append(f"{name} (World Heritage)")
            continue
        short, ll = PLACE_FIX.get(name, (None, None))
        src = "hand-entered"
        if ll is None:
            s = by_fold.get(_fold(name))
            if not s:
                skipped.append(f"{name} (no position)")
                continue
            ll, src = (s["lon"], s["lat"]), f"Wikidata {s['qid']}"
            short = re.sub(r" National Historic Sites?$", "", s["name"])
        pos = loc.place(*ll)
        if not pos:
            skipped.append(f"{name} (off map)")
            continue
        if pos["cell"] in park_cells:
            skipped.append(f"{name} (inside a park wonder)")
            continue
        if pos["cbsa"] and pos["cbsa"] in used_cma:
            skipped.append(f"{name} (one per CMA/CA)")
            continue
        if pos["cbsa"]:
            used_cma.add(pos["cbsa"])
        out.append({"id": f"nhs-{_fold(name).replace(' ', '-')}", "name": name, "short": short, "kind": "landmark",
                    "rule": "landmark", "rank": len(out) + 1,
                    "metrics": {"visits": avg, "avg_years": fys, "attendance": pk["places"][name]["attendance"],
                                "position": src},
                    **pos, "cells": None, "curated": False, "listed_as": name})
    return out, skipped


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("ca_boundaries")
    cities = json.loads((Path(__file__).resolve().parents[2] / "web" / "data" / "cities.json").read_text())
    loc = Loc(world, bounds, {c["id"] for c in cities})
    pk_p, hs_p, un_p = (load_interim_payload(n) for n in SOURCES)
    pk, uni = pk_p["data"], un_p["data"]
    fys = pk["fiscal_years"]

    pw, n_over = parks(loc, pk, fys)
    wh = world_heritage(loc)
    un = universities(loc, uni)
    lm, skipped = landmarks(loc, pk, hs_p["data"]["sites"], pw, fys)
    rules = _rules(fys, n_over)
    texts = {r["id"]: r["text"] for r in rules}
    w = pw + wh + un + lm
    for x in w:
        x["rule_text"] = texts[x["rule"]]
    total = sum(p["avg3"] or 0 for p in pk["places"].values())
    doc = {
        "version": 1,
        "country": "CA",
        "vintage": {"parks": pk_p.get("vintage"), "world_heritage": "Wikidata query 2026-11-25 (CC0)",
                    "universities": un_p.get("vintage"), "landmarks": f"{pk_p.get('vintage')}; {hs_p.get('vintage')}"},
        "sources": SOURCES,
        "rules": rules,
        "whs_query": WHS_QUERY,
        "whs_components_dropped": WHS_COMPONENTS,
        "national": {"park_visits": total, "park_visits_years": fys,
                     "park_visits_note": "Sum of the 3-year average attendance of every Parks Canada place reporting",
                     "world_heritage_sites": len(WHS), "u15_universities": len(uni["u15_list"])},
        "wonders": w,
    }
    write_web("wonders.json", doc)
    print(f"    {len(w)} wonders: {dict(Counter(x['rule'] for x in w))}; parks ≥1M: {n_over}; "
          f"landmarks skipped: {skipped}")


# --- check --------------------------------------------------------------------------------

KINDS = {"natural", "recreation", "coastal", "monument", "university", "landmark"}


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "wonders.json"
    if not path.exists():
        return [("NOTE", "wonders.json not built (optional)")]
    d = json.loads(path.read_text())

    def _load(name):
        p = Path(web_dir) / name
        return json.loads(p.read_text()) if p.exists() else None

    world = _load("world.json") or {}
    cities = _load("cities.json") or []
    g = world.get("grid") or {}
    n_cells = (g.get("cols") or 0) * (g.get("rows") or 0)
    owner = world.get("owner") or []
    counties = {c["geoid"] if isinstance(c, dict) else c for c in world.get("counties") or []}
    city_ids = {c["id"] for c in cities}

    def cell_ok(c):
        return isinstance(c, int) and not isinstance(c, bool) and (not n_cells or 0 <= c < n_cells) and \
            (not owner or (c < len(owner) and owner[c] >= 0))

    bad = []
    if d.get("version") != 1:
        bad.append("version must be 1")
    if not isinstance(d.get("sources"), list) or not d.get("sources"):
        bad.append("sources must be a non-empty list")
    rules = {r.get("id"): r for r in d.get("rules") or []}
    if not rules or not all(isinstance(r.get("text"), str) and r.get("kind") in KINDS
                            and set(r.get("kinds") or [r.get("kind")]) <= KINDS for r in rules.values()):
        bad.append("rules must each have an id, a kind (and optional kinds) and text")
    ids, ranks = set(), Counter()
    for x in d.get("wonders") or []:
        tag = f"wonder {x.get('id')!r}"
        if not isinstance(x.get("id"), str) or x["id"] in ids:
            bad.append(f"{tag}: missing or duplicate id")
        ids.add(x.get("id"))
        r = rules.get(x.get("rule"))
        if r is None or x.get("kind") not in (r.get("kinds") or [r.get("kind")]):
            bad.append(f"{tag}: unknown rule or kind not allowed by its rule")
        if not isinstance(x.get("rank"), int) or x["rank"] < 1:
            bad.append(f"{tag}: rank must be an int >= 1")
        ranks[(x.get("rule"), x.get("rank"))] += 1
        if not isinstance(x.get("name"), str) or not isinstance(x.get("short"), str):
            bad.append(f"{tag}: name/short missing")
        if not isinstance(x.get("metrics"), dict):
            bad.append(f"{tag}: metrics must be an object")
        if not cell_ok(x.get("cell")) or not _is_num(x.get("x")) or not _is_num(x.get("y")):
            bad.append(f"{tag}: bad cell/x/y")
        if x.get("cells") is not None and (not x["cells"] or not all(cell_ok(c) for c in x["cells"])):
            bad.append(f"{tag}: cells must be null or a non-empty list of land cells")
        if x.get("county") is not None and counties and x["county"] not in counties:
            bad.append(f"{tag}: county (CDUID) not in world.json")
        if x.get("cbsa") is not None and city_ids and x["cbsa"] not in city_ids:
            bad.append(f"{tag}: cbsa (CMA/CA) not in cities.json")
        if not isinstance(x.get("curated"), bool) or x.get("curated") != bool(rules.get(x.get("rule"), {}).get("curated")):
            bad.append(f"{tag}: curated must match its rule")
        m = x.get("metrics") or {}
        for k in ("visits", "triagency_cad", "rd_usd"):
            if m.get(k) is not None and not (_is_num(m[k]) and m[k] > 0):
                bad.append(f"{tag}: metrics.{k} must be > 0 or null")
    dup = [k for k, v in ranks.items() if v > 1]
    if dup:
        bad.append(f"duplicate ranks within a rule: {dup[:3]}")
    out = [("FAIL", f"wonders.json: {m}") for m in bad[:12]]
    if len(bad) > 12:
        out.append(("FAIL", f"wonders.json: … and {len(bad) - 12} more problems"))
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"wonders.json {size / 1e3:.0f} kB (eager budget ~300 kB)"))
    n = len(d.get("wonders") or [])
    by_rule = Counter(x.get("rule") for x in d.get("wonders") or [])
    if not bad:
        out.append(("PASS", f"wonders.json: {n} wonders ({', '.join(f'{v} {k}' for k, v in by_rule.items())})"))
    if not 30 <= n <= 60:
        out.append(("WARN", f"wonders.json: {n} wonders (expected about 30-60)"))
    return out
