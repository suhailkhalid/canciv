"""CIHI health-system data tables (XLSX): physicians, nurses, hospital beds, hospital stays, ED visits, surgical wait
times and national health expenditure — by province/territory and, where CIHI publishes it, by health region.

LICENCE — NOT an open licence. CIHI Terms of Use (https://www.cihi.ca/en/about-cihi/terms-of-use, read 2026-11-26):
  * "You may freely use and reproduce CIHI Materials for the purposes of education, non-commercial research,
    internal reference and private study." No commercial use without CIHI's prior written authorization.
  * "you may not incorporate CIHI Materials into commercial textbooks or into software applications of any kind
    without CIHI's express prior written authorization" — canciv is a (non-commercial) web application: shipping these
    numbers inside it arguably needs written permission (copyright@cihi.ca). See research/interim/cihi_terms.md.
  * You must credit CIHI as the source (and CIHI's licensors where the material contains licensed elements, e.g.
    Scott's Medical Database / OMP Canadian Medical Directory for physicians); do not remove copyright notices; do
    not sell; do not substitute modified CIHI Materials for the originals; no "recalculation / reverse engineering".
This module only ingests the published tables as-is (no recalculated CIHI indicators); values are copied verbatim.

Files (all direct XLSX downloads from cihi.ca/sites/default/files/document/, no JS/login needed, so nothing is
vendored): see FILES below. Parsed with a stdlib-only XLSX reader (zipfile + ElementTree).

Health-region keys: physicians Table C carries CIHI "map codes" (4 digits, PRUID + 2) which correspond to StatCan
HRUIDs; nurses Table 12 and wait-times regional rows carry names only. Names are matched to the physician map codes
within the same province (normalised: lowercase, dashes/accents folded, "(n.s.)"-style suffixes removed);
`hruid` is null where no match. CIHI's HR vintage is the one current in its 2025/2026 releases (Ontario = 6 Ontario
Health regions, not the 2023 StatCan public-health-unit HRs!) — see the contract note for the HR→CD approach.

Interim (`data`): one block per dataset, each with its own `file`, `period`, `unit` and `notes`:
    physicians: {per100k_series: {total|family|specialist: {PRUID|"01": {year: v}}},
                 health_regions: {map_code: {name, pr, fm_2021, fm_2025, fm_per100k_2025, sp_2021, sp_2025,
                                             sp_per100k_2025}}}
    nurses:     {direct_care_per10k: {type: {PRUID|"selected": {year: v}}},
                 health_regions: [{pr, name, hruid, type, per10k: {year: v}}]}
    beds:       {period, counts: {PRUID|"01x": {setting: n}}, per100k: {...}}
    hospital_stays: {asr_series: {fy: {rate, alos}}, by_pr: {PRUID|"01x": {...}}}
    ed:         {period, by_pr: {PRUID|"01x": {...}}}
    wait_times: {years, indicators, provinces: {PRUID|"01": {indicator: {metric: {year: v}}}},
                 regions: [{pr, region, hruid, indicator, metric, year, v}]}
    nhex:       {years, forecast_years, total|public|private: {per_capita|millions: {PRUID|"01": {year: v}}},
                 pct_gdp: {...}}
"01x" = CIHI's "Canada (excluding …)" aggregates, kept with their label. 'n/a', 'n/r', '—', '§' -> null.
"""

from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from ..core.source import Source, SourceInfo

BASE = "https://www.cihi.ca/sites/default/files/document/"
FILES = {
    "physicians": "supply-distribution-migration-physicians-in-canada-2025-data-tables-en.xlsx",
    "nurses": "nursing-in-canada-2016-2025-data-tables-en.xlsx",
    "beds": "hospital-beds-2024-2025-data-tables-en.xlsx",
    "stays": "dad-hmdb-childbirth-2024-2025-data-tables-en.xlsx",
    "ed": "emergency-department-visits-apr-2025-mar-2026-data-tables-en.xlsx",
    "wait": "wait-times-priority-province-canada-2008-2025-data-tables-en.xlsx",
    "nhex_b": "nhex-series-b-2026-en.xlsx",
}
TERMS_URL = "https://www.cihi.ca/en/about-cihi/terms-of-use"
LICENSE = ("CIHI Terms of Use — NOT open: free use/reproduction for education, non-commercial research, internal "
           "reference and private study only; no commercial use, and no incorporation into software applications "
           "of any kind, without CIHI's prior written authorization (copyright@cihi.ca); must credit "
           "\"Canadian Institute for Health Information\" (and CIHI's licensors, e.g. Scott's Medical Database / "
           "OMP for physician data); do not remove copyright notices, sell, or substitute modified CIHI Materials "
           "for the originals. " + TERMS_URL)
