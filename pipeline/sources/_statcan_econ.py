"""Shared helpers for the StatCan economy sources (ca_gdp_*, ca_business_counts, ca_lfs_cma, ca_census_industry).

StatCan full-table downloads are `https://www150.statcan.gc.ca/n1/tbl/csv/<pid8>-eng.zip`, each holding
`<pid8>.csv` (UTF-8 with BOM) and `<pid8>_MetaData.csv`. Rows are streamed (some CSVs are ~200 MB).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Iterator

BASE = "https://www150.statcan.gc.ca/n1/tbl/csv/{pid}-eng.zip"
LICENSE = "Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)"

_CODE = re.compile(r"\[([^\]]+)\]\s*$")


def url(pid: str) -> str:
    return BASE.format(pid=pid)


def fname(pid: str) -> str:
    return f"{pid}-eng.zip"


def rows(path: Path, pid: str, *, dict_rows: bool = True) -> Iterator:
    """Stream the data CSV of a StatCan table zip (DictReader rows, or (header, row-list) pairs)."""
    with zipfile.ZipFile(path) as z, z.open(f"{pid}.csv") as f:
        text = io.TextIOWrapper(f, encoding="utf-8-sig", newline="")
        if dict_rows:
            yield from csv.DictReader(text)
        else:
            r = csv.reader(text)
            header = next(r)
            for row in r:
                yield header, row


def code_of(label: str) -> str | None:
    """'Manufacturing [31-33]' → '31-33'; None when the label has no bracketed code."""
    m = _CODE.search(label)
    return m.group(1) if m else None


def strip_code(label: str) -> str:
    return _CODE.sub("", label).strip()


def num(s: str) -> float | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def geo(dguid: str) -> tuple[str, str] | None:
    """Normalise a StatCan DGUID to (level, uid) using the canciv keys.

    level: 'nation' | 'pr' | 'cd' | 'csd' | 'cma' | 'cma_part' (uid = PRUID(2)+CMAUID(3)).
    Handles odd unpadded forms seen in the LFS tables (e.g. '2021S05031' = St. John's '001').
    """
    d = (dguid or "").strip()
    m = re.fullmatch(r"\d{4}([AS])(\d{4})(\d+)", d)
    if not m:
        return None
    kind, typ, rest = m.groups()
    if kind == "A":
        if typ == "0000" and rest.endswith("11124"):
            return ("nation", "01")
        if typ == "0002":
            return ("pr", rest[-2:])
        if typ == "0003":
            return ("cd", rest[-4:])
        if typ == "0005":
            return ("csd", rest[-7:])
        return None
    if typ == "0503":
        return ("cma", rest[-3:].zfill(3))
    if typ == "0505" and len(rest) == 5:
        return ("cma_part", rest)
    return None
