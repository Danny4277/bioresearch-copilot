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


#: Which ranking texts ``build_retrieval_plan`` builds. Acquisition is unaffected.
RANKING_STRATEGIES = ("released_v0_1_4", "question_context")

#: The production default. Unchanged by Phase 5A: see ``build_retrieval_plan`` for why the
#: provisional result does not yet support moving it.
DEFAULT_RANKING_STRATEGY = "released_v0_1_4"


def build_retrieval_plan(
    question: str,
    predictions: ModelPredictions,
    context: ExperimentContext,
    genes_per_group: int = 8,
    ranking_strategy: str = DEFAULT_RANKING_STRATEGY,
) -> RetrievalPlan:
    """Europe PMC queries and ranking texts for one question and prediction.

    ``ranking_strategy`` selects which ranking texts are built. The Europe PMC queries are
    the same either way: this changes ranking, not acquisition.

    ``"released_v0_1_4"`` (the default) builds the question, the biological-context text and
    the per-gene neutral and contrary probes. ``"question_context"`` builds only the question
    and the context text.

    Phase 5A compared them on 22 new questions -- 14 development, 8 reserved -- over a frozen
    424-paper corpus. Removing the gene-group texts raised nDCG@12 from 0.4287 to 0.5063 on
    the development split and from 0.4945 to 0.5608 on the reserved split, with directly
    relevant papers in the top 12 rising on both.

    That is an **end-to-end retrieval-strategy comparison over a shared source corpus, not a
    ranking comparison over identical candidate sets**: ``per_text=8`` means each ranking text
    contributes only its top 8 papers, so changing the ranking texts also changes the
    candidate set, and the two effects are not separated here. The judgments behind the
    numbers are AI-generated keyword and semantic proxies, which do not establish direct
    experimental support. ``"question_context"`` is therefore offered as a selectable
    experimental strategy and the released default is unchanged, pending a fresh evaluation
    over equal candidate pools. See ``benchmarks/phase5a/``.
    """
    if ranking_strategy not in RANKING_STRATEGIES:
        raise ValueError(
            f"unknown ranking_strategy {ranking_strategy!r}; "
            f"expected one of {sorted(RANKING_STRATEGIES)}"
        )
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
    if ranking_strategy != "released_v0_1_4":
        return RetrievalPlan(europe_pmc_queries=queries, ranking_texts=texts)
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


#: ``events(kind, info)``: progress as it happens, for UIs and metrics. Never raises into
#: the pipeline: an exception in the callback is swallowed.
EventFn = Callable[[str, dict], None]


def _emitter(events: EventFn | None) -> Callable[..., None]:
    def emit(kind: str, **info) -> None:
        if events is None:
            return
        try:
            events(kind, info)
        except Exception:  # a UI problem must never break a report
            pass

    return emit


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
    events: EventFn | None = None,
) -> None:
    """Search Europe PMC for each query and add new papers; failures are recorded, not raised.

    ``events(kind, info)``, if given, is told as each step starts: ``search`` (query number
    and total) and ``embedding`` (query number and how many new papers)."""
    emit = _emitter(events)
    total = len(plan.europe_pmc_queries)
    for number, query in enumerate(plan.europe_pmc_queries, start=1):
        emit("search", query_no=number, queries=total)
        try:
            papers = search_fn(query, max_results=max_results_per_query)
        except europe_pmc.SearchIncomplete as e:  # keep the pages that arrived
            papers = e.papers
            record.errors.append(f"Europe PMC query cut short ({query!r}): {e}")
            record.incomplete_queries.append(query)
        except europe_pmc.DeadlineReached as e:
            record.errors.append(f"Europe PMC query not run ({query!r}): {e}")
            record.incomplete_queries.append(query)
            continue
        except (requests.RequestException, ValueError, KeyError) as e:
            record.errors.append(f"Europe PMC query failed ({query!r}): {type(e).__name__}: {e}")
            record.incomplete_queries.append(query)
            continue
        record.fetched[query] = len(papers)
        if papers:
            emit("embedding", query_no=number, queries=total, papers=len(papers))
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
    ranking_strategy: str = DEFAULT_RANKING_STRATEGY,
    events: EventFn | None = None,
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
        ranking_strategy=ranking_strategy,
    )
    if fetch:
        fetch_into_index(
            plan,
            store,
            embedder,
            record,
            search_fn=search_fn,
            max_results_per_query=max_results_per_query,
            events=events,
        )
        record.literature_coverage = "incomplete" if record.incomplete_queries else "complete"
    else:
        record.literature_coverage = "not_searched"
    record.index_size = len(store)
    _emitter(events)("ranking", papers=len(store), texts=len(plan.ranking_texts))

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
