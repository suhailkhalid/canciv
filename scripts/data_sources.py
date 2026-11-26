"""Regenerate docs/DATA_SOURCES.md from web/data/sources.json (the in-app Almanac bibliography).

    uv run python scripts/data_sources.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web/data/sources.json"
OUT = ROOT / "docs/DATA_SOURCES.md"


def cell(s: str) -> str:
    return " ".join(str(s).split()).replace("|", "\\|")


def main() -> None:
    sources = sorted(json.loads(SRC.read_text()), key=lambda s: s["id"])
    lines = [
        "# Data sources",
        "",
        "Generated from `web/data/sources.json` by `scripts/data_sources.py`; do not edit by hand. Every file the build",
        "used, with its exact URL, retrieval timestamp and SHA-256, is listed in `web/data/sources.json` (also shown in the",
        "app's Almanac). Licence texts and attribution statements: [DATA_LICENSES.md](../DATA_LICENSES.md).",
        "",
        "CIHI health-system data (`ca_cihi`) are not open and are not part of this repository or its built data; see",
        "[KNOWN_ISSUES.md](KNOWN_ISSUES.md).",
        "",
        "| id | source | publisher | licence | retrieved | powers |",
        "|---|---|---|---|---|---|",
    ]
    for s in sources:
        dates = sorted({(f.get("retrieved") or "")[:10] for f in s.get("files") or [] if f.get("retrieved")})
        when = dates[-1] if len(dates) == 1 else (f"{dates[0]} – {dates[-1]}" if dates else "checked in")
        used = s.get("used_for") or []
        used = ", ".join(used) if isinstance(used, list) else str(used)
        title = f"[{cell(s['title'])}]({s['homepage']})" if s.get("homepage") else cell(s["title"])
        lines.append(f"| `{s['id']}` | {title} | {cell(s.get('publisher', ''))} | {cell(s.get('license', ''))} | "
                     f"{when} | {cell(used)} |")
    lines.append("")
    OUT.write_text("\n".join(lines))
    print(f"wrote {OUT.relative_to(ROOT)} ({len(sources)} sources)")


if __name__ == "__main__":
    main()
