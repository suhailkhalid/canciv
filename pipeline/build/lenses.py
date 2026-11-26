"""Lenses = per-hex map overlays built from census-division (CD) data, land cover and Indigenous lands.

Canada port: the US "county" is a 2021 census division (CDUID, 293). Each Canadian hex is sampled at 7 points
(see world.py). A CD's population (Census 2021, 98-10-0022 "Total - Age") is spread over the hexes in proportion
to how many of all its sample points fall in each hex, so every CD's people are counted exactly once. CDs that no
sample point hits are added in full to the hex holding their centre (centroid of the largest boundary ring), or the
nearest land hex of their province if that centre lies on water. Density = people ÷ the hex's land area; every other
CD lens is the mean of the CDs in the hex, weighted by those people.

The CD formulas live here (`cd_records`, COUNTY_LENSES) so counties.json computes identical numbers.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "ca_boundaries", "ca_census2021", "ca_popest", "ca_religion", "ca_health", "ca_disasters",
            "ca_indigenous_lands", "ca_cma", "ca_low_income", "ca_life_expectancy", "ca_agriculture", "ca_crime",
            "ca_housing_market", "ca_gazetteer"]
PRODUCES = ["lenses.json"]

VINTAGE = "Census of Population 2021 (StatCan); population estimates 2025"
CENSUS = "ca_census2021"
LONG_FORM = "Census 2021 long-form (25% sample) estimate, randomly rounded to 5."

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "prosperity", "name": "Prosperity"},
    {"id": "knowledge", "name": "Knowledge"},
    {"id": "health", "name": "Health"},
    {"id": "housing", "name": "Housing"},
    {"id": "life", "name": "Daily life"},
    {"id": "faith", "name": "Faith"},
    {"id": "hazards", "name": "Hazards"},
    {"id": "land", "name": "Land"},
]


def nice(v: float, up: bool) -> float:
    """v rounded outward (up or down) to 2 significant digits."""
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return round((math.ceil if up else math.floor)(v / mag) * mag, 10)


def percentile_domain(values: list, log: bool) -> list[float] | None:
    """[2nd, 98th] percentile of the non-null hex values, rounded outward; positive values only on a log scale."""
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return None
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    lo, hi = nice(lo, False), nice(hi, True)
    return [lo, hi] if hi > lo else [lo, nice(vals[-1], True)]


DOMAIN_NOTE = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."


def _div(a, b):
    return a / b if a is not None and b else None


# ---------------------------------------------------------------- CD records

INCOME = "Median household total income (2020) (2020 constant dollars)"


def cd_records(cduids: list[str]) -> dict[str, dict]:
    """CDUID → flat record of the inputs every CD lens/column uses (None where missing)."""
    census = load_interim(CENSUS)["cd"]
    pe = load_interim("ca_popest")
    yrs = pe["years_cd"]
    i21, i25 = yrs.index(2021), yrs.index(max(yrs))
    rel = load_interim("ca_religion")["cds"]
    li = load_interim("ca_low_income")["cds"]
    lex = load_interim("ca_life_expectancy")
    hr_le = health_region_values(lex, cduids)
    out = {}
    for g in cduids:
        c = census.get(g) or {}
        age, inc = c.get("age") or {}, c.get("income") or {}
        ed = (c.get("education") or {}).get("25 to 64 years") or {}
        im, vm, lang = c.get("immigration") or {}, c.get("visible_minority") or {}, c.get("language_home") or {}
        hs = c.get("housing") or {}
        tenure = hs.get("Total - Housing indicators") or {}
        chn = hs.get("Percent of households in core housing need") or {}
        com = (c.get("commuting") or {}).get("Average commuting duration (in minutes)") or {}
        p = (pe["cd"].get(g) or {}).get("pop") or []
        r = rel.get(g) or {}
        imt = im.get("Total - Immigrant status and period of immigration")
        out[g] = {
            "pop": age.get("Total - Age"),
            "income": inc.get(INCOME),
            "age": age.get("Median age"),
            "bachelors": _div(ed.get("Bachelor’s degree or higher"), ed.get("Total - Highest certificate, diploma or degree")),
            "core_need": chn["Total - Tenure"] / 100 if chn.get("Total - Tenure") is not None else None,
            "low_income": _lim(li.get(g), "2020"),
            "low_income_2015": _lim(li.get(g), "2015"),
            "life_expectancy": hr_le[g]["le"],
            "premature_mortality": hr_le[g]["premature"],
            "homeownership": _div(tenure.get("Owner"), tenure.get("Total - Tenure")),
            "commute": com.get("Total - Main mode of commuting"),
            "immigrants": _div(im.get("Immigrants"), imt),
            "recent_immigrants": _div(im.get("2016 to 2021"), imt),
            "visible_minority": _div(vm.get("Total visible minority population"), vm.get("Total - Visible minority")),
            "french_home": _div(lang.get("French"), lang.get("Total - Language spoken most often at home")),
            "growth": (p[i25] / p[i21] - 1) * 100 if len(p) > i25 and p[i21] else None,
            "religion": r if r.get("total") else None,
        }
    return out


def _lim(rec: dict | None, year: str) -> float | None:
    """Published LIM-AT prevalence (%, 98-10-0103, all ages) as a 0..1 share; None if suppressed / no universe."""
    a = ((rec or {}).get(year) or {}).get("all") or {}
    return a["pct"] / 100 if a.get("pct") is not None and a.get("pop") else None


def health_region_values(lex: dict, cduids: list[str]) -> dict[str, dict]:
    """CDUID → {le, premature, hr: [HRUIDs], fallback: bool} via the approximate _HR lookup (2023 HRs, same vintage as
    13-10-0988/0931). Several HRs → unweighted mean (Greater Vancouver); no HR value → the province's (fallback)."""
    le, mo = lex["le"], lex["mortality"]
    period = mo["latest"]

    def le_of(rec):
        return ((((rec or {}).get("latest") or {}).get("at_birth") or {}).get("both") or {}).get("v")

    def pm_of(rec):
        return (((rec or {}).get(period) or {}).get("premature") or {}).get("asr")

    out = {}
    for g in cduids:
        ids = _HR.get(g) or _SINGLE_HR.get(g[:2])
        ids = ids if isinstance(ids, list) else [ids] if ids else []
        rec = {"hr": ids}
        for key, f, tier in (("le", le_of, le), ("premature", pm_of, mo)):
            got = [f(tier["health_regions"].get(h)) for h in ids]
            got = [v for v in got if v is not None]
            if got:
                rec[key] = round(sum(got) / len(got), 2)
            else:
                rec[key] = f(tier["provinces"].get(g[:2]))
                rec[key + "_fallback"] = rec[key] is not None
        out[g] = rec
    return out


def _rel_share(key):
    return lambda r: _div(r["religion"].get(key), r["religion"]["total"]) if r.get("religion") else None


