"""Shared helpers for Statistics Canada (www150) table CSV zips. Not a Source.

Two CSV layouts exist on www150:

* long  (17-10-xxxx etc.): REF_DATE, GEO, DGUID, <dims...>, UOM, ..., VALUE, STATUS, SYMBOL, ...
* wide  (98-10-xxxx Census 2021 tables): REF_DATE, GEO, DGUID, <dims...>, Coordinate,
  then one "<Dim (n)>: <member> [k]" column per member of the last dimension, each followed
  by a "Symbol(s)" column.

Big tables are stream-parsed straight out of the zip with csv (never loaded whole).
Tables that would blow the raw-cache budget are fetched once, filtered on the fly into
`<pid>-filtered.csv.gz` (header + kept rows), and the zip is deleted; its manifest entry
(url, sha256, size) is kept as provenance.
"""

from __future__ import annotations

import csv
import gzip
import io
import re
import zipfile
from pathlib import Path

TABLE_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/{pid}-eng.zip"
TABLE_HOME = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={pid}01"

csv.field_size_limit(1 << 24)

# DGUID schema (chars 5..9 of e.g. "2021A00033520") -> level name
_SCHEMA = {
    "A0000": "canada",
    "A0002": "pr",
    "A0003": "cd",
    "A0005": "csd",
    "S0503": "cma",
    "S0504": "ca",
}


def geo(dguid: str) -> tuple[str | None, str | None]:
    """'2021A00033520' -> ('cd', '3520'); '2021S0503535' -> ('cma', '535'); Canada -> ('canada', '01').

    CMA/CA *parts* (tables "with parts") use schema S0503/S0504 with a 5-char UID
    (CMA uid + 2-digit PRUID) — returned as ('cma_part'|'ca_part', '50535').
    Unknown schemas return (None, None).
    """
    d = (dguid or "").strip()
    if len(d) < 10:
        return None, None
    level = _SCHEMA.get(d[4:9])
    uid = d[9:]
    if level is None:
        return None, None
    if level == "canada":
        return "canada", "01"
    if level in ("cma", "ca") and len(uid) > 3:
        return level + "_part", uid
    return level, uid


def num(v: str):
    """'123' -> 123, '1.5' -> 1.5, '' / '..' / 'x' / 'F' -> None."""
    v = (v or "").strip()
    if not v or not re.match(r"^-?\d", v):
        return None
    try:
        f = float(v)
    except ValueError:
        return None
    return int(f) if f.is_integer() and "." not in v else f


def fetch_table(src, pid: str | int, force: bool = False) -> Path:
    pid = str(pid)
    rel = f"{pid}-eng.zip"
    path = src.download(TABLE_URL.format(pid=pid), rel, force=force, expect_binary=True)
    if not zipfile.is_zipfile(path):
        src.discard(rel)
        raise RuntimeError(f"{pid}: not a zip (got an error page?)")
    return path


def filtered_path(src, pid) -> Path:
    return src.raw_dir / f"{pid}-filtered.csv.gz"


def fetch_table_filtered(src, pid: str | int, keep, force: bool = False) -> Path:
    """Download a big table once, keep header + rows where keep(row: list[str], header) is true.

    Result: data/raw/<id>/<pid>-filtered.csv.gz. The zip itself is deleted afterwards.
    """
    pid = str(pid)
    out = filtered_path(src, pid)
    if out.exists() and not force:
        return out
    zpath = fetch_table(src, pid, force=force)
    tmp = out.with_suffix(".tmp")
    kept = 0
    with gzip.open(tmp, "wt", encoding="utf-8", newline="") as g:
        w = csv.writer(g)
        header = None
        for row in _iter_zip_rows(zpath, pid):
            if header is None:
                header = row
                w.writerow(row)
                continue
            if keep(row, header):
                w.writerow(row)
                kept += 1
    if kept == 0:
        tmp.unlink()
        raise RuntimeError(f"{pid}: filter kept no rows")
    tmp.replace(out)
    zpath.unlink()  # keep the manifest entry (provenance), drop the big zip
    print(f"    {pid}: kept {kept} rows -> {out.name}")
    return out


def _iter_zip_rows(zpath: Path, pid: str):
    with zipfile.ZipFile(zpath) as z:
        member = f"{pid}.csv"
        if member not in z.namelist():
            member = next(n for n in z.namelist() if n.endswith(".csv") and "MetaData" not in n)
        with z.open(member) as f:
            yield from csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))