ATTRIBUTION = "Source: Canadian Institute for Health Information (CIHI)."

PR = {  # every spelling CIHI uses -> PRUID
    "n.l.": "10", "newfoundland and labrador": "10", "p.e.i.": "11", "prince edward island": "11",
    "n.s.": "12", "nova scotia": "12", "n.b.": "13", "new brunswick": "13", "que.": "24", "quebec": "24",
    "ont.": "35", "ontario": "35", "man.": "46", "manitoba": "46", "sask.": "47", "saskatchewan": "47",
    "alta.": "48", "alberta": "48", "b.c.": "59", "british columbia": "59", "y.t.": "60", "yukon": "60",
    "n.w.t.": "61", "northwest territories": "61", "nun.": "62", "nunavut": "62", "canada": "01",
    "canada (average)": "01",
}

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_xlsx(path) -> dict[str, list[list[str]]]:
    """{sheet name: rows (list of cell strings, '' for empty)} — values as stored (numbers unformatted)."""
    z = zipfile.ZipFile(path)
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            ss.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS):
        t = rels[s.get(RNS)].lstrip("/")
        t = t if t.startswith("xl/") else "xl/" + t
        rows = []
        for row in ET.fromstring(z.read(t)).iter(f"{{{NS['m']}}}row"):
            vals = {}
            for c in row.findall("m:c", NS):
                ref = re.match(r"[A-Z]+", c.get("r")).group()
                ci = 0
                for ch in ref:
                    ci = ci * 26 + ord(ch) - 64
                typ, v = c.get("t"), c.find("m:v", NS)
                if typ == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                elif v is None:
                    continue
                elif typ == "s":
                    val = ss[int(v.text)]
                else:
                    val = v.text or ""
                vals[ci - 1] = val
            rows.append([vals.get(i, "") for i in range(max(vals) + 1)] if vals else [])
        out[s.get("name").strip()] = rows
    return out


def num(v):
    v = (v or "").strip().replace(",", "")
    if not re.match(r"^-?\d", v):
        return None
    try:
        f = float(v.rstrip("%"))
    except ValueError:
        return None
    return int(f) if f.is_integer() and "." not in v and "E" not in v.upper() else round(f, 6)


def pr_of(label: str):
    s = re.sub(r"[*†‡§]+", "", (label or "")).strip().lower()
    s = re.sub(r"\s+", " ", s)
    if s in PR:
        return PR[s]
    if s.startswith("canada"):
        return "01x:" + label.strip()
    return None


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\((n\.?s\.?|n\.?l\.?|alta\.?|regional.*|total)\)", "", s)
    s = re.sub(r"[–—-]", " ", s)
    s = re.sub(r"\b(region|zone|health|network|regional|authority|hsda|lhin)\b", " ", s)
    return " ".join(re.findall(r"[a-z0-9]+", s))


# Regions CIHI names in nurses / wait-times tables that are not physician map codes. Verified against StatCan
# 13-10-0988 (2023 HR boundaries): Alberta's 5 zones are HRUIDs 4831-4835 (CIHI's physician table instead uses 7
# "corridors" 4841-4847). BC's 5 health authorities are aggregates of HSDAs whose HRUIDs share the 3-digit
# prefix (Interior 591x, Fraser 592x, Vancouver Coastal 593x, Island 594x, Northern 595x).
EXTRA_HR = {
    ("48", "south"): "4831", ("48", "calgary"): "4832", ("48", "central"): "4833",
    ("48", "edmonton"): "4834", ("48", "north"): "4835",
}
BC_HA = {"interior": "591", "fraser": "592", "vancouver coastal": "593", "island": "594", "northern": "595"}


