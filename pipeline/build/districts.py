"""Districts: real industry specialisation (Canadian Business Counts) as strategy-game districts, per CMA/CA and per
census division.

Statistics Canada's Canadian Business Counts (table 33-10-1176, `ca_business_counts`) give establishments by
employment-size class and NAICS (2-3 digit) for every census subdivision. Jobs are an ESTIMATE: establishments x
size-class midpoint (`est_emp`), establishment-based (head-office bias: Calgary's oil companies), so only relative
shares are meaningful. A city's jobs are the sum of its member CSDs (ca_cma `csds`, for CMAs and CAs alike), a census
division's the sum of its CSDs, and the nation's the sum of all CSDs. Nothing is suppressed (`suppressed` is always 0).

Location quotient (LQ) = (city jobs in the district's industries / city jobs in all industries) / (same for Canada).

Rule (published as `rule`): as upstream usaciv. A district appears when its LQ >= MIN_LQ with >= MIN_JOBS jobs or
MIN_SHARE of the city's jobs ("broad"), or when one of its specialities has LQ >= SPECIALTY_LQ with enough jobs
("specialty"). Ranked by strength = jobs above the national norm; up to MAX_PER_CITY. Harbor needs water. Canadian
public administration has no defence code: in cities with a Canadian Armed Forces base (ca_military) federal public
administration (NAICS 911) counts as the Encampment and not the Government plaza. The badge follows the strongest
district (or an extreme one). Universities (ca_universities, tri-agency research funding) are attached to the nearest
city and named in a College town badge.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["ca_business_counts", "ca_cma", "ca_universities", "ca_military", "_world", "cities.json", "world.json"]
PRODUCES = ["districts.json"]

MIN_LQ = 1.25
MIN_JOBS = 1000
MIN_SHARE = 0.01
SPECIALTY_LQ = 3.0
SPECIALTY_JOBS = 5000
SPECIALTY_SHARE = 0.005
MAX_PER_CITY = 5
TOP_INDUSTRIES = 8
ALL_OWN = [0]          # Business Counts have no ownership split (kept for the contract shape)
BADGE_LQ = 6.0
BADGE_SHARE = 0.03
COLLEGE_SHARE = 0.15
BASE_KM = 40           # a CAF base within this distance of a city footprint hex makes 911 its Encampment
UNIV_KM = 40           # universities attach to the nearest city within this distance

RULE_TEXT = (
    f"Jobs are an estimate: Statistics Canada Business Counts establishments times the midpoint of their employment "
    f"size class, summed over the city's census subdivisions. A district appears when the jobs in its industries have "
    f"a location quotient (the city's share of jobs in them divided by Canada's share) of at least {MIN_LQ:g} and "
    f"number at least {MIN_JOBS:,} or {MIN_SHARE:.0%} of the city's jobs, or when one of its listed specialities has a "
    f"location quotient of at least {SPECIALTY_LQ:g} with at least {SPECIALTY_JOBS:,} jobs or {SPECIALTY_SHARE:.1%} "
    f"of the city's jobs (and never fewer than {MIN_JOBS:,}). Districts are ranked by jobs above the national norm "
    f"(jobs minus jobs divided by the quotient); up to {MAX_PER_CITY} per city. A Harbour also needs a city hex on or "
    f"next to water or a mapped river. Federal public administration counts as an Encampment in cities within "
    f"{BASE_KM} km of a Canadian Armed Forces base, else in the Government plaza. The city type is named after the "
    f"strongest district, or after a district with a quotient of at least {BADGE_LQ:g} and {BADGE_SHARE:.0%} of the "
    f"city's jobs; 'Capital city' goes only to Ottawa - Gatineau and 'Seat of government' to provincial and "
    f"territorial capitals. Establishment counts place head-office jobs where the head office is (Calgary's oil "
    f"companies), so treat the figures as indicative."
)


def _d(id, name, color, naics, own, sub, badge, labels, description, caveat=None):
    return {
        "id": id, "name": name, "icon": "d-" + id.replace("_", "-"), "color": color, "naics": naics, "own": own,
        "sub": sub, "badge": {"id": badge[0], "label": badge[1], "labels": labels},
        "description": description, "caveat": caveat,
    }


CATALOG = [
    _d("campus", "Campus", "#4a7bd0", ["541", "518", "513", "334", "611"], ALL_OWN,
       {"541": "Professional, scientific & tech services", "518": "Data processing & hosting",
        "513": "Software & publishing", "334": "Computer & electronics makers", "611": "Universities & colleges"},
       ("scientific", "Knowledge city"),
       {"541": "Tech city", "518": "Tech city", "513": "Tech city", "334": "Tech city", "611": "College town"},
       "Knowledge work: professional, scientific and technical services (incl. computer systems design and R&D), "
       "data hosting, software and publishing, computer and electronics manufacturing (also in the Industrial zone), and education.",
       "NAICS 541 also holds law, accounting and engineering firms (4-digit codes are not kept)."),
    _d("commercial_hub", "Commercial hub", "#d0a23a", ["52"], ALL_OWN,
       {"523": "Securities & investment", "524": "Insurance", "522": "Banking & credit"},
       ("commercial", "Finance city"), {"523": "Finance capital", "524": "Insurance city", "522": "Banking city"},
       "Finance and insurance: banks and credit unions, securities and investment, insurers."),
    _d("industrial_zone", "Industrial zone", "#c2643a", ["31-33", "211", "212", "213"], ALL_OWN,
       {"336": "Transportation equipment (autos, aerospace)", "334": "Electronics", "325": "Chemicals & pharma",
        "324": "Oil refining", "331": "Primary metals", "321": "Wood products", "322": "Pulp & paper",
        "311": "Food processing", "211": "Oil & gas", "213": "Oil & mining services", "212": "Mining"},
       ("industrial", "Factory town"),
       {"336": "Motor city", "334": "Electronics city", "325": "Chemical city", "324": "Refinery town",
        "331": "Steel town", "321": "Mill town", "322": "Paper town", "311": "Food town", "211": "Oil town",
        "213": "Oil town", "212": "Mining town"},
       "Manufacturing plus oil and gas extraction, mining and their support services."),
    _d("harbor", "Harbour", "#2f8fb0", ["483", "488"], ALL_OWN,
       {"483": "Shipping lines", "488": "Port & transport services"},
       ("maritime", "Port city"), {"483": "Port city", "488": "Port city"},
       "Water transport and transport support (port and harbour services, cargo handling, pilots).",
       "Only for cities with a hex on or next to water or a mapped river. NAICS 488 also holds airport and rail support."),
    _d("theater_square", "Theater square", "#a15bc4", ["711", "512", "516"], ALL_OWN,
       {"711": "Performing arts & sports", "512": "Film & recording", "516": "Broadcasting"},
       ("cultural", "Arts city"), {"711": "Arts city", "512": "Film capital", "516": "Media city"},
       "Culture and media: theatres, festivals, spectator sports, film and music studios, broadcasters."),
    _d("entertainment_complex", "Entertainment complex", "#d0508a", ["713", "721"], ALL_OWN,
       {"713": "Amusement, gambling & recreation", "721": "Hotels & resorts"},
       ("entertainment", "Resort city"), {"713": "Resort city", "721": "Resort city"},
       "Leisure: amusement, casinos, golf, ski and fitness, plus hotels and resorts."),
    _d("aerodrome", "Aerodrome", "#6a8fb8", ["481"], ALL_OWN,
       {"481": "Airlines"},
       ("aviation", "Air hub"), {"481": "Air hub"},
       "Aviation: scheduled and charter air transport (aerospace manufacturing is inside NAICS 336, Industrial zone).",
       "Airport services are in NAICS 488 (Harbour)."),
    _d("government_plaza", "Government plaza", "#8a9a5b", ["911", "912", "914", "919"], ALL_OWN,
       {"911": "Federal government", "912": "Provincial government", "914": "Indigenous government",
        "919": "International bodies"},
       ("governmental", "Government town"),
       {"911": "Government town", "912": "Government town", "914": "Government town", "919": "Government town"},
       "Federal, provincial/territorial, Indigenous and international public administration. Municipal "
       "government is in every city and is left out.",
       "In cities near a Canadian Armed Forces base, federal administration (911) counts as the Encampment instead."),
    _d("encampment", "Encampment", "#8a4a3a", ["911"], ALL_OWN,
       {"911": "Defence & federal establishments"},
       ("militaristic", "Military town"), {"911": "Military town"},
       "Federal public administration in cities hosting a Canadian Armed Forces base (navy cities: 'Navy town').",
       "Business Counts have no defence code: this is all federal administration establishments, and uniformed "
       "members are not counted by size class reliably (see the Military layer)."),
    _d("aqueduct", "Aqueduct & dam", "#3aa0a0", ["22"], ALL_OWN,
       {"221": "Power, gas & water utilities"},
       ("utility", "Utility town"), {"221": "Power town"},
       "Utilities: electric power generation and distribution, natural gas distribution, water and sewage."),
    _d("medical_center", "Medical centre", "#d05050", ["621", "622"], ALL_OWN,
       {"622": "Hospitals", "621": "Clinics & ambulatory care"},
       ("medical", "Hospital town"), {"622": "Hospital town", "621": "Hospital town"},
       "Health care: hospitals, doctors' and dentists' offices, labs and home care."),
]
BY_ID = {d["id"]: d for d in CATALOG}
IDS = [d["id"] for d in CATALOG]


class Metrics:
    """Adds up Business Counts estimated employment over sets of CSDs."""

    def __init__(self, est_csds: dict):
        self.e = est_csds
        self.nat: dict[str, int] = {}
        for row in est_csds.values():
            for k, v in row.items():
                self.nat[k] = self.nat.get(k, 0) + v
        self.us_emp = self.nat.get("1", 0)
        self.us_wages = None

    def total(self, csds: list[str]) -> dict:
        known = [c for c in csds if c in self.e]
        emp = sum(self.e[c].get("1", 0) for c in known)
        return {"emp": emp if known and emp else None, "wages": None, "known": len(known)}

    def industry(self, codes, own, csds) -> dict:
        emp = sum(self.e[c].get(k, 0) for c in csds if c in self.e for k in codes)
        return {"emp": emp, "wages": None, "chg": None, "suppressed": 0}

    def us(self, codes, own) -> int:
        return sum(self.nat.get(k, 0) for k in codes)


def _r(x, nd=3):
    return None if x is None else round(x, nd)


def lq(emp, total, us_emp, us_total):
    if emp is None or not total or not us_emp or not us_total:
        return None
    return (emp / total) / (us_emp / us_total)


def excess(emp, q) -> float:
    return emp * (1 - 1 / q) if emp and q and q > 1 else 0.0


def evaluate(m: Metrics, fips: list[str], total, wet: bool = True, base: bool = False) -> list[dict]:
    """Every district that passes the rule for this set of CSDs, strongest first (max MAX_PER_CITY)."""
    out = []
    if not total:
        return out
    for d in CATALOG:
        if d["id"] == "harbor" and not wet:
            continue
        if d["id"] == "encampment" and not base:
            continue
        naics, subs_codes = d["naics"], list(d["sub"])
        if d["id"] == "government_plaza" and base:
            naics = [c for c in naics if c != "911"]
            subs_codes = [c for c in subs_codes if c != "911"]
        v = m.industry(naics, d["own"], fips)
        if not v["emp"]:
            continue
        dlq = lq(v["emp"], total, m.us(naics, d["own"]), m.us_emp)
        share = v["emp"] / total
        broad = dlq is not None and dlq >= MIN_LQ and (v["emp"] >= MIN_JOBS or share >= MIN_SHARE)
        subs = []
        for code in subs_codes:
            s = m.industry([code], d["own"], fips)
            if s["emp"] < MIN_JOBS:
                continue
            slq = lq(s["emp"], total, m.us([code], d["own"]), m.us_emp)
            if slq is not None and slq > 1:
                subs.append((code, slq, s["emp"], excess(s["emp"], slq), False))
        special = [x for x in subs if x[1] >= SPECIALTY_LQ
                   and (x[2] >= SPECIALTY_JOBS or x[2] >= SPECIALTY_SHARE * total)]
        best_sub = max(special or subs, key=lambda x: x[3], default=None)
        specialty = bool(special)
        if not (broad or specialty):
            continue
        strength = max(excess(v["emp"], dlq) if broad else 0, best_sub[3] if specialty else 0)
        out.append({
            "id": d["id"], "lq": _r(dlq, 2), "emp": v["emp"], "share": _r(share, 4), "avg_pay": None,
            "sub": best_sub[0] if best_sub else None, "sub_lq": _r(best_sub[1], 2) if best_sub else None,
            "sub_emp": best_sub[2] if best_sub else None,
            "sub_lower_bound": False if best_sub else None,
            "via": "broad" if broad else "specialty", "strength": round(strength),
            "suppressed": 0, "lower_bound": False,
        })
    out.sort(key=lambda r: -r["strength"])
    return out[:MAX_PER_CITY]


def badge_district(dists: list[dict]) -> dict | None:
    """The district the city type is named after: the strongest, unless a listed district is extreme."""
    if not dists:
        return None
    extreme = [d for d in dists if d["lq"] is not None and d["lq"] >= BADGE_LQ and (d["share"] or 0) >= BADGE_SHARE]
    return max(extreme, key=lambda d: d["strength"]) if extreme else dists[0]


# Provincial / territorial capitals (CMA/CA name, province): 'Seat of government' goes only to these.
PROV_CAPITALS = [("Victoria", "BC"), ("Edmonton", "AB"), ("Regina", "SK"), ("Winnipeg", "MB"), ("Toronto", "ON"),
                 ("Québec", "QC"), ("Fredericton", "NB"), ("Halifax", "NS"), ("Charlottetown", "PE"),
                 ("St. John's", "NL"), ("Whitehorse", "YT"), ("Yellowknife", "NT"), ("Iqaluit", "NU")]


def holds_state_capital(city: dict) -> bool:
    return any(city.get("name") == n and p in (city.get("states") or []) for n, p in PROV_CAPITALS)


def badge_for(best: dict | None, capital: bool = False, state_capital: bool = False, navy: bool = False) -> dict | None:
    if not best:
        return None
    d = BY_ID[best["id"]]
    sub = best["sub"]
    use_sub = sub is not None and best["sub_lq"] is not None and best["sub_lq"] >= SPECIALTY_LQ
    label = d["badge"]["labels"].get(sub, d["badge"]["label"]) if use_sub else d["badge"]["label"]
    if capital and d["id"] == "government_plaza":
        label = "Capital city"
    elif d["id"] == "government_plaza" and state_capital:
        label = "Seat of government"
    elif d["id"] == "encampment" and navy:
        label = "Navy town"
    if use_sub:
        text = f"{d['sub'][sub]}: {best['sub_lq']:.1f}× the national share of jobs (estimate)"
    else:
        text = f"{d['name']}: {best['lq']:.1f}× the national share of jobs (estimate)"
    return {"id": d["badge"]["id"], "label": label, "district": d["id"], "text": text, "basis": "business_counts"}


def wet_cities(cities: list[dict], world_i: dict, world: dict) -> set[str]:
    """Ids of cities with a footprint hex on or next to water, or on a mapped river."""
    grid = HexGrid(**world_i["grid"])
    water = world_i["water"]
    river_cells = set()
    for r in world.get("rivers") or []:
        pts = r.get("pts") or []
        for i in range(0, len(pts) - 2, 2):
            x0, y0, x1, y1 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
            n = max(1, int(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / 4))
            for k in range(n + 1):
                c = grid.cell_at(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
                if c is not None and 0 <= c < len(water):
                    river_cells.add(c)
    out = set()
    for c in cities:
        cells = c.get("footprint") or ([c["cell"]] if c.get("cell") is not None else [])
        for cell in cells:
            if cell in river_cells or any(water[n] > 0 for n in [cell, *grid.neighbours(cell)]):
                out.add(c["id"])
                break
    return out


def _near(cities, grid, x, y, km):
    """Id of the city with a footprint hex centre nearest (x, y) within km, else None."""
    best, bd = None, km
    for c in cities:
        pts = [grid.center(*grid.col_row(k)) for k in (c.get("footprint") or [])] or [(c["x"], c["y"])]
        dd = min(math.hypot(px - x, py - y) for px, py in pts)
        if dd <= bd:
            best, bd = c["id"], dd
    return best


def build() -> None:
    payload = load_interim_payload("ca_business_counts")
    bc = payload["data"]
    cma = load_interim("ca_cma")["cma"]
    world_i = load_interim("_world")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    world = json.loads((WEB_DATA / "world.json").read_text())
    proj, grid = MapProjection(**world_i["projection"]), HexGrid(**world_i["grid"])
    m = Metrics(bc["est_emp"]["csds"])
    titles = {k: v for k, v in bc["naics"].items() if k not in ("1", "2")}
    wet = wet_cities(cities, world_i, world)

    bases: dict[str, list[str]] = {}
    for b in load_interim("ca_military").get("bases") or []:
        if b.get("lat") is None:
            continue
        cid = _near(cities, grid, *proj(b["lon"], b["lat"]), BASE_KM)
        if cid:
            bases.setdefault(cid, []).append(b.get("component") or "")
    univs: dict[str, list[dict]] = {}
    for u in load_interim("ca_universities")["institutions"].values():
        if u.get("lat") is None:
            continue
        cid = _near(cities, grid, *proj(u["lon"], u["lat"]), UNIV_KM)
        if cid:
            univs.setdefault(cid, []).append(u)

    detail = [c for c in titles if len(c) == 3 and c != "221"]
    industries = {c: {"title": titles[c], "us_emp": m.us([c], ALL_OWN)} for c in titles}

    out_cities: dict[str, dict | None] = {}
    for c in cities:
        csds = (cma.get(c["id"]) or {}).get("csds") or []
        tot = m.total(csds)
        if tot["emp"] is None:
            out_cities[c["id"]] = None
            continue
        total = tot["emp"]
        top = []
        for code in detail:
            v = m.industry([code], ALL_OWN, csds)
            if v["emp"] < MIN_JOBS:
                continue
            ilq = lq(v["emp"], total, industries[code]["us_emp"], m.us_emp)
            if ilq is None:
                continue
            top.append({"naics": code, "emp": v["emp"], "lq": _r(ilq, 2), "avg_pay": None, "oty_pct": None,
                        "suppressed": 0, "lower_bound": False})
        top.sort(key=lambda r: -r["lq"])
        base = c["id"] in bases
        dists = evaluate(m, csds, total, c["id"] in wet, base)
        best = badge_district(dists)
        badge = badge_for(best, bool(c.get("capital")), holds_state_capital(c),
                          navy="navy" in bases.get(c["id"], []))
        ul = sorted(univs.get(c["id"], []), key=lambda u: -(u.get("triagency_cad") or 0))
        if badge and best["id"] == "campus" and best.get("sub") == "611" and ul:
            badge["text"] = f"{ul[0]['name']}: " + badge["text"]
        out_cities[c["id"]] = {
            "emp": total, "avg_pay": None, "counties": [tot["known"], len(csds)],
            "top": top[:TOP_INDUSTRIES], "districts": dists, "badge": badge,
            "bases": sorted(set(bases.get(c["id"], []))) or None,
            "universities": [{"name": u["name"], "u15": bool(u.get("u15")), "triagency_cad": u.get("triagency_cad")}
                             for u in ul] or None,
        }

    by_cd: dict[str, list[str]] = {}
    for csd in m.e:
        by_cd.setdefault(csd[:4], []).append(csd)
    out_counties = {}
    for cd, csds in sorted(by_cd.items()):
        t = m.total(csds)["emp"]
        if not t:
            continue
        dists = evaluate(m, csds, t, True, False)
        out_counties[cd] = {"emp": t, "districts": [[d["id"], d["lq"], d["emp"]] for d in dists]}

    doc = {
        "version": 1,
        "vintage": f"Statistics Canada Canadian Business Counts {bc['ref_date']} (estimated employment)",
        "year": int(bc["ref_date"][:4]),
        "sources": ["ca_business_counts", "ca_cma", "ca_universities", "ca_military"],
        "rule": {"min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE, "specialty_lq": SPECIALTY_LQ,
                 "specialty_jobs": SPECIALTY_JOBS, "specialty_share": SPECIALTY_SHARE,
                 "max_per_city": MAX_PER_CITY, "harbor_needs_water": True, "badge_lq": BADGE_LQ,
                 "badge_share": BADGE_SHARE, "college_share": COLLEGE_SHARE, "base_km": BASE_KM, "text": RULE_TEXT,
                 "county_note": "Census-division districts use the same rule without the Harbour water test or "
                                "the Encampment (federal administration stays in the Government plaza)."},
        "catalog": [dict(d, naics=list(d["naics"])) for d in CATALOG],
        "industries": industries,
        "national": {"emp": m.us_emp, "avg_pay": None},
        "cities": out_cities,
        "counties": out_counties,
    }
    write_web("districts.json", doc)


# ---------------------------------------------------------------------------------------------- check


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "districts.json"
    if not p.exists():
        return [("NOTE", "districts.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"districts.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text())
    except ValueError as exc:
        return [("FAIL", f"districts.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "districts.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "rule", "catalog", "industries", "national", "cities", "counties"):
        if k not in doc:
            bad(f"missing key {k!r}")
    if out:
        return out
    sp = web_dir / "sources.json"
    if sp.exists() and isinstance(doc["sources"], list):
        try:
            known = {x.get("id") for x in json.loads(sp.read_text()) if isinstance(x, dict)}
        except (ValueError, AttributeError):
            known = None
        if known is not None and set(doc["sources"]) - known:
            out.append(("WARN", f"districts.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if not isinstance(doc["sources"], list) or not doc["sources"]:
        bad("sources must be a non-empty list")
    if not isinstance(doc["rule"], dict) or not isinstance(doc["rule"].get("text"), str):
        bad("rule.text missing")
    cat = doc["catalog"]
    ids = [d.get("id") for d in cat] if isinstance(cat, list) else []
    if ids != IDS:
        bad(f"catalog ids {ids} != {IDS}")
    for d in cat if isinstance(cat, list) else []:
        for k in ("name", "icon", "color", "naics", "own", "sub", "badge", "description"):
            if k not in d:
                bad(f"catalog {d.get('id')}: missing {k!r}")
    industries = doc["industries"] if isinstance(doc["industries"], dict) else {}
    cities_path = web_dir / "cities.json"
    city_ids = None
    if cities_path.exists():
        try:
            city_ids = {c.get("id") for c in json.loads(cities_path.read_text()) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            city_ids = None
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    if city_ids is not None:
        missing = city_ids - set(cities)
        extra = set(cities) - city_ids
        if missing:
            bad(f"{len(missing)} cities.json ids missing, e.g. {sorted(missing)[:3]}")
        if extra:
            bad(f"{len(extra)} ids not in cities.json, e.g. {sorted(extra)[:3]}")
    n_null = n_badge = n_lower = 0
    counts = {i: 0 for i in IDS}
    for cid, row in cities.items():
        if row is None:
            n_null += 1
            continue
        if not isinstance(row.get("emp"), (int, float)) or row["emp"] <= 0:
            bad(f"city {cid}: emp must be a positive number")
        dl = row.get("districts")
        if not isinstance(dl, list) or len(dl) > MAX_PER_CITY:
            bad(f"city {cid}: districts must be a list of at most {MAX_PER_CITY}")
            continue
        for d in dl:
            if d.get("id") not in counts:
                bad(f"city {cid}: unknown district {d.get('id')!r}")
                continue
            counts[d["id"]] += 1
            if d.get("emp") is None or d["emp"] <= 0:
                bad(f"city {cid}: district {d['id']} without jobs")
            if d.get("lower_bound") != (d.get("suppressed", 0) > 0):
                bad(f"city {cid}: district {d['id']} lower_bound disagrees with suppressed")
            if d.get("lower_bound"):
                n_lower += 1
        for t in row.get("top") or []:
            if t.get("naics") not in industries:
                bad(f"city {cid}: top industry {t.get('naics')!r} not in industries")
        b = row.get("badge")
        if b is not None:
            n_badge += 1
            if b.get("basis") == "ipeds":  # (usaciv only)
                if b.get("withheld") is not True or b.get("district") != "campus":
                    bad(f"city {cid}: an IPEDS badge must be a withheld Campus")
            elif not dl or b.get("district") not in {d.get("id") for d in dl}:
                bad(f"city {cid}: badge does not name one of its districts")
        elif dl:
            bad(f"city {cid}: districts but no badge")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    out.append(("PASS", f"districts.json: {len(cities)} cities ({n_null} without Business Counts data), {n_badge} with a city "
                        f"type, {len(doc['counties'])} census divisions"))
    out.append(("NOTE", "districts.json: cities per district: " + ", ".join(f"{k} {v}" for k, v in counts.items())))
    out.append(("NOTE", f"districts.json: {n_lower} city districts are lower bounds"))
    return out
