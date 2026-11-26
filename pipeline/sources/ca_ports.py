"""Canada Port Authorities (CPAs): cargo tonnage at the 17 federal port authorities.

Canada has no live StatCan port-level tonnage table; Transport Canada's Statistical Addendum Table M17
("Cargo Tonnage Handled by Canada Port Authorities") is the reference. Its host, tdih-cdit.tc.canada.ca, was
unreachable from the build machine (timeouts, 403 gateway, 502), so this source:

1. tries the live M17 HTML table (quick reachability probe first, so a dead host costs ~20 s, not minutes);
2. otherwise uses the vendored, hand-transcribed `data/ca_ports.csv` (citations in its header).

Ports are points at the main harbour (hand-placed, approximate). Only the 17 CPAs have tonnage; large private /
industrial ports (Port Hawkesbury, Come By Chance, Baie-Comeau, Kitimat, Port-Cartier) are absent.
"""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path

from ..core import fetch
from ..core.source import Source, SourceInfo
from ._ca_util import cite_vendored
from ._resource_util import download_checked

M17_URL = "https://tdih-cdit.tc.canada.ca/en/addendum-tables-2024/M17"
VENDORED = Path(__file__).resolve().parent / "data" / "ca_ports.csv"
# Upstream citations of the hand transcription (also in the CSV header).
VENDORED_CITES = [
    M17_URL,
    "https://dv7.openplus.ca/sites/default/files/addendum-2022/en/M17-en.pdf",
    "https://shipowners.ca/canada-international-trade-by-sea",
]


def _key(name: str) -> str:
    s = name.lower().replace("î", "i").replace("é", "e").replace("è", "e")
    for k, pat in (("vancouver_fraser", "vancouver"), ("montreal", "montr"), ("sept_iles", "sept"),
                   ("quebec", "quebec"), ("saint_john", "saint john"), ("prince_rupert", "rupert"),
                   ("hamilton_oshawa", "hamilton"), ("halifax", "halifax"), ("thunder_bay", "thunder"),
                   ("windsor", "windsor"), ("trois_rivieres", "trois"), ("nanaimo", "nanaimo"),
                   ("toronto", "toronto"), ("belledune", "belledune"), ("st_johns", "st. john"),
                   ("saguenay", "saguenay"), ("port_alberni", "alberni")):
        if pat in s:
            return k
    return ""


def _read_vendored() -> list[dict]:
    with open(VENDORED, encoding="utf-8") as fh:
        return list(csv.DictReader(line for line in fh if not line.startswith("#")))


class CaPorts(Source):
    info = SourceInfo(
        id="ca_ports",
        title="Cargo tonnage handled by the 17 Canada Port Authorities (Transport Canada Table M17)",
        publisher="Transport Canada (Transportation in Canada, Statistical Addendum Table M17)",
        homepage=M17_URL,
        license="Open Government Licence – Canada",
        description="Total cargo (domestic and international, all commodity types) handled at each of the 17 Canada "
        "Port Authorities, in millions of tonnes. Transport Canada's data site could not be reached when this was "
        "built, so the figures were transcribed by hand from the published M17 tables (2022 for every port; 2023–2024 "
        "preliminary for the nine largest) and the port positions are hand-placed harbour points (approximate). Private "
        "and industrial ports outside the port-authority system are not included.",
        used_for=["Ports on the map (harbour icons sized by tonnage)"],
    )

    PAGE = "M17.html"

    def fetch(self, force=False):
        if self.offline:
            return
        if fetch.url_exists(M17_URL, timeout=20):
            download_checked(self, M17_URL, self.PAGE, force=force, skip_errors=True)
        else:
            print("      Transport Canada data hub unreachable; the vendored transcription will be used")

    def _parse_live(self) -> tuple[int, dict[str, float]] | None:
        p = self.raw_dir / self.PAGE
        if not p.exists():
            return None
        text = p.read_text(errors="replace")
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S | re.I)
        years, out = None, {}
        for r in rows:
            cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                     for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S | re.I)]
            ys = [int(m.group(1)) for c in cells if (m := re.match(r"(20\d\d)", c))]
            if len(ys) >= 3 and years is None:
                years = ys
                continue
            if years and cells and (k := _key(cells[0])):
                vals = [float(c.replace(",", "")) for c in cells[1:1 + len(years)] if re.fullmatch(r"-?[\d.,]+", c)]
                if len(vals) == len(years):
                    out[k] = vals[-1]
        return (years[-1], out) if years and len(out) >= 15 else None

    def process(self):
        vend = _read_vendored()
        live = self._parse_live()
        ports = []
        for r in vend:
            if live:
                year, mt, origin = live[0], live[1].get(r["cpa"]), "live"
            else:
                year, mt = next(((y, float(r[f"t{y}"])) for y in (2024, 2023, 2022) if r.get(f"t{y}")), (None, None))
                origin = "transcribed"
            ports.append({
                "id": r["cpa"], "name": r["name"], "province": r["province"],
                "lat": float(r["lat"]), "lon": float(r["lon"]),
                "tonnes": round(mt * 1e6) if mt is not None else None, "year": year,
                "t2022": float(r["t2022"]) if r["t2022"] else None,
                "t2023": float(r["t2023"]) if r["t2023"] else None,
                "t2024": float(r["t2024"]) if r["t2024"] else None,
                "origin": origin,
            })
        ports.sort(key=lambda p: -(p["tonnes"] or 0))
        for i, p in enumerate(ports):
            p["rank"] = i + 1
        origin = "live M17 page" if live else "hand transcription of published tables"
        print(f"    {len(ports)} port authorities from the {origin}")
        return {"vintage": f"Transport Canada M17 ({origin})",
                "_files": ([self.PAGE] if live else []) + [cite_vendored(self, VENDORED, VENDORED_CITES, "2026-11-25")],
                "units": {"tonnes": "tonnes of cargo handled per year (M17 publishes millions of tonnes, 1 decimal)",
                          "t2022": "million tonnes", "t2023": "million tonnes", "t2024": "million tonnes (preliminary)"},
                "mixed_years": not live,
                "ports": ports}
