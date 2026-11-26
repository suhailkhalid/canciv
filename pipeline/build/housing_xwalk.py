"""2011 → 2021 geography crosswalk for the CMHC housing tables (ca_housing_market), shared by lenses.py and living.py.

The CMHC rent/vacancy/starts tables (republished by StatCan, 34-10-0127/0133/0154) are keyed on **2011** geography
(see research/interim/ca_housing_market.md). We map them to 2021 codes explicitly:

* CMAs/CAs: a 2011 code is kept when the same 3-digit CMAUID exists in the 2021 delineation (ca_cma) **and** the
  names agree (accents, case, punctuation, the "/ French name" and " - " suffixes ignored), or when it is listed in
  RENAMED below (same code, renamed/enlarged area). Anything else is unmatched and dropped (listed in the output).
* CSDs: same rule against the 2021 CSD names of 98-10-0103 (ca_low_income, 5,161 CSDs on 2021 geography), plus
  explicit code changes in RECODED. The seven bare 7-digit codes of unstated vintage are accepted only when the
  2021 CSD with that code has the same (renamed) municipality; otherwise unmatched.

No match is guessed from name alone across different codes, except the RECODED entries (checked by hand).
"""

from __future__ import annotations

import re
import unicodedata

# 2011 code → reason; same code in 2021, name changed or area redrawn (checked against 2021 names).
RENAMED_CMA = {"522": "Belleville CA (2011) → Belleville - Quinte West CA (2021), same code, area enlarged"}
RENAMED_CSD = {
    "3513020": "Prince Edward (2011) → Prince Edward County (2021), same code",
    "4806001": "Foothills No. 13 → Foothills County, same code",
    "4812004": "Bonnyville No. 87 (CMHC spells 'Bonnyvill'), same code",
    "4817095": "Mackenzie No. 23 → Mackenzie County, same code",
}
# 2011 CSDUID → 2021 CSDUID where the code changed (checked by hand).
RECODED_CSD = {"1208001": ("1208003", "West Hants MD (2011) → West Hants Regional Municipality (2021, merged with "
                                      "Windsor in 2020): boundary differs")}


def norm(s: str) -> str:
    s = s.split(",")[0].split(" / ")[0]
    s = re.sub(r"\(.*?\)", "", s)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def crosswalk(hm: dict, cma21: dict, csd21: dict) -> dict:
    """→ {"cma": {code2011: code2021}, "csd": {...}, "notes": {code: why}, "unmatched": [{tier, code, name, why}]}.

    hm = ca_housing_market interim; cma21 = ca_cma "cma" dict; csd21 = {CSDUID: name} (2021)."""
    cma_map, csd_map, notes, unmatched = {}, {}, {}, []
    cma_codes = {}
    for block in ("rents", "vacancy", "starts"):
        for tier in ("cmas", "cas"):
            for code, rec in (hm.get(block, {}).get(tier) or {}).items():
                cma_codes.setdefault(code, rec["name"])
    for code, name in sorted(cma_codes.items()):
        c = cma21.get(code)
        if code in RENAMED_CMA and c:
            cma_map[code] = code
            notes[code] = RENAMED_CMA[code]
        elif c and norm(c["name"]) == norm(name):
            cma_map[code] = code
        else:
            why = "2011 code not in the 2021 delineation" if not c else f"2021 code {code} is {c['name']}"
            unmatched.append({"tier": "cma/ca", "code": code, "name": name, "why": why})
    for code, rec in sorted((hm.get("rents", {}).get("csds") or {}).items()):
        name = rec["name"]
        if code in RECODED_CSD:
            new, why = RECODED_CSD[code]
            csd_map[code] = new
            notes[code] = why
        elif code in RENAMED_CSD and code in csd21:
            csd_map[code] = code
            notes[code] = RENAMED_CSD[code]
        elif code in csd21 and norm(csd21[code]) == norm(name):
            csd_map[code] = code
        else:
            why = (rec.get("dguid_note") or "") + (f"; 2021 code {code} is {csd21[code]}" if code in csd21
                                                     else "; code not in 2021 CSDs")
            unmatched.append({"tier": "csd", "code": code, "name": name, "why": why.strip("; ")})
    return {"cma": cma_map, "csd": csd_map, "notes": notes, "unmatched": unmatched}


def cma_record(hm: dict, block: str, code2021: str, xw: dict) -> dict | None:
    """The CMHC record (cmas, else cas) for a 2021 CMAUID via the crosswalk, or None."""
    inv = {v: k for k, v in xw["cma"].items()}
    old = inv.get(code2021)
    if old is None:
        return None
    b = hm.get(block, {})
    return (b.get("cmas") or {}).get(old) or (b.get("cas") or {}).get(old)
