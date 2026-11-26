"""Canadian universities: Wikidata locations + Tri-agency (NSERC, SSHRC, CIHR) award dollars per institution,
the U15 membership list, and StatCan PSIS enrolment by province.

Canadian analogue of ipeds.py + nsf_herd.py. Canada has no open per-institution R&D-expenditure series (CAUBO
financial data is member-only; Research Infosource is proprietary), so the open proxy is the dollars the three
federal granting agencies paid to each institution in their latest published fiscal year. Per-institution
enrolment is not published openly; PSIS enrolment is kept at province × institution-type level only.
"""

from __future__ import annotations

import csv
import io
import json
import re
import urllib.parse
from collections import defaultdict

from ..core.source import Source, SourceInfo
from ._ca_util import PR_NAME, dguid_uid, fold, num, statcan_rows
from ._resource_util import download_checked, xlsx_rows

WD_ENDPOINT = "https://query.wikidata.org/sparql"
WD_HEADERS = {"Accept": "application/sparql-results+json",
              "User-Agent": "canciv/0.1 (Canada civ-map open data pipeline; https://github.com/karpathy/usaciv fork) python-urllib"}
WD_QUERY = """
SELECT ?u ?uLabel ?frLabel ?coord WHERE {
  ?u wdt:P31/wdt:P279* wd:Q3918 ; wdt:P17 wd:Q16 ; wdt:P625 ?coord .
  OPTIONAL { ?u rdfs:label ?frLabel . FILTER(LANG(?frLabel) = "fr") }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,fr". }
}"""
WD_FILE = "universities_wikidata.json"
NSERC = "https://www.nserc-crsng.gc.ca/opendata/NSERC_FY{y}_Expenditures.csv"
SSHRC = "https://www.sshrc-crsh.gc.ca/opendata/SSHRC_FY{y}_Expenditures.csv"
CIHR = {  # open.canada.ca dataset 49edb1d7-…; one xlsx per fiscal year (Apr–Mar)
    "2025-26": "https://open.canada.ca/data/dataset/49edb1d7-5cb4-4fa7-897c-515d1aad5da3/resource/c7b21862-428e-4107-aa32-0b4a41d368cf/download/cihr_investments_investissements_irsc_202526.xlsx",
    "2024-25": "https://open.canada.ca/data/dataset/49edb1d7-5cb4-4fa7-897c-515d1aad5da3/resource/b9d0adcd-a898-4e70-9dca-5b96db76ffe3/download/cihr_investments_investissements_irsc_202425.xlsx",
}
PSIS = "https://www150.statcan.gc.ca/n1/tbl/csv/37100018-eng.zip"

# U15 Group of Canadian Research Universities: the published membership list (u15.ca), used as the rule.
U15 = ["University of Alberta", "University of British Columbia", "University of Calgary", "Dalhousie University",
       "Université Laval", "University of Manitoba", "McGill University", "McMaster University",
       "Université de Montréal", "University of Ottawa", "Queen's University", "University of Saskatchewan",
       "University of Toronto", "University of Waterloo", "Western University"]

# Official names (by Wikidata QID) where Wikidata's English label is a translation of an official French name (or
# could drift to one). Applied after award matching, so CROSSWALK keeps using the Wikidata labels.
OFFICIAL_NAMES = {
    "Q273619": "Polytechnique Montréal",            # Wikidata en: "Polytechnic School of Montreal"
    "Q3577916": "École de technologie supérieure",  # ÉTS
    "Q273527": "HEC Montréal",
    "Q1067935": "Université Laval",                 # en: "Laval University"
    "Q2579532": "Université de Sherbrooke",         # en: "University of Sherbrooke"
    "Q392189": "Université de Montréal",
    "Q3114833": "Grand Séminaire de Montréal",      # en: "Major Seminary of Montreal"
    "Q3152403": "Institut national de la recherche scientifique",  # en: "National Institute of Scientific Research"
    "Q1634522": "Université du Québec à Montréal",
    "Q3578074": "École nationale d'administration publique",
    "Q288006": "Université TÉLUQ",
}

# Tri-agency programmes administered by SSHRC's Tri-agency Institutional Programs Secretariat (TIPS): they appear in
# SSHRC's award file but are funded across NSERC/SSHRC/CIHR, so they are reported separately ("tips_cad").
TIPS_PROGRAMS = ("Research Support Fund", "New Frontiers in Research Fund", "Parental Leave - NFRF",
                 "Canada Biomedical Research Fund", "Canada Research Chairs", "Canada First Research Excellence Fund",
                 "Canada Excellence Research Chair", "Canada 150 Research Chair")

