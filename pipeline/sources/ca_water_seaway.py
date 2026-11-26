"""St. Lawrence Seaway cargo tonnage by section, 2010 -> latest (Transport Canada TDIH addendum table M14).

Page: https://tdih-cdit.tc.canada.ca/en/addendum-tables/2024/table-m14-st-lawrence-seaway-cargo-traffic-2010-2024
(HTML table, millions of tonnes, columns "Montreal–Lake Ontario Section" and "Welland Canal Section"; source
St. Lawrence Seaway Management Corporation). Parsed from the HTML with regex.
Interim: {unit: "Mt", years: {YYYY: {mlo: v, welland: v}}}
"""

from __future__ import annotations

import html
import re

from ..core.source import Source, SourceInfo

URL = "https://tdih-cdit.tc.canada.ca/en/addendum-tables/2024/table-m14-st-lawrence-seaway-cargo-traffic-2010-2024"


def _num(s):
    s = s.strip().replace(",", "")
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else None


class CaWaterSeaway(Source):
    info = SourceInfo(
        id="ca_water_seaway",
        title="St. Lawrence Seaway cargo traffic by section, 2010 to 2024",
        publisher="Transport Canada, Transportation Data and Information Hub (table M14; data from the St. Lawrence "
        "Seaway Management Corporation)",
        homepage=URL,
        license="Open Government Licence – Canada",
        description="Cargo carried through the two sections of the St. Lawrence Seaway each year, in millions of "
        "tonnes: the Montreal–Lake Ontario section (the St. Lawrence locks) and the Welland Canal (bypassing "
        "Niagara Falls between Lakes Erie and Ontario).",
        used_for=["Lakes advisor: shipping through the Seaway", "Seaway route tooltip"],
    )

    def fetch(self, force=False):
        self.download(URL, "m14.html", force=force)

    def process(self) -> dict:
        t = (self.raw_dir / "m14.html").read_text(encoding="utf-8", errors="replace")
        tab = t[t.find("<table"):t.find("</table>")]
        heads = [html.unescape(re.sub(r"<[^>]+>", "", h)).strip() for h in re.findall(r"<th[^>]*>(.*?)</th>", tab, re.S)]
        assert any("Welland" in h for h in heads) and any("Montreal" in h for h in heads), heads
        years = {}
        for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tab, re.S):
            cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)]
            if len(cells) >= 3 and re.fullmatch(r"\d{4}", cells[0]):
                years[cells[0]] = {"mlo": _num(cells[1]), "welland": _num(cells[2])}
        assert len(years) >= 10, years
        print(f"  {len(years)} years {min(years)}..{max(years)}; {max(years)}: {years[max(years)]}")
        return {"unit": "Mt", "years": years, "vintage": f"TDIH M14 2010-{max(years)}", "_files": ["m14.html"]}
