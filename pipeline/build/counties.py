"""Counties: one row per census division (CD, the Canadian "county") for the Explorer table (column-oriented).

Metrics are the CD values behind the lenses (same formulas, see lenses.py), plus land area (sum of the CD's CSD land
areas, Census 2021 via ca_gazetteer) and density, land-cover shares averaged over the CD's hex samples (world.py
`pct`), and the CMA/CA the CD belongs to (ca_cma, by population share).
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .lenses import (AMENITIES_NOTE, BELONGING, CENSUS, COUNTY_LENSES, DISASTER_SINCE, DISASTERS_NOTE,
                     FAITH_CATEGORIES, FAITH_NOTE, RELIGION_LENSES, VINTAGE, WELLBEING_MEASURES, _rel_share,
                     amenities_by_county, cd_records, cd_shapes, cd_veterans, disasters_by_cd, dominant_tradition,
                     faith_county, health_by_cd, nearest_land, veterans_share)

REQUIRES = ["_world", "ca_boundaries", "ca_gazetteer", "ca_census2021", "ca_popest", "ca_cma", "ca_religion",
            "ca_health", "ca_disasters", "ca_low_income", "ca_life_expectancy"]
PRODUCES = ["counties.json"]

# Output key → lens id (lenses.COUNTY_LENSES); the lens supplies the formula and metadata.
METRICS = {
    "income": "income", "low_income": "low_income", "life_expectancy": "life_expectancy",
    "premature_mortality": "premature_mortality", "median_age": "age", "growth": "growth", "immigrants": "immigrants",
    "recent_immigrants": "recent_immigrants", "visible_minority": "visible_minority", "french_home": "french_home",
    "bachelors": "bachelors", "commute": "commute", "homeownership": "homeownership",
}
LAND = {  # output key → (world pct key, label, description)
    "forest": ("forest", "Forest", "Share of the CD's land covered by forest (NRCan 2020 land cover, NALCMS 1, 2, 5, 6)"),
    "crop": ("crop", "Cropland", "Share of the CD's land in cropland (NALCMS 15)"),
    "pasture": ("pasture", "Pasture", "Always 0: NALCMS has no pasture class (kept for the shared column set)"),
    "developed": ("developed", "Built-up", "Share of the CD's land that is urban/built-up (NALCMS 17, 2 km cells)"),
}
LAND_NOTE = (", averaged over the hex samples that fall in the CD (each hex's share counted once per sample). "
             "Null for small CDs that no sample hits.")


def _field(key, label, fmt, unit, higher_is, source, description):
    return {"key": key, "label": label, "format": fmt, "unit": unit, "higher_is": higher_is,
            "source": source, "description": description}


def _county_text(desc: str) -> str:
    """A lens description reworded for a single CD (drop the hex-weighting remarks)."""
    desc = re.sub(r",? of the census divisions in each hex, weighted by population", "", desc)
    return re.sub(r" A hex [^.]*\.", "", desc)


def fields() -> list[dict]:
    out = [
        _field("geoid", "CDUID", "text", None, "neutral", "ca_boundaries", "4-digit census division code (PRUID + CD)."),
        _field("name", "Census division", "text", None, "neutral", "ca_boundaries", "Census division name (2021)."),
        _field("state", "Province", "text", None, "neutral", "ca_boundaries", "Province/territory abbreviation."),
        _field("population", "Population", "int", "people", "neutral", CENSUS,
               "Census 2021 population (98-10-0022 total; 100% count, randomly rounded)."),
        _field("land_km2", "Land area", "km2", "km²", "neutral", "ca_gazetteer",
               "Land area: sum of the CD's census subdivisions' land area (Census 2021, 98-10-0002)."),
        _field("density", "Density", "float", "people / km²", "neutral", CENSUS,
               "Residents per km² of land: 2021 census population ÷ land area."),
    ]
    for key, lid in METRICS.items():
        meta = COUNTY_LENSES[lid][1]
        out.append(_field(key, meta["name"], meta["format"], meta["unit"], meta["higher_is"], meta["source"],
                          _county_text(meta["description"])))
    for key, (_, label, desc) in LAND.items():
        out.append(_field(key, label, "pct", "share of land", "neutral", "ca_landcover", desc + LAND_NOTE))
    out.append(_field("cbsa", "Metro area", "text", None, "neutral", "ca_cma",
                      "CMAUID of the census metropolitan area / census agglomeration holding at least half of the CD's "
                      "2021 population (StatCan 2021 delineation, 98-10-0003), kept only if cities.json has that id; "
                      "null otherwise."))
    out.append(_field("cell", "Map hex", "int", None, "neutral", "ca_boundaries",
                      "A representative Canadian land hex: the one nearest the CD's centre (centroid of its largest "
                      "boundary ring), in its own province where possible."))
    out.append(_field("low_income_2015", "Low income 2015", "pct", "residents in low income (LIM-AT), 2015", "bad",
                      "ca_low_income", "LIM-AT prevalence for income year 2015 (2016 Census, re-tabulated on 2021 "
                      "geography; 98-10-0103). Not lowered by pandemic benefits, unlike 2020."))
    out += community_fields()
    return out


def community_fields() -> list[dict]:
    """Faith, wellbeing, disaster and veteran columns, after `cell` (see docs/DATA_CONTRACTS.md counties.json)."""
    cats = "; ".join(f"{c['id']} = {c['name']}" for c in FAITH_CATEGORIES)
    out = [
        _field("faith", "Faith", "float", "residents with a religion, per 100", "neutral", "ca_religion",
               "Residents reporting any religion per 100 residents in private households (Census 2021, 98-10-0354). "
               + FAITH_NOTE),
        _field("faith_tradition", "Largest tradition", "text", None, "neutral", "ca_religion",
               f"The religious group with the most people in 2021 ({cats}). " + FAITH_NOTE),
        _field("amenities", "Wellbeing", "float", "index (100 = average CD)", "good", "ca_health",
               "Health and wellbeing index: 100 − 10 × the mean z-score of the CCHS 2023/2024 shares of adults with "
               + ", ".join(lab for _, lab in WELLBEING_MEASURES) + " (z against all CDs). " + AMENITIES_NOTE),
        _field("mhlth", "Fair/poor mental health", "pct", "adults 18+", "bad", "ca_health",
               "Share of adults rating their mental health fair or poor (CCHS 2023/2024, crude; the CD's health "
               "region, approximate mapping; province value where suppressed). Stands in for the US 'mental distress'."),
        _field("loneliness", "Weak community belonging", "pct", "adults 18+", "bad", "ca_health",
               "Share of adults whose sense of belonging to their local community is somewhat or very weak (1 − the "
               "CCHS 'somewhat/very strong' share; health region, approximate). Stands in for the US loneliness measure."),
        _field("disasters", "Disasters", "int", "natural disasters recorded", "bad", "ca_disasters",
               f"Natural-disaster events in the Canadian Disaster Database since {DISASTER_SINCE} whose recorded point "
               "falls in the CD. " + DISASTERS_NOTE),
        _field("veterans", "Veterans", "int", "people", "neutral", CENSUS,
               "Always null: census veteran counts are published for CMAs only (98-10-0142), not CDs."),
        _field("veterans_pct", "Veterans share", "pct", "of people 17+", "neutral", CENSUS,
               "Veterans among people 17+ in the CMA holding at least half of the CD's population (Census 2021, "
               "98-10-0142, CMAs/CAs only); null elsewhere. A CMA value, not the CD's own."),
        _field("armed_forces", "Armed forces", "int", "people", "neutral", CENSUS,
               "Always null: census counts of serving members are CMA-only."),
        _field("armed_forces_pct", "Armed forces share", "pct", "of people 17+", "neutral", CENSUS,
               "Currently serving CAF members (Regular + Reserve) among people 17+ in the CD's CMA (as veterans_pct)."),
        _field("disasters_province", "Province disasters", "int", "natural disasters recorded", "bad", "ca_disasters",
               f"Natural-disaster events in the Canadian Disaster Database since {DISASTER_SINCE} listing the CD's "
               "province (an event spanning provinces counts in each)."),
    ]
    for lid, (_, name, _, _, what) in RELIGION_LENSES.items():
        out.append(_field(lid, name, "pct", "share of residents", "neutral", "ca_religion",
                          f"Share of residents in private households reporting {what} Census 2021, 98-10-0354."))
    return out


def _round(v, fmt):
    if v is None:
        return None
    if fmt == "pct":
        return round(v, 4)
    if fmt in ("usd", "cad"):
        return round(v)
    return round(v, 1) if abs(v) < 1000 else round(v)


def build() -> None:
    world = load_interim("_world")
    cduids = world["counties"]
    bounds = {c["cduid"]: c for c in load_interim("ca_boundaries")["cds"]}
    abbr = {s["pruid"]: s["abbr"] for s in load_interim("ca_boundaries")["provinces"]}
    gaz = load_interim("ca_gazetteer")
    land_km2 = Counter()
    for c in gaz["csd"].values():
        if c.get("land_km2"):
            land_km2[c["cduid"]] += c["land_km2"]
    recs = cd_records(cduids)
    shapes, centres = cd_shapes()

    # CMA of each CD: the CMA/CA holding ≥ half its population (CSD 2021 pops from ca_cma).
    cma = load_interim("ca_cma")["cma"]
    in_cma = defaultdict(Counter)
    for u, m in cma.items():
        for csd, p in (m.get("csd_pop") or {}).items():
            in_cma[csd[:4]][u] += p or 0
    try:
        city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        city_ids = None

    def cma_of(g):
        top = in_cma[g].most_common(1)
        pop = recs[g]["pop"]
        if not top or not pop or top[0][1] < 0.5 * pop:
            return None
        return top[0][0] if city_ids is None or top[0][0] in city_ids else None

    pct, cover = world.get("pct"), world.get("cover")
    proj, grid, owner = MapProjection(**world["projection"]), HexGrid(**world["grid"]), world["owner"]
    state_idx = {p: k for k, p in enumerate(world["states"])}

    def rep_cell(g):
        if not centres.get(g):
            return None
        x, y = proj(*centres[g])
        c = nearest_land(grid, owner, max(grid.cell_at(x, y), 0), x, y, state_idx.get(g[:2], -1))
        return c if c >= 0 else None

    land_sum = [Counter() for _ in cduids]
    land_n = Counter()
    if pct and cover:
        for cell, s in enumerate(world["county_samples"]):
            if not s or not cover[cell] or owner[cell] < 0:
                continue
            for k in s:
                if k < 0:
                    continue
                land_n[k] += 1
                for key, (pk, _, _) in LAND.items():
                    land_sum[k][key] += pct[pk][cell]

    hd = load_interim_payload("ca_health")["data"]
    hv = health_by_cd(hd, cduids)
    amen, _ = amenities_by_county(hv, cduids)
    per_cd, per_pr, _ = disasters_by_cd(load_interim("ca_disasters")["cdd"], shapes)
    vet_cma, vets = cd_veterans(cduids)

    fs = fields()
    columns = [f["key"] for f in fs]
    fmt = {f["key"]: f["format"] for f in fs}
    rows = []
    for k, g in enumerate(cduids):
        r, b, h = recs[g], bounds.get(g, {}), hv[g]
        pop, area = r["pop"], land_km2.get(g)
        fc = faith_county(r["religion"])
        trad = dominant_tradition(fc["trad"]) if fc else None
        v = vets.get(vet_cma[g]) if vet_cma[g] else None
        bel = h.get(BELONGING)
        row = {
            "geoid": g, "name": b.get("name"), "state": abbr.get(g[:2]),
            "population": round(pop) if pop is not None else None,
            "land_km2": round(area, 1) if area else None,
            "density": round(pop / area, 1) if pop is not None and area else None,
            **{key: _round(COUNTY_LENSES[lid][0](r), fmt[key]) for key, lid in METRICS.items()},
            **{key: (round(land_sum[k][key] / land_n[k] / 100, 4) if land_n[k] else None) for key in LAND},
            "low_income_2015": _round(r["low_income_2015"], "pct"),
            "cbsa": cma_of(g),
            "cell": rep_cell(g),
            "faith": round(fc["faith"], 1) if fc else None,
            "faith_tradition": FAITH_CATEGORIES[trad]["id"] if trad is not None else None,
            "amenities": round(amen[g], 1) if amen.get(g) is not None else None,
            "mhlth": _round(h["perceived_mental_health_fair_or_poor"] / 100, "pct")
            if h.get("perceived_mental_health_fair_or_poor") is not None else None,
            "loneliness": _round(1 - bel / 100, "pct") if bel is not None else None,
            "disasters": per_cd.get(g, 0),
            "veterans": None,
            "veterans_pct": _round(veterans_share(v), "pct"),
            "armed_forces": None,
            "armed_forces_pct": _round(v["Currently serving member"] / v["Total - Military service status"], "pct")
            if v and v.get("Currently serving member") is not None and v.get("Total - Military service status") else None,
            "disasters_province": per_pr.get(g[:2], 0),
            **{lid: _round(_rel_share(key)(r), "pct") for lid, (key, *_) in RELIGION_LENSES.items()},
        }
        rows.append([row[c] for c in columns])

    write_web("counties.json", {"vintage": VINTAGE, "fields": fs, "columns": columns, "rows": rows})
    col = {c: i for i, c in enumerate(columns)}
    cnt = lambda c: sum(1 for row in rows if row[col[c]] is not None)  # noqa: E731
    print(f"    {len(rows)} CDs × {len(columns)} columns; non-null: population {cnt('population')}, income "
          f"{cnt('income')}, growth {cnt('growth')}, land_km2 {cnt('land_km2')}, cbsa {cnt('cbsa')}"
          f"{'' if city_ids is not None else ' (no cities.json: raw CMAUIDs)'}, cell {cnt('cell')}, faith "
          f"{cnt('faith')}, amenities {cnt('amenities')}, veterans_pct {cnt('veterans_pct')}, land shares "
          f"{sum(1 for k in range(len(rows)) if land_n[k])}")
