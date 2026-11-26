"""StatCan 33-10-1176: Canadian Business Counts, with employees, by CMA/CA and CSD, NAICS and employment size.

The 188 MB CSV is streamed row by row; only NAICS 2-digit sectors (incl. ranges like "31-33") and 3-digit
subsectors are kept (plus the all-industries total "1" and "Unclassified" "2").

Business Counts are counts of *establishments* (locations), not jobs. `est_emp` is an ESTIMATE of employment:
Σ count[size class] × midpoint (MIDPOINTS below). It is labelled as such and is meant as a relative weight
(location quotients, allocation keys), not an employment statistic. StatCan cautions against using
Business Counts as a time series.

Interim shape (`data`):
    ref_date "2026-01", sizes [8 class labels], midpoints [8 floats]
    naics: {code: title}
    cmas: {cmauid: {"name": str, "ind": {code: [n1..n8]}}}      counts per size class, in `sizes` order
    csds: {csduid: {"name": str, "ind": {code: [n1..n8]}}}
    est_emp: {"cmas": {uid: {code: int}}, "csds": {uid: {code: int}}}   ESTIMATE (count × midpoint)
Missing codes mean zero establishments (the table only lists non-zero cells).
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan_econ as sc

PID = "33101176"
SIZES = ["1 to 4 employees", "5 to 9 employees", "10 to 19 employees", "20 to 49 employees",
         "50 to 99 employees", "100 to 199 employees", "200 to 499 employees", "500 plus employees"]
MIDPOINTS = [2.5, 7.0, 15.0, 35.0, 75.0, 150.0, 350.0, 750.0]


def _keep(code: str) -> bool:
    return code in ("1", "2") or (code.replace("-", "").isdigit() and (len(code) in (2, 3) or "-" in code))


class CaBusinessCounts(Source):
    info = SourceInfo(
        id="ca_business_counts",
        title="Canadian Business Counts, with employees, by CMA and census subdivision (33-10-1176)",
        publisher="Statistics Canada",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3310117601",
        license=sc.LICENSE,
        description="Number of business locations with employees, by metro area and municipality (census "
        "subdivision), industry (NAICS sectors and subsectors) and employment-size class. Employment derived "
        "from it is an ESTIMATE: each size class's count times the class midpoint (e.g. 20–49 employees → 35). "
        "Head offices can make a city look bigger in an industry than its actual operations (e.g. oil and gas "
        "in Calgary).",
        used_for=["Estimated employment by industry (district specialisation)", "GDP allocation keys (estimate)"],
    )

    def fetch(self, force=False):
        self.download(sc.url(PID), sc.fname(PID), force=force, expect_binary=True)

    def process(self):
        naics: dict[str, str] = {}
        geos = {"cma": {}, "csd": {}}
        ref = None
        idx = None
        for header, row in sc.rows(self.raw_dir / sc.fname(PID), PID, dict_rows=False):
            if idx is None:
                idx = {h: i for i, h in enumerate(header)}
                iG, iD, iS, iN, iV = (idx[k] for k in ("GEO", "DGUID", "Employment size",
                                                       "North American Industry Classification System (NAICS)",
                                                       "VALUE"))
            size = row[iS]
            if size not in SIZES:
                continue  # "Total, with employees" is the sum of the classes
            label = row[iN]
            code = sc.code_of(label)
            if not code or not _keep(code):
                continue
            g = sc.geo(row[iD])
            if not g or g[0] not in geos:
                continue
            v = sc.num(row[iV])
            if not v:
                continue
            ref = ref or row[0]
            naics.setdefault(code, sc.strip_code(label))
            rec = geos[g[0]].setdefault(g[1], {"name": row[iG], "ind": {}})
            rec["ind"].setdefault(code, [0] * len(SIZES))[SIZES.index(size)] += int(v)
        est = {k: {uid: {c: round(sum(n * m for n, m in zip(cnt, MIDPOINTS))) for c, cnt in r["ind"].items()}
                   for uid, r in recs.items()} for k, recs in geos.items()}
        if len(geos["csd"]) < 1000 or len(geos["cma"]) < 30:
            raise RuntimeError(f"33-10-1176: too few geographies ({len(geos['cma'])} CMA, {len(geos['csd'])} CSD)")
        return {
            "vintage": f"StatCan 33-10-1176 Canadian Business Counts, {ref}",
            "ref_date": ref,
            "sizes": SIZES,
            "midpoints": MIDPOINTS,
            "naics": naics,
            "cmas": geos["cma"],
            "csds": geos["csd"],
            "est_emp": {"cmas": est["cma"], "csds": est["csd"]},
            "_files": [sc.fname(PID)],
        }
