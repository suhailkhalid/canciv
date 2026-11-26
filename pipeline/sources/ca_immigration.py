"""Immigration dynamics 2015 → latest: permanent residents, temporary residents, asylum claimants.

StatCan (estimates, quarterly):
* 17-10-0121  non-permanent residents (NPR) stock by type, Canada + provinces, quarterly from 2021-Q3
* 17-10-0040  components of international migration (immigrants, emigrants, net NPR...), quarterly
* 17-10-0149  components of population change by CMA/CA (annual July-June), streamed & filtered to
              all ages / total gender — the only sub-provincial view of net NPR flows

IRCC open data (administrative counts, monthly from Jan 2015; rounded to 5, "--" = 0-5 → stored as
null; preliminary and revised):
* ODP-PR-PT_CMA.csv          new permanent residents by CMA of intended destination
* ODP-PR-Citz.csv            new permanent residents by country of citizenship (Canada)
* ODP-TR-Study-IS_PT_study   study permit holders by province & study level (permit-effective month)
* ODP-TR-Study-IS_CITZ       study permit holders by country of citizenship
* ODP-TR-Work-IMP-PT_program International Mobility Program work permit holders by province & program
* EN_ODP-TR-Work-TFWP_PT_program_sign.xlsx  TFWP work permit holders by province
* ODP-TR-Work-IMP-CITZ       IMP work permit holders by country of citizenship
* ODP-Asylum-PT_OfficeType   asylum claimants by province of claim & office type

IRCC files are tab-separated, UTF-8 with BOM today (historically UTF-16): both handled.
Permit-holder counts are people whose permit became effective in that month (flows), not stock.
"""

from __future__ import annotations

import csv
import io
import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc
from ._ca_util import xlsx_rows

IRCC = "https://www.ircc.canada.ca/opendata-donneesouvertes/data/"
FILES = {
    "pr_cma": "ODP-PR-PT_CMA.csv",
    "pr_citz": "ODP-PR-Citz.csv",
    "study_pt": "ODP-TR-Study-IS_PT_study.csv",
    "study_citz": "ODP-TR-Study-IS_CITZ.csv",
    "imp_pt": "ODP-TR-Work-IMP-PT_program.csv",
    "imp_citz": "ODP-TR-Work-IMP-CITZ.csv",
    "tfwp_pt": "EN_ODP-TR-Work-TFWP_PT_program_sign.xlsx",
    "asylum_pt": "ODP-Asylum-PT_OfficeType.csv",
}
# municipality tier (additive): name-only IRCC files keyed (province, census division, CSD) of intended destination
CSD_FILES = {
    "pr_csd": "ODP-PR-CSD.csv",  # PR admissions by PT/CD/CSD, monthly from 2015
    "pgwp_csd": "ODP-TR-Work-PGWP-PT_CSD.csv",  # PGWP holders (IMP post-graduate employment) by PT/CD/CSD, monthly
}
NPR_PID, INTL_PID, CMA_COMP_PID, DELIN_PID = "17100121", "17100040", "17100149", "98100003"
FIRST_YEAR = 2015
MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
PROV = {
    "Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12", "New Brunswick": "13",
    "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47", "Alberta": "48",
    "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62",
}


def ircc_num(v: str):
    v = (v or "").strip().replace(",", "")
    if v in ("", "--"):
        return None  # suppressed 0-5
    try:
        return int(v)
    except ValueError:
        return None


def _keep_cma_comp(row, header):
    idx = {h.lstrip("\ufeff"): i for i, h in enumerate(header)}
    return (
        int(row[idx["REF_DATE"]][:4]) >= FIRST_YEAR
        and row[idx["Gender"]].startswith("Total")
        and row[idx["Age group"]] == "All ages"
    )