# County lenses: id → (CD record → value, lens metadata incl. source).
COUNTY_LENSES = {
    "income": (lambda r: r["income"], {
        "group": "prosperity", "name": "Income", "icon": "l-income", "emoji": "💵",
        "unit": "median household income, C$ (2020)", "format": "cad", "scale": "linear", "higher_is": "good",
        "ramp": ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"], "source": CENSUS,
        "description": "Median total income of private households in 2020, in Canadian dollars, of the census divisions "
        "in each hex, weighted by population (Census 2021, table 98-10-0057; incomes come from 2020 tax records, a "
        "year lifted by pandemic benefits such as CERB). A hex mixing CDs shows the weighted mean of their medians.",
    }),
    "low_income": (lambda r: r["low_income"], {
        "group": "prosperity", "name": "Low income", "icon": "l-poverty", "emoji": "🥣",
        "unit": "residents in low income (LIM-AT), 2020", "format": "pct", "scale": "linear", "higher_is": "bad",
        "ramp": ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"], "source": "ca_low_income",
        "note": "2020 incomes include pandemic benefits (CERB etc.), which pushed low-income rates down: Canada "
        "11.1% in 2020 vs 14.4% in 2015 (2016 Census, on 2021 boundaries). Compare places within one year, not "
        "2020 with earlier years.",
        "description": "Prevalence of low income on the after-tax low-income measure (LIM-AT): share of people in "
        "private households whose adjusted after-tax household income is below half the national median, for "
        "income year 2020 (Census 2021, table 98-10-0103; published percent, not recomputed). Population-weighted "
        "over a hex's census divisions. The universe is persons in private households for whom low-income status is "
        "determined (StatCan's Census dictionary lists the exclusions). Suppressed CDs are blank.",
    }),
    "life_expectancy": (lambda r: r["life_expectancy"], {
        "group": "health", "name": "Life expectancy", "icon": "l-life-expectancy", "emoji": "❤️",
        "unit": "years at birth, 2022/2024", "format": "years", "scale": "linear", "higher_is": "good",
        "ramp": ["#2a0a12", "#5e1a2a", "#9a3a3f", "#d06d4f", "#ecb06c", "#f9eab8"], "source": "ca_life_expectancy",
        "note": "Published by health region, not census division: each CD takes its health region's value through an "
        "approximate name/geography lookup (2023 health regions), so neighbouring CDs share one value.",
        "description": "Life expectancy at birth, both sexes, 3-year period 2022/2024 (StatCan 13-10-0988), of the "
        "health region each census division is assigned to (an approximate lookup; Greater Vancouver averages its "
        "health service delivery areas, unweighted; a region without a published value takes its province's). "
        "Population-weighted over a hex's census divisions.",
    }),
    "premature_mortality": (lambda r: r["premature_mortality"], {
        "group": "health", "name": "Premature deaths", "icon": "l-premature", "emoji": "⚰️",
        "unit": "deaths under 75 per 100,000 (age-standardized), 2021/2023", "format": "float", "scale": "linear",
        "higher_is": "bad", "ramp": ["#0d1420", "#1f2f4a", "#3d4f7a", "#7a5a8a", "#c06a6a", "#f2b880"],
        "source": "ca_life_expectancy",
        "note": "Published by health region, not census division (approximate CD lookup, 2023 health regions).",
        "description": "Premature mortality: deaths before age 75 per 100,000 people, age-standardized, 3-year "
        "average 2021/2023 (StatCan 13-10-0931), of the health region each census division is assigned to (an "
        "approximate lookup; a region without a value takes its province's). Population-weighted over a hex.",
    }),
    "age": (lambda r: r["age"], {
        "group": "people", "name": "Median age", "icon": "l-age", "emoji": "🎂",
        "unit": "years", "format": "years", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#00224e", "#35456c", "#666970", "#948e77", "#c8b866", "#fee838"], "source": CENSUS,
        "description": "Median age of residents (Census 2021, table 98-10-0022). A hex mixing several CDs shows the "
        "population-weighted mean of their medians, an approximation of the true median.",
    }),
    "growth": (lambda r: r["growth"], {
        "group": "people", "name": "Growth", "icon": "l-growth", "emoji": "📈",
        "unit": "% population change, 2021→2025", "format": "float", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#2b0b3f", "#5a3b8c", "#8f86b8", "#d8d2c4", "#7fbf7b", "#1b7837"], "source": "ca_popest",
        "description": "Population change from 1 July 2021 to 1 July 2025, in percent (StatCan population estimates, "
        "table 17-10-0152, 2021 CD boundaries). Estimates, not census counts; the latest years are preliminary, and "
        "they include non-permanent residents, whose 2022–2024 surge drives much of the growth.",
    }),
    "immigrants": (lambda r: r["immigrants"], {
        "group": "people", "name": "Immigrants", "icon": "l-foreign-born", "emoji": "🌍",
        "unit": "share of residents who are immigrants", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#0b0405", "#382a54", "#395d9c", "#3497a9", "#60ceac", "#def5e5"], "source": CENSUS,
        "description": "Share of residents in private households who are, or have been, landed immigrants / permanent "
        "residents (Census 2021, table 98-10-0348). Non-permanent residents (work/study permit holders, asylum "
        "claimants) are not immigrants here. " + LONG_FORM,
    }),
    "recent_immigrants": (lambda r: r["recent_immigrants"], {
        "group": "people", "name": "Recent immigrants", "icon": "l-foreign-born", "emoji": "🛬",
        "unit": "share of residents who immigrated 2016–2021", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#081d2b", "#12406b", "#2c6fa8", "#5aa2d2", "#a3cfe8", "#eef7fb"], "source": CENSUS,
        "description": "Share of residents who became permanent residents between 1 January 2016 and 11 May 2021 "
        "(Census 2021, table 98-10-0348). Misses the large post-2021 arrivals. " + LONG_FORM,
    }),
    "visible_minority": (lambda r: r["visible_minority"], {
        "group": "people", "name": "Visible minority", "icon": "l-visible-minority", "emoji": "🧑‍🤝‍🧑",
        "unit": "share of residents in a visible minority group", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "ramp": ["#1b0c2a", "#43205a", "#743a7e", "#a85d8f", "#d891a0", "#f8d6c8"],
        "source": CENSUS,
        "description": "Share of residents belonging to a visible minority as defined by the Employment Equity Act "
        "(persons, other than Indigenous peoples, who are non-Caucasian in race or non-white in colour) (Census 2021, "
        "table 98-10-0352). " + LONG_FORM,
    }),
    "french_home": (lambda r: r["french_home"], {
        "group": "people", "name": "French at home", "icon": "l-language", "emoji": "⚜️",
        "unit": "share speaking French alone most often at home", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "ramp": ["#0a1230", "#14306e", "#1f56a8", "#5a8bd0", "#a9c6ea", "#f3f8ff"],
        "source": CENSUS,
        "description": "Share of residents whose language spoken most often at home is French alone (Census 2021, table "
        "98-10-0228; 100% short-form question). People reporting French equally with English or another language "
        "are not counted, so bilingual areas read lower.",
    }),
    "bachelors": (lambda r: r["bachelors"], {
        "group": "knowledge", "name": "Degrees", "icon": "l-degrees", "emoji": "🎓",
        "unit": "adults 25–64 with a bachelor's degree or higher", "format": "pct", "scale": "linear",
        "higher_is": "good", "ramp": ["#08203e", "#0f4c81", "#2a7fc1", "#5fa8e0", "#a6d1f2", "#eaf5ff"],
        "source": CENSUS,
        "description": "Share of adults aged 25 to 64 whose highest certificate is a bachelor's degree or higher "
        "(Census 2021, table 98-10-0387; the table is published for ages 25–64, not 25+). College/CEGEP diplomas "
        "are not counted. " + LONG_FORM,
    }),
    "commute": (lambda r: r["commute"], {
        "group": "life", "name": "Commute", "icon": "l-commute", "emoji": "🚗",
        "unit": "mean minutes to work, one way", "format": "minutes", "scale": "linear", "higher_is": "bad",
        "ramp": ["#2b0b1e", "#5e1742", "#93275f", "#c84f7c", "#ea8fa8", "#fbd9e1"], "source": CENSUS,
        "description": "Average one-way commuting duration of employed commuters with a usual or no fixed workplace, "
        "all modes (Census 2021, table 98-10-0479; May 2021, during COVID-19, so work-from-home and transit use "
        "differ from normal years). " + LONG_FORM,
    }),
    "homeownership": (lambda r: r["homeownership"], {
        "group": "life", "name": "Homeowners", "icon": "l-homeownership", "emoji": "🔑",
        "unit": "private households that own their dwelling", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "ramp": ["#1c1a05", "#45410f", "#76701d", "#a8a033", "#d4ce62", "#f8f6c4"],
        "source": CENSUS,
        "description": "Homeownership rate: owner households ÷ all private households (Census 2021, table 98-10-0259). "
        "Dwellings provided by a First Nation or band count in the total but not as owned, so reserves read low. "
        + LONG_FORM,
    }),
}

