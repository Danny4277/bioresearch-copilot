"""The project page (site/): builds, references only what exists, loads nothing external."""

from __future__ import annotations

import importlib.util
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _build_module():
    spec = importlib.util.spec_from_file_location("site_build", ROOT / "site" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def _page(html: str) -> _Page:
    page = _Page()
    page.feed(html)
    return page


def test_the_page_builds_with_every_asset(tmp_path):
    out = tmp_path / "_site"
    _build_module().build(out)
    html = (out / "index.html").read_text(encoding="utf-8")
    page = _page(html)
    local = [
        a.get("src") or a.get("href") or a.get("srcset")
        for tag, a in page.tags
        if tag in ("img", "link", "source", "a")
    ]
    local = [u for u in local if u and not u.startswith(("http", "#", "data:", "mailto:"))]
    assert local, "the page references no local files"
    for url in local:
        assert (out / url).is_file(), url
    assert (out / ".nojekyll").exists()


def test_the_page_loads_nothing_external_and_runs_no_script():
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = _page(html)
    assert not [t for t, _ in page.tags if t in ("script", "iframe", "object", "embed")]
    loaded = []  # everything the browser fetches to render the page (not links it follows)
    for tag, attrs in page.tags:
        if tag in ("img", "source"):
            loaded.append(attrs.get("src") or attrs.get("srcset") or "")
        elif tag == "link" and attrs.get("rel") in ("stylesheet", "icon", "preload"):
            loaded.append(attrs.get("href") or "")
    assert loaded
    for url in loaded:
        assert not url.startswith(("http:", "https:", "//")), url
    css = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
    assert "@import" not in css and "url(http" not in css


def test_anchors_alt_text_and_structure():
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = _page(html)
    ids = {a["id"] for _, a in page.tags if "id" in a}
    for tag, attrs in page.tags:
        href = attrs.get("href", "")
        if tag == "a" and href.startswith("#") and href != "#":
            assert href[1:] in ids, href
        if tag == "img":
            assert attrs.get("alt"), attrs.get("src")
    assert '<html lang="en">' in html
    assert len(re.findall(r"<h1[\s>]", html)) == 1
    assert sum(1 for t, _ in page.tags if t == "main") == 1


def test_the_page_keeps_the_scientific_and_cost_distinctions():
    text = re.sub(r"\s+", " ", (ROOT / "site" / "index.html").read_text(encoding="utf-8"))
    assert "The app does not run CellGemma" in text
    assert "Live Gemini results" in text and "Mock result (no Gemini request)" in text
    assert "A verified quotation is not a verified conclusion." in text
    assert "not scientific validation of any conclusion" in text
    assert "no TPU result is claimed" in text
    assert "Local, but not offline." in text
    assert "cost the project $0" in text and "may incur charges" in text
    assert "not affiliated with, sponsored by or endorsed by" in text


def test_the_pages_workflow_runs_only_on_request():
    wf = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    on_block = wf.split("\non:", 1)[1].split("\npermissions:", 1)[0]
    assert "workflow_dispatch" in on_block
    assert "push" not in on_block and "schedule" not in on_block
