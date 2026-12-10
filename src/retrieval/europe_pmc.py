"""Search Europe PMC and return papers with their abstracts.

Uses the public REST API (no key needed):
https://www.ebi.ac.uk/europepmc/webservices/restfulwebservice
Results are paged with ``cursorMark``; 429 and 5xx responses are retried with backoff.
"""

from __future__ import annotations

import html
import re
import time
from collections.abc import Callable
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


class DeadlineReached(requests.Timeout):
    """The caller's overall time budget ran out before or between requests."""


class SearchIncomplete(requests.RequestException):
    """A query failed after some pages had arrived. ``papers`` holds what arrived, so the
    caller can keep them and still record the query as cut short."""

    def __init__(self, message: str, papers: list[Paper]):
        super().__init__(message)
        self.papers = papers


def _remaining(deadline: float | None, clock: Callable[[], float]) -> float | None:
    return None if deadline is None else deadline - clock()


def _get(
    session: requests.Session,
    params: dict[str, Any],
    timeout: float,
    retries: int,
    backoff: float,
    *,
    retry_timeouts: bool = False,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """One page. Retries 429/5xx (and, with ``retry_timeouts``, a timed-out request) up to
    ``retries`` times. With ``deadline`` (a ``clock()`` time), no request or wait runs past
    it: each request's timeout is cut to the time left, and none starts once it is gone."""
    for attempt in range(retries + 1):
        left = _remaining(deadline, clock)
        if left is not None and left <= 0:
            raise DeadlineReached("search time budget used up")
        try:
            resp = session.get(
                SEARCH_URL, params=params, timeout=timeout if left is None else min(timeout, left)
            )
        except requests.Timeout:
            if retry_timeouts and attempt < retries:
                continue
            raise
        if resp.status_code in RETRY_STATUS and attempt < retries:
            wait = backoff * 2**attempt
            left = _remaining(deadline, clock)
            if left is not None and wait >= left:
                raise DeadlineReached("search time budget used up before a retry")
            sleep(wait)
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
    retry_timeouts: bool = False,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> list[Paper]:
    """Return up to ``max_results`` papers matching a Europe PMC query, in relevance order.

    ``query`` uses Europe PMC syntax, e.g. ``MYC AND K562 AND erythroid`` or
    ``"MYC knockdown" AND OPEN_ACCESS:Y``. Papers without an abstract are skipped
    unless ``require_abstract`` is False. ``max_pages`` caps the number of result pages
    requested (default: no cap, as before), so skipping abstract-less results cannot page on
    without end.

    ``retry_timeouts`` also retries a timed-out request (within ``retries``). ``deadline``
    (a ``clock()`` time) bounds every request, page and retry of this query; past it the
    search stops. A failure after some pages arrived raises :class:`SearchIncomplete` with
    those papers; a failure before any arrived raises the original error.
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
            try:
                data = _get(
                    session,
                    params,
                    timeout,
                    retries,
                    backoff,
                    retry_timeouts=retry_timeouts,
                    deadline=deadline,
                    clock=clock,
                )
            except (requests.RequestException, ValueError) as e:
                if papers:
                    raise SearchIncomplete(
                        f"stopped after {len(papers)} papers: {type(e).__name__}: {e}", papers
                    ) from e
                raise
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
