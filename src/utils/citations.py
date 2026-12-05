"""Format Europe PMC papers as numbered citations for grounded answers."""

from __future__ import annotations

from collections.abc import Sequence

from src.retrieval.europe_pmc import Paper


def short_authors(author_string: str, max_authors: int = 2) -> str:
    """``"Wu X, Lu M, Jia W."`` -> ``"Wu X et al."``; two or fewer authors are kept."""
    names = [a.strip() for a in author_string.rstrip(".").split(",") if a.strip()]
    if not names:
        return "Anonymous"
    if len(names) <= max_authors:
        return " & ".join(names)
    return f"{names[0]} et al."


def identifier(paper: Paper) -> str:
    """Best stable identifier: PMID, then PMCID, then DOI, then the Europe PMC key."""
    if paper.pmid:
        return f"PMID:{paper.pmid}"
    if paper.pmcid:
        return paper.pmcid
    if paper.doi:
        return f"doi:{paper.doi}"
    return paper.key


def format_citation(paper: Paper) -> str:
    """One-line reference: ``Wu X et al. (2026). Title. PloS one. PMID:42691027. <url>``."""
    year = f" ({paper.year})" if paper.year else ""
    title = paper.title.rstrip(".")
    journal = f" {paper.journal}." if paper.journal else ""
    return (
        f"{short_authors(paper.authors)}{year}. {title}.{journal} {identifier(paper)}. {paper.url}"
    )


def format_references(papers: Sequence[Paper]) -> str:
    """Numbered reference list matching ``[n]`` markers in an answer (1-based)."""
    return "\n".join(f"[{i}] {format_citation(p)}" for i, p in enumerate(papers, start=1))
