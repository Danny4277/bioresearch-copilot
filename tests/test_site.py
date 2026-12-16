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
        target = out / url
        assert target.is_file() or (target / "index.html").is_file(), url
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
    assert "not independently verified" in text
    assert "Every claim points" not in text
    assert "Installing needs an internet connection" in text


def test_the_recording_only_plays_when_the_reader_starts_it():
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = _page(html)
    gifs = [i for i, (t, a) in enumerate(page.tags) if t == "img" and a["src"].endswith(".gif")]
    assert len(gifs) == 1
    opened = [i for i, (t, _) in enumerate(page.tags) if t == "details"]
    assert opened and opened[0] < gifs[0], "the GIF must sit inside a closed <details>"
    assert not any(t == "details" and "open" in a for t, a in page.tags)
    assert 'media="(prefers-reduced-motion: reduce)"' in html


def test_the_pages_workflow_runs_only_on_request():
    wf = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    on_block = wf.split("\non:", 1)[1].split("\npermissions:", 1)[0]
    assert "workflow_dispatch" in on_block
    assert "push" not in on_block and "schedule" not in on_block


# -- research articles (articles/, rendered from docs/articles/*.md) ----------------------

ARTICLE = "articles/beyond-cellgemma/index.html"
SOURCE = ROOT / "docs" / "articles" / "01-beyond-cellgemma.md"


def _built(tmp_path) -> Path:
    out = tmp_path / "_site"
    _build_module().build(out)
    return out


def test_articles_are_rendered_from_their_markdown_only(tmp_path):
    out = _built(tmp_path)
    html = (out / ARTICLE).read_text(encoding="utf-8")
    title = SOURCE.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
    assert title == (
        "Beyond CellGemma: Literature-Grounded Interpretation of Single-Cell Perturbation "
        "Predictions with PerturbEvidence"
    )
    assert f'<h1 class="article-title">{title}</h1>' in html
    # No second, hand-edited copy of an article lives in site/.
    assert not [
        p
        for p in (ROOT / "site").rglob("*")
        if p.suffix in (".md", ".html") and p.name != "index.html"
    ]
    assert (out / "articles" / "index.html").is_file()
    assert 'href="articles/"' in (ROOT / "site" / "index.html").read_text(encoding="utf-8")


def test_article_pages_reference_only_what_exists_and_load_nothing_external(tmp_path):
    out = _built(tmp_path)
    for rel in (ARTICLE, "articles/index.html"):
        path = out / rel
        html = path.read_text(encoding="utf-8")
        page = _page(html)
        assert not [t for t, _ in page.tags if t in ("script", "iframe", "object", "embed")]
        ids = {a["id"] for _, a in page.tags if "id" in a}
        for tag, attrs in page.tags:
            href = attrs.get("href", "")
            src = attrs.get("src", "")
            if tag == "a" and href.startswith("#") and href != "#":
                assert href[1:] in ids, (rel, href)
            if tag == "img":
                assert attrs.get("alt") and not src.startswith(("http", "//")), src
                assert (path.parent / src).resolve().is_file(), src
            if tag == "link" and attrs.get("rel") in ("stylesheet", "icon"):
                assert not href.startswith(("http", "//")), href
            if tag == "a" and href and not href.startswith(("http", "#", "mailto:")):
                target = (path.parent / href.split("#")[0]).resolve()
                assert target.is_file() or (target / "index.html").is_file(), (rel, href)
        assert len(re.findall(r"<h1[\s>]", html)) == 1


def test_the_article_has_attribution_navigation_references_and_metadata(tmp_path):
    html = (_built(tmp_path) / ARTICLE).read_text(encoding="utf-8")
    url = "https://danny4277.github.io/perturbevidence/articles/beyond-cellgemma/"
    assert f'<link rel="canonical" href="{url}">' in html
    assert f'<meta property="og:url" content="{url}">' in html
    assert '<meta property="og:type" content="article">' in html
    assert '<meta name="author" content="Daniel Hernandez">' in html
    assert "og:image" in html and "twitter:card" in html
    assert "By <strong>Daniel Hernandez</strong>" in html and "min read" in html
    toc = re.findall(r'<li><a href="#([a-z0-9-]+)">', html.split('class="toc"', 1)[1])
    assert len(toc) >= 8 and "references" in toc
    cited = set(re.findall(r'href="#ref-(\d+)"', html))
    listed = set(re.findall(r'id="ref-(\d+)"', html))
    assert cited and cited == listed
    for link in (
        "https://github.com/Danny4277/perturbevidence/releases/tag/v0.1.4",
        "https://github.com/Danny4277/perturbevidence/blob/main/docs/install.md",
        'href="https://github.com/Danny4277/perturbevidence"',
        'href="../../"',
    ):
        assert link in html, link
    for asset in ("system.svg", "02-report.png", "05-provenance.png"):
        assert f"../../assets/{asset}" in html


def test_the_article_keeps_its_editorial_qualifications():
    text = re.sub(r"\s+", " ", SOURCE.read_text(encoding="utf-8"))
    assert "not a peer-reviewed publication" in text
    assert "never live CellGemma inference" in text and "there is no live inference" in text
    assert "first version of the prompt (v1)" in text and "prompt v2, which excludes" in text
    assert "Gene names written without a sign" in text and "are not checked" in text
    assert "A verified quotation is a quotation, not a verified conclusion." in text
    assert "eligible to use the Gemini API" in text and "may incur charges" in text
    assert "no TPU result is claimed" in text
    assert "does not mean that all relevant published literature was examined" in text
    assert "within the scope CellGemma supports" in text and "any gene and cell line" not in text
    for absolute in ("can never mistake", "always represented", "should score well"):
        assert absolute not in text, absolute
    assert "Draft for review" not in text


def test_the_diagram_reserves_its_space_before_it_loads(tmp_path):
    # With width:auto a lazy image has no size until it loads, so a direct link to a
    # later section (#ref-5) landed hundreds of pixels short. A definite width lets the
    # width/height attributes reserve the space; the cap must keep the diagram's ratio.
    svg = (ROOT / "docs" / "diagrams" / "system.svg").read_text(encoding="utf-8")
    box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    width, height = round(float(box[1])), round(float(box[2]))
    css = re.sub(
        r"/\*.*?\*/", "", (ROOT / "site" / "styles.css").read_text(encoding="utf-8"), flags=re.S
    )
    rules = re.findall(r"([^{}]*\.diagram img)\s*\{([^}]*)\}", css)
    assert len(rules) >= 3
    for selector, body in rules:
        decls = dict(
            (k.strip(), v.strip())
            for k, v in (d.split(":", 1) for d in body.split(";") if ":" in d)
        )
        assert decls.get("width", "") not in ("", "auto"), selector.strip()
        cap = re.fullmatch(r"min\(100%, calc\(([\d.]+)rem \* (\d+) / (\d+)\)\)", decls["width"])
        if cap:
            assert (int(cap[2]), int(cap[3])) == (width, height), selector.strip()
            assert decls.get("max-height") == f"{cap[1]}rem", selector.strip()
    built = _built(tmp_path)
    for html in (
        (ROOT / "site" / "index.html").read_text(encoding="utf-8"),
        (built / ARTICLE).read_text(encoding="utf-8"),
    ):
        imgs = [
            a for t, a in _page(html).tags if t == "img" and a.get("src", "").endswith("system.svg")
        ]
        assert imgs
        for attrs in imgs:
            assert (attrs.get("width"), attrs.get("height")) == (str(width), str(height))
            assert attrs.get("loading") == "lazy"