# Agency spellings -> the Wikidata English label (hand crosswalk for names that do not fold to a Wikidata label).
CROSSWALK = {
    "the university of western ontario": "University of Western Ontario",
    "university of western ontario": "University of Western Ontario",
    "western university": "University of Western Ontario",
    "ecole polytechnique de montreal": "Polytechnic School of Montreal",
    "polytechnique montreal": "Polytechnic School of Montreal",
    "universite du quebec institut national de la recherche scientifique": "Institut national de la recherche scientifique",
    "institut national de la recherche scientifique": "Institut national de la recherche scientifique",
    "the university of british columbia": "University of British Columbia",
    "ecole de technologie superieure": "École de technologie supérieure",
    "universite du quebec ecole de technologie superieure": "École de technologie supérieure",
    "hec montreal": "HEC Montréal",
    "saint mary s university halifax": "Saint Mary's University",
    "ecole des hautes etudes commerciales": "HEC Montréal",
    "toronto metropolitan university": "Toronto Metropolitan University",
    "university of ontario institute of technology": "Ontario Tech University",
    "ontario tech university": "Ontario Tech University",
    "memorial university of newfoundland": "Memorial University of Newfoundland",
    "university of king s college": "University of King's College",
    "universite du quebec a montreal": "Université du Québec à Montréal",
    "universite du quebec a trois rivieres": "Université du Québec à Trois-Rivières",
    "universite du quebec a chicoutimi": "Université du Québec à Chicoutimi",
    "universite du quebec a rimouski": "Université du Québec à Rimouski",
    "universite du quebec en outaouais": "Université du Québec en Outaouais",
    "universite du quebec en abitibi temiscamingue": "Université du Québec en Abitibi-Témiscamingue",
}


def _key(name: str) -> str:
    k = fold(re.sub(r"\s*\(.*$", "", name or ""))  # drop "(The University of Western Ontario)" etc.
    k = re.sub(r"^the ", "", k)
    return k.strip()


