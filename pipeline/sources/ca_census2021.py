"""Census 2021 topic tables (www150 98-10-xxxx) at Canada, province, census division and CMA/CA level.

Canada's stand-in for the ACS: one 2021 snapshot (no yearly updates). The full Census Profile
(www12) is blocked from the build host, so each topic comes from a www150 topic table:

| topic | CD (+PR, Canada) | CMA/CA (+PR, Canada) |
|---|---|---|
| age (broad groups, median/average) | 98-10-0022 | 98-10-0020 |
| household income (median total / after-tax, 2020 $) | 98-10-0057 | 98-10-0061 |
| education (highest certificate, age 25-64 and 15+) | 98-10-0387 | 98-10-0384 |
| industry (NAICS sectors) x occupation (NOC broad), employed labour force | 98-10-0456 (CD, CSD) | sum of member CSDs of 98-10-0456 |
| commuting main mode + average duration | 98-10-0479 | 98-10-0457 |
| immigrant status & period | 98-10-0348 | 98-10-0302 |
| place of birth (immigrants, top countries) | 98-10-0350 | 98-10-0302 |
| visible minority | 98-10-0352 | 98-10-0324 |
| language spoken most often at home | 98-10-0228 | 98-10-0227 |
| housing tenure + core housing need / affordability | 98-10-0259 | 98-10-0258 |
| median / average shelter cost by tenure | – | 98-10-0253 |
| veterans (military service status, 17+) | – | 98-10-0142 |

Big tables are filtered on the fly at fetch time (see _statcan.fetch_table_filtered): only rows whose
non-topic dimensions are at their "Total" member (and Statistics = Count, Census year = 2021) are kept.
Long-form (25% sample) counts are randomly rounded and are estimates; 100% data are counts.
"""

from __future__ import annotations

import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc

STAT_OK = {"Count", "2021 Counts", "Number of private households"}
ALL = None  # keep every member of a free dimension

AGE_COLS = {"Total - Age", "0 to 14 years", "15 to 64 years", "65 years and over", "85 years and over",
            "Average age", "Median age"}
DUR = {"Total - Commuting duration", "Average commuting duration (in minutes)", "Less than 15 minutes",
       "15 to 29 minutes", "30 to 44 minutes", "45 to 59 minutes", "60 minutes and over"}
CD, CMA = {"canada", "pr", "cd", "csd"}, {"canada", "pr", "cma", "ca"}  # CD tables also carry CSD rows

# (topic, pid, levels, free dims {dim-name prefix: allowed members or ALL}, filter at fetch?, either-total dims)
# Every non-free dimension must sit at its "Total" member (Statistics = count, Census year = 2021).
TABLES = [
    ("age", "98100022", CD, {"Age": AGE_COLS}, False, None),
    ("age", "98100020", CMA, {"Age": AGE_COLS}, False, None),
    ("income", "98100057", CD, {"Household income statistics": ALL}, False, None),
    ("income", "98100061", CMA, {"Household income statistics": ALL}, False, None),
    ("education", "98100387", CD, {"Age": {"Total - Age", "25 to 64 years"}, "Highest certificate": ALL}, True, None),
    ("education", "98100384", CMA, {"Age": {"Total - Age", "25 to 64 years"}, "Highest certificate": ALL}, False, None),
    ("industry_occupation", "98100456", CD | {"csd"}, {"Occupation": ALL, "Industry": ALL}, True, ("Occupation", "Industry")),
    ("commuting", "98100479", CD, {"Main mode of commuting": ALL, "Commuting duration": DUR}, True, None),
    ("commuting", "98100457", CMA, {"Main mode of commuting": ALL, "Commuting duration": DUR}, True, None),
    ("immigration", "98100348", CD, {"Immigrant status": ALL}, False, None),
    ("place_of_birth", "98100350", CD, {"Place of birth": ALL, "Period of immigration": ALL}, True, None),
    ("place_of_birth", "98100302", CMA, {"Place of birth": ALL, "Immigrant status": ALL}, True, None),
    ("visible_minority", "98100352", CD, {"Visible minority": ALL}, False, None),
    ("visible_minority", "98100324", CMA, {"Visible minority": ALL}, True, None),
    ("language_home", "98100228", CD, {"Language spoken most often at home": ALL}, False, None),
    ("language_home", "98100227", CMA, {"Language spoken most often at home": ALL}, False, None),
    ("housing", "98100259", CD, {"Housing indicators": ALL, "Tenure": ALL}, False, None),
    ("housing", "98100258", CMA, {"Housing indicators": ALL, "Tenure": ALL}, False, None),
    ("shelter_cost", "98100253", CMA, {"Shelter cost": {"Median shelter cost", "Average shelter cost"}, "Tenure": ALL}, True, None),
    ("veterans", "98100142", CMA, {"Military service status": ALL}, True, None),
]
# CSD-only tables for topics whose CD table has no CSD rows (98-10-0228 is CD-only):
CSD_TABLES = [
    ("language_home", "98100229", {"csd"}, {"Language spoken most often at home": ALL}, False, None),  # CSDs >= 5,000
]
# --- municipality (CSD) tier: sc.big_csds() = pop >= 50,000 UNION top 10 per province/territory (98-10-0002) ---
# All CSD topics come from the CD tables above (they are "census divisions and census subdivisions" tables),
# except language_home (98-10-0229). No CSD-level shelter-cost or veterans table is used.
DELIN_PID = "98100003"  # CMA/CA component CSDs, to sum CSD industry/occupation into CMAs


