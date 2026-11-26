"""Military layer (Canada): CAF bases and wings as forts, defence spending and personnel by province, and the
Encampment rule for cities. Writes web/data/military.json (loaded eagerly, so kept small).

* Installations: the ~32 main Regular Force bases, wings and northern sites named on DND's "CAF Footprint" page
  (+ 8 Wing Trenton), from `ca_military` (Wikidata coordinates). DND publishes no open base boundaries or per-base
  headcounts, so there are no areas, no hex footprints and no restricted ranges; the `tier` is editorial
  (`curated`): 'major' for the large garrisons, air bases, fleet bases and training areas, 'site' for northern
  forward operating locations, CFS Alert, Nanisivik and the HMCS Cabot Naval Reserve Division, 'base' for the rest.
  1 Wing Kingston shares CFB Kingston's site and is folded into it (`parts`).
* Provinces: DND "Defence Economic Presence" — spending (personnel, O&M, capital, grants & contributions) and military
  personnel by province/territory, plus DND public servants. The page (dated 2025-10-20) does not state the fiscal
  year (probably 2023-24).
* Cities: a CMA/CA gets an Encampment when a 'major' or 'base' installation lies in a hex assigned to it in
  world.json (no open count of armed-forces residents by CMA is used, so `armed_forces`/`share` are null).

Also home to `Locator` (lon/lat → map km, Canadian land cell, census division, CMA), shared with wonders.py.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "ca_military", "ca_boundaries", "ca_gazetteer", "ca_popest", "ca_gdp_prov", "cities.json"]
PRODUCES = ["military.json"]

COMPONENTS = [
    {"id": "army", "name": "Canadian Army", "codes": ["army"]},
    {"id": "navy", "name": "Royal Canadian Navy", "codes": ["navy"]},
    {"id": "air_force", "name": "Royal Canadian Air Force", "codes": ["air_force"]},
    {"id": "joint", "name": "Joint / Military Personnel Command (training bases)", "codes": ["joint"]},
]
COMPONENT_IDS = [c["id"] for c in COMPONENTS]
SHORT = {"army": "army", "navy": "rcn", "air_force": "rcaf", "joint": "joint"}
NAVAL = {"navy"}
STATUSES = ["act", "semi", "care", "clsd", "excs"]
TIERS = ["major", "base", "site"]

# Editorial: DND publishes no per-base headcount or open boundary, so size is curated from widely published
# descriptions (largest garrisons, fleet bases, main air bases and the big training areas).
MAJOR = {"CFB Petawawa", "CFB Valcartier", "CFB Gagetown", "CFB Edmonton", "CFB Halifax", "CFB Esquimalt",
         "8 Wing Trenton", "16 Wing Borden", "4 Wing Cold Lake", "CFB Wainwright", "CFB Suffield", "CFB Kingston",
         "CFB Shilo", "14 Wing Greenwood", "17 Wing Winnipeg", "3 Wing Bagotville"}
SITE = {"Inuvik FOL", "Yellowknife FOL", "Iqaluit FOL", "CFS Alert", "Nanisivik Naval Facility", "HMCS Cabot"}
# Bases whose main role is joint/tri-service training under Military Personnel Command.
JOINT_COMPONENT = {"16 Wing Borden": "CFB Borden: the CAF's largest training base (Military Personnel Command); "
                                     "16 Wing is its RCAF training wing",
                   "CFB Saint-Jean": "Home of the CAF Leadership and Recruit School (Military Personnel Command)"}
JOINT_FLAG = {"CFB Kingston"}  # Army base + 1 Wing + CAF schools and RMC on one site
FOLD = {"1 Wing Kingston": "CFB Kingston"}

TIER_RULE = (f"DND publishes no per-base headcount and no open base boundaries, so tiers are editorial (curated): "
             f"'major' = the {len(MAJOR)} largest garrisons, fleet bases, main air bases and training areas "
             f"({', '.join(sorted(MAJOR))}); 'site' = northern forward operating locations, CFS Alert, Nanisivik "
             "and the HMCS Cabot Naval Reserve Division; 'base' = every other base or wing on DND's list. "
             "1 Wing Kingston shares CFB Kingston's site and is listed as its part.")
RANGE_RULE = ("No restricted ranges are drawn: DND publishes no open boundary data for its bases or training areas "
              "(e.g. CFB Suffield, the Cold Lake Air Weapons Range), and Wikidata areas are incomplete and "
              "inconsistent, so none are mapped.")
CITY_RULE = ("A CMA or CA gets an Encampment when a 'major' or 'base' installation (not a northern site or reserve "
             "division) lies in one of its hexes. Tier: 'fortress' when it "
             "holds a 'major' installation and has fewer than 150,000 people (a base town such as Petawawa, Cold Lake "
             "or Oromocto), otherwise 'garrison'. 'naval' when its Navy installations outweigh the others, counting "
             "a 'major' installation as 4 and a 'base' as 1. No open count of armed-forces residents by CMA is used, "
             "so none is shown.")
FORTRESS_POP = 150_000
TIER_WEIGHT = {"major": 4, "base": 1, "site": 0}

CAVEATS = ("Bases: the main Regular Force bases and wings named on DND's CAF Footprint page (plus 8 Wing Trenton, which "
           "the page omits), placed at their Wikidata coordinates (HMCS Cabot is approximate, at St. John's). Reserve "
           "armouries and the Canadian Rangers' 200+ patrols are not shown. No base boundaries or per-base headcounts "
           "are public, so tiers are editorial and no ranges are drawn. Provincial spending and personnel are DND's "
           "'Defence Economic Presence' figures (page dated 2025-10-20; fiscal year not stated, probably 2023-24); "
           "spending includes personnel, operations and maintenance, capital and grants and contributions, in "
           "Canadian dollars. 13,156 DND public servants in the National Capital Region are not split between "
           "Ontario and Quebec.")


# --- shared geography ----------------------------------------------------------------


class Locator:
    """lon/lat → (x, y, Canadian land cell) and map km → CDUID / CMA id / province abbr.

    Same interface as upstream's (wonders.py): `abbr_by_fips` maps PRUID → abbr, counties are CDUIDs (whose first two
    digits are the PRUID), `cbsa_of` maps CDUID → cities.json CMA/CA id."""

    def __init__(self, world: dict):
        self.world = world
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]
        abbr_of = load_interim("ca_gazetteer")["pr_abbr"]
        bounds = load_interim("ca_boundaries")
        self.abbrs = [abbr_of.get(pr) for pr in world["states"]]
        self.mapped = {a for a in self.abbrs if a}
        self.state_names = {p["name"].upper(): p["abbr"] for p in bounds["provinces"]}
        self.abbr_by_fips = abbr_of
        keep = self.county_set = set(world["counties"])
        self.county_ids, shapes = [], []
        self.counties_by_name = []
        for c in bounds["cds"]:
            if c["cduid"] in keep:
                self.county_ids.append(c["cduid"])
                shapes.append(Shape([[self.proj(lon, lat) for lon, lat in ring] for ring in c["rings"]]))
                self.counties_by_name.append({"geoid": c["cduid"], "name": c["name"], "state_fips": c["pruid"]})
        self.county_index = ShapeIndex(shapes, 100.0)
        cities = json.loads((WEB_DATA / "cities.json").read_text())
        self.cities = {c["id"]: c for c in cities}
        self.cbsa_of: dict[str, str] = {}
        for c in sorted(cities, key=lambda c: -(c.get("population") or 0)):  # a CD in several CMAs → the largest
            for g in c.get("counties") or []:
                self.cbsa_of.setdefault(g, c["id"])

    def cma_at(self, cell: int) -> str | None:
        """cities.json id of the CMA/CA whose world.json footprint holds the cell (CDs are too coarse in Canada)."""
        cma, cmas = self.world.get("cma") or [], self.world.get("cmas") or []
        k = cma[cell] if 0 <= cell < len(cma) else -1
        return cmas[k] if k is not None and k >= 0 and cmas[k] in self.cities else None

    def land_cell(self, x: float, y: float, rings: int = 1) -> int:
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = [n for c in frontier for n in self.grid.neighbours(c) if n not in seen]
            seen.update(ring)
            land = [n for n in ring if self.owner[n] >= 0]
            if land:
                return min(land, key=lambda n: _d2(self.grid.center(*self.grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def place(self, lon: float, lat: float, rings: int = 1):
        x, y = self.proj(lon, lat)
        return x, y, self.land_cell(x, y, rings)

    def county_at(self, x: float, y: float, cell: int | None = None) -> str | None:
        k = self.county_index.locate(x, y)
        if k >= 0:
            return self.county_ids[k]
        if cell is not None and cell >= 0 and self.world["county"][cell] >= 0:
            return self.world["counties"][self.world["county"][cell]]
        return None

    def state_of(self, county: str | None, cell: int, filed: str | None = None) -> str | None:
        """The filed province abbr if mapped, else the census division's province, else the cell owner's."""
        if filed and filed in self.mapped:
            return filed
        if county and self.abbr_by_fips.get(county[:2]) in self.mapped:
            return self.abbr_by_fips[county[:2]]
        return self.abbrs[self.owner[cell]] if cell >= 0 and self.owner[cell] >= 0 else None

    def covered_cells(self, shapes: list[Shape]) -> list[int]:
        g, out = self.grid, set()
        dy = 1.5 * g.radius
        for s in shapes:
            x0, y0, x1, y1 = s.bbox
            for row in range(max(0, int(y0 / dy) - 1), min(g.rows, int(y1 / dy) + 2)):
                for col in range(g.cols):
                    cx, cy = g.center(col, row)
                    if x0 <= cx <= x1 and y0 <= cy <= y1 and s.contains(cx, cy):
                        idx = g.index(col, row)
                        if self.owner[idx] >= 0:
                            out.add(idx)
        return sorted(out)

    def settle(self, x: float, y: float, cell: int) -> tuple[float, float]:
        # Keep the TRUE projected point even when the hex was snapped to land (Esquimalt, Shearwater sit on the
        # shore): the map draws sites at x/y, `cell` is only the land hex the site belongs to.
        return round(x, 1), round(y, 1)


def _d2(a, b) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "site"


def _r(v, nd=0):
    if v is None:
        return None
    return int(round(v)) if nd == 0 else round(v, nd)


# --- installations ---------------------------------------------------------------------


def installations(loc: Locator, bases: list[dict]):
    out, dropped, parts = [], Counter(), defaultdict(list)
    for b in bases:
        if b["name"] in FOLD:
            parts[FOLD[b["name"]]].append(b)
            continue
        x, y, cell = loc.place(b["lon"], b["lat"], rings=2)
        if cell < 0:
            dropped["off the map"] += 1
            continue
        county = loc.county_at(x, y, cell)
        comp = "joint" if b["name"] in JOINT_COMPONENT else b["component"]
        tier = "major" if b["name"] in MAJOR else "site" if b["name"] in SITE else "base"
        xs, ys = loc.settle(x, y, cell)
        note = JOINT_COMPONENT.get(b["name"]) or b.get("note")
        out.append({
            "id": slug(b["name"])[:40].rstrip("-") + "-" + SHORT[comp],
            "name": b["name"], "dnd_name": b.get("dnd_name"), "component": comp,
            "joint": b["name"] in JOINT_FLAG or comp == "joint", "status": "act", "tier": tier, "curated": True,
            "area_km2": None, "cells": None, "x": xs, "y": ys, "lon": round(b["lon"], 5), "lat": round(b["lat"], 5), "cell": cell, "county": county,
            "cbsa": loc.cma_at(cell),
            "state": loc.state_of(county, cell, loc.abbr_by_fips.get(b["state"])),
            "state_filed": loc.abbr_by_fips.get(b["state"]),
            "approximate": bool(b.get("approximate")), "wikidata": b.get("qid") or None,
            "note": note,
        })
    by_name = {i["name"]: i for i in out}
    for head, ps in parts.items():
        h = by_name.get(head)
        if h is None:
            dropped["fold target missing"] += len(ps)
            continue
        h["parts"] = sorted(p["name"] for p in ps)
        comps = [h["component"]] + [p["component"] for p in ps if p["component"] != h["component"]]
        if len(comps) > 1:
            h["components"] = comps
        h["joint"] = True
        dropped["folded into a larger installation"] += len(ps)
    out.sort(key=lambda i: (TIERS.index(i["tier"]), i["state"] or "", i["name"]))
    return out, dropped


SPEND_LABEL = "DND spending and personnel located in provinces (DND CAF footprint, fiscal year not stated, likely 2023-24)"
# National DND/CAF total from the Departmental Results Report (open, canada.ca), shown separately from the
# province-located footprint figures above; the two differ in scope and must not be compared as like for like.
DEPT_TOTAL = {
    "spending": 33_469_476_787, "fte": 90_587, "fiscal_year": "2023-24", "currency": "CAD",
    "label": "DND/CAF total actual spending (incl. internal services), 2023-24 Departmental Results Report",
    "url": "https://www.canada.ca/en/department-national-defence/corporate/reports-publications/"
           "departmental-results-report/2023-24-index/glance.html",
}


# --- provinces -----------------------------------------------------------------------------


def states_block(loc: Locator, mil: dict, pop: dict, gdp: dict) -> dict:
    out = {}
    for pr, rec in mil["provinces"].items():
        a = loc.abbr_by_fips.get(pr)
        if not a:
            continue
        spend = rec["spending_m"] * 1_000_000
        p = pop.get(pr)
        g = gdp.get(pr)
        ps = rec.get("dnd_public_servants")
        out[a] = {
            "personnel": {"total": rec["personnel"], "military": rec["personnel"],
                          "civilian": {"total": ps} if ps is not None else None,
                          "scope": "military personnel (Regular and Reserve Force) by province, DND; civilian = DND "
                                   "public servants outside the National Capital Region"},
            "spending": {"total": spend, "contracts": None, "grants": None, "payroll": None,
                         "currency": "CAD",
                         "pct_gdp": _r(spend / g, 4) if g else None,
                         "per_resident": _r(spend / p) if p else None,
                         "personnel": rec["personnel"], "top_counties": [], "top_vendors": []},
        }
    return dict(sorted(out.items()))


# --- cities -------------------------------------------------------------------------------


def cities_block(loc: Locator, inst: list[dict]) -> dict:
    by_cma = defaultdict(list)
    for i in inst:
        if i["status"] == "act" and i["tier"] != "site" and i["cbsa"]:
            by_cma[i["cbsa"]].append(i)
    out = {}
    for cid, city in loc.cities.items():
        sites = list(by_cma.get(cid, []))  # footprints overlap at their edges, so only the cell's own CMA counts
        if not sites:
            continue
        sites.sort(key=lambda i: (TIERS.index(i["tier"]), i["name"]))
        naval = sum(TIER_WEIGHT[i["tier"]] for i in sites if i["component"] in NAVAL)
        other = sum(TIER_WEIGHT[i["tier"]] for i in sites if i["component"] not in NAVAL)
        major = any(i["tier"] == "major" for i in sites)
        out[cid] = {"tier": "fortress" if major and (city.get("population") or 0) < FORTRESS_POP else "garrison",
                    "armed_forces": None, "share": None, "naval": naval > other,
                    "installations": [i["id"] for i in sites[:8]], "installation_count": len(sites)}
    return dict(sorted(out.items(), key=lambda kv: (kv[1]["tier"] != "fortress", kv[0])))


# --- build --------------------------------------------------------------------------------


def build() -> None:
    world = load_interim("_world")
    loc = Locator(world)
    mil_p = load_interim_payload("ca_military")
    mil = mil_p["data"]
    pe = load_interim("ca_popest")
    gdp_p = load_interim("ca_gdp_prov")
    pop = {pr: rec["pop"][-1] for pr, rec in pe["provinces"].items()}
    gdp = {pr: v for pr, v in (gdp_p.get("gdp_market_nominal") or {}).items() if v and pr != "01"}

    inst, dropped = installations(loc, mil["bases"])
    states = states_block(loc, mil, pop, gdp)
    cities = cities_block(loc, inst)
    tot = mil["total"]
    spend = tot["spending_m"] * 1_000_000
    canada_pop = pe["canada"]["pop"][-1]
    canada_gdp = (gdp_p.get("gdp_market_nominal") or {}).get("01") or sum(gdp.values()) or None
    vint = mil_p.get("vintage") or "DND CAF Footprint page (2025-10-20)"
    doc = {
        "version": 1,
        "country": "CA",
        "currency": "CAD",
        "vintage": {"installations": "DND CAF Footprint page (2025-10-20) + Wikidata coordinates",
                    "personnel": vint, "spending": vint, "acs": None},
        "sources": ["ca_military"],
        "rule": CITY_RULE,
        "rules": {"tier": TIER_RULE, "ranges": RANGE_RULE, "encampment": CITY_RULE,
                  "installations": "The main Regular Force bases, wings and northern sites on DND's CAF Footprint page "
                                   "(plus 8 Wing Trenton), at their Wikidata coordinates. Each is filed under the "
                                   "province DND lists; a point just offshore is placed on the nearest land hex.",
                  "names": "Names follow DND's footprint page (CFB = Canadian Forces Base; Wing = RCAF wing; "
                           "FOL = forward operating location; CFS = Canadian Forces Station)."},
        "flagships": sorted(MAJOR),
        "caveats": CAVEATS,
        "components": COMPONENTS,
        "installations": inst,
        "ranges": [],
        "states": states,
        "national": {
            "personnel": {"total": tot["personnel"], "military": tot["personnel"],
                          "ncr_public_servants": tot.get("ncr_public_servants")},
            "personnel_scope": "military personnel summed over the 13 provinces and territories (DND footprint page)",
            "spending": {"total": spend, "contracts": None, "grants": None, "payroll": None, "currency": "CAD",
                         "pct_gdp": _r(spend / canada_gdp, 4) if canada_gdp else None,
                         "per_resident": _r(spend / canada_pop) if canada_pop else None,
                         "scope": "DND spending located in the 13 provinces and territories (DND CAF footprint, "
                                  "fiscal year not stated, likely 2023-24); excludes NCR headquarters, unallocated and "
                                  "overseas spending, so it is NOT the departmental total",
                         "label": SPEND_LABEL},
            "department_total": DEPT_TOTAL,
            "veterans": None,
            "armed_forces_resident": None,
            "acs_scope": "No open census count of veterans or armed-forces residents is used for Canada.",
        },
        "cities": cities,
    }
    write_web("military.json", doc)
    tiers = Counter(i["tier"] for i in inst)
    comps = Counter(i["component"] for i in inst)
    print(f"    {len(inst)} installations ({', '.join(f'{v} {k}' for k, v in tiers.items())}; "
          f"{', '.join(f'{v} {k}' for k, v in comps.items())}); {dict(dropped)}")
    print(f"    {len(states)} provinces: ${tot['spending_m']:,}M, {tot['personnel']:,} personnel; "
          f"{len(cities)} Encampment cities ({sum(c['tier'] == 'fortress' for c in cities.values())} fortress)")


# --- check --------------------------------------------------------------------------------


def _load(web_dir: Path, name: str):
    p = Path(web_dir) / name
    return json.loads(p.read_text()) if p.exists() else None


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "military.json"
    if not path.exists():
        return [("NOTE", "military.json not built (optional)")]
    out: list[tuple[str, str]] = []
    bad = []
    d = json.loads(path.read_text())
    world = _load(web_dir, "world.json") or {}
    cities = _load(web_dir, "cities.json") or []
    g = world.get("grid") or {}
    n_cells = (g.get("cols") or 0) * (g.get("rows") or 0)
    owner = world.get("owner") or []
    counties = {c["geoid"] for c in world.get("counties") or []}
    city_ids = {c["id"] for c in cities}

    def cell_ok(c):
        return isinstance(c, int) and not isinstance(c, bool) and (not n_cells or 0 <= c < n_cells) and \
            (not owner or (c < len(owner) and owner[c] >= 0))

    if d.get("version") != 1:
        bad.append("version must be 1")
    if not isinstance(d.get("sources"), list) or not d.get("sources"):
        bad.append("sources must be a non-empty list")
    if not isinstance(d.get("rule"), str):
        bad.append("rule (Encampment rule text) missing")
    comp_ids = [c.get("id") for c in d.get("components") or []]
    if not comp_ids:
        bad.append("components missing")
    ids = set()
    for i in d.get("installations") or []:
        tag = f"installation {i.get('id')!r}"
        if not isinstance(i.get("id"), str) or i["id"] in ids:
            bad.append(f"{tag}: missing or duplicate id")
        ids.add(i.get("id"))
        if i.get("component") not in comp_ids:
            bad.append(f"{tag}: unknown component {i.get('component')!r}")
        if i.get("status") not in STATUSES or i.get("tier") not in TIERS or not isinstance(i.get("joint"), bool):
            bad.append(f"{tag}: bad status/tier/joint")
        if i.get("area_km2") is not None and not (_is_num(i["area_km2"]) and i["area_km2"] > 0):
            bad.append(f"{tag}: area_km2 must be > 0 or null")
        if i.get("cells") is not None and (not isinstance(i["cells"], list) or not i["cells"]
                                           or not all(cell_ok(c) for c in i["cells"])):
            bad.append(f"{tag}: cells must be null or a non-empty list of land cells")
        if not cell_ok(i.get("cell")) or not _is_num(i.get("x")) or not _is_num(i.get("y")):
            bad.append(f"{tag}: bad cell/x/y")
        if i.get("county") is not None and counties and i["county"] not in counties:
            bad.append(f"{tag}: county {i['county']} not in world.json")
        if i.get("cbsa") is not None and city_ids and i["cbsa"] not in city_ids:
            bad.append(f"{tag}: cbsa {i['cbsa']} not in cities.json")
    for r in d.get("ranges") or []:
        if not r.get("cells") or not all(cell_ok(c) for c in r["cells"]) or not _is_num(r.get("area_km2")):
            bad.append(f"range {r.get('id')!r}: needs area_km2 and non-empty land cells")
        if r.get("installation") is not None and r["installation"] not in ids:
            bad.append(f"range {r.get('id')!r}: unknown installation")
    for abbr, st in (d.get("states") or {}).items():
        p = st.get("personnel")
        if p is not None:
            for grp in ("active", "guard_reserve", "civilian"):
                vals = (p.get(grp) or {}).values()
                if not all(v is None or (isinstance(v, int) and v >= 0) for v in vals):
                    bad.append(f"state {abbr}: personnel.{grp} must be ints >= 0 or null")
            if p.get("total") is not None and not (isinstance(p["total"], int) and p["total"] >= 0):
                bad.append(f"state {abbr}: personnel.total must be an int >= 0")
        s = st.get("spending")
        if s is not None:
            if s.get("total") is not None and not (_is_num(s["total"]) and s["total"] >= 0):
                bad.append(f"state {abbr}: spending.total must be >= 0 (dollars)")
            if s.get("pct_gdp") is not None and not 0 <= s["pct_gdp"] <= 1:
                bad.append(f"state {abbr}: pct_gdp must be a 0..1 share")
            for c in s.get("top_counties") or []:
                if c.get("county") is not None and counties and c["county"] not in counties:
                    bad.append(f"state {abbr}: top county {c['county']} not in world.json")
    for cid, c in (d.get("cities") or {}).items():
        if city_ids and cid not in city_ids:
            bad.append(f"city {cid}: not in cities.json")
        if c.get("tier") not in ("garrison", "fortress") or not (
                c.get("share") is None or (_is_num(c.get("share")) and 0 <= c["share"] <= 1)):
            bad.append(f"city {cid}: bad tier/share")
        if not all(x in ids for x in c.get("installations") or []):
            bad.append(f"city {cid}: unknown installation id")
    for m in bad[:12]:
        out.append(("FAIL", f"military.json: {m}"))
    if len(bad) > 12:
        out.append(("FAIL", f"military.json: … and {len(bad) - 12} more problems"))
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"military.json {size / 1e3:.0f} kB (eager budget ~300 kB)"))
    if not bad:
        inst = d.get("installations") or []
        tiers = Counter(i["tier"] for i in inst)
        cs = d.get("cities") or {}
        out.append(("PASS", f"military.json: {len(inst)} installations ({tiers.get('major', 0)} major, "
                            f"{tiers.get('base', 0)} base, {tiers.get('site', 0)} site), {len(d.get('ranges') or [])} "
                            f"ranges, {len(d.get('states') or {})} provinces, {len(cs)} Encampment cities "
                            f"({sum(c['tier'] == 'fortress' for c in cs.values())} fortress)"))
        no_sp = [a for a, s in (d.get("states") or {}).items() if s.get("spending") is None]
        if no_sp:
            out.append(("NOTE", f"military.json: no DND spending for {', '.join(no_sp)}"))
    return out