class CAUniversities(Source):
    info = SourceInfo(
        id="ca_universities",
        title="Canadian universities: locations, Tri-agency research awards, U15 membership, provincial enrolment",
        publisher="Wikidata; NSERC; SSHRC; CIHR; U15 Group of Canadian Research Universities; Statistics Canada (PSIS)",
        homepage="https://open.canada.ca/data/en/dataset/c1b0f627-8c29-427c-ab73-33968ad9176e",
        license="Wikidata CC0; award and StatCan data under the Open Government Licence – Canada / StatCan Open Licence",
        description="University locations are Wikidata items (CC0) that are an instance of university in Canada with "
        "a coordinate (main campus point only). Research size is the open proxy for R&D: dollars paid by NSERC, "
        "SSHRC and CIHR to each institution in each agency's latest published fiscal year (the years differ by "
        "agency; CIHR pays some grants to affiliated hospitals and research institutes, which are not credited to "
        "the university, so medical-doctoral universities are understated). SSHRC's award file also carries the tri-agency "
        "programmes SSHRC administers (Research Support Fund, Canada Research Chairs, CFREF, CERC, NFRF, CBRF/BRIF); "
        "these are split out as a separate 'tri-agency programmes' figure rather than counted as SSHRC's own grants. Agency institution names are joined to "
        "Wikidata by normalised name plus a small hand crosswalk; unmatched payees are listed. The 'U15' flag is the "
        "published membership list of the U15 Group, used as the research-university rule. Enrolment is NOT per "
        "institution (not openly published): it is StatCan 37-10-0018 headcount by province (territories combined) "
        "and institution type for the latest academic year.",
        used_for=["Wonders: research universities (U15 rule; Tri-agency dollars as the open-data check)",
                  "Knowledge lens: university positions"],
    )

    def _latest(self, tmpl, prefix, years, force):
        if self.offline:
            got = sorted(self.raw_dir.glob(f"{prefix}_FY*.csv"))
            return got[-1].name if got else None
        for y in years:
            rel = f"{prefix}_FY{y}.csv"
            if download_checked(self, tmpl.format(y=y), rel, force=force, skip_errors=True):
                with open(self.raw_dir / rel, "rb") as f:
                    if b"<html" not in f.read(2000).lower():
                        return rel
                self.discard(rel)
        return None

    def fetch(self, force=False):
        url = WD_ENDPOINT + "?" + urllib.parse.urlencode({"query": WD_QUERY, "format": "json"})
        self.download(url, WD_FILE, force=force, headers=WD_HEADERS)
        from datetime import date
        ys = list(range(date.today().year, date.today().year - 4, -1))
        if not self._latest(NSERC, "NSERC", ys, force):
            raise RuntimeError("no NSERC expenditures file found")
        if not self._latest(SSHRC, "SSHRC", ys, force):
            raise RuntimeError("no SSHRC expenditures file found")
        for fy, u in CIHR.items():
            if download_checked(self, u, f"CIHR_{fy}.xlsx", force=force, magic=b"PK", skip_errors=True):
                break
        else:
            raise RuntimeError("no CIHR investments file found")
        self.download(PSIS, "37100018-eng.zip", force=force, expect_binary=True)

    # --- agencies -------------------------------------------------------------------------------
    def _nserc(self, rel):
        tot, prov = defaultdict(float), {}
        with open(self.raw_dir / rel, encoding="utf-8-sig", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                if (r.get("CountryEN") or "").upper() not in ("CANADA", ""):
                    continue
                n = " ".join((r.get("Institution-Établissement") or "").split())
                v = num(r.get("AwardAmount"))
                if n and v:
                    tot[n] += v
                    prov.setdefault(n, r.get("ProvinceEN"))
        return tot, prov

    def _sshrc(self, rel, tips=False):
        """SSHRC award file. It also lists the tri-agency programmes SSHRC administers through TIPS (Research Support
        Fund, Canada Research Chairs, CFREF, CERC, NFRF, CBRF/BRIF): tips=False sums SSHRC's own programmes, tips=True
        only those tri-agency ones."""
        tot, prov = defaultdict(float), {}
        with open(self.raw_dir / rel, encoding="utf-8-sig", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                n = " ".join((r.get("Institution") or r.get("Établissement") or "").split())
                v = num(r.get("Amount-Montant"))
                if (r.get("Program") or "").startswith(TIPS_PROGRAMS) != tips:
                    continue
                if n and v:
                    tot[n] += v
                    prov.setdefault(n, r.get("Province_EN"))
        return tot, prov

    def _cihr(self, rel):
        tot = defaultdict(float)
        header = None
        for row in xlsx_rows(self.raw_dir / rel):
            if header is None:
                header = {v: k for k, v in row.items()}
                continue
            n = row.get(header["InstitutionPaidNameEN_NomEtablissementPayeAN"]) or row.get(
                header["InstitutionPaidNameFR_NomEtablissementPayeFR"]) or ""
            n = " ".join(re.sub(r"\s*\([^)]*\)\s*$", "", n).split())
            v = num(row.get(header["AmountPaidFY_MontantPayeAF"]))
            if n and v:
                tot[n] += v
        return tot, {}

    def process(self):
        wd = json.loads((self.raw_dir / WD_FILE).read_text(encoding="utf-8"))["results"]["bindings"]
        unis: dict[str, dict] = {}
        index: dict[str, str] = {}
        for b in wd:
            qid = b["u"]["value"].rsplit("/", 1)[-1]
            m = re.match(r"Point\(([-\d.eE]+) ([-\d.eE]+)\)", b["coord"]["value"])
            if not m or qid in unis:
                continue
            name = b.get("uLabel", {}).get("value", qid)
            unis[qid] = {"qid": qid, "name": name, "name_fr": b.get("frLabel", {}).get("value"),
                         "lon": round(float(m.group(1)), 5), "lat": round(float(m.group(2)), 5),
                         "u15": False, "nserc_cad": None, "sshrc_cad": None, "cihr_cad": None, "tips_cad": None, "triagency_cad": None}
        for qid, u in unis.items():
            for n in (u["name"], u["name_fr"]):
                if n:
                    index.setdefault(_key(n), qid)
        by_label = {u["name"]: q for q, u in unis.items()}

        def match(name):
            k = _key(name)
            if k in CROSSWALK and CROSSWALK[k] in by_label:
                return by_label[CROSSWALK[k]]
            return index.get(k)

        for n in U15:
            q = match(n)
            if q:
                unis[q]["u15"] = True
        u15_missing = [n for n in U15 if not match(n)]

        nserc_rel = sorted(p.name for p in self.raw_dir.glob("NSERC_FY*.csv"))[-1]
        sshrc_rel = sorted(p.name for p in self.raw_dir.glob("SSHRC_FY*.csv"))[-1]
        cihr_rel = sorted(p.name for p in self.raw_dir.glob("CIHR_*.xlsx"))[-1]
        unmatched: dict[str, dict] = {}
        agencies = {}
        for agency, (tot, _prov), rel in (("nserc", self._nserc(nserc_rel), nserc_rel),
                                          ("sshrc", self._sshrc(sshrc_rel), sshrc_rel),
                                          ("tips", self._sshrc(sshrc_rel, tips=True), sshrc_rel),
                                          ("cihr", self._cihr(cihr_rel), cihr_rel)):
            matched_sum = 0.0
            for n, v in tot.items():
                q = match(n)
                if q:
                    u = unis[q]
                    u[f"{agency}_cad"] = round((u[f"{agency}_cad"] or 0) + v)
                    matched_sum += v
                else:
                    unmatched.setdefault(n, {})[f"{agency}_cad"] = round(v)
            m = re.search(r"(FY\d{4}|\d{4}-\d{2})", rel)
            fy = m.group(1) if m else rel
            agencies[agency] = {"file": rel, "fiscal_year": fy, "total_cad": round(sum(tot.values())),
                                "matched_cad": round(matched_sum), "payees": len(tot)}
        for u in unis.values():
            parts = [u[k] for k in ("nserc_cad", "sshrc_cad", "cihr_cad", "tips_cad") if u[k]]
            u["triagency_cad"] = sum(parts) if parts else None
        ranked = sorted((u for u in unis.values() if u["triagency_cad"]), key=lambda u: -u["triagency_cad"])
        for i, u in enumerate(ranked, 1):
            u["triagency_rank"] = i
        for qid, official in OFFICIAL_NAMES.items():
            if qid in unis and unis[qid]["name"] != official:
                unis[qid]["name_wikidata"] = unis[qid]["name"]
                unis[qid]["name"] = official
        top_unmatched = dict(sorted(unmatched.items(), key=lambda kv: -sum(kv[1].values()))[:60])

        # --- PSIS enrolment, province x institution type, latest year ---
        enrol: dict[str, dict] = defaultdict(dict)
        latest = None
        rows = []
        for r in statcan_rows(self.raw_dir / "37100018-eng.zip"):
            if (r["Registration status"] != "Total, registration status"
                    or not r["International Standard Classification of Education (ISCED)"].startswith("Total")
                    or r["Field of study"] != "Total, field of study" or r["Gender"] != "Total, gender"
                    or r["Status of student in Canada"] != "Total, status of student in Canada"
                    or r["Selected statistics"] != "Number"):
                continue
            rows.append((r["REF_DATE"], r["GEO"], r["DGUID"], r["Institution type"], num(r["VALUE"])))
            latest = max(latest or r["REF_DATE"], r["REF_DATE"])
        for ref, geo, dg, typ, v in rows:
            if ref != latest:
                continue
            key = "CA" if geo == "Canada" else ("territories" if geo == "Territories" else PR_NAME.get(geo, dguid_uid(dg)[1]))
            t = {"University": "university", "College": "college"}.get(typ, "total")
            enrol[key][t] = int(v) if v is not None else None

        print(f"    {len(unis)} universities (Wikidata), {sum(u['u15'] for u in unis.values())}/15 U15 matched "
              f"{u15_missing or ''}; agencies {[(a, d['fiscal_year'], round(d['matched_cad'] / max(d['total_cad'], 1), 2)) for a, d in agencies.items()]};"
              f" top: {[(u['name'], round(u['triagency_cad'] / 1e6)) for u in ranked[:5]]}; PSIS {latest}")
        return {"vintage": f"Wikidata universities; NSERC {agencies['nserc']['fiscal_year']}, SSHRC "
                           f"{agencies['sshrc']['fiscal_year']} (+ tri-agency TIPS programmes, same file), CIHR {agencies['cihr']['fiscal_year']}; PSIS {latest}",
                "_files": [WD_FILE, nserc_rel, sshrc_rel, cihr_rel, "37100018-eng.zip"],
                "unit": "CAD (nominal), paid in the agency's fiscal year",
                "u15_list": U15, "u15_unmatched": u15_missing, "agencies": agencies,
                "institutions": dict(sorted(unis.items())),
                "unmatched_payees_top": top_unmatched,
                "enrolment_year": latest, "enrolment_by_province": dict(enrol)}
