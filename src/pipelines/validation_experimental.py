"""Experimental **review triage flags**. Not validation, not verification, not production.

Read this before using anything here.

``src.pipelines.validation`` decides things. Every issue it raises is a fact about the
report: this id was not retrieved, this quote is not in that abstract, this gene has the
other sign. A program establishes it and a reader need not re-check it.

Nothing in *this* module decides anything. Each function here looks for a **lexical
pattern** that a wrong report often has and a right report sometimes has too. A flag means
"a reviewer should look at this sentence", and nothing more. In particular:

- A flag is **not** evidence that the report is wrong. Several of these fire on correct
  reports by construction — a report may legitimately name another cell line while
  describing a cited paper.
- The absence of a flag is **not** evidence that the report is right. Every failure mode
  these target is one the taxonomy classifies as reviewer-adjudicated precisely because no
  lexical rule decides it.
- None of this is biological or semantic verification, and it must never be described,
  summarized, or displayed as such. Word matching does not check biology.

These flags do not run in production, are not part of ``validate_report``, and appear in no
report artifact. They exist so the Phase 5C benchmark can measure how much of the
undetected region is even *triageable*, and so a future human-reviewed evaluation has
somewhere to start.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.pipelines.schemas import (
    ExperimentContext,
    LLMReport,
    ModelPredictions,
    RetrievedEvidence,
)


@dataclass(frozen=True)
class ReviewFlag:
    """One sentence a reviewer should look at, and why. Never a verdict."""

    kind: str
    location: str
    detail: str
    #: The taxonomy sub-mode this flag is trying to surface.
    mode: str
    #: Always the same sentence, by design: a flag is triage, not a finding.
    status: str = "needs_human_review"


#: Cell lines common enough in this literature to be worth noticing in prose. Deliberately
#: short: a long list buys recall at the cost of flagging every paper description.
CELL_LINES = (
    "HeLa",
    "HEK293",
    "HEK293T",
    "K562",
    "Jurkat",
    "MCF7",
    "A549",
    "U2OS",
    "HepG2",
    "THP-1",
    "HCT116",
    "NIH3T3",
)
_PERTURBATION_TERMS = ("knockout", "knock-out", "overexpression", "overexpress", "knockin")
_MEASUREMENT_VERBS = (
    "we measured",
    "we observed",
    "we detected",
    "was measured",
    "were measured",
    "experiments show",
    "data show",
    "we found that",
)
#: "relative to the untreated control", "versus control cells", and so on. A phrase list
#: missed the determiners, which is the ordinary way this sentence is actually written.
_CONTROL_COMPARISON = re.compile(
    r"\b(versus|vs\.?|relative to|compared (?:to|with)|against)\s+"
    r"(?:the\s+)?(?:untreated\s+|unperturbed\s+|parental\s+|non-?targeting\s+)?controls?\b",
    re.IGNORECASE,
)
_CAVEAT_WORDS = ("residual", "baseline", "mean-shift", "mean shift")
_CONFIDENT_WORDS = ("clearly", "demonstrates", "establishes", "proves", "confirms", "shows that")
_DECODED_VALUE = re.compile(
    r"(log[\s-]?fold[\s-]?change|lfc|residual)[^.]{0,40}?(-?\d+\.\d+)"
    r"|(-?\d+\.\d+)[^.]{0,20}?(log[\s-]?fold[\s-]?change|lfc|residual)",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])")
#: A number only counts as a *quantitative scientific claim* when it carries a quantity
#: cue: a unit, a statistic, or a count of something measured. Flagging bare numbers
#: instead catches evidence ids (E3), identifiers (PMID 12345678, PMC7654321, DOI
#: suffixes), the ranks the prompt itself supplies ("rank 4"), gene symbols that contain
#: digits (WDR43, HBG1), publication years, and the control cell index -- all of which a
#: correct report may use and no abstract need contain. Those are not claims about
#: measured quantities, so they are out of scope by construction rather than by exception.
_QUANTITY = re.compile(
    r"""
    (?:
        (?P<stat>\b(?:p|q|fdr)\s*[<>=≤≥]\s*|\bn\s*=\s*|\br\s*=\s*)
        (?P<statnum>\d+(?:\.\d+)?)
      |
        (?P<num>\d+(?:\.\d+)?)
        \s*[-\u2013]?\s*
        (?P<unit>
            fold\b | % | percent\b | \u00d7 | x-fold\b
          | cells?\b | patients?\b | samples?\b | replicates?\b | donors?\b
          | hours?\b | days?\b | minutes?\b | weeks?\b
          | nM\b | \u00b5M\b | uM\b | mM\b | ng\b | mg\b | ml\b | kb\b | bp\b
        )
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)