def rows(src, pid: str | int):
    """Yield (header, row) pairs from the cached table (filtered gz if present, else zip)."""
    pid = str(pid)
    fp = filtered_path(src, pid)
    if fp.exists():
        f = gzip.open(fp, "rt", encoding="utf-8", newline="")
        it = csv.reader(f)
    else:
        f = None
        it = _iter_zip_rows(src.raw_dir / f"{pid}-eng.zip", pid)
    try:
        header = None
        for r in it:
            if header is None:
                header = [h.lstrip("\ufeff") for h in r]
                continue
            if len(r) < 3:  # footnote lines at the end of some files
                continue
            yield header, r
    finally:
        if f:
            f.close()


def raw_file(src, pid) -> str:
    """Name of the cached file actually used (for _files). A filtered table cites the manifest entry of the
    upstream zip it was cut from (the zip itself is deleted after filtering)."""
    pid = str(pid)
    from ..core.fetch import read_manifest
    if filtered_path(src, pid).exists() and f"{pid}-eng.zip" in read_manifest(src.id):
        return f"{pid}-eng.zip"
    return filtered_path(src, pid).name if filtered_path(src, pid).exists() else f"{pid}-eng.zip"


def wide_columns(header: list[str]) -> dict[str, int]:
    """Wide-format value columns: {member label (without the '[k]' suffix and dim prefix): index}."""
    out = {}
    for i, h in enumerate(header):
        if ":" in h and re.search(r"\[\d+\]\s*$", h):
            label = h.split(":", 1)[1]
            label = re.sub(r"\s*\[\d+\]\s*$", "", label).strip()
            out[label] = i
    return out


def col(header: list[str], name: str) -> int:
    """Index of a dimension column whose name starts with `name` (e.g. 'Gender')."""
    for i, h in enumerate(header):
        if h == name or h.startswith(name + " (") or h.startswith(name):
            return i
    raise KeyError(f"no column {name!r} in {header[:12]}")


# ---------------------------------------------------------------- census subdivisions (municipalities)
POP_PID = "98100002"  # Population and dwelling counts: Canada, provinces/territories, CDs and CSDs (2021)
CSD_MIN_POP = 50_000  # "municipality" tier: CSDs with 2021 population >= this get full profiles


def csd_population(src) -> dict[str, dict]:
    """{CSDUID (7-digit): {name, cd, cd_name, pr, pop, pop_2016, dwellings, land_km2}} from 98-10-0002
    (must have been fetched via fetch_table(src, POP_PID)). Names are plain (no CSD-type suffix), so they are
    for display / matching name-only files like IRCC's; always join on the UID."""
    out, cd_names = {}, {}
    for header, r in rows(src, POP_PID):
        lvl, uid = geo(r[2])
        w = wide_columns(header)
        get = lambda k: num(r[w[k]]) if k in w else None  # noqa: E731
        if lvl == "cd":
            cd_names[uid] = r[1]
        elif lvl == "csd":
            out[uid] = {"name": r[1], "cd": uid[:4], "pr": uid[:2], "pop": get("Population, 2021"),
                        "pop_2016": get("Population, 2016"), "dwellings": get("Total private dwellings, 2021"),
                        "land_km2": get("Land area in square kilometres, 2021")}
    for rec in out.values():
        rec["cd_name"] = cd_names.get(rec["cd"])
    return out


_EXCLUDE = re.compile(r"Subd\.|Unorgani[sz]ed|\bPart\b", re.I)
TOP_PER_PR = 10


def big_csds(src, min_pop: int = CSD_MIN_POP, top_n: int = TOP_PER_PR) -> dict[str, dict]:
    """The municipality tier: union of CSDs with 2021 pop >= min_pop and the top_n most populous CSDs in each
    province/territory, excluding non-town CSDs (NS 'Subd. X' county subdivisions, 'Unorganized' areas, and
    'Part' CSDs) from the per-province top-N (a >= min_pop CSD is always kept)."""
    allc = csd_population(src)
    keep = {u for u, r in allc.items() if (r["pop"] or 0) >= min_pop}
    by_pr: dict[str, list] = {}
    for u, r in allc.items():
        if r["pop"] and not _EXCLUDE.search(r["name"]):
            by_pr.setdefault(r["pr"], []).append(u)
    for us in by_pr.values():
        keep |= set(sorted(us, key=lambda u: -allc[u]["pop"])[:top_n])
    return {u: allc[u] for u in sorted(keep)}
