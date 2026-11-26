"""Great Lakes annual maximum ice cover, 1973 -> latest winter (NOAA GLERL Great Lakes Ice Cover Database).

Files (https://www.glerl.noaa.gov/data/ice/glicd/):
  AMIC.txt        year sup mic hur eri ont bas   (annual maximum % ice cover, per lake and whole basin)
  dates_AMIC.txt  same with the date of each maximum ("Feb-27"); tab-separated, column header "America" is
                  Lake Ontario (sic) and "All_Lakes" the basin.
Year = the calendar year of the winter's end (2026 = winter 2025-26).
Interim: {unit: "%", lakes: {sup|mic|hur|eri|ont|bas: {name, series: {YYYY: {pct, date}}, mean, max, min}}}
mean/max/min are computed by canciv over the full series.
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo

BASE = "https://www.glerl.noaa.gov/data/ice/glicd/"
NAMES = {"sup": "Lake Superior", "mic": "Lake Michigan", "hur": "Lake Huron", "eri": "Lake Erie",
         "ont": "Lake Ontario", "bas": "Great Lakes (total)"}


class CaWaterIce(Source):
    info = SourceInfo(
        id="ca_water_ice",
        title="Great Lakes annual maximum ice cover, 1973 to present",
        publisher="NOAA Great Lakes Environmental Research Laboratory (Great Lakes Ice Cover Database; charts "
        "from the US National Ice Center and the Canadian Ice Service)",
        homepage="https://www.glerl.noaa.gov/data/ice/",
        license="US Government work, public domain (17 U.S.C. 105)",
        description="Highest percentage of each lake's surface covered by ice in each winter since 1973, and the "
        "date it was reached, for Superior, Michigan, Huron, Erie, Ontario and the Great Lakes as a whole. The "
        "long-term mean and extremes are computed by canciv from the series.",
        used_for=["Ice-cover timeline", "Lake tooltips: last winter's maximum ice vs average"],
    )

    def fetch(self, force=False):
        for f in ("AMIC.txt", "dates_AMIC.txt"):
            self.download(BASE + f, f, force=force)

    def process(self) -> dict:
        keys = list(NAMES)
        pct = {}
        for line in (self.raw_dir / "AMIC.txt").read_text().splitlines()[1:]:
            p = line.split()
            if len(p) == 7 and p[0].isdigit():
                pct[p[0]] = [float(x) for x in p[1:]]
        dates = {}
        for line in (self.raw_dir / "dates_AMIC.txt").read_text().splitlines():
            p = line.split()
            if len(p) >= 13 and p[0].isdigit():
                vals = p[1:13]
                dates[p[0]] = [vals[2 * i + 1] for i in range(6)]
                for i in range(6):  # cross-check the two files
                    assert abs(float(vals[2 * i]) - pct[p[0]][i]) < 0.05, (p[0], i)
        lakes = {}
        for i, k in enumerate(keys):
            s = {y: {"pct": v[i], "date": (dates.get(y) or [None] * 6)[i]} for y, v in sorted(pct.items())}
            vals = [x["pct"] for x in s.values()]
            lakes[k] = {"name": NAMES[k], "series": s, "mean": round(sum(vals) / len(vals), 1),
                        "max": max(vals), "min": min(vals)}
        last = max(pct)
        print(f"  {len(pct)} winters {min(pct)}..{last}; basin {last}: {pct[last][5]}%")
        return {"unit": "%", "lakes": lakes, "vintage": f"GLERL GLICD winters 1973-{last}",
                "_files": ["AMIC.txt", "dates_AMIC.txt"]}