def _dname(h: str) -> str:
    return re.sub(r"\s*\(.*?\)\s*$", "", h).strip()


def _dims(header):
    """[(index, dim name without '(..)' code)] for row dimensions (between DGUID and Coordinate)."""
    out = []
    for i, h in enumerate(header[3:], start=3):
        if h.lower() == "coordinate":
            break
        out.append((i, _dname(h)))
    return out


def _col_dim(header) -> str:
    """Name of the dimension spread across the value columns."""
    for h in header:
        if ":" in h and re.search(r"\[\d+\]\s*$", h):
            return _dname(h.split(":", 1)[0])
    raise RuntimeError("no wide columns")


def _match(name, free):
    return next((f for f in free if name.startswith(f)), None)


def _ok(name, v, free, either_ok=False):
    f = _match(name, free)
    if f is not None:
        allowed = free[f]
        return allowed is None or v in allowed
    if name.startswith("Statistics"):
        return v in STAT_OK
    if name.startswith("Census year"):
        return v == "2021"
    # "Total - X" / "Total – X" only: "Total visible minority population" is a sub-total, not the margin
    return bool(re.match(r"Total\s*[-–]", v))


def _keep_row(free, either=None):
    def keep(row, header):
        dims = _dims(header)
        vals = {n: (row[i] if i < len(row) else "") for i, n in dims}
        for n, v in vals.items():
            if not _ok(n, v, free):
                return False
        if either:  # e.g. occupation x industry: keep only the margins (one of them at Total)
            ev = [vals[n] for n in vals if _match(n, {e: 1 for e in either})]
            if ev and not any(x.startswith("Total") for x in ev):
                return False
        return True

    return keep


def _clean(label: str) -> str:
    return re.sub(r"\s+", " ", label).strip()