# Religion share lenses (group faith), Census 2021 98-10-0354: id → (interim key, name, emoji, icon, what).
RELIGION_LENSES = {
    "no_religion": ("no_religion", "No religion", "🚫", "l-no-religion",
                    "no religion or a secular perspective (atheist, agnostic, humanist, …)."),
    "christian": ("christian", "Christian", "✝️", "l-christian", "any Christian denomination, incl. 'Christian, n.o.s.'."),
    "muslim": ("muslim", "Muslim", "☪️", "l-muslim", "Muslim."),
    "sikh": ("sikh", "Sikh", "🪯", "l-sikh", "Sikh."),
    "hindu": ("hindu", "Hindu", "🕉️", "l-hindu", "Hindu."),
    "jewish": ("jewish", "Jewish", "✡️", "l-jewish",
               "Jewish (religion only; people of Jewish ethnicity reporting no religion are not counted)."),
}
RELIGION_NOTE = ("Self-reported religious identity in the 2021 census (25% sample, rounded to 5), not attendance or "
                 "belief. StatCan 98-10-0354.")

FAITH_CATEGORIES = [
    {"id": "catholic", "name": "Catholic", "color": "#e3b23c", "description": "Catholic (Roman and Eastern Catholic)."},
    {"id": "protestant", "name": "Protestant & other Christian", "color": "#4f7cc0",
     "description": "Christian groups other than Catholic and Orthodox (United Church, Anglican, Baptist, Pentecostal, "
     "Lutheran, Presbyterian, Anabaptist, Latter-day Saints, Jehovah's Witnesses, 'Christian, n.o.s.', …)."},
    {"id": "orthodox", "name": "Orthodox Christian", "color": "#2f9e95", "description": "Eastern and Oriental Orthodox."},
    {"id": "muslim", "name": "Muslim", "color": "#3f9b4a", "description": "Muslim."},
    {"id": "sikh", "name": "Sikh", "color": "#e07b2a", "description": "Sikh."},
    {"id": "hindu", "name": "Hindu", "color": "#c8643b", "description": "Hindu."},
    {"id": "jewish", "name": "Jewish", "color": "#8a5bb5", "description": "Jewish."},
    {"id": "buddhist", "name": "Buddhist", "color": "#d9c24a", "description": "Buddhist."},
    {"id": "other", "name": "Other faiths", "color": "#9a9aa8",
     "description": "Traditional (North American Indigenous) spirituality and other religions."},
]
FAITH_NOTE = RELIGION_NOTE + " 'No religion' is left out when picking the largest group."


def faith_county(r: dict | None) -> dict | None:
    """ca_religion CD record → {"faith": residents with any religion per 100, "trad": {category: people}}."""
    if not r or not r.get("total"):
        return None
    g = lambda k: r.get(k) or 0  # noqa: E731
    trad = {"catholic": g("catholic"), "orthodox": g("orthodox"),
            "protestant": max(g("christian") - g("catholic") - g("orthodox"), 0),
            "muslim": g("muslim"), "sikh": g("sikh"), "hindu": g("hindu"), "jewish": g("jewish"),
            "buddhist": g("buddhist"), "other": g("indigenous_spirituality") + g("other_religions")}
    return {"faith": (r["total"] - g("no_religion")) / r["total"] * 100, "trad": trad}


def dominant_tradition(trad: dict) -> int | None:
    best = max(range(len(FAITH_CATEGORIES)), key=lambda i: trad.get(FAITH_CATEGORIES[i]["id"], 0))
    return best if trad.get(FAITH_CATEGORIES[best]["id"], 0) > 0 else None


# ---------------------------------------------------------------- wellbeing (CCHS by health region → CD)