def _norm(s: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return "".join(ch for ch in s if ch.isalnum())


class CaImmigration(Source):
    info = SourceInfo(
        id="ca_immigration",
        title="Immigration: permanent residents, temporary residents and asylum claimants (StatCan + IRCC)",
        publisher="Statistics Canada (17-10-0121, 17-10-0040, 17-10-0149); Immigration, Refugees and Citizenship Canada (open data)",
        homepage="https://open.canada.ca/data/en/dataset/f7e5498e-0ad8-4417-85c9-9b8aff9b9eda",
        license="Statistics Canada Open Licence; Open Government Licence – Canada (IRCC)",
        description="How many people arrive and settle: new permanent residents each month by metro area and by "
        "country of citizenship, new study and work permit holders by province and by country, asylum claimants "
        "by province, and Statistics Canada's quarterly estimates of the non-permanent resident population (by "
        "type) and of international migration, plus yearly migration components by metro area. StatCan figures "
        "are estimates; IRCC counts are preliminary administrative counts rounded to 5 (values 0-5 suppressed).",
        used_for=["Immigration (arrivals, temporary residents)", "Population growth drivers"],
    )

    def fetch(self, force=False):
        for name in FILES.values():
            self.download(IRCC + name, name, force=force, expect_binary=name.endswith(".xlsx"))
        for name in CSD_FILES.values():
            self.download(IRCC + name, name, force=force)
        sc.fetch_table(self, sc.POP_PID, force=force)
        for pid in (NPR_PID, INTL_PID, DELIN_PID):
            sc.fetch_table(self, pid, force=force)
        sc.fetch_table_filtered(self, CMA_COMP_PID, _keep_cma_comp, force=force)

    # ---------------------------------------------------------------- IRCC readers
    def _ircc(self, key):
        raw = (self.raw_dir / {**FILES, **CSD_FILES}[key]).read_bytes()
        enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
        rd = csv.DictReader(io.StringIO(raw.decode(enc)), delimiter="\t")
        for r in rd:
            y = (r.get("EN_YEAR") or "").strip()
            m = MONTHS.get((r.get("EN_MONTH") or "").strip())
            if not y.isdigit() or not m or int(y) < FIRST_YEAR:
                continue
            yield f"{y}-{m:02d}", r

    @staticmethod
    def _series(acc: dict, months: list[str]):
        return [acc.get(m) for m in months]

    def _monthly(self, key, group_fn):
        """{group: {month: total}} summing rows (suppressed cells count as 0 in sums, flagged)."""
        out: dict[str, dict] = {}
        for month, r in self._ircc(key):
            g = group_fn(r)
            if g is None:
                continue
            v = ircc_num(r.get("TOTAL", r.get("Total"))) or 0
            d = out.setdefault(g, {})
            d[month] = d.get(month, 0) + v
        return out

    def _tfwp(self):
        rows = xlsx_rows(self.raw_dir / FILES["tfwp_pt"])
        hdr = next(i for i, r in enumerate(rows) if r and r[0].startswith("Province/territory"))
        years, mon = rows[hdr], rows[hdr + 2]
        cols, y = {}, None
        for i in range(2, len(mon)):
            if i < len(years) and years[i].isdigit():
                y = years[i]
            if mon[i] in MONTHS and y:
                cols[i] = f"{y}-{MONTHS[mon[i]]:02d}"
        out = {}
        for r in rows[hdr + 3:]:
            if r and r[0].endswith(" Total") and r[0][:-6] in PROV:
                out[PROV[r[0][:-6]]] = {m: ircc_num(r[i]) if i < len(r) else None for i, m in cols.items()}
        return out

    # ---------------------------------------------------------------- StatCan readers
    def _quarterly(self, pid, dim):
        out: dict[str, dict] = {}
        qs = set()
        idx = None
        for header, r in sc.rows(self, pid):
            if idx is None:
                idx = {h: i for i, h in enumerate(header)}
            d = r[idx["REF_DATE"]]
            if int(d[:4]) < FIRST_YEAR:
                continue
            lvl, uid = sc.geo(r[idx["DGUID"]])
            if lvl not in ("canada", "pr"):
                continue
            qs.add(d)
            out.setdefault(uid, {}).setdefault(r[idx[dim]], {})[d] = sc.num(r[idx["VALUE"]])
        qs = sorted(qs)
        return qs, {u: {k: [v.get(q) for q in qs] for k, v in comp.items()} for u, comp in out.items()}

    def process(self):
        # ---- CMA name -> CMAUID (from 98-10-0003)
        cma_names, cma_by_key = {}, {}
        for _h, r in sc.rows(self, DELIN_PID):
            lvl, uid = sc.geo(r[2])
            if lvl in ("cma", "ca"):
                cma_names[uid] = r[1]
                cma_by_key.setdefault(_norm(r[1]), []).append(uid)
                if " / " in r[1]:  # bilingual names, e.g. "Greater Sudbury / Grand Sudbury"
                    cma_by_key.setdefault(_norm(r[1].split(" / ")[0]), []).append(uid)

        # ---- IRCC PR by CMA
        unmatched = set()

        def cma_group(r):
            name = re.sub(r"\s*\([^)]*part\)$", "", r["EN_CENSUS_METROPOLITAN_AREA"].strip())  # "Ottawa - Gatineau (Quebec part)"
            pr = PROV.get(r["EN_PROVINCE_TERRITORY"].strip(), "99")
            uids = cma_by_key.get(_norm(name))
            if uids:
                return uids[0]
            unmatched.add(name)
            return f"other_{pr}"  # outside CMA/CA (or not stated) within province

        pr_cma = self._monthly("pr_cma", cma_group)
        pr_prov = self._monthly("pr_cma", lambda r: PROV.get(r["EN_PROVINCE_TERRITORY"].strip(), "not_stated"))
        months = sorted({m for d in pr_prov.values() for m in d})
        ser = lambda acc: {k: self._series(v, months) for k, v in acc.items()}  # noqa: E731

        pr_citz = self._monthly("pr_citz", lambda r: r["EN_COUNTRY_OF_CITIZENSHIP"].strip())
        study_pt = self._monthly("study_pt", lambda r: PROV.get(r["EN_PROVINCE_TERRITORY"].strip(), "not_stated"))
        study_lvl = self._monthly("study_pt", lambda r: r["EN_STUDY_LEVEL"].strip())
        study_citz = self._monthly("study_citz", lambda r: r["EN_COUNTRY_OF_CITIZENSHIP"].strip())
        imp_pt = self._monthly("imp_pt", lambda r: PROV.get(r["EN_PROVINCE_TERRITORY"].strip(), "not_stated"))
        imp_prog = self._monthly("imp_pt", lambda r: r["EN_PROGRAM_LEVEL_2"].strip())
        imp_citz = self._monthly("imp_citz", lambda r: r["EN_COUNTRY_OF_CITIZENSHIP"].strip())
        asylum_pt = self._monthly("asylum_pt", lambda r: PROV.get(r["EN_PROVINCE_TERRITORY"].strip(), "not_stated"))
        asylum_office = self._monthly("asylum_pt", lambda r: r["EN_CLAIM_OFFICE_TYPE"].strip())
        tfwp_pt = self._tfwp()

        # ---- StatCan
        q_npr, npr = self._quarterly(NPR_PID, "Non-permanent resident types")
        q_intl, intl = self._quarterly(INTL_PID, "Components of population growth")
        comp_years, cma_comp = [], {}
        idx = None
        for header, r in sc.rows(self, CMA_COMP_PID):
            if idx is None:
                idx = {h: i for i, h in enumerate(header)}
            lvl, uid = sc.geo(r[idx["DGUID"]])
            if lvl not in ("cma", "ca"):
                continue
            y = r[idx["REF_DATE"]]  # "2023/2024"
            if y not in comp_years:
                comp_years.append(y)
            cma_comp.setdefault(uid, {}).setdefault(r[idx["Components of population growth"]], {})[y] = sc.num(r[idx["VALUE"]])
        comp_years.sort()
        cma_comp = {u: {k: [v.get(y) for y in comp_years] for k, v in c.items()} for u, c in cma_comp.items()}

        # ---- IRCC by CSD (municipality tier). IRCC gives names only: join to CSDUID via 98-10-0002 on
        # (PRUID, normalised CD name, normalised CSD name); a key shared by >1 CSD is ambiguous and dropped.
        big = sc.big_csds(self)
        allc = sc.csd_population(self)
        keymap: dict[tuple, list] = {}
        for u, c in allc.items():
            keymap.setdefault((c["pr"], _norm(c["cd_name"] or ""), _norm(c["name"])), []).append(u)
        csd_unmatched, csd_ambiguous = set(), set()

        def csd_group(r):
            pr = PROV.get(r["EN_PROVINCE_TERRITORY"].strip())
            k = (pr, _norm(r["EN_CENSUS_DIVISION"]), _norm(r["EN_CENSUS_SUBDIVISION"]))
            us = keymap.get(k)
            if not us:
                csd_unmatched.add(" / ".join(x for x in (r["EN_PROVINCE_TERRITORY"], r["EN_CENSUS_DIVISION"], r["EN_CENSUS_SUBDIVISION"])))
                return None
            if len(us) > 1:  # e.g. Langley City vs Township: IRCC has one row; kept as a combined group
                csd_ambiguous.add(f"{k}: {us}")
                return "+".join(sorted(us)) if any(u in big for u in us) else None
            return us[0] if us[0] in big else None

        pr_csd = self._monthly("pr_csd", csd_group)
        pgwp_csd = self._monthly("pgwp_csd", csd_group)
        unmatched_big = sorted(u for u in big if u not in pr_csd)
        csd_unmatched_big = sorted(n for n in csd_unmatched if _norm(n.rsplit(" / ", 1)[-1]) in {_norm(c["name"]) for c in big.values()})

        # ---- checks
        def year_total(acc, y):
            return sum(v for d in acc.values() for m, v in d.items() if m.startswith(str(y)) and v)

        pr_by_year = {y: year_total(pr_prov, y) for y in range(FIRST_YEAR, int(months[-1][:4]) + 1)}
        if not (350_000 < pr_by_year[2022] < 500_000):
            raise RuntimeError(f"IRCC PR 2022 total implausible: {pr_by_year[2022]}")
        oak = sum(v for m, v in pr_csd.get("3524001", {}).items() if m.startswith("2022"))
        if not 1000 < oak < 6000 or len(pr_csd) < len(big) - 15:
            raise RuntimeError(f"IRCC PR by CSD: Oakville 2022 {oak}; matched {len(pr_csd)}/{len(big)} CSDs")
        npr_latest = npr["01"]["Total, non-permanent residents"][-1]
        if not (1_500_000 < npr_latest < 4_000_000):
            raise RuntimeError(f"NPR latest implausible {npr_latest}")
        return {
            "vintage": f"IRCC monthly open data to {months[-1]}; StatCan NPR to {q_npr[-1]}",
            "months": months,  # all IRCC monthly series align with this list ("YYYY-MM")
            "pr_admissions": {
                "by_cma": ser(pr_cma),  # CMAUID or "other_<PRUID>" -> [monthly]
                "by_province": ser(pr_prov),
                "by_citizenship": ser(pr_citz),
                "cma_names": cma_names,
                "by_year_canada": pr_by_year,
            },
            "study_permits": {"by_province": ser(study_pt), "by_level": ser(study_lvl), "by_citizenship": ser(study_citz)},
            "work_permits_imp": {"by_province": ser(imp_pt), "by_program": ser(imp_prog), "by_citizenship": ser(imp_citz)},
            "work_permits_tfwp": {"by_province": {k: self._series(v, months) for k, v in tfwp_pt.items()}},
            "asylum_claimants": {"by_province": ser(asylum_pt), "by_office_type": ser(asylum_office)},
            "npr_stock": {"quarters": q_npr, "by_geo": npr},  # "01"/PRUID -> {type: [quarterly]}
            "intl_migration": {"quarters": q_intl, "by_geo": intl},  # "01"/PRUID -> {component: [quarterly]}
            "cma_components": {"years": comp_years, "by_cma": cma_comp},  # CMAUID -> {component: [annual Jul-Jun]}
            "unmatched_cma_names": sorted(unmatched),
            # additive, municipality tier: CSDUID -> [monthly, aligned with "months"]; None = no row / suppressed
            "pr_admissions_csd": {"by_csd": {u: self._series(pr_csd.get(u, {}), months) for u in big},
                                  "csd_names": {u: c["name"] for u, c in big.items()},
                                  "unmatched_csds": unmatched_big,
                                  "unmatched_ircc_names_like_tier": csd_unmatched_big,
                                  "ambiguous_keys": sorted(csd_ambiguous),
                                  # same-name CSD pairs IRCC cannot tell apart: "uid1+uid2" -> combined [monthly]
                                  "by_csd_group": {g: self._series(v, months) for g, v in sorted(pr_csd.items()) if "+" in g}},
            "pgwp_csd": {"by_csd": {u: self._series(pgwp_csd.get(u, {}), months) for u in big},
                         "by_csd_group": {g: self._series(v, months) for g, v in sorted(pgwp_csd.items()) if "+" in g}},
            "_files": list(FILES.values()) + list(CSD_FILES.values()) + [sc.raw_file(self, sc.POP_PID)] + [sc.raw_file(self, p) for p in (NPR_PID, INTL_PID, CMA_COMP_PID, DELIN_PID)],
        }
