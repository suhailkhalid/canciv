"""Religion by census division, Census of Population 2021 (StatCan table 98-10-0354).

Canadian analogue of usrc_2020.py. A census (self-reported affiliation of everyone in private households), not a
count of congregation adherents, so "No religion" is a real category here.
"""

from __future__ import annotations

import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc
from ._ca_util import dguid_uid, num, statcan_rows

URL = "https://www150.statcan.gc.ca/n1/tbl/csv/98100354-eng.zip"
FILE = "98100354-eng.zip"

# Column label (after "Religion (25):", footnote stripped) -> key.
RELIGIONS = {
    "Total - Religion": "total", "Buddhist": "buddhist", "Christian": "christian",
    "Christian, n.o.s.": "christian_nos", "Anabaptist": "anabaptist", "Anglican": "anglican", "Baptist": "baptist",
    "Catholic": "catholic", "Christian Orthodox": "orthodox", "Jehovah's Witness": "jehovahs_witness",
    "Latter Day Saints": "latter_day_saints", "Lutheran": "lutheran",
    "Methodist and Wesleyan (Holiness)": "methodist_wesleyan", "Pentecostal and other Charismatic": "pentecostal",
    "Presbyterian": "presbyterian", "Reformed": "reformed", "United Church": "united_church",
    "Other Christian and Christian-related traditions": "other_christian", "Hindu": "hindu", "Jewish": "jewish",
    "Muslim": "muslim", "Sikh": "sikh", "Traditional (North American Indigenous) spirituality": "indigenous_spirituality",
    "Other religions and spiritual traditions": "other_religions", "No religion and secular perspectives": "no_religion",
}


class CAReligion(Source):
    info = SourceInfo(
        id="ca_religion",
        title="Religion by census division, 2021 Census (StatCan 98-10-0354)",
        publisher="Statistics Canada",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810035401",
        license="Statistics Canada Open Licence",
        description="Population in private households by religion (25 categories, incl. 'No religion and secular "
        "perspectives'), all ages and genders, for every census division, province and Canada, 2021 Census "
        "(25% long-form sample, so counts are weighted estimates rounded to 5). Christian is the sum of its "
        "denominations, including 'Christian, n.o.s.'.",
        used_for=["Religion lens: largest tradition and share with no religion by census division"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)
        sc.fetch_table(self, sc.POP_PID, force=force)

    def process(self):
        cds, prs, canada = {}, {}, None
        big = sc.big_csds(self)  # municipality tier (pop >= 50k UNION top 10 per PR/territory)
        csds = {}
        cols = None
        for r in statcan_rows(self.raw_dir / FILE, "98100354.csv"):
            if cols is None:
                cols = {}
                for c in r:
                    m = re.match(r"Religion \(25\):(.*?)\[\d+\]$", c or "")
                    if m and m.group(1) in RELIGIONS:
                        cols[RELIGIONS[m.group(1)]] = c
                missing = set(RELIGIONS.values()) - set(cols)
                if missing:
                    raise RuntimeError(f"{FILE}: religion columns missing {missing}")
            if r["Age (15C)"] != "Total - Age" or r["Gender (3)"] != "Total - Gender" or r["Statistics (2)"] != "2021 Counts":
                continue
            rec = {k: (int(v) if (v := num(r[c])) is not None else None) for k, c in cols.items()}
            level, uid = dguid_uid(r["DGUID"])
            name = r["GEO"]
            if level == "0003":
                cds[uid] = {"name": re.sub(r"\s*\(.*\)$", "", name), **rec}
            elif level == "0005" and uid in big:
                csds[uid] = {"name": big[uid]["name"], **rec}
            elif level == "0002":
                prs[uid] = {"name": name, **rec}
            elif level == "0000":
                canada = rec
        if len(cds) < 290:
            raise RuntimeError(f"{FILE}: only {len(cds)} census divisions (expected 293)")
        tor = cds.get("3520")
        if not tor or not 0.2 < tor["no_religion"] / tor["total"] < 0.5:
            raise RuntimeError(f"Toronto (3520) looks wrong: {tor}")
        # 98-10-0354 publishes CSD rows only for larger CSDs: every tier CSD >= 5,000 must be present
        absent = [u for u in big if u not in csds and big[u]["pop"] >= 5000]
        if absent or csds.get("3524001", {}).get("total", 0) < 200_000:
            raise RuntimeError(f"CSD religion: {len(csds)}/{len(big)}, absent {absent}; Oakville {csds.get('3524001')}")
        print(f"    {len(csds)} CSDs; {len(cds)} census divisions, {len(prs)} provinces/territories; Canada no religion "
              f"{canada['no_religion'] / canada['total']:.1%}")
        return {"vintage": "Census of Population 2021 (98-10-0354)", "year": 2021, "_files": [FILE, sc.raw_file(self, sc.POP_PID)],
                "unit": "persons in private households", "religions": list(RELIGIONS.values()),
                "canada": canada, "provinces": prs, "cds": dict(sorted(cds.items())),
                # additive: municipality tier, CSDUID (7-digit) -> {name, <religion keys>}; small CSDs may be null
                "csd": dict(sorted(csds.items()))}