# Approximate health region (HRUID, 2023 boundaries) of each CD, by name and geography: no HR boundary file is
# reachable from here (see ca_health). A list = several HRs (unweighted mean). Single-HR provinces/territories below.
_HR = {
    # Newfoundland and Labrador zones
    "1001": "1020", "1002": "1021", "1007": "1021", "1006": "1022", "1008": "1022", "1003": "1023", "1004": "1023",
    "1005": "1023", "1009": "1024", "1010": "1024", "1011": "1024",
    # Nova Scotia zones
    **{f"12{n:02d}": "1201" for n in range(1, 8)}, "1208": "1202", "1210": "1202", "1211": "1202", "1212": "1202",
    "1209": "1204", **{f"12{n:02d}": "1203" for n in range(13, 19)},
    # New Brunswick zones
    "1306": "1301", "1307": "1301", "1308": "1301", "1301": "1302", "1302": "1302", "1305": "1302", "1303": "1303",
    "1304": "1303", "1310": "1303", "1311": "1303", "1312": "1304", "1313": "1304", "1314": "1305", "1315": "1306",
    "1309": "1307",
    # Quebec régions sociosanitaires (by MRC)
    **{f"24{n:02d}": "2401" for n in range(7, 15)}, **{f"24{n:02d}": "2411" for n in range(1, 7)},
    **{f"24{n:02d}": "2403" for n in (15, 16, 20, 21, 22, 23, 34)},
    **{f"24{n:02d}": "2412" for n in (17, 18, 19, 25, 26, 27, 28, 29, 31, 33)},
    **{f"24{n:02d}": "2404" for n in (32, 35, 36, 37, 38, 39, 49, 50, 51, 90)},
    **{f"24{n:02d}": "2405" for n in (30, 40, 41, 42, 43, 44, 45, 46, 47)},
    **{f"24{n:02d}": "2416" for n in (48, 53, 54, 55, 56, 57, 58, 59, 67, 68, 69, 70, 71)},
    **{f"24{n:02d}": "2414" for n in (52, 60, 61, 62, 63, 64)}, "2465": "2413", "2466": "2406",
    **{f"24{n:02d}": "2415" for n in range(72, 80)}, **{f"24{n:02d}": "2407" for n in range(80, 85)},
    **{f"24{n:02d}": "2408" for n in range(85, 90)}, **{f"24{n:02d}": "2402" for n in range(91, 95)},
    **{f"24{n:02d}": "2409" for n in range(95, 99)}, "2499": "2410",
    # Ontario public health units
    "3501": "3558", "3502": "3558", "3506": "3551", "3507": "3543", "3509": "3543", "3510": "3541", "3511": "3541",
    "3512": "3538", "3513": "3538", "3514": "3535", "3516": "3535", "3546": "3535", "3515": "3555", "3518": "3530",
    "3519": "3570", "3520": "3595", "3521": "3553", "3522": "3566", "3523": "3566", "3524": "3536", "3525": "3537",
    "3526": "3546", "3528": "3534", "3529": "3527", "3530": "3565", "3531": "3550", "3540": "3550", "3532": "3575",
    "3534": "3575", "3536": "3540", "3537": "3568", "3538": "3542", "3539": "3544", "3541": "3533", "3542": "3533",
    "3543": "3560", "3544": "3560", "3547": "3557", "3548": "3547", "3549": "3547", "3551": "3561", "3552": "3561",
    "3553": "3561", "3554": "3563", "3556": "3556", "3557": "3526", "3558": "3562", "3559": "3549", "3560": "3549",
    # Manitoba regional health authorities
    "4611": "4601", **{f"46{n:02d}": "4605" for n in (2, 3, 4, 8, 9, 10)},
    **{f"46{n:02d}": "4603" for n in (1, 12, 13, 14, 18, 19)},
    **{f"46{n:02d}": "4602" for n in (5, 6, 7, 15, 16, 17, 20)}, **{f"46{n:02d}": "4604" for n in (21, 22, 23)},
    # Saskatchewan
    "4711": "4724", "4706": "4727", **{f"47{n:02d}": "4726" for n in (1, 2, 5, 9)},
    **{f"47{n:02d}": "4725" for n in (3, 4, 7, 8)}, **{f"47{n:02d}": "4723" for n in (10, 14, 15)},
    **{f"47{n:02d}": "4722" for n in (12, 13, 16, 17)}, "4718": "4721",
    # Alberta zones
    **{f"48{n:02d}": "4831" for n in (1, 2, 3, 4)}, **{f"48{n:02d}": "4832" for n in (5, 6, 15)},
    **{f"48{n:02d}": "4833" for n in (7, 8, 9, 10, 14)}, "4811": "4834",
    **{f"48{n:02d}": "4835" for n in (12, 13, 16, 17, 18, 19)},
    # British Columbia health service delivery areas
    "5901": "5911", "5903": "5912", "5905": "5912", "5907": "5913", "5935": "5913", "5937": "5913", "5933": "5914",
    "5939": "5914", "5941": "5914", "5909": "5921", "5915": ["5922", "5923", "5931", "5932", "5933"],
    "5927": "5933", "5929": "5933", "5931": "5933", "5945": "5933", "5917": "5941", "5919": "5942", "5921": "5942",
    "5923": "5942", "5924": "5943", "5926": "5943", "5943": "5943", "5947": "5951", "5949": "5951", "5957": "5951",
    "5951": "5952", "5953": "5952", "5955": "5953", "5959": "5953",
}
_SINGLE_HR = {"11": "1100", "60": "6001", "61": "6101", "62": "6201"}

WELLBEING_MEASURES = [  # CCHS indicator (all "bad" shares), short label
    ("perceived_mental_health_fair_or_poor", "fair/poor mental health"),
    ("mood_disorder", "mood disorder"),
    ("perceived_health_fair_or_poor", "fair/poor general health"),
    ("perceived_life_stress_most_days_quite_a_bit_or_extremely_str", "high life stress"),
]
BELONGING = "sense_of_belonging_to_local_community_somewhat_strong_or_ver"
AMENITIES_NOTE = ("CCHS 2023/2024 survey estimates by health region, assigned to census divisions by an approximate "
                  "name/geography lookup (health regions do not nest in CDs); not a happiness survey.")
DISASTERS_NOTE = ("Events in the Canadian Disaster Database, placed by the CDD's single point per event, so a big "
                  "event counts in one CD only. Not a measure of damage.")


def health_by_cd(health: dict, cduids: list[str]) -> dict[str, dict]:
    """CDUID → {indicator: percent} from the CD's health region(s), falling back per indicator to the province;
    `_hr` lists the region names used."""
    hrs, prs = health["health_regions"], health["provinces"]
    out = {}
    for g in cduids:
        ids = _HR.get(g) or _SINGLE_HR.get(g[:2])
        ids = ids if isinstance(ids, list) else [ids] if ids else []
        prov = (prs.get(g[:2]) or {}).get("values") or {}
        vals = {}
        for ind in health["indicators"]:
            got = [hrs[h]["values"].get(ind) for h in ids if h in hrs and hrs[h]["values"].get(ind) is not None]
            vals[ind] = sum(got) / len(got) if got else prov.get(ind)
        vals["_hr"] = [hrs[h]["name"] for h in ids if h in hrs]
        out[g] = vals
    return out


def amenities_by_county(hv: dict[str, dict], cduids: list[str]) -> tuple[dict, dict]:
    """CDUID → 100 − 10 × mean z of WELLBEING_MEASURES (z against all CDs, unweighted), and the z reference stats."""
    full = {g: hv[g] for g in cduids if g in hv and all(hv[g].get(m) is not None for m, _ in WELLBEING_MEASURES)}
    stats = {}
    for m, _ in WELLBEING_MEASURES:
        vals = [r[m] for r in full.values()]
        mean = sum(vals) / len(vals)
        stats[m] = (mean, math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)) or 1)
    k = len(WELLBEING_MEASURES)
    out = {g: (100 - 10 * sum((full[g][m] - stats[m][0]) / stats[m][1] for m, _ in WELLBEING_MEASURES) / k)
           if g in full else None for g in cduids}
    return out, stats


# ---------------------------------------------------------------- disasters, veterans, geometry helpers

DISASTER_SINCE = 2000


def disasters_by_cd(cdd: dict, shapes: dict[str, Shape]) -> tuple[Counter, Counter, int]:
    """Natural-group CDD events since DISASTER_SINCE → (CDUID → count, PRUID → count, events not placed in a CD)."""
    per_cd, per_pr, miss = Counter(), Counter(), 0
    for e in cdd["events"]:
        if e.get("group") != "Natural" or (e.get("year") or 0) < DISASTER_SINCE:
            continue
        for p in set(e.get("provinces") or []):
            per_pr[p] += 1
        hit = None
        if e.get("lon") is not None and e.get("lat") is not None:
            hit = next((g for g, s in shapes.items() if s.contains(e["lon"], e["lat"])), None)
        if hit:
            per_cd[hit] += 1
        else:
            miss += 1
    return per_cd, per_pr, miss


def cd_shapes() -> tuple[dict[str, Shape], dict[str, tuple[float, float]]]:
    """CDUID → lon/lat Shape, and CDUID → centre (area centroid of its largest ring)."""
    shapes, centres = {}, {}
    for cd in load_interim("ca_boundaries")["cds"]:
        rings = [[tuple(p) for p in r] for r in cd["rings"]]
        shapes[cd["cduid"]] = Shape(rings)
        best, ba = None, 0.0
        for r in rings:
            a = cx = cy = 0.0
            for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
                f = x0 * y1 - x1 * y0
                a += f
                cx += (x0 + x1) * f
                cy += (y0 + y1) * f
            if abs(a) > ba:
                ba, best = abs(a), (cx / (3 * a), cy / (3 * a))
        centres[cd["cduid"]] = best
    return shapes, centres


