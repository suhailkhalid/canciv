"""CMHC rental market and housing starts, republished by Statistics Canada: average rents (34-10-0133), vacancy
rates (34-10-0127) and monthly starts / under construction / completions (34-10-0154). Series 2015 → latest.

All three use **2011 census geography codes** in their DGUIDs:
    2011S0503xxx  CMA          -> cmas[xxx]        (2011 CMAUID; identical to the 2021 code for every CMA here)
    2011S0504xxx  CA           -> cas[xxx]         (2011 CAUID — some CAs were retired/merged by 2021; check)
    2011S0505/6 ppxxx  CMA/CA provincial part -> parts["ppxxx"] (e.g. "35505" Ottawa-Gatineau Ontario part)
    2011A0005ccccccc  CSD     -> csds[ccccccc]     (2011 CSDUID; most equal the 2021 code, some were renumbered)
    bare 7-digit code ("2475028") -> csds, flagged dguid_note="bare code, vintage unstated"
    2006S0504xxx      -> cas[xxx] flagged vintage 2006
    blank DGUID (e.g. "La Baie, Quebec", "Montréal excluding Saint-Jérôme", aggregate "Census metropolitan areas")
                      -> unkeyed[GEO name]
Codes are kept exactly as published; mapping 2011 -> 2021 codes is a builder decision (record any remap there).

Interim (`data`):
    rents:     {years, latest, unit "CAD/month",
                structures: {key: label}, units: {key: label},
                <tier>: {uid: {name, latest: {structure: {unit: v}}, series: {unit: {year: v}}}}}
                series = "Row and apartment structures of three units and over" (the CMHC headline universe)
                A published value of exactly 0 (no units of that type surveyed) is stored as null.
    vacancy:   {years, latest, unit "percent", <tier>: {uid: {name, series: {year: v}}}}
               (purpose-built rental apartments/rows, CMHC October survey)
    starts:    {months: [first, last], complete_years, unit "dwelling units",
                <tier>: {uid: {name,
                    annual: {starts|completions: {year: sum of 12 months}}, under_construction_dec: {year: v},
                    last12: {starts|completions: {unit_type: n}}, last_month: str}}}
               Annual = sum of the 12 published monthly values (actual, not seasonally adjusted); a year with
               any missing month is null. Under construction is a stock: December value.
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID_RENT = "34100133"
PID_VAC = "34100127"
PID_STARTS = "34100154"
FIRST_YEAR = 2015
STRUCT = {
    "Row and apartment structures of three units and over": "row_apt_3plus",
    "Row structures of three units and over": "row_3plus",
    "Apartment structures of three units and over": "apt_3plus",
    "Apartment structures of six units and over": "apt_6plus",
}
UNIT = {"Bachelor units": "bachelor", "One bedroom units": "1br", "Two bedroom units": "2br",
        "Three bedroom units": "3br_plus"}
EST = {"Housing starts": "starts", "Housing under construction": "under_construction",
       "Housing completions": "completions"}
UTYPE = {"Total units": "total", "Single-detached units": "single", "Semi-detached units": "semi",
         "Row units": "row", "Apartment and other unit types": "apartment"}


def key(dguid: str, name: str):
    d = (dguid or "").strip()
    if not d:
        return "unkeyed", name, None
    if d.isdigit() and len(d) == 7:
        return "csds", d, "bare code, vintage unstated"
    vint, schema, uid = d[:4], d[4:9], d[9:]
    note = None if vint == "2011" else f"{vint} geography code"
    if schema == "S0503":
        return "cmas", uid, note
    if schema == "S0504":
        return "cas", uid, note
    if schema in ("S0505", "S0506"):
        return "parts", uid, note
    if schema == "A0005":
        return "csds", uid, note
    raise RuntimeError(f"unhandled DGUID {d!r} ({name})")


def _rec(tab, tier, uid, name, note):
    rec = tab.setdefault(tier, {}).setdefault(uid, {"name": name})
    if note:
        rec["dguid_note"] = note
    return rec


class CAHousingMarket(Source):
    info = SourceInfo(
        id="ca_housing_market",
        title="Rents, vacancy rates and housing starts by metropolitan area (CMHC data via StatCan 34-10-0133, "
        "34-10-0127, 34-10-0154)",
        publisher="Canada Mortgage and Housing Corporation, republished by Statistics Canada",
        homepage=sc.TABLE_HOME.format(pid=PID_RENT),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Average monthly rent of purpose-built rental units by bedroom count (CMHC Rental Market "
        "Survey, each October) for census metropolitan areas, census agglomerations and some municipalities; "
        "rental vacancy rates for the larger metropolitan areas; and monthly housing starts, units under "
        "construction and completions for the larger metropolitan areas, 2015 to the latest month. Rents are "
        "survey estimates for existing purpose-built rentals (not asking rents for vacant units, and not condos "
        "rented by owners). Areas use 2011 census codes.",
        used_for=["Rent city stat (CMA/CA + some CSDs)", "Housing-pressure mechanic (vacancy, starts)"],
    )

    def fetch(self, force=False):
        for pid in (PID_RENT, PID_VAC, PID_STARTS):
            sc.fetch_table(self, pid, force=force)

    def process(self):
        # ---- rents
        rents, ryears, zeros = {}, set(), 0
        for header, r in sc.rows(self, PID_RENT):
            d = dict(zip(header, r))
            y = d["REF_DATE"]
            if int(y) < FIRST_YEAR:
                continue
            ryears.add(y)
            tier, uid, note = key(d["DGUID"], d["GEO"])
            rec = _rec(rents, tier, uid, d["GEO"], note)
            v = sc.num(d["VALUE"])
            if v == 0:  # published $0 = no units of that type in the survey universe, not a free rent
                zeros += 1
                v = None
            s, u = STRUCT[d["Type of structure"]], UNIT[d["Type of unit"]]
            rec.setdefault("_all", {}).setdefault(y, {}).setdefault(s, {})[u] = v
            if s == "row_apt_3plus":
                rec.setdefault("series", {}).setdefault(u, {})[y] = v
        rlatest = max(ryears)
        for tier in rents.values():
            for rec in tier.values():
                rec["latest"] = rec.pop("_all").get(rlatest)
        for tier in rents.values():
            for uid, rec in tier.items():
                for u, ser in rec.get("series", {}).items():
                    for y, v in ser.items():
                        if v is not None and not 200 <= v <= 6000:
                            raise RuntimeError(f"rent {uid} {u} {y} = {v}")
        # ---- vacancy
        vac, vyears = {}, set()
        for header, r in sc.rows(self, PID_VAC):
            d = dict(zip(header, r))
            y = d["REF_DATE"]
            if int(y) < FIRST_YEAR:
                continue
            vyears.add(y)
            tier, uid, note = key(d["DGUID"], d["GEO"])
            v = sc.num(d["VALUE"])
            if v is not None and not 0 <= v <= 40:
                raise RuntimeError(f"vacancy {uid} {y} = {v}")
            _rec(vac, tier, uid, d["GEO"], note).setdefault("series", {})[y] = v
        # ---- starts (monthly)
        monthly = {}  # (tier, uid) -> {est: {utype: {month: v}}}
        names, notes, months = {}, {}, set()
        for header, r in sc.rows(self, PID_STARTS):
            d = dict(zip(header, r))
            m = d["REF_DATE"]
            if int(m[:4]) < FIRST_YEAR - 1:
                continue
            months.add(m)
            tier, uid, note = key(d["DGUID"], d["GEO"])
            names[(tier, uid)], notes[(tier, uid)] = d["GEO"], note
            monthly.setdefault((tier, uid), {}).setdefault(EST[d["Housing estimates"]], {}).setdefault(
                UTYPE[d["Type of unit"]], {})[m] = sc.num(d["VALUE"])
        last = max(months)
        last12 = sorted(months)[-12:]
        complete_years = sorted({m[:4] for m in months if int(m[:4]) >= FIRST_YEAR
                                 and all(f"{m[:4]}-{k:02d}" in months for k in range(1, 13))})
        starts = {}
        for (tier, uid), ests in monthly.items():
            rec = _rec(starts, tier, uid, names[(tier, uid)], notes[(tier, uid)])
            rec["last_month"] = last
            for est in ("starts", "completions"):
                tot = ests.get(est, {}).get("total", {})
                ann = {}
                for y in complete_years:
                    vals = [tot.get(f"{y}-{k:02d}") for k in range(1, 13)]
                    ann[y] = None if None in vals else sum(vals)
                rec.setdefault("annual", {})[est] = ann
                rec.setdefault("last12", {})[est] = {
                    ut: (None if any(s.get(mm) is None for mm in last12) else sum(s[mm] for mm in last12))
                    for ut, s in ests.get(est, {}).items()}
            uc = ests.get("under_construction", {}).get("total", {})
            rec["under_construction_dec"] = {y: uc.get(f"{y}-12") for y in complete_years}
            rec["under_construction_latest"] = uc.get(last)
            # unit types should add to total over the last 12 months
            l12 = rec["last12"]["starts"]
            parts = [l12.get(k) for k in ("single", "semi", "row", "apartment")]
            if None not in parts and l12.get("total") is not None and abs(sum(parts) - l12["total"]) > 5:
                raise RuntimeError(f"starts {uid}: unit types {sum(parts)} != total {l12['total']}")
        n_r = {t: len(v) for t, v in rents.items()}
        tor = starts["cmas"]["535"]["annual"]["starts"]
        print(f"    rents {min(ryears)}..{rlatest}: {n_r} ({zeros} published $0 cells -> null); vacancy {min(vyears)}..{max(vyears)}: "
              f"{ {t: len(v) for t, v in vac.items()} }; starts {min(months)}..{last}, complete years "
              f"{complete_years[0]}..{complete_years[-1]}, Toronto starts {complete_years[-1]} = "
              f"{tor[complete_years[-1]]}")
        srt = lambda t: {k: dict(sorted(v.items())) for k, v in sorted(t.items())}  # noqa: E731
        return {
            "vintage": f"CMHC Rental Market Survey Oct {rlatest}; Starts and Completions Survey to {last}",
            "_files": [sc.raw_file(self, p) for p in (PID_RENT, PID_VAC, PID_STARTS)],
            "geo_vintage": "2011 census geography codes as published (see module docstring)",
            "rents": {"years": sorted(ryears), "latest": rlatest, "unit": "CAD per month (average, October)",
                      "series_structure": "row_apt_3plus",
                      "zero_cells_nulled": zeros, "structures": {v: k for k, v in STRUCT.items()},
                      "units": {v: k for k, v in UNIT.items()}, **srt(rents)},
            "vacancy": {"years": sorted(vyears), "latest": max(vyears), "unit": "percent (October)", **srt(vac)},
            "starts": {"months": [min(months), last], "complete_years": complete_years, "last12_months": last12,
                       "unit": "dwelling units (actual, not seasonally adjusted)",
                       "unit_types": {v: k for k, v in UTYPE.items()}, **srt(starts)},
        }