class CaCensus2021(Source):
    info = SourceInfo(
        id="ca_census2021",
        title="Census of Population 2021 topic tables (98-10-xxxx): age, income, education, work, commuting, "
        "immigration, diversity, language, housing, veterans",
        publisher="Statistics Canada",
        homepage="https://www12.statcan.gc.ca/census-recensement/2021/dp-pd/index-eng.cfm",
        license="Statistics Canada Open Licence",
        description="Characteristics of the population from the 2021 Census for every province, census division "
        "and census metropolitan area / agglomeration: age, median household income, education, industry and "
        "occupation of workers, how people commute, immigrants and their countries of birth, visible minorities, "
        "home language, housing tenure and affordability, and veterans. Most of these come from the long-form "
        "census (a 25% sample), so they are estimates, randomly rounded to multiples of 5; age, language and "
        "household counts are full counts. A 2021 snapshot: the 2026 Census results arrive from 2027.",
        used_for=["Demographics panels (age, income, education)", "Jobs by industry and occupation",
                  "Commuting", "Immigration and diversity", "Housing", "Veterans"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, DELIN_PID, force=force)
        sc.fetch_table(self, sc.POP_PID, force=force)
        for _t, pid, *_ in CSD_TABLES:
            sc.fetch_table(self, pid, force=force)
        for topic, pid, _levels, free, big, either in TABLES:
            print(f"    {topic}: {pid}")
            if big:
                sc.fetch_table_filtered(self, pid, _keep_row(free, either), force=force)
            else:
                sc.fetch_table(self, pid, force=force)

    # ------------------------------------------------------------------ process
    def _table(self, pid, levels, free, either, csd_keep=None):
        """{level: {uid: nested {free member: ... value}}} for one table, plus {uid: name}."""
        out: dict[str, dict] = {}
        keep = _keep_row(free, either)
        wide = dims = cdim = None
        names = {}
        for header, r in sc.rows(self, pid):
            if wide is None:
                cdim = _col_dim(header)
                wide = {_clean(k): v for k, v in sc.wide_columns(header).items()}
                wide = {k: v for k, v in wide.items() if _ok(cdim, k, free)}
                if not wide:
                    raise RuntimeError(f"{pid}: no usable columns for {cdim}")
                dims = _dims(header)
            if not keep(r, header):
                continue
            lvl, uid = sc.geo(r[2])
            if lvl not in levels:
                continue
            if lvl == "csd" and csd_keep is not None and uid not in csd_keep:
                continue
            path = [_clean(r[i]) for i, n in dims if _match(n, free)]
            col_free = _match(cdim, free) is not None
            node = out.setdefault(lvl, {}).setdefault(uid, {})
            for c, i in wide.items():
                keys = path + ([c] if col_free else [])
                v = sc.num(r[i])
                if not keys:
                    continue
                d = node
                for k in keys[:-1]:
                    d = d.setdefault(k, {})
                d[keys[-1]] = v
            names[uid] = r[1]
        return out, names

    def process(self):
        data: dict[str, dict] = {"canada": {}, "pr": {}, "cd": {}, "cma": {}}
        names: dict[str, dict] = {"pr": {}, "cd": {}, "cma": {}}
        tables_used = {}
        csd_io = {}
        big = sc.big_csds(self)  # CSDUID -> {name, pop, ...}, 2021 pop >= CSD_MIN_POP
        csd_data: dict[str, dict] = {u: {} for u in big}
        csd_tables: dict[str, list] = {}
        for topic, pid, levels, free, _big, either in TABLES + CSD_TABLES:
            # industry x occupation keeps every CSD (summed into CMAs below); other topics only the big ones
            t, nm = self._table(pid, levels, free, either, None if topic == "industry_occupation" else set(big))
            if (topic, pid) not in [(c[0], c[1]) for c in CSD_TABLES]:
                tables_used.setdefault(topic, []).append(pid)
            if "csd" in t:
                csd_tables.setdefault(topic, []).append(pid)
            for lvl, recs in t.items():
                tgt = {"ca": "cma", "canada": "canada", "csd": "csd"}.get(lvl, lvl)
                if tgt == "csd":
                    if topic == "industry_occupation":
                        csd_io = recs
                    for uid, rec in recs.items():
                        if uid in csd_data:
                            csd_data[uid][topic] = rec
                    continue
                for uid, rec in recs.items():
                    if tgt == "canada":
                        uid = "01"
                    data[tgt].setdefault(uid, {})[topic] = rec
                    if tgt in names:
                        names[tgt].setdefault(uid, nm.get(uid))
        # --- CMA industry/occupation = sum of member CSDs ---
        csd_to_cma = {}
        cur = None
        for _h, r in sc.rows(self, DELIN_PID):
            lvl, uid = sc.geo(r[2])
            if lvl in ("cma", "ca"):
                cur = uid
            elif lvl == "csd" and cur:
                csd_to_cma[uid] = cur
        agg: dict[str, dict] = {}
        for csd, rec in csd_io.items():
            cma = csd_to_cma.get(csd)
            if not cma:
                continue
            a = agg.setdefault(cma, {})
            for occ, vals in rec.items():
                o = a.setdefault(occ, {})
                for k, v in vals.items():
                    o[k] = (o.get(k) or 0) + (v or 0)
        for u, m in big.items():
            m["cma"] = csd_to_cma.get(u)  # CMA/CA UID the CSD belongs to (98-10-0003), else None
        for cma, rec in agg.items():
            data["cma"].setdefault(cma, {})["industry_occupation"] = rec
        # --- derived convenience fields ---
        for lvl in ("canada", "pr", "cd", "cma"):
            for uid, rec in data[lvl].items():
                rec["top_birth_countries"] = _top_countries(rec)
        for uid, rec in csd_data.items():
            rec["top_birth_countries"] = _top_countries(rec)
        # --- sanity ---
        c_age = data["canada"]["01"]["age"]["Total - Age"]
        n_cd = len(data["cd"])
        n_cma = len(data["cma"])
        if c_age != 36991980 and abs(c_age - 36991981) > 10:
            raise RuntimeError(f"Canada age total {c_age}")
        if n_cd != 293 or n_cma != 152:
            raise RuntimeError(f"geo counts cd={n_cd} cma={n_cma}")
        oak = csd_data.get("3524001", {}).get("age", {}).get("Total - Age")
        if abs((oak or 0) - 213759) > 5 or not 130 <= len(csd_data) <= 190:
            raise RuntimeError(f"CSD tier: Oakville age total {oak}, {len(csd_data)} CSDs")
        # Several tables (98-10-0229 language, 0348/0350/0352 immigration & visible minority, ...) publish only
        # CSDs >= 5,000 people: those topics are simply absent (not imputed) for smaller CSDs.
        missing = {u: [t for t in csd_tables if t not in r and big[u]["pop"] >= 5000] for u, r in csd_data.items()}
        missing = {u: m for u, m in missing.items() if m}
        if missing:
            raise RuntimeError(f"CSD topics missing: {missing}")
        return {
            "vintage": "Census of Population 2021",
            "tables": tables_used,  # topic -> [pid, ...]
            "names": names,
            "canada": data["canada"]["01"],
            "pr": data["pr"],  # PRUID -> {topic: {...}}
            "cd": data["cd"],  # CDUID -> {topic: {...}}
            "cma": data["cma"],  # CMAUID (CMA and CA) -> {topic: {...}}
            "_files": [sc.raw_file(self, p) for p in [DELIN_PID] + [t[1] for t in TABLES]]
            + [sc.raw_file(self, p) for p in [sc.POP_PID] + [t[1] for t in CSD_TABLES]],
            # --- municipality tier (additive): CSDs with 2021 population >= csd_min_pop ---
            "csd_min_pop": sc.CSD_MIN_POP,
            "csd_tables": csd_tables,  # topic -> [pid, ...] used for the csd records
            "csd_meta": big,  # CSDUID -> {name, cd, cd_name, pr, pop, pop_2016, dwellings, land_km2} (98-10-0002)
            "csd": csd_data,  # CSDUID (7-digit) -> {topic: {...}} same topic shapes as "cd"
        }


_POB_AGGREGATES = {
    "Total – Place of birth", "Total - Place of birth", "Inside Canada", "Outside Canada", "Americas", "North America",
    "Central America", "Caribbean and Bermuda", "South America", "Europe", "Western Europe", "Eastern Europe",
    "Northern Europe", "Southern Europe", "Africa", "Western Africa", "Eastern Africa", "Northern Africa",
    "Central Africa", "Southern Africa", "Asia", "West Central Asia and the Middle East", "Eastern Asia",
    "Southeast Asia", "Southern Asia", "Oceania", "Antarctica and Adjacent Islands",
}
_PROVS = {"Newfoundland and Labrador", "Prince Edward Island", "Nova Scotia", "New Brunswick", "Quebec", "Ontario",
          "Manitoba", "Saskatchewan", "Alberta", "British Columbia", "Yukon", "Northwest Territories", "Nunavut"}


def _top_countries(rec, n=10):
    """Top-n countries of birth of immigrants: from place_of_birth (CD) or immigration_pob (CMA/PR)."""
    src = rec.get("place_of_birth") or rec.get("immigration_pob")
    if not isinstance(src, dict):
        return None
    out = []
    for name, vals in src.items():
        if name in _POB_AGGREGATES or name in _PROVS or name.startswith("Other") or name == "_":
            continue
        v = vals.get("Total immigrant population", vals.get("Immigrants"))
        if v:
            out.append([name, v])
    out.sort(key=lambda x: -x[1])
    return out[:n]
