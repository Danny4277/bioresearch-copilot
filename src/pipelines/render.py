"""Render a ``ResearchReport`` as Markdown. References come from retrieved records only."""

from __future__ import annotations

from src.pipelines.schemas import RELATIONSHIPS, ResearchReport, RetrievedEvidence
from src.retrieval.europe_pmc import Paper
from src.utils.citations import format_citation


def _paper(e: RetrievedEvidence) -> Paper:
    source, _, pid = e.key.partition(":")
    return Paper(
        id=pid,
        source=source,
        title=e.title,
        abstract=e.abstract,
        authors=e.authors,
        journal=e.journal,
        year=e.year,
        pmid=e.pmid,
        pmcid=e.pmcid,
        doi=e.doi,
    )


def _refs(ids: list[str]) -> str:
    return f" [{', '.join(ids)}]" if ids else ""


def _preds(preds: list[str]) -> str:
    return f" _(predictions: {' '.join(preds)})_" if preds else ""


def coverage_warning(retrieval) -> str | None:
    """The incomplete-coverage warning shown with a report, or ``None`` when coverage was
    complete, not searched, or not recorded."""
    if retrieval.literature_coverage != "incomplete":
        return None
    n, total = len(retrieval.incomplete_queries), len(retrieval.europe_pmc_queries)
    return (
        f"Incomplete literature coverage: {n} of {total} planned Europe PMC queries failed, "
        "were cut short or were not run, so relevant papers may be missing from the "
        "evidence. The report is shown, but it is not used as a shared cached answer."
    )


def coverage_warning_lines(retrieval) -> list[str]:
    text = coverage_warning(retrieval)
    return [f"> **Warning.** {text}", ""] if text else []


def render_markdown(r: ResearchReport) -> str:
    c, p, m = r.context, r.provenance, r.model_predictions
    out = [
        "# Research report",
        "",
        f"**Question:** {r.question}",
        "",
        f"**Status:** {r.status} · **Evidence:** {r.evidence_sufficiency} · "
        f"**Created:** {r.created_at}",
        "",
        *coverage_warning_lines(r.retrieval),
        "## Summary",
        "",
        r.summary,
        "",
        "## Experimental context and provenance",
        "",
        "| | |",
        "|---|---|",
        f"| Perturbation | {c.perturbation_type} of {c.perturbation_target} |",
        f"| Cell line / cell | {c.cell_line}, control cell index {c.cell_index} |",
        f"| Prediction | {p.source}; {p.model_id}; {p.decoding}, max_new_tokens "
        f"{p.max_new_tokens} |",
        f"| Accelerator / software | {p.accelerator}; {p.framework} |",
        f"| Prediction files | `{p.run_dir}` at commit `{(p.source_commit or 'unknown')[:12]}`"
        f"{' (modified since commit)' if p.modified_since_commit else ''} |",
        "",
        "## Model predictions (CellGemma output, not evidence)",
        "",
        f"_{m.direction_reference}_",
        "",
        "Positive residual (+): " + " ".join(g.signed for g in m.up),
        "",
        "Negative residual (−): " + " ".join(g.signed for g in m.down),
        "",
        "## Published evidence",
        "",
    ]
    if not r.published_evidence:
        out.append("_No verified published evidence._")
    for rel in RELATIONSHIPS:
        items = [e for e in r.published_evidence if e.relationship == rel]
        if not items:
            continue
        out += [f"### {rel.capitalize()}", ""]
        for e in items:
            ids = sorted({x.evidence_id for x in e.excerpts}, key=lambda s: int(s[1:]))
            out.append(f"- {e.statement}{_refs(ids)}{_preds(e.related_predictions)}")
            for x in e.excerpts:
                out.append(f'  - > "{x.quote}" [{x.evidence_id}]')
        out.append("")
    out += ["", "## Biological interpretations", ""]
    out += [
        f"- {i.statement}{_refs(i.evidence_ids)}{_preds(i.related_predictions)}"
        for i in r.interpretations
    ] or ["_None._"]
    out += ["", "## Research hypotheses", ""]
    for h in r.hypotheses:
        out += [
            f"- **{h.statement}**{_refs(h.evidence_ids)}{_preds(h.related_predictions)}",
            f"  - Rationale: {h.rationale}",
            f"  - Proposed experiment: {h.proposed_experiment}",
        ]
    if not r.hypotheses:
        out.append("_None._")
    out += ["", "## Limitations", ""]
    out += [f"- {t}" for t in r.limitations + r.automatic_limitations]
    v = r.validation
    out += [
        "",
        "## Validation",
        "",
        f"- Excerpts verified: {v.excerpts_verified}/{v.excerpts_checked}; "
        f"items dropped: {v.items_dropped}; issues: {len(v.issues)}",
        "- Evidence relationships: "
        + ", ".join(f"{k} {n}" for k, n in v.relationship_counts.items()),
    ]
    out += [f"  - {i.kind} ({i.location}, {i.action}): {i.detail}" for i in v.issues]
    g = r.generation
    out += ["", "## Generation", ""]
    if g is None:
        out.append("- LLM not called.")
    else:
        out += [
            f"- Provider {g.provider}; requested `{g.requested_model}`; returned "
            f"`{g.returned_model_version or 'not reported'}`; prompt {g.prompt_version}",
            f"- Attempts {g.attempts}; latency {g.latency_s}s; usage "
            + (", ".join(f"{k} {n}" for k, n in g.usage.items()) or "not reported"),
        ]
        if g.error:
            out.append(f"- Error: {g.error}")
    rr = r.retrieval
    out += ["", "## Literature retrieval", ""]
    out.append(f"- Literature coverage: **{rr.literature_coverage or 'not recorded'}**")
    out += [f"- Query: `{q}` ({rr.fetched.get(q, 0)} papers)" for q in rr.europe_pmc_queries]
    out.append(f"- Index: {rr.index_size} papers, {rr.index_model_id or 'model not recorded'}")
    out += [f"- {e}" for e in rr.errors]
    out += ["", "## References (retrieved evidence)", ""]
    out += [
        f"- [{e.evidence_id}] {format_citation(_paper(e))} (score {e.best_score:.3f})"
        for e in r.evidence
    ] or ["_None retrieved._"]
    return "\n".join(out).rstrip() + "\n"
