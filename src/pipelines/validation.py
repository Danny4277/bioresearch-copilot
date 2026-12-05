"""Check an LLM report against the retrieved evidence and the model predictions.

What is checked, and what happens on failure:
- Citations: every evidence ID must be one retrieved for this report. Unknown IDs are
  removed; PMIDs, PMCIDs, DOIs or ``[E..]`` markers in free text that do not belong to
  the retrieved set are replaced with ``[citation removed]``.
- Excerpts: each quote must occur in its cited title/abstract (whitespace, case, quote
  and dash variants normalized). Missing or too-short quotes are removed; a published
  evidence item left with no verified excerpt is dropped. A verified excerpt shows the
  paper says it, not that it supports the claim: no second model judges that.
- Predictions: signed genes (``+GENE``/``-GENE``) must match CellGemma's genes and
  directions. Mismatches are removed from structured fields and flagged in prose.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections import Counter

from src.pipelines.schemas import (
    RELATIONSHIPS,
    Hypothesis,
    Interpretation,
    LLMReport,
    ModelPredictions,
    PublishedEvidence,
    RetrievedEvidence,
    ValidationIssue,
    ValidationSummary,
)

MIN_EXCERPT_CHARS = 20
REMOVED = "[citation removed]"

_TRANSLATE = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "−": "-",
        "<": " ",
        ">": " ",
        "‹": " ",
        "›": " ",
    }
)

_E_MARKER = re.compile(r"\[\s*(E\d+(?:\s*[,;]\s*E\d+)*)\s*\]")
_PMID = re.compile(r"\bPMID\s*:?\s*(\d{4,9})\b", re.IGNORECASE)
_PMCID = re.compile(r"\b(PMC\d{4,9})\b")
_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\]\)\"',;]+)")
_ANY_REF = re.compile(rf"{_PMID.pattern}|{_PMCID.pattern}|{_DOI.pattern}", re.IGNORECASE)
_SIGNED_GENE = re.compile(r"(?<![\w/+-])([+-])([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*)\b")


def normalize(text: str) -> str:
    """Lowercased, NFKC, unified quotes/dashes, no angle brackets, single spaces."""
    text = unicodedata.normalize("NFKC", html.unescape(text or "")).translate(_TRANSLATE)
    return " ".join(text.lower().split()).strip(" .")


def source_text(ev: RetrievedEvidence) -> str:
    return normalize(f"{ev.title} {ev.abstract}")


class _Validator:
    def __init__(self, evidence: list[RetrievedEvidence], predictions: ModelPredictions):
        self.by_id = {e.evidence_id: e for e in evidence}
        self.sources = {e.evidence_id: source_text(e) for e in evidence}
        self.pmids = {e.pmid for e in evidence if e.pmid}
        self.pmcids = {e.pmcid.upper() for e in evidence if e.pmcid}
        self.dois = {e.doi.lower().rstrip(".") for e in evidence if e.doi}
        self.directions = predictions.signed
        self.summary = ValidationSummary()

    def issue(self, kind: str, location: str, detail: str, action: str) -> None:
        self.summary.issues.append(
            ValidationIssue(kind=kind, location=location, detail=detail, action=action)
        )

    # -- free text -------------------------------------------------------------------
    def clean_text(self, text: str, location: str) -> str:
        def e_marker(m: re.Match) -> str:
            ids = [i.strip() for i in re.split(r"[,;]", m.group(1))]
            unknown = [i for i in ids if i not in self.by_id]
            if not unknown:
                return m.group(0)
            self.issue("unknown_evidence_id", location, ", ".join(unknown), "removed_reference")
            known = [i for i in ids if i in self.by_id]
            return f"[{', '.join(known)}]" if known else REMOVED

        def check(pattern: re.Pattern, known: set[str], kind: str, key=lambda s: s) -> None:
            nonlocal text

            def repl(m: re.Match) -> str:
                if key(m.group(1)) in known:
                    return m.group(0)
                self.issue(kind, location, m.group(0), "removed_reference")
                return REMOVED

            text = pattern.sub(repl, text)

        text = _E_MARKER.sub(e_marker, text)
        check(_PMID, self.pmids, "unretrieved_pmid")
        check(_PMCID, self.pmcids, "unretrieved_pmcid", key=str.upper)
        check(_DOI, self.dois, "unretrieved_doi", key=lambda s: s.lower().rstrip("."))
        for sign, gene in _SIGNED_GENE.findall(text):
            direction = "up" if sign == "+" else "down"
            if gene not in self.directions:
                if len(gene) >= 2:
                    self.issue("gene_not_predicted", location, f"{sign}{gene}", "flagged")
            elif self.directions[gene] != direction:
                self.issue("direction_mismatch", location, f"{sign}{gene}", "flagged")
        return text

    # -- structured fields -----------------------------------------------------------
    def clean_predictions(self, refs: list[str], location: str) -> list[str]:
        kept = []
        for ref in refs:
            ref = ref.strip()
            sign, gene = ref[:1], ref[1:].upper()
            if sign not in "+-" or not gene:
                self.issue("bad_prediction_ref", location, ref, "removed_prediction_ref")
            elif gene not in self.directions:
                self.issue("gene_not_predicted", location, ref, "removed_prediction_ref")
            elif self.directions[gene] != ("up" if sign == "+" else "down"):
                self.issue("direction_mismatch", location, ref, "removed_prediction_ref")
            else:
                kept.append(f"{sign}{gene}")
        return kept

    def clean_ids(self, ids: list[str], location: str) -> list[str]:
        kept = []
        for i in ids:
            i = i.strip().strip("[]")
            if i in self.by_id:
                if i not in kept:
                    kept.append(i)
            else:
                self.issue("unknown_evidence_id", location, i, "removed_reference")
        return kept

    def published(self, item: PublishedEvidence, n: int) -> PublishedEvidence | None:
        loc = f"published_evidence[{n}]"
        self.summary.items_checked += 1
        excerpts = []
        for ex in item.excerpts:
            self.summary.excerpts_checked += 1
            quote = normalize(ex.quote)
            if ex.evidence_id not in self.by_id:
                self.issue("unknown_evidence_id", loc, ex.evidence_id, "removed_excerpt")
            elif len(quote) < MIN_EXCERPT_CHARS:
                self.issue("excerpt_too_short", loc, ex.quote, "removed_excerpt")
            elif quote not in self.sources[ex.evidence_id]:
                self.issue(
                    "excerpt_not_in_source",
                    loc,
                    f"{ex.evidence_id}: {ex.quote[:160]}",
                    "removed_excerpt",
                )
            else:
                self.summary.excerpts_verified += 1
                excerpts.append(ex)
        if not excerpts:
            self.summary.items_dropped += 1
            # the dropped statement is logged without any references it carried
            detail = _ANY_REF.sub("[reference]", item.statement)[:160]
            self.issue("no_verified_excerpt", loc, detail, "dropped_item")
            return None
        return item.model_copy(
            update={
                "statement": self.clean_text(item.statement, loc),
                "related_predictions": self.clean_predictions(item.related_predictions, loc),
                "excerpts": excerpts,
            }
        )

    def linked(self, item: Interpretation | Hypothesis, loc: str):
        self.summary.items_checked += 1
        update = {
            "statement": self.clean_text(item.statement, loc),
            "related_predictions": self.clean_predictions(item.related_predictions, loc),
            "evidence_ids": self.clean_ids(item.evidence_ids, loc),
        }
        if isinstance(item, Hypothesis):
            update["rationale"] = self.clean_text(item.rationale, loc)
            update["proposed_experiment"] = self.clean_text(item.proposed_experiment, loc)
        if not update["evidence_ids"] and not update["related_predictions"]:
            self.issue("ungrounded", loc, "cites no evidence and no prediction", "flagged")
        return item.model_copy(update=update)


def validate_report(
    report: LLMReport,
    evidence: list[RetrievedEvidence],
    predictions: ModelPredictions,
) -> tuple[LLMReport, ValidationSummary]:
    """Return a cleaned copy of ``report`` and what was changed or flagged."""
    v = _Validator(evidence, predictions)
    published = [
        p for n, item in enumerate(report.published_evidence) if (p := v.published(item, n))
    ]
    cleaned = report.model_copy(
        update={
            "summary": v.clean_text(report.summary, "summary"),
            "published_evidence": published,
            "interpretations": [
                v.linked(it, f"interpretations[{n}]") for n, it in enumerate(report.interpretations)
            ],
            "hypotheses": [
                v.linked(h, f"hypotheses[{n}]") for n, h in enumerate(report.hypotheses)
            ],
            "limitations": [
                v.clean_text(t, f"limitations[{n}]") for n, t in enumerate(report.limitations)
            ],
        }
    )
    counts = Counter(p.relationship for p in published)
    v.summary.relationship_counts = {r: counts.get(r, 0) for r in RELATIONSHIPS}
    return cleaned, v.summary