def nearest_land(grid: HexGrid, owner: list, start: int, x: float, y: float, state: int) -> int:
    """Nearest hex to (x, y) owned by `state` (any province if state < 0), by rings of neighbours; −1 if none."""
    seen, frontier = {start}, [start]
    for _ in range(60):
        cands = [c for c in frontier if (owner[c] == state if state >= 0 else owner[c] >= 0)]
        if cands:
            def d(c):
                cx, cy = grid.center(*grid.col_row(c))
                return (cx - x) ** 2 + (cy - y) ** 2
            return min(cands, key=d)
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
        frontier = nxt
    return -1


def cd_veterans(cduids: list[str]) -> tuple[dict[str, str | None], dict[str, dict]]:
    """CDUID → CMAUID of the CMA holding ≥50% of the CD's 2021 population (only CMAs with census veterans data),
    and CMAUID → census veterans record (98-10-0142/-0145; all 152 CMAs/CAs in the interim)."""
    cma = load_interim("ca_cma")["cma"]
    census = load_interim(CENSUS)
    vets = {u: c["veterans"] for u, c in census["cma"].items() if c.get("veterans")}
    share = defaultdict(Counter)
    for u, m in cma.items():
        for csd, p in (m.get("csd_pop") or {}).items():
            share[csd[:4]][u] += p or 0
    out = {}
    for g in cduids:
        pop = ((census["cd"].get(g) or {}).get("age") or {}).get("Total - Age")
        top = share[g].most_common(1)
        out[g] = top[0][0] if top and pop and top[0][1] >= 0.5 * pop and top[0][0] in vets else None
    return out, vets


def veterans_share(v: dict | None) -> float | None:
    return _div(v.get("Veteran"), v.get("Total - Military service status")) if v else None


def _spread(weights, cvals: list, digits: int) -> list:
    """Population-weighted mean of the CD values over each hex's parts (None where no part has a value)."""
    out = [None] * len(weights)
    for i, parts in enumerate(weights):
        vals = [(cvals[k], p) for k, p in parts if cvals[k] is not None]
        wsum = sum(p for _, p in vals)
        if wsum:
            out[i] = round(sum(v * p for v, p in vals) / wsum, digits)
    return out


# Land lenses from the world builder's per-hex land-cover shares (NALCMS mapped to NLCD codes), 0..100 → 0..1.
LAND_LENSES = {
    "forest": (["forest"], {
        "name": "Forest", "icon": "l-forest", "emoji": "🌲",
        "ramp": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
        "description": "Share of the hex's land covered by needleleaf, broadleaf or mixed forest (NRCan 2020 Land Cover "
        "of Canada / NALCMS classes 1, 2, 5, 6, resampled to 2 km). Sparse taiga and shrubland are not counted.",
    }),
    "farmland": (["crop", "pasture"], {
        "name": "Farmland", "icon": "l-farmland", "emoji": "🚜",
        "ramp": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
        "description": "Share of the hex's land that is cropland (NRCan 2020 Land Cover of Canada, NALCMS class 15). "
        "NALCMS has no pasture class: tame pasture and hay mostly fall under grassland, so this undercounts farmland.",
    }),
    "developed": (["developed"], {
        "name": "Built-up", "icon": "l-developed", "emoji": "🏙️",
        "ramp": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
        "description": "Share of the hex's land that is urban/built-up (NRCan 2020 Land Cover of Canada, NALCMS class "
        "17, at 2 km resolution, so small towns and roads mostly vanish).",
    }),
}


def _hex_points(grid: HexGrid, i: int) -> list[tuple[float, float]]:
    cx, cy = grid.center(*grid.col_row(i))
    r = 0.6 * grid.radius
    return [(cx, cy)] + [(cx + r * math.cos(math.radians(60 * k - 30)), cy + r * math.sin(math.radians(60 * k - 30)))
                         for k in range(6)]


