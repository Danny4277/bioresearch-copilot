"""Search Europe PMC and return papers with their abstracts.

Uses the public REST API (no key needed):
https://www.ebi.ac.uk/europepmc/webservices/restfulwebservice
Results are paged with ``cursorMark``; 429 and 5xx responses are retried with backoff.
"""

from __future__ import annotations

import html
import re
import time
from dataclasses import asdict, dataclass
from typing import Any

import requests

SEARCH_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
USER_AGENT = "bioresearch-copilot/0.1 (+https://github.com/Danny4277/bioresearch-copilot)"
MAX_PAGE_SIZE = 1000  # Europe PMC's limit per request
RETRY_STATUS = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Paper:
    id: str
    source: str
    title: str
    abstract: str
    authors: str = ""
    journal: str = ""
    year: int | None = None
    pmid: str | None = None
    pmcid: str | None = None
    doi: str | None = None
    is_open_access: bool = False
    cited_by: int = 0

    @property
    def key(self) -> str:
        """Unique key across Europe PMC sources, e.g. ``MED:42691027``."""
        return f"{self.source}:{self.id}"

    @property
    def url(self) -> str:
        return f"https://europepmc.org/article/{self.source}/{self.id}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Paper:
        return cls(**d)


_TAG = re.compile(r"<[^>]+>")
_HEADING = re.compile(r"<h\d>(.*?)</h\d>", re.IGNORECASE | re.DOTALL)


def clean_html(text: str | None) -> str:
    """Strip Europe PMC's HTML: section headings become ``Heading:``, tags are removed."""
    if not text:
        return ""
    text = _HEADING.sub(lambda m: f" {m.group(1).strip()}: ", text)
    text = _TAG.sub(" ", text)
    return " ".join(html.unescape(text).split())


def parse_result(r: dict[str, Any]) -> Paper:
    """Turn one ``resultList.result`` entry (``resultType=core``) into a Paper."""
    journal = (r.get("journalInfo") or {}).get("journal") or {}
    year = r.get("pubYear")
    return Paper(
        id=str(r["id"]),
        source=str(r.get("source", "")),
        title=clean_html(r.get("title")),
        abstract=clean_html(r.get("abstractText")),
        authors=r.get("authorString", "") or "",
        journal=journal.get("title") or journal.get("isoabbreviation") or "",
        year=int(year) if year and str(year).isdigit() else None,
        pmid=r.get("pmid"),
        pmcid=r.get("pmcid"),
        doi=r.get("doi"),
        is_open_access=r.get("isOpenAccess") == "Y",
        cited_by=int(r.get("citedByCount") or 0),
    )


def _get(
    session: requests.Session,
    params: dict[str, Any],
    timeout: float,
    retries: int,
    backoff: float,
) -> dict[str, Any]:
    for attempt in range(retries + 1):
        resp = session.get(SEARCH_URL, params=params, timeout=timeout)
        if resp.status_code in RETRY_STATUS and attempt < retries:
            time.sleep(backoff * 2**attempt)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("unreachable")


def search(
    query: str,
    max_results: int = 25,
    *,
    require_abstract: bool = True,
    session: requests.Session | None = None,
    timeout: float = 30.0,
    retries: int = 3,
    backoff: float = 1.0,
    max_pages: int | None = None,
) -> list[Paper]:
    """Return up to ``max_results`` papers matching a Europe PMC query, in relevance order.

    ``query`` uses Europe PMC syntax, e.g. ``MYC AND K562 AND erythroid`` or
    ``"MYC knockdown" AND OPEN_ACCESS:Y``. Papers without an abstract are skipped
    unless ``require_abstract`` is False. ``max_pages`` caps the number of result pages
    requested (default: no cap, as before), so skipping abstract-less results cannot page on
    without end.
    """
    if max_results <= 0:
        return []
    own_session = session is None
    session = session or requests.Session()
    session.headers.setdefault("User-Agent", USER_AGENT)
    papers: list[Paper] = []
    seen: set[str] = set()
    cursor = "*"
    pages = 0
    try:
        while len(papers) < max_results and (max_pages is None or pages < max_pages):
            pages += 1
            params = {
                "query": query,
                "format": "json",
                "resultType": "core",
                "pageSize": min(MAX_PAGE_SIZE, max(25, max_results)),
                "cursorMark": cursor,
            }
            data = _get(session, params, timeout, retries, backoff)
            results = (data.get("resultList") or {}).get("result") or []
            for r in results:
                paper = parse_result(r)
                if paper.key in seen or (require_abstract and not paper.abstract):
                    continue
                seen.add(paper.key)
                papers.append(paper)
                if len(papers) == max_results:
                    break
            next_cursor = data.get("nextCursorMark")
            if not results or not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor
    finally:
        if own_session:
            session.close()
    return papers
