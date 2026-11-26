"""Great Lakes lake-wide monthly mean water levels, 1918 -> latest (NOAA GLERL Water Level Dashboard).

The dashboard serves the *coordinated* lake-wide averages (US Army Corps of Engineers + Canadian Hydrographic
Service, the official binational series) as plain text files; the inventory is
https://www.glerl.noaa.gov/data/wlevels/dashboard/inventoryHTML5.csv. Files used per lake (superior, miHuron,
clair, erie, ontario):
  data/lakewide/<lake>.txt        monthly means, year x jan..dec, "NA" = not yet available (metres, IGLD 1985)
  data/lakewide/<lake>_ann.txt    annual means (publisher's, complete years only)
  data/records/<lake>_mean.txt    long-term monthly average (1918 - last year), 12 rows
  data/records/<lake>_range.txt   monthly record min / max (1918 - last year), 12 rows
  data/records/<lake>_lwd.txt     Low Water (chart) Datum, metres IGLD85
Quirk: every lakewide/<lake>.txt carries the header line "Lake Erie: Monthly Lake-Wide ..." (copy-paste bug at
GLERL); the values are the right lake's (Superior ~183 m, Erie ~174 m) — we ignore the header.

Interim (`data`): {unit, datum, lakes: {key: {name, months: {"YYYY-MM": m}, annual: {YYYY: m},
  lt_monthly_mean: [12], record_low: [12], record_high: [12], chart_datum, latest: {month, level,
  vs_lt_mean_m}, derived: {record_high: {month, level}, record_low: {month, level}, mean_1918_last: m}}}}
"derived" values are computed here from the monthly file (max/min/mean over complete data) and labelled so.
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo

BASE = "https://www.glerl.noaa.gov/data/wlevels/dashboard/"
LAKES = {"superior": "Lake Superior", "miHuron": "Lakes Michigan-Huron", "clair": "Lake St. Clair",
         "erie": "Lake Erie", "ontario": "Lake Ontario"}
FILES = ["data/lakewide/{k}.txt", "data/lakewide/{k}_ann.txt", "data/records/{k}_mean.txt",
         "data/records/{k}_range.txt", "data/records/{k}_lwd.txt"]


def _f(s: str):
    s = s.strip()
    if not s or s.upper() == "NA":
        return None
    return float(s)


class CaWaterLevels(Source):
    info = SourceInfo(
        id="ca_water_levels",
        title="Great Lakes lake-wide monthly mean water levels, 1918 to present",
        publisher="NOAA Great Lakes Environmental Research Laboratory (Water Level Dashboard); coordinated "
        "lake-wide averages from the US Army Corps of Engineers and the Canadian Hydrographic Service",
        homepage="https://www.glerl.noaa.gov/data/wlevels/dashboard/",
        license="US Government work, public domain (17 U.S.C. 105); coordinated data jointly published with "
        "Fisheries and Oceans Canada / CHS",
        description="Monthly lake-wide average water level (metres above International Great Lakes Datum 1985) "
        "for Superior, Michigan-Huron, St. Clair, Erie and Ontario from January 1918 to the latest published "
        "month, with GLERL's long-term monthly averages, monthly record highs/lows (1918 to last year) and chart "
        "datum. The record month/year and the overall mean are computed by canciv from the monthly series.",
        used_for=["Lakes advisor: water level timeline", "Lake tooltips: current level vs long-term average"],
    )

    def fetch(self, force=False):
        for k in LAKES:
            for f in FILES:
                rel = f.format(k=k)
                self.download(BASE + rel, rel.replace("/", "_"), force=force)

    def process(self) -> dict:
        lakes, files = {}, []
        for k, name in LAKES.items():
            rd = lambda f: (self.raw_dir / f.format(k=k).replace("/", "_")).read_text()
            files += [f.format(k=k).replace("/", "_") for f in FILES]
            months = {}
            for line in rd(FILES[0]).splitlines():
                p = line.split()
                if len(p) == 13 and p[0].isdigit():
                    for i, v in enumerate(p[1:]):
                        x = _f(v)
                        if x is not None:
                            months[f"{p[0]}-{i + 1:02d}"] = x
            annual = {p[0]: float(p[1]) for p in (l.split() for l in rd(FILES[1]).splitlines()) if len(p) == 2}
            mean = [float(l) for l in rd(FILES[2]).split()[1:]]
            rng = [l.split() for l in rd(FILES[3]).splitlines()[1:] if l.strip()]
            lwd = float(rd(FILES[4]).split()[0])
            assert len(mean) == 12 and len(rng) == 12, k
            last = max(months)
            hi = max(months, key=lambda m: months[m])
            lo = min(months, key=lambda m: months[m])
            lakes[k] = {
                "name": name, "months": months, "annual": annual,
                "lt_monthly_mean": mean, "record_low": [float(a) for a, _ in rng],
                "record_high": [float(b) for _, b in rng], "chart_datum": lwd,
                "latest": {"month": last, "level": months[last],
                           "vs_lt_mean_m": round(months[last] - mean[int(last[5:]) - 1], 2)},
                "derived": {"record_high": {"month": hi, "level": months[hi]},
                            "record_low": {"month": lo, "level": months[lo]},
                            "mean_all_months": round(sum(months.values()) / len(months), 3)},
            }
            print(f"  {k}: {len(months)} months {min(months)}..{last}; high {hi} {months[hi]} low {lo} {months[lo]}")
        return {"unit": "m", "datum": "IGLD 1985", "lakes": lakes,
                "vintage": f"GLERL dashboard through {max(l['latest']['month'] for l in lakes.values())}",
                "_files": files}
