"""Render the research articles in docs/articles/ into pages of the project site.

The Markdown file is the only copy of an article: this module turns it into HTML at build
time, so there is nothing to keep in sync by hand. It handles the small Markdown subset the
articles use (headings, paragraphs, block quotes, lists, figures, code spans, emphasis,
links, a horizontal rule) and fails the build on anything it cannot place, such as an image
that is not a site asset. Standard library only; the pages carry no scripts.

Article conventions:

- the first ``#`` heading is the title, and a paragraph ``*By Name*`` is the byline;
- the first block quote is the article's status note, shown under the title;
- ``[n]`` in the text cites the n-th entry of the numbered list under ``## References``;
- ``![alt](../screenshots/x.png "caption")`` becomes a figure, if the image is a site asset.
"""

from __future__ import annotations

import html
import math
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

SITE_URL = "https://danny4277.github.io/perturbevidence/"
REPO_URL = "https://github.com/Danny4277/perturbevidence"
RELEASE_URL = f"{REPO_URL}/releases/tag/v0.1.4"
INSTALL_URL = f"{REPO_URL}/blob/main/docs/install.md"
WORDS_PER_MINUTE = 220


@dataclass(frozen=True)
class Article:
    slug: str  # served at articles/<slug>/
    source: str  # Markdown file, relative to the repository root
    published: str  # ISO date shown on the page
    description: str  # meta description and social preview text
    image: str  # site asset used as the social preview image


ARTICLES = (
    Article(
        slug="beyond-cellgemma",
        source="docs/articles/01-beyond-cellgemma.md",
        published="2026-12-13",
        description=(
            "How PerturbEvidence turns one precomputed CellGemma prediction into a short, "
            "checkable reading list: deterministic Europe PMC retrieval with contrary probes, "
            "a fixed report schema, validation of citations, quotations and signed gene "
            "references, and what those checks do not prove."
        ),
        image="01-overview.png",
    ),
)


@dataclass
class Rendered:
    title: str = ""
    author: str = ""
    note: str = ""  # HTML of the status note
    body: str = ""  # HTML of the article
    toc: list[tuple[str, str]] = field(default_factory=list)  # (id, heading text)
    references: int = 0
    words: int = 0

    @property
    def minutes(self) -> int:
        return max(1, math.ceil(self.words / WORDS_PER_MINUTE))


# -- inline ------------------------------------------------------------------------------

_CODE = re.compile(r"`([^`]+)`")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_AUTOLINK = re.compile(r"<(https?://[^>\s]+)>")
_CITE = re.compile(r"\[(\d{1,3})\](?!\()")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class _Inline:
    def __init__(self, cites: set[int]) -> None:
        self.cites = cites  # reference numbers cited in the text

    def __call__(self, text: str) -> str:
        held: list[str] = []

        def hold(fragment: str) -> str:
            held.append(fragment)
            return f"\x00{len(held) - 1}\x00"

        text = _CODE.sub(lambda m: hold(f"<code>{html.escape(m.group(1))}</code>"), text)
        text = _AUTOLINK.sub(
            lambda m: hold(f'<a href="{html.escape(m.group(1))}">{html.escape(m.group(1))}</a>'),
            text,
        )
        text = _LINK.sub(
            lambda m: hold(
                f'<a href="{html.escape(m.group(2))}">{self._emphasis(html.escape(m.group(1)))}</a>'
            ),
            text,
        )
        text = html.escape(text, quote=False)

        def cite(m: re.Match) -> str:
            n = int(m.group(1))
            self.cites.add(n)
            return (
                f'<sup class="cite"><a href="#ref-{n}" aria-label="Reference {n}">[{n}]</a></sup>'
            )

        text = _CITE.sub(cite, text)
        text = self._emphasis(text)
        return re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], text)

    @staticmethod
    def _emphasis(text: str) -> str:
        text = _BOLD.sub(r"<strong>\1</strong>", text)
        return _ITALIC.sub(r"<em>\1</em>", text)


# -- figures -----------------------------------------------------------------------------

