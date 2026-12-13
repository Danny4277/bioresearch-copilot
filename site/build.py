"""Assemble the project page into ``_site/`` for GitHub Pages or a local preview.

The page's own files live in ``site/``; its images are the repository's existing
documentation assets, copied rather than duplicated in git. Research articles are rendered
from their Markdown in ``docs/articles/`` by ``site/articles.py``. Standard library only.

    python site/build.py            # writes _site/
    python -m http.server -d _site  # preview at http://localhost:8000
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
OUT = ROOT / "_site"

PAGE_FILES = ("index.html", "styles.css")

#: Served path under assets/ -> source in the repository.
ASSETS = {
    "demo.gif": "docs/media/demo.gif",
    "system.svg": "docs/diagrams/system.svg",
    "01-overview.png": "docs/screenshots/01-overview.png",
    "02-report.png": "docs/screenshots/02-report.png",
    "03-publications.png": "docs/screenshots/03-publications.png",
    "05-provenance.png": "docs/screenshots/05-provenance.png",
}


def _articles():
    """site/articles.py, loaded by path (site/ is not a package)."""
    spec = importlib.util.spec_from_file_location("site_articles", SITE / "articles.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def build(out: Path = OUT) -> list[Path]:
    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    written = []
    for name in PAGE_FILES:
        written.append(Path(shutil.copy2(SITE / name, out / name)))
    for served, source in ASSETS.items():
        written.append(Path(shutil.copy2(ROOT / source, out / "assets" / served)))
    # Research articles: rendered from docs/articles/*.md, the only copy of each article.
    written.extend(_articles().build_articles(ROOT, out, ASSETS))
    # Serve files as they are: no Jekyll processing on GitHub Pages.
    (out / ".nojekyll").write_text("", encoding="utf-8")
    html = (out / "index.html").read_text(encoding="utf-8")
    missing = [a for a in ASSETS if f"assets/{a}" not in html]
    if missing:
        raise SystemExit(f"assets copied but not used by the page: {missing}")
    return written


def main() -> int:
    files = build()
    size = sum(p.stat().st_size for p in files) / 1e6
    print(f"built {OUT.relative_to(ROOT)}/: {len(files)} files, {size:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