def match_hr(p, name, by_name, all_codes):
    """-> (hruid | None, [member hruids] | None)."""
    n = norm(name)
    if (p, n) in by_name:
        return by_name[(p, n)], None
    if (p, n) in EXTRA_HR:
        return EXTRA_HR[(p, n)], None
    if p == "59" and n in BC_HA:
        return None, sorted(c for c in all_codes if c.startswith(BC_HA[n]))
    return None, None


def find_row(rows, pred, start=0):
    for i in range(start, len(rows)):
        if rows[i] and pred(rows[i]):
            return i
    raise RuntimeError("row not found")


def year_block(rows, title_prefix):
    """Tables laid out as: title row, header row ['Year'|..., PT abbreviations..., 'Canada'], then one row per year."""
    i = find_row(rows, lambda r: r[0].startswith(title_prefix))
    head = rows[i + 1]
    out = {}
    for r in rows[i + 2:]:
        if not r or not re.match(r"^\d{4}", r[0].strip()):
            break
        y = r[0].strip()
        for j, h in enumerate(head[1:], 1):
            p = pr_of(h)
            if p:
                out.setdefault(p, {})[y] = num(r[j]) if j < len(r) else None
    return out


class CACihi(Source):
    info = SourceInfo(
        id="ca_cihi",
        title="Health system data tables: physicians, nurses, hospital beds and stays, emergency visits, surgical "
        "wait times, health spending (Canadian Institute for Health Information)",
        publisher="Canadian Institute for Health Information (CIHI)",
        homepage="https://www.cihi.ca/en/access-data-and-reports/data-tables",
        license=LICENSE,
        description="Published CIHI data tables, copied as-is: physicians per 100,000 people by province (1971–2025) "
        "and family physicians and specialists by health region (2025); regulated nurses in direct care per "
        "10,000 people by province and health region (2016–2025); staffed hospital beds by province (2024–2025); "
        "hospitalizations and alternate-level-of-care days (2024–2025); emergency department visits and time spent "
        "in the ED (2025–2026, reporting provinces only); wait times for hip and knee replacement, cataract surgery "
        "and other priority procedures (share treated within the medical benchmark, 2008–2025); and total, public "
        "and private health spending per person by province (1975–2026; 2025 and 2026 are CIHI forecasts). "
        "Coverage varies by table and some provinces are missing for some years. " + ATTRIBUTION,
        used_for=["Health advisor charts (province)", "Physician / nurse supply by health region"],
    )

    def fetch(self, force=False):
        for f in FILES.values():
            self.download(BASE + f, f, force=force, expect_binary=True)

    def _book(self, key):
        return read_xlsx(self.raw_dir / FILES[key])

    # ------------------------------------------------------------------ physicians
    def physicians(self):
        b = self._book("physicians")
        series = {
            "total": year_block(b["Table 17.0"], "Table 17.0"),
            "family": year_block(b["Table 17.1"], "Table 17.1"),
            "specialist": year_block(b["Table 17.2"], "Table 17.2"),
        }
        rows = b["Table C Health regions"]
        h = find_row(rows, lambda r: r[0] == "Jurisdiction")
        hdr = [re.sub(r"\s+", " ", c) for c in rows[h]]
        assert "Family medicine physicians per 100,000 population, 2025" in hdr[6] and "Specialist" in hdr[13], hdr
        hrs, cur_pr = {}, None
        for r in rows[h + 1:]:
            if not r or r[0].startswith("Notes"):
                break
            r = r + [""] * (17 - len(r))
            if r[0]:
                cur_pr = pr_of(r[0]) or pr_of(r[2])
                continue
            code = r[1].strip()
            if not re.match(r"^\d{4}$", code):
                continue  # "Unknown" rows
            hrs[code] = {"name": r[2].strip(), "pr": cur_pr, "fm_2021": num(r[3]), "fm_2025": num(r[4]),
                         "fm_per100k_2025": num(r[6]), "sp_2021": num(r[10]), "sp_2025": num(r[11]),
                         "sp_per100k_2025": num(r[13])}
        return {"file": FILES["physicians"], "unit": {"per100k": "physicians per 100,000 population",
                                                      "fm/sp": "number of physicians (Dec 31)"},
                "notes": "Scott's Medical Database (CIHI; raw data © OMP Canadian Medical Directory). Ontario 2025 "
                         "and Canada 2025 totals withheld by CIHI ('—', data release delayed) -> null. HR map codes "
                         "as published (PRUID + 2 digits).",
                "per100k_series": series, "health_regions": hrs}

    # ------------------------------------------------------------------ nurses
    def nurses(self, phys_hrs):
        b = self._book("nurses")
        rows = b["Table 6"]
        h = find_row(rows, lambda r: r[0] == "Type of professional")
        head = rows[h]
        prov, typ = {}, None
        for r in rows[h + 1:]:
            if not r or r[0] == "Notes":
                break
            if r[0]:
                typ = r[0]
            y = r[1]
            for j, lab in enumerate(head[2:], 2):
                p = pr_of(lab.replace("\n", " "))
                if p is None and "Northwest Territories/" in lab:
                    p = "61+62"
                if p is None and lab.startswith("Selected jurisdictions"):
                    p = "selected"
                if p:
                    prov.setdefault(typ, {}).setdefault(p, {})[y] = num(r[j]) if j < len(r) else None
        rows = b["Table 12"]
        h = find_row(rows, lambda r: r[0] == "Type of professional")
        years = rows[h][3:]
        by_name = {}
        for code, rec in phys_hrs.items():
            by_name.setdefault((rec["pr"], norm(rec["name"])), code)
        hr, unmatched = [], set()
        for r in rows[h + 1:]:
            if len(r) < 4 or r[0] in ("", "Notes"):
                if r and r[0] == "Notes":
                    break
                continue
            p = pr_of(r[1])
            name = r[2].strip()
            code, members = None, None
            if name.startswith("Other"):
                unmatched.add((p, name))  # "Other*" = HR unknown; kept, never mapped
            elif "(total)" not in name.lower() and "regional integrated" not in name.lower():
                code, members = match_hr(p, name, by_name, phys_hrs)
                if code is None and members is None:
                    unmatched.add((p, name))
            hr.append({"pr": p, "name": name, "hruid": code, "hruid_members": members, "type": r[0],
                       "per10k": {y: num(r[3 + i]) if 3 + i < len(r) else None for i, y in enumerate(years)}})
        return {"file": FILES["nurses"], "unit": "regulated nurses employed in direct care per 10,000 population",
                "notes": "Health Workforce Database (CIHI). Types: NP, RN, LPN, RPN. '—' (not reported / data "
                         "quality) -> null; several provinces missing for some years (see workbook notes). HR rows "
                         "matched to physician map codes by name; hruid null where no match.",
                "direct_care_per10k": prov, "health_regions": hr,
                "unmatched_regions": sorted(f"{p}:{n}" for p, n in unmatched)}

    # ------------------------------------------------------------------ beds
    def beds(self):
        rows = self._book("beds")["Table 2"]
        out = {}
        for title, key in (("Table 2.1", "counts"), ("Table 2.2", "per100k")):
            i = find_row(rows, lambda r, t=title: r[0].startswith(t))
            head = [re.sub(r"[†‡\s]+", " ", c).strip() for c in rows[i + 1]]
            for r in rows[i + 2:]:
                if not r or r[0] == "Notes":
                    break
                p = pr_of(r[0])
                out.setdefault(key, {})[p] = {head[j]: num(r[j]) for j in range(1, len(head)) if j < len(r)}
        # check: counts sum to "Canada (excluding Nunavut)"
        cnt = out["counts"]
        tot = next(v for k, v in cnt.items() if k.startswith("01x"))
        s = sum(v["Total Hospital Beds"] or 0 for k, v in cnt.items() if not k.startswith("01x"))
        if s != tot["Total Hospital Beds"]:
            raise RuntimeError(f"beds sum {s} != {tot['Total Hospital Beds']}")
        return {"file": FILES["beds"], "period": "2024–2025",
                "unit": {"counts": "staffed beds in operation", "per100k": "beds per 100,000 population"},
                "notes": "Canadian MIS Database (CIHI) and MSSS Quebec. Nunavut not reported. 'n/r' -> null.",
                **out}

    # ------------------------------------------------------------------ hospital stays
    def stays(self):
        b = self._book("stays")
        rows = b["Table 1"]
        i = find_row(rows, lambda r: r[0] == "Fiscal year")
        asr = {}
        for r in rows[i + 1:]:
            if not r or not re.match(r"^\d{4}", r[0]):
                break
            asr[r[0]] = {"rate_per100k": num(r[1]), "alos_days": num(r[2])}
        rows = b["Table 7"]
        i = find_row(rows, lambda r: r[0] == "Province/territory")
        head = [re.sub(r"\s+", " ", c).strip() for c in rows[i]]
        by = {}
        for r in rows[i + 1:]:
            if not r or r[0] == "Notes":
                break
            by[pr_of(r[0])] = {head[j]: num(r[j]) for j in range(1, len(head)) if j < len(r)}
        tot = next(v for k, v in by.items() if k.startswith("01x"))
        k0 = head[1]
        s = sum(v[k0] for k, v in by.items() if not k.startswith("01x"))
        if s != tot[k0]:
            raise RuntimeError(f"hospitalizations sum {s} != {tot[k0]}")
        return {"file": FILES["stays"], "notes": "Hospital Morbidity Database / OMHRS (CIHI). Table 7 excludes "
                "Quebec (ALC not reported). Canada series is age–sex-standardized per 100,000.",
                "asr_series": asr, "by_pr": by}

    # ------------------------------------------------------------------ ED
    def ed(self):
        rows = self._book("ed")["Table 1"]
        i = find_row(rows, lambda r: r[0].startswith("Province/territory"))
        head = [re.sub(r"[†‡§*\s]+", " ", c).strip() for c in rows[i]]
        by = {}
        for r in rows[i + 1:]:
            if not r or r[0] == "Notes":
                break
            p = pr_of(r[0]) or ("01x:" + r[0] if r[0].startswith("Total") else None)
            by[p] = {head[j]: num(r[j]) for j in range(1, len(head)) if j < len(r)}
        tot = next(v for k, v in by.items() if k.startswith("01x"))
        k0 = head[1]
        s = sum(v[k0] or 0 for k, v in by.items() if not k.startswith("01x"))
        if s != tot[k0]:
            raise RuntimeError(f"ED visits sum {s} != {tot[k0]}")
        return {"file": FILES["ed"], "period": "April 2025 to March 2026",
                "unit": "visits; length of stay in hours",
                "notes": "NACRS (CIHI). Only reporting provinces/territories; P.E.I., Man., Sask., B.C. are partial "
                         "(participating EDs only); N.S. n/a; N.L., N.B., N.W.T., Nun. absent. Not comparable "
                         "as population rates.", "by_pr": by}

    # ------------------------------------------------------------------ wait times
    def wait(self, phys_hrs):
        rows = self._book("wait")["Table 1"]
        i = find_row(rows, lambda r: r[0] == "Reporting level")
        by_name = {}
        for code, rec in phys_hrs.items():
            by_name.setdefault((rec["pr"], norm(rec["name"])), code)
        prov, regions, years, inds, unmatched = {}, [], set(), set(), set()
        for r in rows[i + 1:]:
            if len(r) < 8:
                continue
            level, pname, reg, ind, met, yr, unit, val = r[:8]
            if not re.match(r"^\d{4}$", yr):
                continue  # fiscal/partial-year rows ('2024FY', '2024Q3Q4') are kept out of the annual series
            v = num(val)
            years.add(yr)
            inds.add(ind)
            if level in ("Provincial", "National"):
                p = "01" if level == "National" else pr_of(pname)
                prov.setdefault(p, {}).setdefault(ind, {}).setdefault(met, {})[yr] = v
            elif level == "Regional":
                p = pr_of(pname)
                code, members = match_hr(p, reg, by_name, phys_hrs)
                if code is None and members is None:
                    unmatched.add(f"{p}:{reg}")
                regions.append({"pr": p, "region": reg, "hruid": code, "hruid_members": members,
                                "indicator": ind, "metric": met,
                                "year": yr, "v": v})
        for p, d in prov.items():
            for ind, mets in d.items():
                for y, v in mets.get("% meeting benchmark", {}).items():
                    if v is not None and not 0 <= v <= 100:
                        raise RuntimeError(f"{p} {ind} {y} % benchmark {v}")
        return {"file": FILES["wait"], "years": sorted(years), "indicators": sorted(inds),
                "unit": {"% meeting benchmark": "percent", "50th percentile": "days", "90th percentile": "days",
                         "Volume": "cases"},
                "notes": "CIHI wait times for priority procedures, calendar years. Benchmarks: hip/knee "
                         "replacement 182 days, cataract surgery 112 days (high-risk) per CIHI. 'n/a' -> null.",
                "provinces": prov, "regions": regions, "unmatched_regions": sorted(unmatched)}

    # ------------------------------------------------------------------ NHEX
    def nhex(self):
        b = self._book("nhex_b")
        out = {}
        spec = {"total": ("Total", "B.1"), "public": ("Public", "B.3"), "private": ("Private", "B.2")}
        for key, (sheet, t) in spec.items():
            rows = b[sheet]
            out[key] = {"millions": year_block(rows, f"Table {t}.1.a"),
                        "per_capita": year_block(rows, f"Table {t}.2.a")}
        out["pct_gdp"] = year_block(b["Total"], "Table B.1.3.a")
        years = sorted(out["total"]["per_capita"]["01"])
        fc = [y for y in years if y.endswith("f")]
        # check: public + private = total (per capita, Canada & provinces, within rounding)
        for p, ser in out["total"]["per_capita"].items():
            for y, v in ser.items():
                pu, pv = out["public"]["per_capita"].get(p, {}).get(y), out["private"]["per_capita"].get(p, {}).get(y)
                if None not in (v, pu, pv) and abs(pu + pv - v) > 1:
                    raise RuntimeError(f"NHEX {p} {y}: public+private {pu + pv} != total {v}")
        return {"file": FILES["nhex_b"], "years": years, "forecast_years": fc,
                "unit": {"millions": "millions of current dollars", "per_capita": "current dollars per person",
                         "pct_gdp": "percent of provincial/territorial GDP"},
                "notes": "National Health Expenditure Database (CIHI), 2026 release. Years ending in ' f' are CIHI "
                         "forecasts (estimates), not actuals.", **out}

    def process(self):
        phys = self.physicians()
        data = {
            "physicians": phys,
            "nurses": self.nurses(phys["health_regions"]),
            "beds": self.beds(),
            "hospital_stays": self.stays(),
            "ed": self.ed(),
            "wait_times": self.wait(phys["health_regions"]),
            "nhex": self.nhex(),
        }
        ph = phys["per100k_series"]["total"]
        if len(phys["health_regions"]) < 70:
            raise RuntimeError(f"only {len(phys['health_regions'])} physician HRs")
        for p, ser in ph.items():
            for y, v in ser.items():
                if v is not None and not 0 <= v <= 600:
                    raise RuntimeError(f"physicians per 100k {p} {y} = {v}")
        print(f"    physicians: {len(phys['health_regions'])} HRs; nurses HR rows "
              f"{len(data['nurses']['health_regions'])} ({len(data['nurses']['unmatched_regions'])} unmatched names); "
              f"wait-times regional rows {len(data['wait_times']['regions'])} "
              f"({len(data['wait_times']['unmatched_regions'])} unmatched regions); NHEX years "
              f"{data['nhex']['years'][0]}..{data['nhex']['years'][-1]}")
        return {"vintage": "CIHI data tables released 2025–2026 (see per-block file/period)",
                "_files": list(FILES.values()), "license": LICENSE, "attribution": ATTRIBUTION,
                "terms_url": TERMS_URL, **data}