_FIGURE = re.compile(r'^!\[([^\]]+)\]\(([^)\s]+)(?:\s+"([^"]+)")?\)$')


def _png_size(path: Path) -> tuple[int, int] | None:
    head = path.read_bytes()[:24]
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", head[16:24])
    return None


def _svg_size(path: Path) -> tuple[int, int] | None:
    m = re.search(r'viewBox="[\d.]+ [\d.]+ ([\d.]+) ([\d.]+)"', path.read_text("utf-8")[:4000])
    return (round(float(m.group(1))), round(float(m.group(2)))) if m else None


class _Figures:
    def __init__(self, root: Path, source: Path, assets: dict[str, str], prefix: str) -> None:
        self.root, self.source, self.prefix = root, source, prefix
        self.by_source = {src: served for served, src in assets.items()}
        self.used: list[str] = []

    def __call__(self, alt: str, src: str, caption: str | None, inline: _Inline) -> str:
        target = (self.source.parent / src).resolve().relative_to(self.root).as_posix()
        served = self.by_source.get(target)
        if served is None:
            raise SystemExit(f"{self.source.name}: image {src} is not a site asset")
        self.used.append(served)
        path = self.root / target
        size = _png_size(path) if path.suffix == ".png" else _svg_size(path)
        dims = f' width="{size[0]}" height="{size[1]}"' if size else ""
        url = f"{self.prefix}assets/{served}"
        kind = "diagram" if path.suffix == ".svg" else "shot"
        img = f'<img src="{url}"{dims} loading="lazy" decoding="async" alt="{html.escape(alt)}">'
        cap = (
            f"<figcaption>{inline(caption)} Select to open full size.</figcaption>"
            if caption
            else ""
        )
        return f'<figure class="figure {kind}"><a href="{url}">{img}</a>{cap}</figure>'


# -- blocks ------------------------------------------------------------------------------

_ITEM = re.compile(r"^(?:(-)|(\d+)\.)\s+(.*)$")


def render(root: Path, article: Article, assets: dict[str, str], prefix: str) -> Rendered:
    source = root / article.source
    lines = source.read_text(encoding="utf-8").splitlines()
    out = Rendered()
    cites: set[int] = set()
    inline = _Inline(cites)
    figures = _Figures(root, source, assets, prefix)
    blocks: list[str] = []
    in_refs = False
    ref_numbers: list[int] = []
    words: list[str] = []

    def count(text: str) -> None:
        if not in_refs:
            text = re.sub(r"https?://\S+|!\[[^\]]*\]\([^)]*\)", " ", text)
            words.extend(re.findall(r"[A-Za-z0-9][\w'’.-]*", text))

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            text = line[level:].strip()
            if level == 1:
                if out.title:
                    raise SystemExit(f"{source.name}: more than one title")
                out.title = text
            else:
                hid = _slug(text)
                if level == 2:
                    out.toc.append((hid, text))
                    in_refs = text == "References"
                count(text)
                blocks.append(f'<h{level} id="{hid}">{inline(text)}</h{level}>')
            i += 1
            continue
        if line.strip() == "---":
            blocks.append("<hr>")
            i += 1
            continue
        if line.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(lines[i].lstrip(">").strip())
                i += 1
            text = " ".join(quote)
            count(text)
            rendered = f"<p>{inline(text)}</p>"
            if not out.note:
                out.note = rendered
            else:
                blocks.append(f'<blockquote class="callout">{rendered}</blockquote>')
            continue
        m = _ITEM.match(line)
        if m:
            ordered = m.group(2) is not None
            start = int(m.group(2)) if ordered else 1
            items: list[str] = []
            while i < len(lines):
                m = _ITEM.match(lines[i])
                if m and (m.group(2) is not None) == ordered:
                    items.append(m.group(3).strip())
                    i += 1
                elif lines[i].startswith(" ") and lines[i].strip() and items:
                    items[-1] += " " + lines[i].strip()
                    i += 1
                else:
                    break
            lis = []
            for k, item in enumerate(items):
                count(item)
                attr = ""
                if ordered and in_refs:
                    n = start + k
                    ref_numbers.append(n)
                    attr = f' id="ref-{n}"'
                lis.append(f"<li{attr}>{inline(item)}</li>")
            if ordered:
                start_attr = f' start="{start}"' if start != 1 else ""
                cls = ' class="refs"' if in_refs else ""
                blocks.append(f"<ol{start_attr}{cls}>{''.join(lis)}</ol>")
            else:
                blocks.append(f"<ul>{''.join(lis)}</ul>")
            continue
        para = []
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].startswith(("#", ">"))
            and not _ITEM.match(lines[i])
            and lines[i].strip() != "---"
        ):
            para.append(lines[i].strip())
            i += 1
        text = " ".join(para)
        fig = _FIGURE.match(text)
        byline = re.fullmatch(r"\*By ([^*]+)\*", text)
        if fig:
            blocks.append(figures(fig.group(1), fig.group(2), fig.group(3), inline))
        elif byline and not out.author:
            out.author = byline.group(1).strip()
        else:
            count(text)
            blocks.append(f"<p>{inline(text)}</p>")

    if not out.title or not out.author:
        raise SystemExit(f"{source.name}: a title and a '*By Name*' byline are required")
    missing = sorted(cites - set(ref_numbers))
    if missing:
        raise SystemExit(f"{source.name}: cited but not in References: {missing}")
    uncited = sorted(set(ref_numbers) - cites)
    if uncited:
        raise SystemExit(f"{source.name}: references never cited in the text: {uncited}")
    out.body = "\n".join(blocks)
    out.references = len(ref_numbers)
    out.words = len(words)
    return out


