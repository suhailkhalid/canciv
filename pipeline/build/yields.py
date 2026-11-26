"""The game-concept → real-data mapping, in one place (Canada).

Each yield is defined once here and exported to the browser, so the UI and the Almanac always describe exactly what
was computed. Gold is GDP (an ESTIMATE below the province, see gdp_estimate.py); the other yields count workers by
industry where they live (Census 2021, table 98-10-0456, employed persons 15+).
"""

from __future__ import annotations

import re

# NAICS 2017 sector code → (key, label). Keys are shared by `jobs` and `gdp_by_industry`.
SECTORS = {
    "11": ("agriculture", "Agriculture, forestry, fishing & hunting"),
    "21": ("mining", "Mining, quarrying, oil & gas"),
    "22": ("utilities", "Utilities"),
    "23": ("construction", "Construction"),
    "31-33": ("manufacturing", "Manufacturing"),
    "41": ("wholesale", "Wholesale trade"),
    "44-45": ("retail", "Retail trade"),
    "48-49": ("transportation", "Transportation & warehousing"),
    "51": ("information", "Information & cultural industries"),
    "52": ("finance", "Finance & insurance"),
    "53": ("real_estate", "Real estate, rental & leasing"),
    "54": ("professional", "Professional, scientific & technical"),
    "55": ("management", "Management of companies"),
    "56": ("admin", "Administrative, support & waste services"),
    "61": ("education", "Educational services"),
    "62": ("health", "Health care & social assistance"),
    "71": ("arts", "Arts, entertainment & recreation"),
    "72": ("accommodation", "Accommodation & food services"),
    "81": ("other", "Other services (except public administration)"),
    "91": ("public_admin", "Public administration"),
}
KEY_OF = {code: key for code, (key, _) in SECTORS.items()}
INDUSTRY_LINES = {key: (code, label) for code, (key, label) in SECTORS.items()}  # key → (NAICS code, label)
# Canada's sector 91 is public administration only: public schools and hospitals are in 61 and 62.
GDP_INDUSTRIES = {key: label for _, (key, label) in SECTORS.items()}

WORKERS_NOTE = "counted where they live (Census 2021, table 98-10-0456; employed persons 15+, May 2021)."

YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "Food",
        "color": "#7fbf3f",
        "unit": "workers",
        "industries": ["agriculture"],
        "description": "Workers in agriculture, forestry, fishing & hunting, " + WORKERS_NOTE,
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "Production",
        "color": "#d9823b",
        "unit": "workers",
        "industries": ["manufacturing", "construction", "mining"],
        "description": "Workers in manufacturing, construction and mining, quarrying, oil & gas, " + WORKERS_NOTE,
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "Gold",
        "color": "#f2c94c",
        "unit": "cad",
        "industries": [],
        "description": "Gross domestic product per year, Canadian dollars, current prices, at basic prices (2024). "
        "Province totals are Statistics Canada's GDP by industry (36-10-0402, 2021 current dollars carried to 2024 "
        "with real growth and provincial prices: an ESTIMATE). GDP for metros (CMAs) and agglomerations (CAs) is an "
        "ESTIMATE: the provincial GDP of each industry is shared out to municipalities by Census 2021 workers blended "
        "with business counts, then adjusted so the 41 metros match Statistics Canada's published metro GDP "
        "(36-10-0468, 2022, grown to 2024); the 111 smaller agglomerations are not calibrated. Mining and oil & gas "
        "output is placed where the workers live, not at the mine or well.",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "Science",
        "color": "#4fa3e0",
        "unit": "workers",
        "industries": ["professional", "information"],
        "description": "Workers in professional, scientific & technical services and in information & cultural "
        "industries, " + WORKERS_NOTE,
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "Culture",
        "color": "#b07ce0",
        "unit": "workers",
        "industries": ["arts"],
        "description": "Workers in arts, entertainment & recreation, " + WORKERS_NOTE,
    },
]

_CODE = re.compile(r"^(\d\d(?:-\d\d)?) ")


def census_jobs(io: dict | None) -> tuple[dict[str, int | None], int | None]:
    """ca_census2021 `industry_occupation` → ({key: workers}, employed total). Margins: total-occupation row."""
    if not io:
        return {k: None for k in INDUSTRY_LINES}, None
    row = next((v for k, v in io.items() if k.startswith("Total - Occupation")), None) or {}
    jobs: dict[str, int | None] = {k: None for k in INDUSTRY_LINES}
    total = None
    for label, v in row.items():
        if label.startswith("Total - Industry"):
            total = v
            continue
        m = _CODE.match(label)
        if m and m.group(1) in KEY_OF:
            jobs[KEY_OF[m.group(1)]] = int(v) if v is not None else None
    return jobs, (int(total) if total is not None else None)


def sector_jobs(rec: dict | None) -> tuple[dict[str, int | None], int | None]:
    """ca_census_industry record {code|"total": persons} → ({key: workers}, total)."""
    rec = rec or {}
    return {key: rec.get(code) for code, (key, _) in SECTORS.items()}, rec.get("total")


def gdp_profile(est: dict | None, year: int) -> dict:
    """A `_gdp_est` area {total, by: {code: cad}} → the `gdp` argument of economy() (every industry estimated)."""
    if not est:
        return {"total": None, "year": year, "by_industry": None, "undisclosed": None, "estimated": None}
    by = {KEY_OF[c]: v for c, v in est["by"].items() if c in KEY_OF}
    return {"total": est["total"], "year": year, "by_industry": by, "undisclosed": None, "estimated": sorted(by)}


def economy(rec: dict, gdp: dict | None = None) -> dict:
    """Yields + economic profile. `rec` = {population, jobs {key: n}, employed, median_income, median_rent,
    home_value, unemployment (0..1)} (any may be missing/None); `gdp` from gdp_profile()."""
    jobs = rec.get("jobs") or {k: None for k in INDUSTRY_LINES}
    gdp = gdp or {}
    yields = {}
    for y in YIELDS:
        if y["key"] == "gold":
            yields["gold"] = gdp.get("total")
        else:
            vals = [jobs.get(k) for k in y["industries"]]
            yields[y["key"]] = None if any(v is None for v in vals) else sum(vals)
    income, rent = rec.get("median_income"), rec.get("median_rent")
    return {
        "population": rec.get("population"),
        "yields": yields,
        "jobs": jobs,
        "employed": rec.get("employed"),
        "median_income": income,
        "median_rent": rent,
        "home_value": rec.get("home_value"),
        "unemployment": rec.get("unemployment"),
        "rent_burden": round(rent * 12 / income, 4) if rent and income else None,
        "gdp": gdp.get("total"),
        "gdp_year": gdp.get("year"),
        "gdp_by_industry": gdp.get("by_industry"),
        "gdp_undisclosed": gdp.get("undisclosed"),
        "gdp_estimated": gdp.get("estimated"),
    }


INCOME_KEY = "Median total income of households ($) (2020)"


def census_profile(geo: dict | None) -> dict:
    """Median household income (2020 $) and median renter shelter cost ($/month, 2021) from a ca_census2021 geo."""
    geo = geo or {}
    inc = (geo.get("income") or {}).get(INCOME_KEY)
    if inc is None:  # CD tables use another label set
        inc = next((v for k, v in (geo.get("income") or {}).items() if k.startswith("Median household total income (2020)")), None)
    rent = ((geo.get("shelter_cost") or {}).get("Median shelter cost") or {}).get("Renter")
    return {"median_income": inc, "median_rent": rent, "home_value": None}