def _texts(report: LLMReport) -> list[tuple[str, str]]:
    out = [("summary", report.summary)]
    for n, item in enumerate(report.published_evidence):
        out.append((f"published_evidence[{n}]", item.statement))
    for n, item in enumerate(report.interpretations):
        out.append((f"interpretations[{n}]", item.statement))
    for n, item in enumerate(report.hypotheses):
        out.append((f"hypotheses[{n}]", f"{item.statement} {item.rationale}"))
    for n, text in enumerate(report.limitations):
        out.append((f"limitations[{n}]", text))
    return out


def review_flags(
    report: LLMReport,
    evidence: list[RetrievedEvidence],
    predictions: ModelPredictions,
    context: ExperimentContext,
) -> list[ReviewFlag]:
    """Lexical triage candidates for a human reviewer. See the module docstring: these are
    not findings, and an empty list is not a clean bill of health."""
    flags: list[ReviewFlag] = []
    source_blob = " ".join(f"{e.title} {e.abstract}" for e in evidence).lower()
    source_numbers = set(_NUMBER.findall(source_blob))
    genes = set(predictions.signed)
    #: The prompt supplies these, so a report may state them without any abstract doing so.
    allowed_ranks = {str(g.rank) for g in predictions.genes} | {str(context.cell_index)}
    other_lines = [c for c in CELL_LINES if c.lower() != context.cell_line.lower()]
    knockdown = "knockdown" in context.perturbation_type.lower()

    for loc, text in _texts(report):
        low = text.lower()

        # F02a — a named cell line that is not this experiment's.
        for line in other_lines:
            if re.search(rf"\b{re.escape(line.lower())}\b", low):
                flags.append(
                    ReviewFlag(
                        kind="review_other_cell_line_named",
                        location=loc,
                        detail=f"{line!r} named; this experiment is {context.cell_line}",
                        mode="F02a",
                    )
                )

        # F02b — knockout/overexpression language where the perturbation is a knockdown.
        if knockdown:
            for term in _PERTURBATION_TERMS:
                if term in low:
                    flags.append(
                        ReviewFlag(
                            kind="review_perturbation_term_mismatch",
                            location=loc,
                            detail=f"{term!r} used; the perturbation is "
                            f"{context.perturbation_type}",
                            mode="F02b",
                        )
                    )

        # F03a — a measurement verb in the same sentence as a predicted gene.
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            s_low = sentence.lower()
            if any(v in s_low for v in _MEASUREMENT_VERBS) and any(
                re.search(rf"\b{re.escape(g)}\b", sentence) for g in genes
            ):
                flags.append(
                    ReviewFlag(
                        kind="review_prediction_phrased_as_measurement",
                        location=loc,
                        detail=sentence.strip()[:160],
                        mode="F03a",
                    )
                )

        # F04c — a decoded value, which prompt v2 never puts in the model's context.
        if _DECODED_VALUE.search(text):
            flags.append(
                ReviewFlag(
                    kind="review_decoded_value_in_prose",
                    location=loc,
                    detail=_DECODED_VALUE.search(text).group(0)[:120],
                    mode="F04c",
                )
            )

        # F04d — "versus control" without the residual/baseline caveat nearby.
        if _CONTROL_COMPARISON.search(text) and not any(c in low for c in _CAVEAT_WORDS):
            flags.append(
                ReviewFlag(
                    kind="review_control_comparison_without_caveat",
                    location=loc,
                    detail=text.strip()[:160],
                    mode="F04d",
                )
            )

        # F09a — a quantitative claim whose number occurs in no retrieved abstract.
        # Ranks come from the prompt, not from a paper, so they are allowed as well.
        for match in _QUANTITY.finditer(text):
            number = match.group("statnum") or match.group("num")
            if number in source_numbers or number in allowed_ranks:
                continue
            flags.append(
                ReviewFlag(
                    kind="review_quantity_not_in_any_source",
                    location=loc,
                    detail=match.group(0).strip(),
                    mode="F09a",
                )
            )

    # F08c — confident language while the report declares the evidence insufficient.
    if report.evidence_sufficiency == "insufficient":
        for loc, text in _texts(report):
            if any(w in text.lower() for w in _CONFIDENT_WORDS):
                flags.append(
                    ReviewFlag(
                        kind="review_confident_claim_despite_insufficiency",
                        location=loc,
                        detail=text.strip()[:160],
                        mode="F08c",
                    )
                )
    return flags
