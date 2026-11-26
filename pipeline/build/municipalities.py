"""Municipalities = the 183 census subdivisions (CSDs) of the municipality tier.

The tier (ca_census2021 `csd_meta`, research/interim/csd_additions.md) is every CSD with at least 50,000 people in 2021
plus the 10 most populous CSDs of each province and territory, so the big suburban cities (Mississauga, Brampton,
Surrey, Laval, Oakville …) and every territorial capital (Iqaluit) are in. Every join is on the 7-digit CSDUID; names
are for display only (there are two North Vancouvers).

Each municipality gets a City-View-compatible record (the same fields as cities.json, see docs/DATA_CONTRACTS.md):

* position: the NRCan Geographical Names point linked to its CSDUID (cities.core_point), else the centroid of its
  2021 outline (ca_csd_points); its banner cell is the cell under that point, snapped to Canadian land.
* population: Census 2021 count (98-10-0002), growth 2016 → 2021 on 2021 boundaries (ranks and yields use it).
  `population_2025` / `pop_estimates` = StatCan's July 1 CSD estimates (17-10-0155, 2021 boundaries; latest years
  preliminary) when the ca_popest_csd interim is present, else null — never a projection of our own.
* yields / jobs / income: Census 2021 (residents, 98-10-0456 and 98-10-0057), computed by yields.economy() like the
  cities. Gold is the CSD's own estimated GDP 2024 (gdp_estimate.py, before roll-up): an ESTIMATE.
* `profile`: income, education, commuting, housing, age, immigrants, top birthplaces, visible minority, home
  language and religion (Census 2021 CSD tables; nulls stay null; long-form values are 25% sample estimates).
* `citizens`: the City View figure rows (citizens.py rules) from the CSD tables. Ages are the Census 2021 count (not
  the July 1 estimate the metros use) and the nativity row is null (the CSD place-of-birth table covers immigrants only).
* `immigration`: IRCC permanent-resident admissions and post-graduation work permits by calendar year. For the 9
  same-name pairs IRCC cannot tell apart, the municipality's own series is null and `combined` gives the pair's series.
* `districts`: districts.py's Business Counts rule applied to the CSD alone (an estimate; small towns get none).
* `cma`: the parent CMA/CA id (cities.json) or null; `core`: true for the municipality the CMA is named after (its
  banner yields to the metro banner at far zoom).
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import add_ranks, core_point, display_name, nearest_land
from .citizens import full_row
from .districts import (ALL_OWN, MIN_JOBS, TOP_INDUSTRIES, Metrics, _r, badge_district, badge_for, evaluate,
                        holds_state_capital, lq, wet_cities)
from .yields import census_jobs, census_profile, economy, gdp_profile

REQUIRES = ["_world", "_gdp_est", "ca_census2021", "ca_religion", "ca_immigration", "ca_business_counts",
            "ca_gazetteer", "ca_csd_points", "ca_popest_csd", "cities.json", "citizens.json", "world.json"]
PRODUCES = ["municipalities.json"]

NATIONAL_CAPITAL = "3506008"  # Ottawa (CSD)
TOP_N = 10  # per province: the ranking states.json `top_municipalities` mirrors
POP_NOTE = ("Census 2021 count. Statistics Canada's annual municipal population estimates (table 17-10-0155) are not "
            "in this build, so no 2025 figure is shown.")
POP_EST_NOTE = ("Population: Census 2021 count (used for ranks). The {y} figure is Statistics Canada's July 1 estimate "
                "(table 17-10-0155, 2021 boundaries; recent years are preliminary and get revised).")


def csd_estimates() -> tuple[dict, str | None]:
    """CSDUID → {year: estimate} from ca_popest_csd, and its latest year; ({}, None) if the interim is missing."""
    try:
        d = load_interim("ca_popest_csd")
    except FileNotFoundError:
        return {}, None
    return {u: r["pop"] for u, r in d["csds"].items()}, d["latest"]
RELIGIONS = [("christian", "Christian"), ("no_religion", "No religion"), ("muslim", "Muslim"), ("hindu", "Hindu"),
             ("sikh", "Sikh"), ("buddhist", "Buddhist"), ("jewish", "Jewish"),
             ("indigenous_spirituality", "Traditional (North American Indigenous) spirituality"),
             ("other_religions", "Other religions")]
COMMUTE = [("drove_alone", "Drive alone", ["Driver (only worker in vehicle)"], []),
           ("carpool", "Carpool", ["Car, truck or van"], ["Driver (only worker in vehicle)"]),
           ("transit", "Public transit", ["Public transit"], []),
           ("walk", "Walk", ["Walked"], []),
           ("bike", "Bicycle", ["Bicycle"], [])]


NAME_MATCH_KM = 30
CSD_TYPES = {"CY": "City", "DM": "District", "T": "Town", "TP": "Township", "RM": "Rural municipality",
             "MU": "Municipality", "C": "City", "V": "Ville", "VL": "Village", "CT": "Canton", "M": "Municipality"}


def _km(pt, cen) -> float:
    import math
    dy = (pt[1] - cen["lat"]) * 111.2
    dx = (pt[0] - cen["lon"]) * 111.2 * math.cos(math.radians(cen["lat"]))
    return math.hypot(dx, dy)


def _share(part, total, nd=4):
    return round(part / total, nd) if part is not None and total else None


def _first(d: dict | None, prefix: str):
    return next((v for k, v in (d or {}).items() if k.startswith(prefix)), None)


def commute_by_mode(geo: dict) -> dict:
    """CSD commuting is {duration: {mode: n}}; the CMA tables (and citizens.py) use {mode: {duration: n}}."""
    out: dict[str, dict] = {}
    for dur, modes in (geo.get("commuting") or {}).items():
        for mode, v in (modes or {}).items():
            out.setdefault(mode, {})[dur] = v
    return out


def citizens_geo(geo: dict) -> dict:
    """A CSD census record reshaped for citizens.full_row (no place-of-birth × status table: nativity stays null)."""
    age = geo.get("age") or {}
    return {
        "industry_occupation": geo.get("industry_occupation"),
        "education": geo.get("education"),
        "commuting": commute_by_mode(geo),
        "top_birth_countries": geo.get("top_birth_countries"),
        "_age": {"pop": age.get("Total - Age"), "0_14": age.get("0 to 14 years"), "15_64": age.get("15 to 64 years"),
                 "65p": age.get("65 years and over"), "median_age": age.get("Median age")},
    }


def profile(geo: dict | None, rel: dict | None) -> dict:
    geo = geo or {}
    inc = geo.get("income") or {}
    age = geo.get("age") or {}
    tot_age = age.get("Total - Age")
    edu = (geo.get("education") or {}).get("25 to 64 years") or {}
    e_tot = edu.get("Total - Highest certificate, diploma or degree")
    modes = commute_by_mode(geo)

    def mode(m):
        return (modes.get(m) or {}).get("Total - Commuting duration")

    c_tot = mode("Total - Main mode of commuting")
    commute = None
    if c_tot:
        shares = {}
        for key, _, plus, minus in COMMUTE:
            vals = [mode(x) for x in plus + minus]
            shares[key] = None if any(v is None for v in vals) else _share(
                sum(mode(x) for x in plus) - sum(mode(x) for x in minus), c_tot)
        commute = {"commuters": c_tot, "shares": shares,
                   "labels": {k: lab for k, lab, _, _ in COMMUTE},
                   "avg_minutes": (modes.get("Total - Main mode of commuting") or {}).get(
                       "Average commuting duration (in minutes)"),
                   "over_60_min": _share((modes.get("Total - Main mode of commuting") or {}).get("60 minutes and over"),
                                         c_tot)}
    h = geo.get("housing") or {}
    ten = h.get("Total - Housing indicators") or {}
    hh = ten.get("Total - Tenure")
    housing = None if not hh else {
        "households": hh,
        "owner": _share(ten.get("Owner"), hh), "renter": _share(ten.get("Renter"), hh),
        "unaffordable_pct": (h.get("Percent of households in unaffordable housing") or {}).get("Total - Tenure"),
        "core_need_pct": (h.get("Percent of households in core housing need") or {}).get("Total - Tenure"),
        "unsuitable_pct": (h.get("Percent of households in unsuitable housing") or {}).get("Total - Tenure"),
        "inadequate_pct": (h.get("Percent of households in inadequate housing") or {}).get("Total - Tenure"),
    }
    im = geo.get("immigration")
    immig = None
    if im:
        t = im.get("Total - Immigrant status and period of immigration")
        immig = {"total": t, "immigrants": im.get("Immigrants"), "recent_2016_2021": im.get("2016 to 2021"),
                 "non_permanent": im.get("Non-permanent residents"),
                 "immigrant_share": _share(im.get("Immigrants"), t),
                 "recent_share": _share(im.get("2016 to 2021"), t),
                 "non_permanent_share": _share(im.get("Non-permanent residents"), t)}
    vm = geo.get("visible_minority")
    vis = None
    if vm:
        t = vm.get("Total - Visible minority")
        groups = sorted(((k, v) for k, v in vm.items() if not k.startswith("Total") and k not in (
            "Not a visible minority", "Multiple visible minorities", "Visible minority, n.i.e.") and v is not None),
            key=lambda kv: -kv[1])
        vis = {"total": t, "share": _share(vm.get("Total visible minority population"), t),
               "top": [[k, v, _share(v, t)] for k, v in groups[:5] if v > 0]}
    lh = geo.get("language_home")
    lang = None
    if lh:
        t = lh.get("Total - Language spoken most often at home")
        lang = {"total": t, "english": _share(lh.get("English"), t), "french": _share(lh.get("French"), t),
                "non_official": _share(lh.get("Non-official language"), t),
                "multiple": _share(sum(v for k, v in lh.items() if " and " in k and v is not None), t)}
    religion = None
    if rel and rel.get("total"):
        t = rel["total"]
        religion = {"total": t, "groups": sorted(([k, lab, rel.get(k), _share(rel.get(k), t)]
                                                  for k, lab in RELIGIONS if rel.get(k)), key=lambda r: -r[2])}
    return {
        "income": {"median_household": _first(inc, "Median household total income (2020)"),
                   "median_household_after_tax": _first(inc, "Median household after-tax income (2020)"),
                   "median_household_2015": _first(inc, "Median household total income (2015)"),
                   "households": inc.get("Number of households (2021)"), "dollars": "2020 constant dollars"},
        "age": None if not tot_age else {"total": tot_age, "median": age.get("Median age"),
                                         "average": age.get("Average age"),
                                         "under_15": _share(age.get("0 to 14 years"), tot_age),
                                         "working_age": _share(age.get("15 to 64 years"), tot_age),
                                         "over_65": _share(age.get("65 years and over"), tot_age)},
        "education": None if not e_tot else {
            "adults_25_64": e_tot,
            "bachelors_plus": _share(edu.get("Bachelor\u2019s degree or higher"), e_tot),
            "postsecondary": _share(edu.get("Postsecondary certificate, diploma or degree"), e_tot),
            "no_certificate": _share(edu.get("No certificate, diploma or degree"), e_tot)},
        "commute": commute,
        "housing": housing,
        "immigrants": immig,
        "top_birth_countries": [list(x) for x in geo.get("top_birth_countries") or []] or None,
        "visible_minority": vis,
        "language_home": lang,
        "religion": religion,
    }


def yearly(months: list[str], series: list | None) -> dict | None:
    """Monthly IRCC counts → {year: sum}; a year with no row at all is null; None if the whole series is empty."""
    if not series or all(v is None for v in series):
        return None
    out: dict[str, int | None] = {}
    for m, v in zip(months, series):
        y = m[:4]
        if v is not None:
            out[y] = (out.get(y) or 0) + v
        else:
            out.setdefault(y, None)
    return out


def immigration_block(csd: str, im: dict, names: dict) -> dict:
    months = im["months"]
    pr, pg = im["pr_admissions_csd"], im["pgwp_csd"]
    groups = {}
    for key in set(pr.get("by_csd_group") or {}) | set(pg.get("by_csd_group") or {}):
        for part in key.split("+"):
            groups.setdefault(part, key)
    key = groups.get(csd)
    last = months[-1]
    out = {
        "pr_yearly": yearly(months, (pr["by_csd"] or {}).get(csd)),
        "pgwp_yearly": yearly(months, (pg["by_csd"] or {}).get(csd)),
        "months": [months[0], last],
        "partial_year": last[:4] if not last.endswith("-12") else None,
        "combined": None,
        "note": "IRCC open data, by intended destination (PR) or permit start (PGWP); counts rounded to 5, recent "
                "months preliminary; 0-5 counted as 0.",
    }
    if key:
        members = key.split("+")
        out["combined"] = {
            "members": members, "names": [names.get(m, m) for m in members],
            "pr_yearly": yearly(months, (pr.get("by_csd_group") or {}).get(key)),
            "pgwp_yearly": yearly(months, (pg.get("by_csd_group") or {}).get(key)),
            "note": "IRCC lists these same-name municipalities under one name, so only their combined series exists.",
        }
    return out


def districts_row(m: Metrics, csd: str, industries: dict, detail: list[str], wet: bool, muni: dict) -> dict | None:
    tot = m.total([csd])
    if tot["emp"] is None:
        return None
    total = tot["emp"]
    top = []
    for code in detail:
        v = m.industry([code], ALL_OWN, [csd])
        if v["emp"] < MIN_JOBS:
            continue
        ilq = lq(v["emp"], total, industries[code], m.us_emp)
        if ilq is None:
            continue
        top.append({"naics": code, "emp": v["emp"], "lq": _r(ilq, 2), "avg_pay": None, "oty_pct": None,
                    "suppressed": 0, "lower_bound": False})
    top.sort(key=lambda r: -r["lq"])
    dists = evaluate(m, [csd], total, wet, False)
    badge = badge_for(badge_district(dists), muni["capital"], holds_state_capital(muni))
    return {"emp": total, "avg_pay": None, "counties": None, "top": top[:TOP_INDUSTRIES], "districts": dists,
            "badge": badge, "bases": None, "universities": None}


def top_by_province(munis: list[dict], n: int = TOP_N) -> dict[str, list[str]]:
    """{abbr: [muni id, …]} the n most populous municipalities of each province (2021 count, ties by id)."""
    out: dict[str, list[dict]] = {}
    for mu in munis:
        out.setdefault(mu["state"], []).append(mu)
    return {k: [x["id"] for x in sorted(v, key=lambda x: (-x["population"], x["id"]))[:n]] for k, v in out.items()}


def build() -> None:
    world_i = load_interim("_world")
    est = load_interim("_gdp_est")
    census = load_interim("ca_census2021")
    rel = load_interim("ca_religion").get("csd") or {}
    im = load_interim("ca_immigration")
    pest, pest_year = csd_estimates()
    bc = load_interim_payload("ca_business_counts")["data"]
    gaz = load_interim("ca_gazetteer")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    citizens = json.loads((WEB_DATA / "citizens.json").read_text())
    world = json.loads((WEB_DATA / "world.json").read_text())
    proj, grid = MapProjection(**world_i["projection"]), HexGrid(**world_i["grid"])
    owner = world_i["owner"]
    abbr_of = gaz["pr_abbr"]
    state_index = {pr: i for i, pr in enumerate(world_i["states"])}
    city_by_id = {c["id"]: c for c in cities}
    meta = census["csd_meta"]
    names = {k: v["name"] for k, v in meta.items()}

    places = gaz["places"]
    by_csd: dict[str, list] = {}
    for p in places:
        if p.get("csduid"):
            by_csd.setdefault(p["csduid"], []).append(p)

    metrics = Metrics(bc["est_emp"]["csds"])
    titles = {k: v for k, v in bc["naics"].items() if k not in ("1", "2")}
    detail = [c for c in titles if len(c) == 3 and c != "221"]
    nat_ind = {c: metrics.us([c], ALL_OWN) for c in detail}
    national = citizens.get("national")

    centroids = load_interim("ca_csd_points")["points"]
    munis, unplaced, snapped, by_name = [], [], [], []
    # Same-name municipalities in one province (North Vancouver City / District, Langley City / Township) get their
    # census subdivision type in the name, so the banners and lists tell them apart.
    seen: dict[tuple, int] = {}
    for uid, mt in meta.items():
        seen[(mt["pr"], display_name(mt["name"]))] = seen.get((mt["pr"], display_name(mt["name"])), 0) + 1
    for uid, mt in sorted(meta.items()):
        pr = mt["pr"]
        abbr = abbr_of[pr]
        name = display_name(mt["name"])
        base_name = name
        if seen[(pr, name)] > 1:
            name = f"{name} ({CSD_TYPES.get((centroids.get(uid) or {}).get('type'), uid)})"
        pt = core_point(places, by_csd, uid, base_name, pr)
        cma = mt.get("cma")
        parent = city_by_id.get(cma) if cma else None
        cen = centroids.get(uid)
        if pt and pt[2] == "name" and cen and _km(pt, cen) > NAME_MATCH_KM:
            pt = None  # a same-named place elsewhere in the province
        if pt is None and parent and parent["name"] == base_name:
            x, y = parent["x"], parent["y"]  # the metro's core municipality: the metro's own CGN point
            by_name.append(name)
            pos_src = "metro core point (NRCan CGN)"
        elif pt:
            x, y = proj(pt[0], pt[1])
            pos_src = "NRCan CGN point " + ("linked to the CSD" if pt[2] == "csd" else "matched by name")
            if pt[2] == "name":
                by_name.append(name)
        elif cen:  # no CGN point linked to the CSD: the centroid of its outline (reported)
            x, y = proj(cen["lon"], cen["lat"])
            pos_src = "StatCan CSD outline centroid"
            unplaced.append(name)
        else:
            raise RuntimeError(f"cannot place municipality {uid} {name}")
        cell = grid.cell_at(x, y)
        if cell is None or cell < 0 or owner[cell] < 0:
            cell = nearest_land(grid, owner, max(cell or 0, 0), x, y, state_index.get(pr, -1))
            snapped.append(name)
        geo = census["csd"].get(uid) or {}
        jobs, employed = census_jobs(geo.get("industry_occupation"))
        econ = economy({"population": mt["pop"], "jobs": jobs, "employed": employed, "unemployment": None,
                        **census_profile(geo)},
                       gdp_profile(est.get("csd", {}).get(uid), est["year"]))
        pop16 = mt.get("pop_2016")
        mu = {
            "id": uid,
            "name": name,
            "full": f"{mt['name']}, {mt['cd_name'].strip()}, {abbr}",
            "muni": True,
            "kind": "municipality",
            "state": abbr,
            "states": [abbr],
            "cd": mt["cd"],
            "cd_name": " ".join(mt["cd_name"].split()),
            "cma": cma if parent else None,
            "cma_name": parent["name"] if parent else None,
            "cma_kind": parent["kind"] if parent else None,
            "core": bool(parent) and parent["name"] == base_name,
            "metro": False,
            "capital": uid == NATIONAL_CAPITAL,
            "x": round(x, 1),
            "y": round(y, 1),
            "lon": round(proj.inverse(x, y)[0], 5),
            "lat": round(proj.inverse(x, y)[1], 5),
            "pos_src": pos_src,
            "cell": cell,
            "footprint": [cell],
            "counties": [mt["cd"]],
            **econ,
            "population_year": 2021,
            "population_2016": pop16,
            "population_2025": (pest.get(uid) or {}).get("2025"),
            "population_est_year": pest_year if (pest.get(uid) or {}).get(pest_year) is not None else None,
            "pop_estimates": pest.get(uid),
            "population_note": POP_EST_NOTE.format(y=pest_year) if (pest.get(uid) or {}).get(pest_year) is not None
            else POP_NOTE,
            "growth": round(mt["pop"] / pop16 - 1, 4) if pop16 and mt["pop"] else None,
            "growth_years": [2016, 2021],
            "pop_series": {"2016": pop16, "2021": mt["pop"]} if pop16 else {"2021": mt["pop"]},
            "dwellings": mt.get("dwellings"),
            "land_km2": mt.get("land_km2"),
            "density": round(mt["pop"] / mt["land_km2"], 1) if mt.get("land_km2") else None,
            "gdp_calibrated": False,
            "gdp_note": "ESTIMATE: the municipality's share of its province's GDP by industry (Census workers by "
                        "residence blended with Business Counts), raked to the published metro GDP; see the Almanac.",
            "profile": profile(geo, rel.get(uid)),
            "citizens": full_row(citizens_geo(geo), pr, national) if geo else None,
            "immigration": immigration_block(uid, im, names),
        }
        munis.append(mu)

    best_core: dict[str, dict] = {}
    for mu in munis:  # one core per metro (Moncton City, not Moncton Parish)
        if mu["core"] and (mu["cma"] not in best_core or mu["population"] > best_core[mu["cma"]]["population"]):
            best_core[mu["cma"]] = mu
    for mu in munis:
        mu["core"] = mu["core"] and best_core.get(mu["cma"]) is mu
    wet = wet_cities(munis, world_i, world)
    for mu in munis:
        mu["districts"] = districts_row(metrics, mu["id"], nat_ind, detail, mu["id"] in wet, mu)
    munis.sort(key=lambda c: -c["population"])
    add_ranks(munis)
    tops = top_by_province(munis)
    doc = {
        "version": 1,
        "vintage": "Census of Population 2021 (census subdivisions); IRCC open data to "
                   f"{im['months'][-1]}; GDP {est['year']} ESTIMATE",
        "rule": "Every CSD with at least 50,000 people in 2021 plus the 10 most populous CSDs of each province and "
                "territory (Statistics Canada 98-10-0002).",
        "population_note": POP_NOTE,
        "citizens_rows": {"age": "Residents by age (Census 2021 count)",
                          "nativity": "Not published by place of birth and immigrant status for municipalities"},
        "top_by_province": tops,
        "municipalities": munis,
    }
    write_web("municipalities.json", doc)
    print(f"    {len(munis)} municipalities ({sum(m['core'] for m in munis)} metro cores, "
          f"{sum(m['cma'] is None for m in munis)} outside any CMA/CA); population 2021 "
          f"{sum(m['population'] for m in munis):,}; with GDP {sum(m['gdp'] is not None for m in munis)}, "
          f"districts {sum(bool(m['districts'] and m['districts']['districts']) for m in munis)}")
    for label, items in (("placed by CGN name match", by_name),
                         ("placed at the centroid of their CSD outline (no CGN point)", unplaced),
                         ("snapped off water/foreign cells", snapped)):
        if items:
            print(f"    {len(items)} {label}: {', '.join(items[:8])}{' …' if len(items) > 8 else ''}")


# ---------------------------------------------------------------------------------------------- check


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "municipalities.json"
    if not p.exists():
        return [("NOTE", "municipalities.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"municipalities.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text())
    except ValueError as exc:
        return [("FAIL", f"municipalities.json: invalid JSON ({exc})")]
    munis = doc.get("municipalities") if isinstance(doc, dict) else None
    if not isinstance(munis, list) or not munis:
        return [("FAIL", "municipalities.json: 'municipalities' must be a non-empty list")]
    ncell = None
    wp = web_dir / "world.json"
    if wp.exists():
        g = json.loads(wp.read_text())["grid"]
        ncell = g["cols"] * g["rows"]
    city_ids = None
    cp = web_dir / "cities.json"
    if cp.exists():
        city_ids = {c["id"] for c in json.loads(cp.read_text())}
    ids = [m.get("id") for m in munis]
    if len(set(ids)) != len(ids):
        bad("duplicate ids")
    if city_ids and set(ids) & city_ids:
        bad("ids collide with cities.json ids")
    need = ("id", "name", "state", "cd", "cma", "x", "y", "cell", "population", "yields", "jobs", "profile",
            "immigration", "ranks", "peers")
    for m in munis:
        mid = m.get("id")
        if not (isinstance(mid, str) and len(mid) == 7 and mid.isdigit()):
            bad(f"id {mid!r} is not a 7-digit CSDUID")
            continue
        miss = [k for k in need if k not in m]
        if miss:
            bad(f"{mid}: missing {miss}")
            continue
        if m["cd"] != mid[:4]:
            bad(f"{mid}: cd {m['cd']} is not the CSDUID prefix")
        if not isinstance(m["population"], int) or m["population"] <= 0:
            bad(f"{mid}: population must be a positive int")
        if ncell is not None and not (isinstance(m["cell"], int) and 0 <= m["cell"] < ncell):
            bad(f"{mid}: cell {m['cell']} out of range")
        if m["cma"] is not None and city_ids is not None and m["cma"] not in city_ids:
            bad(f"{mid}: parent {m['cma']} not in cities.json")
        if m.get("gdp") is not None and "ESTIMATE" not in (m.get("gdp_note") or ""):
            bad(f"{mid}: GDP without an ESTIMATE label")
        for k, v in (m.get("yields") or {}).items():
            if v is not None and v < 0:
                bad(f"{mid}: negative yield {k}")
        imm = m["immigration"]
        if imm.get("combined") and imm.get("pr_yearly") is not None:
            bad(f"{mid}: combined same-name pair must have a null own PR series")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    tops = doc.get("top_by_province") or {}
    by_id = {m["id"]: m for m in munis}
    for abbr, lst in tops.items():
        pops = [by_id[i]["population"] for i in lst if i in by_id]
        if len(pops) != len(lst) or pops != sorted(pops, reverse=True):
            bad(f"top_by_province {abbr}: unknown ids or not sorted by population")
    if len(tops) != 13:
        bad(f"top_by_province has {len(tops)} provinces/territories, expected 13")
    must = {"3524001": "Oakville", "3521005": "Mississauga", "3521010": "Brampton", "6204003": "Iqaluit",
            "5915004": "Surrey", "2465005": "Laval"}
    absent = [n for i, n in must.items() if i not in by_id]
    if absent:
        bad(f"required municipalities missing: {absent}")
    on = tops.get("ON") or []
    for i in ("3521005", "3521010"):
        if i not in on:
            bad(f"ON top {TOP_N} lacks {must[i]}")
    sp = web_dir / "states.json"
    if sp.exists():
        for s in json.loads(sp.read_text()):
            got = [t.get("id") for t in s.get("top_municipalities") or []]
            if got != tops.get(s.get("abbr"), []):
                bad(f"states.json {s.get('abbr')} top_municipalities {got[:3]}… differ from top_by_province")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    n = len(munis)
    have = lambda f: sum(1 for m in munis if f(m))  # noqa: E731
    out.append(("PASS", f"municipalities.json: {n} municipalities, {have(lambda m: m['cma'])} in a CMA/CA, "
                        f"{have(lambda m: m.get('core'))} metro cores; 13 province top-{TOP_N} lists"))
    out.append(("NOTE", f"municipalities.json coverage: income {have(lambda m: m['median_income'] is not None)}, "
                        f"GDP est. {have(lambda m: m.get('gdp') is not None)}, citizens "
                        f"{have(lambda m: m.get('citizens'))}, religion "
                        f"{have(lambda m: m['profile'].get('religion'))}, PR series "
                        f"{have(lambda m: m['immigration'].get('pr_yearly'))} (+"
                        f"{have(lambda m: m['immigration'].get('combined'))} combined pairs), districts "
                        f"{have(lambda m: m.get('districts') and m['districts']['districts'])} of {n}"))
    return out
