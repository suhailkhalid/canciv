"""Canadian airports: StatCan passenger (23-10-0253) and cargo (23-10-0254) traffic, placed with coordinates.

StatCan's tables name airports only as "Name, Province" (no codes, no coordinates). They are joined by
normalised name to Transport Canada's "Canadian Airports with Air Navigation Services" CSV (lat/lon, IATA,
ICAO; ~93 NAV CANADA-served airports). Airports not in that list (small northern / oil-sands strips) fall
back to OurAirports (public domain), Canadian rows only, matched by name/municipality within the province.
A small alias table covers names that differ between the files. Unmatched airports are reported.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from collections import defaultdict

from ..core.source import Source, SourceInfo

PAX_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/23100253-eng.zip"
CARGO_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/23100254-eng.zip"
TC_URL = ("https://ftp.maps.canada.ca/pub/tc_tc/Airports_Aeroport/canadian_airports_w_air_navigation_services/"
          "Airports_Aeroports.csv")
OA_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"

PROV = {"Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12", "New Brunswick": "13",
        "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47", "Alberta": "48",
        "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62"}
OA_REGION = {"CA-NL": "10", "CA-PE": "11", "CA-NS": "12", "CA-NB": "13", "CA-QC": "24", "CA-ON": "35", "CA-MB": "46",
             "CA-SK": "47", "CA-AB": "48", "CA-BC": "59", "CA-YT": "60", "CA-NT": "61", "CA-NU": "62"}

# StatCan airport name (before ", Province") → ICAO code, where name matching is ambiguous or fails.
ALIASES = {
    "Toronto/Lester B Pearson International": "CYYZ",
    "Montréal/Pierre Elliott Trudeau International": "CYUL",
    "Montréal (St-Hubert)/Montréal Metropolitan": "CYHU",
    "Montréal/Mirabel International": "CYMX",
    "St John's International": "CYYT",
    "Saint John": "CYSJ",
    "Edmonton International": "CYEG",
    "Hamilton": "CYHM",
    "London": "CYXU",
    "Windsor": "CYQG",
    "Sudbury": "CYSB",
    "Vancouver International": "CYVR",
    "Victoria International": "CYYJ",
    "Calgary International": "CYYC",
    "Winnipeg/James Armstrong Richardson International": "CYWG",
    "Ottawa/Macdonald-Cartier International": "CYOW",
    "Québec/Jean Lesage International": "CYQB",
    "Toronto/Billy Bishop Toronto City Centre": "CYTZ",
    "Bagotville": "CYBG",
    "Ulukhakot/Holman": "CYHI",
    "Stephenville": "CYJT",
    "Burlington Airpark": "CZBA",
    "Fort MacKay/Albian Aerodrome": "CAL4",
    "Fort McMurray/Mildred Lake": "CER3",
    "Kitchener/Waterloo Region": "CYKF",
    "Kitchener/Waterloo": "CYKF",
    "Sept-Îles": "CYZV",
    "Masset": "CZMT",
    "Chibougamau/Chapais": "CYMT",
    "Sandspit": "CYZP",
    "Wapekeka": "CYAX",
    "Kangiqsualujjuaq (Georges River)": "CYLU",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = s.replace("saint ", "st ").replace("sainte ", "ste ").replace("st.", "st").replace("-", " ")
    s = re.sub(r"\b(international|intl|airport|regional|municipal|aerodrome|city centre)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _statcan_rows(path, measure_col):
    """Yield (year, geo_name, province_name, measure, value) from a StatCan airport table zip."""
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.endswith(".csv") and "MetaData" not in n)
        with z.open(name) as fh:
            for r in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):
                geo = r["GEO"]
                if ", " not in geo:
                    continue  # Canada / province totals
                nm, prov = geo.rsplit(", ", 1)
                if prov not in PROV:
                    continue
                yield int(r["REF_DATE"][:4]), nm, prov, r[measure_col], _num(r["VALUE"])


class CaAirports(Source):
    info = SourceInfo(
        id="ca_airports",
        title="Air passenger and cargo traffic at Canadian airports (StatCan 23-10-0253 / 23-10-0254)",
        publisher="Statistics Canada (traffic); Transport Canada / NAV CANADA (airport locations); OurAirports (fallback locations)",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=2310025301",
        license="Statistics Canada Open Licence; Open Government Licence – Canada; OurAirports data public domain",
        description="Annual passengers enplaned plus deplaned, and cargo loaded plus unloaded (tonnes), at each Canadian "
        "airport surveyed by Statistics Canada in the latest year (the larger airports; small airports are only surveyed "
        "in some years). StatCan names airports without codes or coordinates, so each is placed by matching its name to "
        "Transport Canada's airport list (or OurAirports for small strips); a few placements rely on a hand alias table. "
        "StatCan passenger totals run about 3-4% below the counts airport authorities publish (different scope); "
        "the StatCan figures are shown unadjusted.",
        used_for=["Airports on the map (runway icons sized by passengers)"],
    )

    PAX, CARGO, TC, OA = "23100253-eng.zip", "23100254-eng.zip", "Airports_Aeroports.csv", "ourairports.csv"

    def fetch(self, force=False):
        self.download(PAX_URL, self.PAX, force=force, expect_binary=True)
        self.download(CARGO_URL, self.CARGO, force=force, expect_binary=True)
        self.download(TC_URL, self.TC, force=force)
        self.download(OA_URL, self.OA, force=force)

    def _places(self):
        by_icao, by_key = {}, defaultdict(list)
        with open(self.raw_dir / self.TC, encoding="cp1252", newline="") as fh:
            for r in csv.DictReader(fh):
                lat, lon = _num(r.get("LATTITUDE")), _num(r.get("LONGITUDE"))
                pr = PROV.get((r.get("PROVINCE_EN") or "").strip())
                if lat is None or lon is None or not pr:
                    continue
                icao = (r.get("ICAO_OACI") or "").strip()
                icao = icao if icao not in ("", "NULL") else None
                iata = (r.get("IATA") or "").strip()
                rec = {"icao": icao, "iata": iata if iata not in ("", "NULL") else None, "lat": round(lat, 5),
                       "lon": round(lon, 5), "src": "tc", "pr": pr}
                if icao:
                    by_icao[icao] = rec
                name = r.get("AIRPORT_AÉROPORT") or r.get("AIRPORT_AEROPORT") or ""
                for k in {_norm(name), _norm(name.split("/")[0]), _norm(r.get("CITY_VILLE") or "")}:
                    if k:
                        by_key[(pr, k)].append(rec)
        oa_key = defaultdict(list)
        with open(self.raw_dir / self.OA, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r["iso_country"] != "CA" or r["type"] in ("heliport", "balloonport", "seaplane_base"):
                    continue
                pr = OA_REGION.get(r["iso_region"])
                icao = r["icao_code"] or r["gps_code"] or r["ident"]
                rec = {"icao": icao, "iata": r["iata_code"] or None, "lat": round(float(r["latitude_deg"]), 5),
                       "lon": round(float(r["longitude_deg"]), 5), "src": "ourairports", "pr": pr,
                       "rank": {"large_airport": 0, "medium_airport": 1}.get(r["type"], 2)}
                by_icao.setdefault(icao, rec)
                if r["type"] == "closed":
                    continue  # reachable through ALIASES only (OurAirports marks e.g. Stephenville closed)
                for k in {_norm(r["name"]), _norm(r["municipality"]), _norm(r["name"].split("/")[0])}:
                    if k:
                        oa_key[(pr, k)].append(rec)
        return by_icao, by_key, oa_key

    def _locate(self, nm, pr, by_icao, by_key, oa_key):
        if nm in ALIASES and ALIASES[nm] in by_icao:
            return by_icao[ALIASES[nm]]
        cands = [_norm(nm), _norm(nm.split("/")[0]), _norm(re.sub(r"\(.*?\)", "", nm))]
        if "/" in nm:
            cands.append(_norm(nm.split("/", 1)[1]))
        for table in (by_key, oa_key):
            for k in cands:
                hits = table.get((pr, k))
                if hits:
                    return min(hits, key=lambda h: (h.get("rank", 0), h["icao"] is None))
        return None

    def process(self):
        pax = defaultdict(dict)  # (name, prov) → {year: {measure: value}}
        for y, nm, prov, meas, v in _statcan_rows(self.raw_dir / self.PAX, "Air passenger traffic"):
            if v is not None:
                pax[(nm, prov)].setdefault(y, {})[meas] = v
        cargo = defaultdict(dict)
        cargo_col = None
        with zipfile.ZipFile(self.raw_dir / self.CARGO) as z:
            n = next(n for n in z.namelist() if "MetaData" not in n)
            cargo_col = next(csv.reader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig")))[3]
        for y, nm, prov, meas, v in _statcan_rows(self.raw_dir / self.CARGO, cargo_col):
            if v is not None:
                cargo[(nm, prov)].setdefault(y, {})[meas] = v
        tot = "Total, passengers enplaned and deplaned"
        year = max(y for d in pax.values() for y, m in d.items() if tot in m)
        cyear = max((y for d in cargo.values() for y, m in d.items()
                     if "Total, cargo loaded and unloaded" in m), default=None)
        by_icao, by_key, oa_key = self._places()
        airports, missing = [], []
        keys = {k for k, d in pax.items() if tot in d.get(year, {})}
        keys |= {k for k, d in cargo.items() if cyear and "Total, cargo loaded and unloaded" in d.get(cyear, {})}
        for nm, prov in sorted(keys):
            pr = PROV[prov]
            p = pax.get((nm, prov), {}).get(year, {})
            pp = pax.get((nm, prov), {}).get(year - 1, {})
            c = cargo.get((nm, prov), {}).get(cyear, {}) if cyear else {}
            if not ((p.get(tot) or 0) > 0 or (c.get("Total, cargo loaded and unloaded") or 0) > 0):
                continue  # surveyed but zero traffic
            loc = self._locate(nm, pr, by_icao, by_key, oa_key)
            if loc is None:
                missing.append(f"{nm}, {prov}")
            airports.append({
                "id": (loc or {}).get("icao") or f"{pr}:{nm}",
                "name": nm, "province": pr,
                "iata": (loc or {}).get("iata"), "icao": (loc or {}).get("icao"),
                "passengers": p.get(tot), "passengers_prev": pp.get(tot),
                "domestic": p.get("Domestic sector"), "transborder": p.get("Transborder sector"),
                "other_international": p.get("Other International sector"),
                "flights": p.get("Passenger flights"),
                "cargo_tonnes": c.get("Total, cargo loaded and unloaded"),
                "lat": (loc or {}).get("lat"), "lon": (loc or {}).get("lon"),
                "coord_source": (loc or {}).get("src"),
            })
        airports.sort(key=lambda a: -(a["passengers"] or 0))
        for i, a in enumerate(a for a in airports if a["passengers"]):
            a["rank"] = i + 1
        print(f"    {len(airports)} airports ({year} passengers, {cyear} cargo); {len(missing)} without coordinates")
        return {"vintage": f"StatCan 23-10-0253 {year} / 23-10-0254 {cyear}",
                "_files": [self.PAX, self.CARGO, self.TC, self.OA],
                "year": year, "cargo_year": cyear,
                "units": {"passengers": "passengers enplaned + deplaned per year", "cargo_tonnes": "tonnes loaded + unloaded"},
                "airports": airports, "missing_coords": missing}