def indigenous_lens(grid: HexGrid, owner: list, proj) -> tuple[list, dict]:
    """Share of each Canadian hex's 7 sample points inside CLSS Aboriginal Lands (reserves, land-claim lands)."""
    il = load_interim("ca_indigenous_lands")
    lands = [land for land in il["lands"] if land.get("rings")]
    shapes = [Shape([[proj(*p) for p in r] for r in land["rings"]]) for land in lands]
    buckets, cell = defaultdict(list), 100.0
    for k, s in enumerate(shapes):
        x0, y0, x1, y1 = s.bbox
        for gx in range(int(x0 // cell), int(x1 // cell) + 1):
            for gy in range(int(y0 // cell), int(y1 // cell) + 1):
                buckets[(gx, gy)].append(k)
    vals = [None] * grid.size
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        pts = _hex_points(grid, i)
        hits = sum(1 for x, y in pts
                   if any(shapes[k].contains(x, y) for k in buckets.get((int(x // cell), int(y // cell)), ())))
        vals[i] = round(hits / len(pts), 4)
    small = 0  # parcels smaller than the sample spacing: their centre's hex shows 1/7
    for land in il["lands"]:
        if land.get("lon") is None:
            continue
        c = grid.cell_at(*proj(land["lon"], land["lat"]))
        if c >= 0 and owner[c] >= 0 and vals[c] == 0:
            vals[c] = round(1 / 7, 4)
            small += 1
    return vals, {"n": len(il["lands"]), "small": small}


# ---------------------------------------------------------------- build


def hex_weights(world, cduids, pops, centres, grid, owner, proj):
    """Per hex [(CD index, people)] and density; CDs that no sample hits are placed by their centre."""
    samples = world["county_samples"]
    hex_area = 1.5 * math.sqrt(3) * grid.radius ** 2
    state_index = {fips: i for i, fips in enumerate(world["states"])}
    total_hits = Counter(k for s in samples for k in (s or []) if k >= 0)
    small_by_cell, moved, lost = defaultdict(list), [], []
    for k, g in enumerate(cduids):
        if not pops[k] or total_hits[k]:
            continue
        if not centres.get(g):
            lost.append(g)
            continue
        x, y = proj(*centres[g])
        cell = grid.cell_at(x, y)
        if cell < 0 or owner[cell] < 0 or not samples[cell]:
            cell = nearest_land(grid, owner, max(cell, 0), x, y, state_index.get(g[:2], -1))
            moved.append(g)
        if cell < 0:
            lost.append(g)
            continue
        small_by_cell[cell].append(k)
    weights = [[] for _ in range(grid.size)]
    density = [None] * grid.size
    for i, s in enumerate(samples):
        s = s or []
        parts = [(k, pops[k] * h / total_hits[k]) for k, h in Counter(x for x in s if x >= 0).items() if pops[k]]
        parts += [(k, pops[k]) for k in small_by_cell.get(i, [])]
        if not parts:
            continue
        land = sum(1 for x in s if x >= 0) or 1
        weights[i] = parts
        density[i] = round(sum(p for _, p in parts) / (hex_area * land / (len(s) or 1)), 2)
    return weights, density, moved, lost


def build() -> None:
    world = load_interim("_world")
    cduids = world["counties"]
    proj, grid, owner = MapProjection(**world["projection"]), HexGrid(**world["grid"]), world["owner"]
    shapes, centres = cd_shapes()
    recs = cd_records(cduids)
    pops = [recs[g]["pop"] for g in cduids]
    weights, density, moved, lost = hex_weights(world, cduids, pops, centres, grid, owner, proj)
    tot_h = sum(p for parts in weights for _, p in parts)
    tot_c = sum(p for p in pops if p)
    print(f"    population on hexes {tot_h:,.0f} of {tot_c:,.0f} ({tot_h / tot_c:.4%}); {len(moved)} unsampled CDs "
          f"placed by their centre{'; not placed: ' + ', '.join(lost) if lost else ''}")

    lenses = [{
        "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
        "unit": "people / km²", "format": "int", "scale": "log", "higher_is": "neutral",
        "ramp": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"], "source": CENSUS,
        "description": "Residents per km² of land. Each census division's 2021 census population (98-10-0022) is spread "
        "over its hexes in proportion to how much of the division each hex covers, so huge northern divisions are "
        "spread thinly even where people live in a few communities.",
        "values": density,
    }]
    for lid, (f, meta) in COUNTY_LENSES.items():
        cv = [f(recs[g]) if recs[g]["pop"] else None for g in cduids]
        vals = _spread(weights, cv, 4 if meta["format"] == "pct" else 1)
        if meta["format"] in ("usd", "cad"):
            vals = [None if v is None else round(v) for v in vals]
        lenses.append({"id": lid, **meta, "values": vals})

    pct, cover = world.get("pct"), world.get("cover") or [1] * grid.size
    if pct:
        for lid, (keys, meta) in LAND_LENSES.items():
            lenses.append({
                "id": lid, "group": "land", **meta, "unit": "share of land", "format": "pct", "scale": "linear",
                "higher_is": "neutral", "source": "ca_landcover",
                "values": [round(sum(pct[k][i] for k in keys) / 100, 2) if owner[i] >= 0 and cover[i] else None
                           for i in range(grid.size)],
            })
    il_vals, il_info = indigenous_lens(grid, owner, proj)
    lenses.append({
        "id": "indigenous_lands", "group": "land", "name": "Indigenous lands", "icon": "l-indigenous", "emoji": "🪶",
        "unit": "share of hex in reserves / settlement lands", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "domain": [0, 1],
        "ramp": ["#15110c", "#3d2b1a", "#6e4a26", "#a8713a", "#d9a65e", "#f6e2b0"], "source": "ca_indigenous_lands",
        "note": "Legal land parcels only (Indian reserves, Indian lands, modern-treaty settlement lands), not "
        "traditional territories or historic treaty areas.",
        "description": f"Share of each hex's 7 sample points inside the {il_info['n']:,} Aboriginal Lands parcels of "
        "NRCan's Canada Lands Survey System (Indian reserves, Indian lands and land-claim settlement lands such as "
        "Inuit-owned lands). Most reserves are far smaller than a 25 km hex: a hex holding a parcel's centre but no "
        f"sample hit shows 1/7 ({il_info['small']} hexes), so the map shows presence more than area. Traditional "
        "territories and numbered-treaty areas are not shown.",
        "values": il_vals,
    })

    lenses += community_lenses(cduids, recs, weights, shapes, grid, world)
    lenses += farm_lenses(cduids, world, grid)
    lenses += cma_lenses(world, grid)

    for lens in lenses:
        if "domain" in lens:
            continue
        lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log")
        lens["description"] += DOMAIN_NOTE
    groups = [g for g in GROUPS if any(l["group"] == g["id"] for l in lenses)]
    write_web("lenses.json", {"vintage": VINTAGE, "groups": groups, "lenses": lenses})
    print(f"    {len(lenses)} lenses: {', '.join(l['id'] for l in lenses)}")


def community_lenses(cduids, recs, weights, shapes, grid, world) -> list[dict]:
    """Faith (+ religion shares), wellbeing, disasters and veterans lenses."""
    lenses = []
    fc = [faith_county(recs[g]["religion"]) for g in cduids]
    trad_idx = []
    for parts in weights:
        tot = Counter()
        for k, p in parts:
            if fc[k] and recs[cduids[k]]["pop"]:
                for t, a in fc[k]["trad"].items():
                    tot[t] += a * p / recs[cduids[k]]["pop"]
        trad_idx.append(dominant_tradition(tot) if tot else None)
    common = {"group": "faith", "source": "ca_religion", "higher_is": "neutral"}
    lenses.append({
        "id": "faith", "name": "Faith", "icon": "l-faith", "emoji": "🕍", **common, "note": RELIGION_NOTE,
        "unit": "residents with a religion, per 100", "format": "float", "scale": "linear", "domain": [0, 100],
        "ramp": ["#1a1033", "#3d2466", "#6b3d8f", "#a5649c", "#d99a8f", "#f7dca0"],
        "description": "Residents reporting any religion per 100 residents in private households (100 − the 'No "
        "religion and secular perspectives' share), Census 2021 table 98-10-0354, population-weighted over a hex's "
        "census divisions. This is self-identification and says nothing "
        "about attendance.",
        "values": _spread(weights, [f["faith"] if f else None for f in fc], 1),
    })
    lenses.append({
        "id": "faith_tradition", "name": "Largest tradition", "icon": "l-faith-tradition", "emoji": "⛪", **common,
        "note": FAITH_NOTE, "unit": "largest religious group", "format": "category", "scale": "linear",
        "categories": FAITH_CATEGORIES, "ramp": [c["color"] for c in FAITH_CATEGORIES],
        "domain": [0, len(FAITH_CATEGORIES) - 1],
        "description": "The religious group with the most people in 2021 (Census 2021, 98-10-0354), summing each group "
        "over the CDs in the hex in proportion to how much of each CD the hex covers. 'No religion' is left out, so a "
        "hex where most people have no religion still shows its largest religious group; 'Protestant & other "
        "Christian' lumps many denominations, which flatters it against Catholic.",
        "values": trad_idx,
    })
    for lid, (key, name, emoji, icon, what) in RELIGION_LENSES.items():
        f = _rel_share(key)
        lenses.append({
            "id": lid, "name": name, "icon": icon, "emoji": emoji, **common, "note": RELIGION_NOTE,
            "unit": "share of residents", "format": "pct", "scale": "linear",
            "ramp": ["#14101f", "#30244f", "#55407a", "#8a6aa3", "#c3a2c9", "#f3e6f0"],
            "description": f"Share of residents in private households reporting {what} Census 2021, table 98-10-0354 "
            "(25% sample, rounded to 5, so small groups in small CDs are noisy), population-weighted over a hex's "
            "census divisions.",
            "values": _spread(weights, [f(recs[g]) for g in cduids], 4),
        })

    hd = load_interim_payload("ca_health")["data"]
    idx, stats = amenities_by_county(health_by_cd(hd, cduids), cduids)
    recipe = "; ".join(f"{lab} {stats[m][0]:.1f}% ± {stats[m][1]:.1f}" for m, lab in WELLBEING_MEASURES)
    lenses.append({
        "id": "amenities", "group": "life", "name": "Wellbeing", "icon": "l-amenities", "emoji": "🎭",
        "unit": "index (100 = average census division)", "format": "float", "scale": "linear", "higher_is": "good",
        "ramp": ["#3b0a1e", "#7a1f3d", "#b9534f", "#e3a35c", "#c9d97a", "#7ecf8e"],
        "source": "ca_health", "note": AMENITIES_NOTE,
        "description": "A health and wellbeing index (standing in for the strategy-game Amenities) from the Canadian "
        f"Community Health Survey {hd.get('period')} (StatCan 13-10-0972; crude percents of adults 18+): 100 − 10 × "
        "the mean z-score of four shares — fair/poor perceived mental health, mood disorder, fair/poor perceived "
        f"health and high life stress — against all census divisions ({recipe}). Survey estimates exist only for "
        "~100 health regions: each CD takes its health region's value through an approximate lookup by name and "
        "geography (Greater Vancouver averages its five areas), or the province's value where a region's estimate "
        "is suppressed, so neighbouring CDs share one value. An estimate, not a measurement per CD.",
        "values": _spread(weights, [idx[g] for g in cduids], 1),
    })

    cdd = load_interim("ca_disasters")["cdd"]
    per_cd, _, miss = disasters_by_cd(cdd, shapes)
    lenses.append({
        "id": "disasters", "group": "hazards", "name": "Disasters", "icon": "l-disasters", "emoji": "🌪️",
        "unit": "natural disasters recorded", "format": "int", "scale": "linear", "higher_is": "bad",
        "ramp": ["#14161f", "#2e2a4a", "#5b3466", "#93405f", "#cf6a4a", "#f4b860"],
        "source": "ca_disasters", "note": DISASTERS_NOTE,
        "description": "Natural-disaster events (floods, wildfires, storms, droughts, …) in the Canadian Disaster "
        f"Database (Public Safety Canada) since {DISASTER_SINCE}, counted in the census division holding the event's "
        "recorded point; a hex shows the population-weighted mean of its CDs, rounded. "
        f"{miss} events have no point inside a CD and count only in the province totals. "
        "The CDD lists events meeting its significance criteria (e.g. 10+ deaths, 100+ people "
        "affected, or a call for assistance), so it is an incomplete record.",
        "values": [None if v is None else int(round(v))
                   for v in _spread(weights, [per_cd.get(g, 0) for g in cduids], 1)],
    })

    cmas, cma_of_hex = world.get("cmas") or [], world.get("cma") or []
    _, vets = cd_veterans(cduids)
    vals = [None] * grid.size
    for i, k in enumerate(cma_of_hex):
        if k is not None and k >= 0 and world["owner"][i] >= 0:
            s = veterans_share(vets.get(cmas[k]))
            vals[i] = round(s, 4) if s is not None else None
    lenses.append({
        "id": "veterans", "group": "people", "coverage": "cma", "name": "Veterans", "icon": "l-veterans", "emoji": "🎖️",
        "unit": "share of people 17+ who are veterans", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#0d1a12", "#1f3d2a", "#3b6340", "#6b8a4e", "#a9b46a", "#ece2a6"], "source": CENSUS,
        "note": "Census military-service data are published for CMAs and CAs only: rural hexes are blank.",
        "description": "Share of people aged 17 and over who are Canadian Armed Forces veterans (Census 2021 "
        "military-service question; table 98-10-0142), shown only on the hexes of the 152 census metropolitan areas and "
        "agglomerations (no data are published for areas outside them; a hex takes its CMA/CA value). Currently serving members are not veterans. " + LONG_FORM,
        "values": vals,
    })
    return lenses


# ---------------------------------------------------------------- farms (Census of Agriculture 2021, by CD)

FARM_TYPES = [  # (id, name, colour, NAICS codes summed for the farm count)
    ("grain", "Oilseed & grain", "#e3b23c", ["1111"]),
    ("vegetable", "Vegetables & melons", "#7fbf4a", ["1112"]),
    ("fruit", "Fruit & tree nuts", "#d0473f", ["1113"]),
    ("greenhouse", "Greenhouse & nursery", "#3fb0a0", ["1114"]),
    ("other_crop", "Hay, maple & other crops", "#b8c86a", ["1119"]),
    ("beef", "Beef cattle", "#8a5a3a", ["112110"]),
    ("dairy", "Dairy", "#e9e2cf", ["112120"]),
    ("hog", "Hogs", "#e79aa6", ["1122"]),
    ("poultry", "Poultry & eggs", "#f08a3a", ["1123"]),
    ("other_animal", "Sheep, horses, bees & other animals", "#8a7bb5", ["1124", "1129"]),
]
FARM_NOTE = ("Census of Agriculture, May 2021. Land and farms are counted in the census division of the farm's "
             "headquarters, not where each field lies.")


def farm_by_cd(cduids: list[str]) -> tuple[dict, dict]:
    """CDUID → farm area share of land (farm ha ÷ CD land km² × 100 ha) and CDUID → dominant FARM_TYPES index."""
    ag = load_interim("ca_agriculture")["cds"]
    land = Counter()
    for c in load_interim("ca_gazetteer")["csd"].values():
        if c.get("land_km2"):
            land[c["cduid"]] += c["land_km2"]
    share, dom = {}, {}
    for g in cduids:
        r = ag.get(g) or {}
        ha = ((r.get("land") or {}).get("total_farm_area") or {}).get("ha")
        share[g] = round(min(ha / (land[g] * 100), 1.0), 4) if ha is not None and land.get(g) else None
        fbt = r.get("farms_by_type") or {}
        counts = [sum(fbt.get(c) or 0 for c in codes) for _, _, _, codes in FARM_TYPES]
        dom[g] = max(range(len(counts)), key=lambda k: counts[k]) if any(counts) else None
    return share, dom


def farm_lenses(cduids, world, grid) -> list[dict]:
    """Area-based lenses: each land hex takes the CD at its centre sample (world `county`)."""
    share, dom = farm_by_cd(cduids)
    county, owner = world["county"], world["owner"]
    at = lambda d: [d.get(cduids[county[i]]) if owner[i] >= 0 and county[i] is not None and county[i] >= 0  # noqa: E731
                    else None for i in range(grid.size)]
    over = sum(1 for g, v in share.items() if v == 1.0)
    return [{
        "id": "farm_area", "group": "land", "coverage": "partial", "name": "Farm area", "icon": "l-farmland", "emoji": "🌾",
        "unit": "share of the census division's land in farms", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "ramp": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
        "source": "ca_agriculture", "note": FARM_NOTE,
        "description": "Total farm area (cropland, pasture, woodland and other farm land; Census of Agriculture 2021, "
        "table 32-10-0249) ÷ the census division's land area (sum of its census subdivisions' land, Census 2021). "
        "Each hex shows the CD at its centre. Farm land is attributed to the headquarters' CD, so a few CDs exceed "
        f"their own land ({over} capped at 100%). CDs with suppressed or no farm data are blank.",
        "values": at(share),
    }, {
        "id": "farm_type", "group": "land", "coverage": "partial", "name": "Farm type", "icon": "l-farm-type", "emoji": "🐄",
        "unit": "most common farm type", "format": "category", "scale": "linear", "higher_is": "neutral",
        "categories": [{"id": i, "name": n, "color": c, "description": f"NAICS {', '.join(codes)}"}
                       for i, n, c, codes in FARM_TYPES],
        "ramp": [c for _, _, c, _ in FARM_TYPES], "domain": [0, len(FARM_TYPES) - 1],
        "source": "ca_agriculture", "note": FARM_NOTE,
        "description": "The farm type (NAICS industry of the farm operation) with the most farms in the census "
        "division at each hex's centre (Census of Agriculture 2021, table 32-10-0231). A count of farms, not "
        "of area or sales: many small hay or beef farms outnumber a few large grain farms.",
        "values": at(dom),
    }]


# ---------------------------------------------------------------- CMA lenses: crime, rents, vacancy, starts

def cma_lenses(world, grid) -> list[dict]:
    from .housing_xwalk import cma_record, crosswalk

    cmas, cma_of_hex, owner = world.get("cmas") or [], world.get("cma") or [], world["owner"]
    crime = load_interim("ca_crime")
    hm = load_interim("ca_housing_market")
    cma21 = load_interim("ca_cma")["cma"]
    csd21 = {u: r["name"] for u, r in load_interim("ca_low_income")["csds"].items()}
    xw = crosswalk(hm, cma21, csd21)
    pe = load_interim("ca_popest")
    ycm = pe["years_cma"]
    cy, ry, vy = crime["latest"], hm["rents"]["latest"], hm["vacancy"]["latest"]
    sy = hm["starts"]["complete_years"][-1]

    def per_cma(f):
        vals = [None] * grid.size
        for i, k in enumerate(cma_of_hex):
            if k is not None and k >= 0 and owner[i] >= 0:
                vals[i] = f(cmas[k])
        return vals

    def csi(u):
        return ((crime["cmas"].get(u) or {}).get("csi") or {}).get(cy)

    def rent(u):
        r = cma_record(hm, "rents", u, xw)
        return (((r or {}).get("series") or {}).get("2br") or {}).get(ry)

    def vac(u):
        r = cma_record(hm, "vacancy", u, xw)
        return ((r or {}).get("series") or {}).get(vy)

    def starts(u):
        r = cma_record(hm, "starts", u, xw)
        n = (((r or {}).get("annual") or {}).get("starts") or {}).get(sy)
        p = (pe["cma"].get(u) or {}).get("pop") or []
        pop = p[ycm.index(int(sy))] if int(sy) in ycm and len(p) > ycm.index(int(sy)) else None
        return round(n / pop * 1000, 2) if n is not None and pop else None

    cma_only = "Published for census metropolitan areas only: hexes outside them are blank."
    return [{
        "id": "crime", "group": "life", "coverage": "cma", "name": "Crime severity", "icon": "l-crime", "emoji": "🚨",
        "unit": f"Crime Severity Index, {cy} (Canada 2006 = 100)", "format": "float", "scale": "linear",
        "higher_is": "bad", "ramp": ["#0e1a14", "#23402c", "#5a6a2e", "#a5772c", "#d8522c", "#f7c0a0"],
        "source": "ca_crime", "note": cma_only + " Police-reported crime only; CMAs follow police-service boundaries.",
        "description": f"Police-reported Crime Severity Index {cy} (StatCan 35-10-0026): offences weighted by the "
        "average sentence they draw, Canada 2006 = 100. Each CMA hex takes its CMA's value (40 CMAs published; "
        "Ottawa - Gatineau as a whole). Changes in reporting and policing affect it.",
        "values": per_cma(csi),
    }, {
        "id": "rent_2br", "group": "housing", "coverage": "cma", "name": "Rent (2-bed)", "icon": "l-rent", "emoji": "🏢",
        "unit": f"average monthly rent, 2-bedroom, October {ry}, C$", "format": "cad", "scale": "linear",
        "higher_is": "bad", "ramp": ["#0c1a2a", "#1e3d5e", "#3a6b8f", "#7a9fb5", "#d8b07a", "#fbe4b5"],
        "source": "ca_housing_market",
        "note": "CMHC Rental Market Survey: purpose-built rentals in row and apartment buildings of 3+ units; not "
        "asking rents, excludes condo and secondary rentals. CMAs and the larger CAs only.",
        "description": f"Average rent of 2-bedroom units in purpose-built row and apartment structures of three units "
        f"and over, October {ry} (CMHC, StatCan 34-10-0133). The table uses 2011 geography; each area is matched to "
        "its 2021 CMA/CA code explicitly (same code and name, or a checked rename), unmatched areas are dropped. "
        "Each hex of a CMA/CA takes its value.",
        "values": per_cma(rent),
    }, {
        "id": "vacancy", "group": "housing", "coverage": "cma", "name": "Vacancy", "icon": "l-vacancy", "emoji": "🔑",
        "unit": f"rental vacancy rate, October {vy}, %", "format": "float", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#3a0b0b", "#7a1f1f", "#b9533a", "#e3a35c", "#c9d97a", "#7ecf8e"], "source": "ca_housing_market",
        "note": cma_only + " CMHC purpose-built rentals (row + apartment, 3+ units).",
        "description": f"Rental vacancy rate, October {vy} (CMHC, StatCan 34-10-0127), row and apartment structures "
        "of three units and over, for the CMAs CMHC publishes. 2011 CMA codes, matched to 2021 explicitly.",
        "values": per_cma(vac),
    }, {
        "id": "starts", "group": "housing", "coverage": "cma", "name": "Housing starts", "icon": "l-starts", "emoji": "🏗️",
        "unit": f"housing starts per 1,000 residents, {sy}", "format": "float", "scale": "linear",
        "higher_is": "neutral", "ramp": ["#14101f", "#30244f", "#55407a", "#8a6aa3", "#c3a2c9", "#f3e6f0"],
        "source": "ca_housing_market", "note": cma_only + " Per-1,000 rate computed here (starts ÷ July 1 population).",
        "description": f"Dwelling units started in {sy} (sum of the 12 monthly counts, CMHC Starts and Completions "
        f"Survey, StatCan 34-10-0154) per 1,000 residents (StatCan July 1 {sy} CMA population estimate, 17-10-0148). "
        "The ratio is computed here, not published. CMAs CMHC publishes only.",
        "values": per_cma(starts),
    }]


def check(web_dir) -> list[tuple[str, str]]:
    """Canadian lenses: presence, required notes, faith domain, coverage summary."""
    import json
    from pathlib import Path

    path = Path(web_dir) / "lenses.json"
    if not path.exists():
        return [("NOTE", "lenses.json missing (pipeline.check reports it)")]
    by_id = {l.get("id"): l for l in json.loads(path.read_text()).get("lenses", []) if isinstance(l, dict)}
    out = []
    expect = ["density", *COUNTY_LENSES, "forest", "farmland", "developed", "indigenous_lands", "faith",
              "faith_tradition", *RELIGION_LENSES, "amenities", "disasters", "veterans", "farm_area", "farm_type",
              "crime", "rent_2br", "vacancy", "starts"]
    need_note = {"faith", "faith_tradition", "amenities", "disasters", "indigenous_lands", "veterans", *RELIGION_LENSES,
                 "low_income", "life_expectancy", "premature_mortality", "farm_area", "farm_type", "crime", "rent_2br",
                 "vacancy", "starts"}
    for lid in expect:
        lens = by_id.get(lid)
        if lens is None:
            out.append(("FAIL", f"lens {lid} not built"))
        elif lid in need_note and not lens.get("note"):
            out.append(("FAIL", f"lens {lid}: the legend caveat (note) is required"))
    if (by_id.get("faith") or {}).get("domain") != [0, 100]:
        out.append(("FAIL", "lens faith: domain must be clamped to [0, 100]"))
    if not out:
        out.append(("PASS", f"lenses: all {len(expect)} Canadian lenses present, notes set"))
    if "poverty" in by_id:
        out.append(("FAIL", "lens poverty (core-housing-need proxy) must be replaced by low_income"))
    for lid in ("income", "low_income", "life_expectancy", "premature_mortality", "growth", "immigrants", "amenities",
                "disasters", "veterans", "indigenous_lands", "farm_area", "crime", "rent_2br", "vacancy", "starts"):
        vals = sorted(v for v in (by_id.get(lid) or {}).get("values", []) if v is not None)
        if vals:
            out.append(("PASS", f"lens {lid}: {len(vals)} hexes, median {vals[len(vals) // 2]}, range {vals[0]}…{vals[-1]}"))
    return out