# -- pages -------------------------------------------------------------------------------

_ICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='7' fill='%230b1b33'/%3E%3Ccircle cx='16' cy='16' "
    "r='9' fill='none' stroke='%23fff' stroke-width='3'/%3E%3Ccircle cx='16' cy='16' "
    "r='3.6' fill='%23fff'/%3E%3C/svg%3E"
)

_NAV = (
    ("#motivation", "Why"),
    ("#demo", "Demo"),
    ("#how", "How it works"),
    ("#quickstart", "Quickstart"),
    ("#limitations", "Limitations"),
    ("#cite", "Cite"),
)


def _date(iso: str) -> str:
    year, month, day = (int(x) for x in iso.split("-"))
    months = "January February March April May June July August September October November December"
    return f"{day} {months.split()[month - 1]} {year}"


def _head(title: str, description: str, url: str, prefix: str, og: str, extra: str = "") -> str:
    e = html.escape
    nav = "".join(f'        <li><a href="{prefix}{h}">{t}</a></li>\n' for h, t in _NAV)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#0b1b33">
<meta property="og:site_name" content="PerturbEvidence">
<meta property="og:type" content="{og}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{url}">
{extra}<meta name="twitter:card" content="summary_large_image">
<link rel="canonical" href="{url}">
<link rel="icon" href="{_ICON}">
<link rel="stylesheet" href="{prefix}styles.css">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>

<header class="site-header">
  <div class="wrap header-inner">
    <a class="wordmark" href="{prefix}" aria-label="PerturbEvidence home">
      <span class="mark" aria-hidden="true"></span>
      <span>PerturbEvidence</span>
    </a>
    <nav aria-label="Site">
      <ul>
{nav}        <li><a href="{prefix}articles/" aria-current="page">Articles</a></li>
      </ul>
    </nav>
  </div>
</header>
"""


def _foot(prefix: str) -> str:
    return f"""
<footer class="site-footer">
  <div class="wrap">
    <p><strong>PerturbEvidence</strong> · v0.1.4 · formerly BioResearch Copilot ·
      <a href="{REPO_URL}/blob/main/LICENSE">Apache-2.0</a> ·
      <a href="{prefix}">Project page</a> · <a href="{REPO_URL}">GitHub</a></p>
    <p>Articles are technical research write-ups by the project's author, not peer-reviewed
      publications. PerturbEvidence is an independent research project, not affiliated with,
      sponsored by or endorsed by Google, EMBL-EBI or Hugging Face.</p>
    <p><strong>Not for clinical use.</strong> Nothing produced by this software is medical
      advice. This page sets no cookies and loads nothing from other sites.</p>
  </div>
