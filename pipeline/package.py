"""Build the deploy package: one file, canciv.zip in the project root. It unzips to a canciv/ folder holding the static
site, ready to upload as /canciv/. (dist/canciv/ is the same folder unzipped, kept for local testing.)

The site gets a copy of the source code as canciv-source.zip, linked from the in-app help, so anyone can download,
run and remix it. Both zips are deterministic (sorted entries, fixed timestamps), so rebuilding from unchanged files
gives byte-identical archives.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from .core.paths import ROOT, WEB

NAME = "canciv"
DIST = ROOT / "dist"
SITE = DIST / NAME
SOURCE_ZIP = f"{NAME}-source.zip"

# What goes into the source zip (relative to ROOT). Downloads, caches and build output are left out: anyone can
# recreate them with `uv run python -m pipeline all`.
SOURCE_ITEMS = ["README.md", "LICENSE", "pyproject.toml", "uv.lock", ".gitignore", "docs", "pipeline", "tests", "web"]
SKIP_NAMES = {"__pycache__", ".DS_Store"}
SKIP_SUFFIXES = {".pyc", ".part"}
# Dev-only pages (art gallery, trailer maker) ship in the source zip but not on the public site.
SITE_SKIP_DIRS = {"dev"}

ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# CIHI data never ship (CIHI's terms need written authorization for software use; see pipeline/core/flags.py): the
# opt-in file is left out and the files that point at it are rewritten, in both the site and the source zip.
CIHI_FILE = "cihi.json"


def _sanitized(f: Path) -> bytes | None:
    """Replacement bytes for a web/data file that may mention the CIHI build, or None to copy it unchanged."""
    if f.parent.name != "data":
        return None
    if f.name == "living.json":
        d = json.loads(f.read_text())
        if d.get("cihi"):
            d["cihi"] = False
            return json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()
    if f.name == "sources.json":
        d = json.loads(f.read_text())
        kept = [s for s in d if s.get("id") != "ca_cihi"]
        if len(kept) != len(d):
            return json.dumps(kept, ensure_ascii=False, indent=1).encode()
    return None


def _skip_cihi(f: Path) -> bool:
    return f.name == CIHI_FILE and f.parent.name == "data"


def _files(base: Path, rel_items):
    for item in rel_items:
        p = base / item
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not (SKIP_NAMES & set(f.relative_to(base).parts)) and f.suffix not in SKIP_SUFFIXES:
                    yield f


def _zip(path: Path, files, base: Path, prefix: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(set(files), key=lambda f: f.relative_to(base).as_posix()):
            info = zipfile.ZipInfo(f"{prefix}/{f.relative_to(base).as_posix()}", ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, _sanitized(f) or f.read_bytes(), compresslevel=9)
    tmp.replace(path)
    return path.stat().st_size


def cmd_package() -> None:
    missing = [p for p in ("data/cities.json", "data/world.json", "index.html") if not (WEB / p).exists()]
    if missing:
        raise SystemExit(f"web/ is incomplete ({', '.join(missing)} missing): run `uv run python -m pipeline all` first")
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir(parents=True)

    # 1. The site: web/ without the dev pages.
    n_site = 0
    for f in _files(WEB, ["."]):
        rel = f.relative_to(WEB)
        if rel.parts[0] in SITE_SKIP_DIRS or _skip_cihi(f):
            continue
        dst = SITE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        clean = _sanitized(f)
        if clean is not None:
            dst.write_bytes(clean)
        else:
            shutil.copy2(f, dst)
        n_site += 1

    # 2. The source code, served next to the site.
    src_files = [f for f in _files(ROOT, SOURCE_ITEMS) if not _skip_cihi(f)]
    src_size = _zip(SITE / SOURCE_ZIP, src_files, ROOT, NAME)

    # 3. The whole site as one zip, for uploading.
    bundle = ROOT / f"{NAME}.zip"
    site_size = _zip(bundle, _files(SITE, ["."]), SITE, NAME)
    (DIST / f"{NAME}-site.zip").unlink(missing_ok=True)  # older layout

    mb = lambda b: f"{b / 1e6:.1f} MB"
    print(f"{bundle.name}  ({mb(site_size)})  ← upload this: it unzips to {NAME}/ ({n_site} site files + {SOURCE_ZIP})")
    print(f"  {SOURCE_ZIP}: {len(src_files)} files, {mb(src_size)}")
