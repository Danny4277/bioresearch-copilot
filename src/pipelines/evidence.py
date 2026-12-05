"""Literature queries and evidence retrieval for a CellGemma prediction.

Queries are built deterministically from the prediction, so a report can be reproduced.
To limit confirmation bias they never encode the predicted direction: Europe PMC
queries pair the target with gene names only, and the semantic ranking uses neutral
texts plus *contrary probes* that state the opposite of each predicted direction, so
papers reporting the reverse effect are ranked alongside those that agree.

Retrieval reuses ``europe_pmc.search`` and ``VectorStore`` unchanged.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import requests

from src.models.embeddings import Embedder
from src.pipelines.schemas import (
    ExperimentContext,
    ModelPredictions,
    RankingText,
    RetrievalRecord,
    RetrievedEvidence,
)
from src.retrieval import europe_pmc
from src.retrieval.europe_pmc import Paper
from src.retrieval.vector_store import VectorStore

SearchFn = Callable[..., list[Paper]]


@dataclass
class RetrievalPlan:
    europe_pmc_queries: list[str]
    ranking_texts: list[RankingText]


def _join(genes: list[str]) -> str:
    return ", ".join(genes)


def build_retrieval_plan(
    question: str,
    predictions: ModelPredictions,
    context: ExperimentContext,
    genes_per_group: int = 8,
) -> RetrievalPlan:
    """Europe PMC queries and ranking texts for one question and prediction."""
    target, cell = context.perturbation_target, context.cell_line
    up = [g.symbol for g in predictions.up[:genes_per_group]]
    down = [g.symbol for g in predictions.down[:genes_per_group]]

    queries = [
        f"{target} AND {cell}",
        f'{target} AND (knockdown OR CRISPRi OR depletion OR "loss of function" OR inhibition)',
    ]
    for genes in (up, down):
        if genes:
            queries.append(f"{target} AND ({' OR '.join(genes)})")

    texts: list[RankingText] = []
    if question.strip():
        texts.append(RankingText(label="question", purpose="question", text=question.strip()))
    texts.append(
        RankingText(
            label="context",
            purpose="context",
            text=f"Transcriptional effects of {target} knockdown in {cell} cells",
        )
    )
    for label, genes, contrary in (("up", up, "decreases"), ("down", down, "increases")):
        if not genes:
            continue
        texts.append(
            RankingText(
                label=f"neutral:{label}",
                purpose="neutral",
                text=f"Regulation of {_join(genes)} by {target} in {cell} cells",
            )
        )
        texts.append(
            RankingText(
                label=f"contrary:{label}",
                purpose="contrary_probe",
                text=f"Loss of {target} {contrary} expression of {_join(genes)}",
            )
        )
    return RetrievalPlan(europe_pmc_queries=queries, ranking_texts=texts)


@dataclass
class RetrievalResult:
    evidence: list[RetrievedEvidence]
    record: RetrievalRecord
    papers: dict[str, Paper] = field(default_factory=dict)


def fetch_into_index(
    plan: RetrievalPlan,
    store: VectorStore,
    embedder: Embedder,
    record: RetrievalRecord,
    *,
    search_fn: SearchFn = europe_pmc.search,
    max_results_per_query: int = 25,
) -> None:
    """Search Europe PMC for each query and add new papers; failures are recorded, not raised."""
    for query in plan.europe_pmc_queries:
        try:
            papers = search_fn(query, max_results=max_results_per_query)
        except (requests.RequestException, ValueError, KeyError) as e:
            record.errors.append(f"Europe PMC query failed ({query!r}): {type(e).__name__}: {e}")
            continue
        record.fetched[query] = len(papers)
        if papers:
            record.added_to_index += store.add_papers(papers, embedder)


def retrieve_evidence(
    plan: RetrievalPlan,
    store: VectorStore,
    embedder: Embedder,
    *,
    fetch: bool = True,
    search_fn: SearchFn = europe_pmc.search,
    max_results_per_query: int = 25,
    k: int = 12,
    per_text: int = 8,
) -> RetrievalResult:
    """Rank the index against every ranking text and keep a diverse top ``k``.

    Each ranking text first contributes its best paper not yet chosen (so contrary
    probes are represented), then the rest are filled by best score. Evidence IDs
    ``E1..En`` follow descending best score.
    """
    record = RetrievalRecord(
        europe_pmc_queries=plan.europe_pmc_queries,
        ranking_texts=plan.ranking_texts,
        index_model_id=store.model_id,
    )
    if fetch:
        fetch_into_index(
            plan,
            store,
            embedder,
            record,
            search_fn=search_fn,
            max_results_per_query=max_results_per_query,
        )
    record.index_size = len(store)

    scores: dict[str, dict[str, float]] = {}
    papers: dict[str, Paper] = {}
    ranked: dict[str, list[str]] = {}
    for rt in plan.ranking_texts:
        hits = store.search_text(rt.text, embedder, k=per_text)
        ranked[rt.label] = [h.paper.key for h in hits]
        for h in hits:
            papers[h.paper.key] = h.paper
            scores.setdefault(h.paper.key, {})[rt.label] = round(h.score, 4)

    def best(key: str) -> float:
        return max(scores[key].values())

    chosen: list[str] = []
    for keys in ranked.values():
        for key in keys:
            if key not in chosen:
                chosen.append(key)
                break
        if len(chosen) >= k:
            break
    for key in sorted(scores, key=best, reverse=True):
        if len(chosen) >= k:
            break
        if key not in chosen:
            chosen.append(key)
    chosen.sort(key=best, reverse=True)

    evidence = [
        RetrievedEvidence(
            evidence_id=f"E{i}",
            key=key,
            title=papers[key].title,
            abstract=papers[key].abstract,
            authors=papers[key].authors,
            journal=papers[key].journal,
            year=papers[key].year,
            pmid=papers[key].pmid,
            pmcid=papers[key].pmcid,
            doi=papers[key].doi,
            url=papers[key].url,
            best_score=best(key),
            scores=scores[key],
        )
        for i, key in enumerate(chosen, start=1)
    ]
    return RetrievalResult(
        evidence=evidence,
        record=record,
        papers={e.evidence_id: papers[e.key] for e in evidence},
    )