</footer>
</body>
</html>
"""


def _links() -> str:
    return f"""<ul class="article-links">
        <li><a href="../../">Project page</a></li>
        <li><a href="{REPO_URL}">GitHub repository</a></li>
        <li><a href="{INSTALL_URL}">Installation guide</a></li>
        <li><a href="{RELEASE_URL}">Release v0.1.4</a></li>
      </ul>"""


def article_page(article: Article, r: Rendered) -> str:
    prefix = "../../"
    url = f"{SITE_URL}articles/{article.slug}/"
    e = html.escape
    extra = (
        f'<meta property="og:image" content="{SITE_URL}assets/{article.image}">\n'
        f'<meta property="article:author" content="{e(r.author)}">\n'
        f'<meta property="article:published_time" content="{article.published}">\n'
        f'<meta name="author" content="{e(r.author)}">\n'
    )
    toc = "\n".join(f'          <li><a href="#{hid}">{e(text)}</a></li>' for hid, text in r.toc)
    return (
        _head(f"{r.title} — PerturbEvidence", article.description, url, prefix, "article", extra)
        + f"""
<main id="main" class="article-main">
  <header class="article-hero">
    <div class="wrap">
      <p class="eyebrow"><a href="../">Articles</a> · Technical research write-up</p>
      <h1 class="article-title">{e(r.title)}</h1>
      <p class="byline">By <strong>{e(r.author)}</strong> ·
        <time datetime="{article.published}">{_date(article.published)}</time> ·
        {r.minutes} min read · {r.references} references</p>
      <div class="article-note">{r.note}</div>
      {_links()}
    </div>
  </header>

  <div class="wrap article-layout">
    <nav class="toc" aria-label="On this page">
      <details open>
        <summary>On this page</summary>
        <ol>
{toc}
        </ol>
      </details>
    </nav>
    <article class="prose">
{r.body}
    </article>
  </div>
</main>
"""
        + _foot(prefix)
    )


def index_page(entries: list[tuple[Article, Rendered]]) -> str:
    prefix = "../"
    url = f"{SITE_URL}articles/"
    e = html.escape
    cards = "\n".join(
        f"""      <li class="panel article-card">
        <h2><a href="{a.slug}/">{e(r.title)}</a></h2>
        <p class="meta">By {e(r.author)} ·
          <time datetime="{a.published}">{_date(a.published)}</time>
          · {r.minutes} min read · technical research write-up</p>
        <p>{e(a.description)}</p>
      </li>"""
        for a, r in entries
    )
    description = (
        "Technical research write-ups about PerturbEvidence: how it interprets single-cell "
        "perturbation predictions against the literature, and what its checks do and do not prove."
    )
    return (
        _head("Articles — PerturbEvidence", description, url, prefix, "website")
        + f"""
<main id="main" class="article-main">
  <header class="article-hero">
    <div class="wrap">
      <p class="eyebrow">Research articles</p>
      <h1 class="article-title">Articles</h1>
      <p class="lede">Technical research write-ups about how PerturbEvidence works, what it
        has measured, and where its limits are. They are not peer-reviewed publications.</p>
    </div>
  </header>
  <div class="wrap">
    <ol class="article-list plain">
{cards}
    </ol>
  </div>
</main>
"""
        + _foot(prefix)
    )


def build_articles(root: Path, out: Path, assets: dict[str, str]) -> list[Path]:
    """Write articles/index.html and one page per article; return the files written."""
    written = []
    entries = []
    for article in ARTICLES:
        r = render(root, article, assets, prefix="../../")
        page = out / "articles" / article.slug / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(article_page(article, r), encoding="utf-8")
        written.append(page)
        entries.append((article, r))
    index = out / "articles" / "index.html"
    index.write_text(index_page(entries), encoding="utf-8")
    written.append(index)
    return written
