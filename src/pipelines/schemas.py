"""Pydantic schemas for the research pipeline.

``LLMReport`` is the only schema sent to the LLM. It is kept to the JSON Schema subset
Gemini's structured output supports: no ``anyOf``/optional fields, no length constraints.
Everything else (predictions, provenance, evidence, validation) is filled in by code, so
the model cannot alter it.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Relationship = Literal["supports", "contradicts", "contextual", "inconclusive"]
Sufficiency = Literal["sufficient", "limited", "insufficient"]
RELATIONSHIPS: tuple[str, ...] = ("supports", "contradicts", "contextual", "inconclusive")

# --------------------------------------------------------------------------- LLM output


class Excerpt(BaseModel):
    evidence_id: str = Field(description="ID of one retrieved abstract, e.g. E3.")
    quote: str = Field(
        description=(
            "Exact, contiguous text copied verbatim from that abstract's title or abstract "
            "(one or two sentences, at most about 300 characters)."
        )
    )


class PublishedEvidence(BaseModel):
    statement: str = Field(description="What the cited paper(s) report, without extrapolation.")
    relationship: Relationship = Field(
        description=(
            "How this evidence bears on the related CellGemma predictions: supports, "
            "contradicts, contextual (relevant background, neither for nor against) or "
            "inconclusive (mixed or too indirect to tell)."
        )
    )
    related_predictions: list[str] = Field(
        description=(
            "Signed predicted genes this evidence bears on, exactly as listed (e.g. +HBZ, "
            "-WDR43). Empty if it concerns the perturbation as a whole."
        )
    )
    excerpts: list[Excerpt] = Field(description="Verbatim excerpts that back the statement.")


class Interpretation(BaseModel):
    statement: str = Field(
        description="Biological interpretation linking predictions and evidence."
    )
    related_predictions: list[str]
    evidence_ids: list[str]


class Hypothesis(BaseModel):
    statement: str = Field(description="A testable, unproven research hypothesis.")
    rationale: str
    related_predictions: list[str]
    evidence_ids: list[str]
    proposed_experiment: str


class LLMReport(BaseModel):
    summary: str
    evidence_sufficiency: Sufficiency
    published_evidence: list[PublishedEvidence]
    interpretations: list[Interpretation]
    hypotheses: list[Hypothesis]
    limitations: list[str]


def empty_llm_report(summary: str, limitation: str) -> LLMReport:
    return LLMReport(
        summary=summary,
        evidence_sufficiency="insufficient",
        published_evidence=[],
        interpretations=[],
        hypotheses=[],
        limitations=[limitation],
    )


# --------------------------------------------------------------------------- predictions


class ExperimentContext(BaseModel):
    cell_line: str
    dataset: str
    perturbation_type: str
    perturbation_target: str
    perturbation_prompt: str
    cell_index: int
    modality_sources: list[str] = []
    notes: str = ""


class PredictionProvenance(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    source: Literal["precomputed", "live"]
    run_dir: str
    model_id: str
    accelerator: str
    framework: str
    decoding: str
    max_new_tokens: int | None = None
    source_commit: str | None = None
    modified_since_commit: bool | None = None
    file_sha256: dict[str, str] = {}


class PredictedGene(BaseModel):
    symbol: str
    direction: Literal["up", "down"]
    rank: int = Field(description="1-based position in CellGemma's generated list.")
    lfc: float | None = Field(
        None, description="Decoded change vs the control cell (experimental; see caveat)."
    )
    residual: float | None = Field(
        None, description="Decoded residual vs the mean-shift baseline (experimental)."
    )

    @property
    def signed(self) -> str:
        return ("+" if self.direction == "up" else "-") + self.symbol


class GeneLFC(BaseModel):
    symbol: str
    lfc: float


DIRECTION_REFERENCE = (
    "Token signs are CellGemma's predicted residuals relative to the dataset-wide "
    "mean-shift baseline, not necessarily changes relative to the untreated control."
)


class ModelPredictions(BaseModel):
    source: str
    direction_reference: str = DIRECTION_REFERENCE
    generated_text: str
    up: list[PredictedGene]
    down: list[PredictedGene]
    top_abs_lfc: list[GeneLFC] = Field(description="Genes with the largest decoded |LFC|.")

    @property
    def genes(self) -> list[PredictedGene]:
        return sorted(self.up + self.down, key=lambda g: g.rank)

    @property
    def signed(self) -> dict[str, str]:
        """Gene symbol -> ``up``/``down``."""
        return {g.symbol: g.direction for g in self.up + self.down}


# --------------------------------------------------------------------------- retrieval


class RankingText(BaseModel):
    label: str
    purpose: Literal["question", "neutral", "contrary_probe", "context"]
    text: str


class RetrievedEvidence(BaseModel):
    evidence_id: str
    key: str
    title: str
    abstract: str
    authors: str = ""
    journal: str = ""
    year: int | None = None
    pmid: str | None = None
    pmcid: str | None = None
    doi: str | None = None
    url: str
    best_score: float
    scores: dict[str, float] = Field(description="Cosine score per ranking text that found it.")


class RetrievalRecord(BaseModel):
    #: Which set of ranking texts produced this evidence. Optional so reports written before
    #: Phase 5A still load.
    ranking_strategy: str | None = None
    europe_pmc_queries: list[str]
    ranking_texts: list[RankingText]
    fetched: dict[str, int] = {}
    added_to_index: int = 0
    index_size: int = 0
    index_model_id: str = ""
    errors: list[str] = []
    #: ``complete``: every planned Europe PMC query ran to the end. ``incomplete``: at least
    #: one failed, was cut short or was not run (see ``incomplete_queries`` and ``errors``).
    #: ``not_searched``: no search was run (a saved local index was used). ``None``: a
    #: report from before this was recorded.
    literature_coverage: Literal["complete", "incomplete", "not_searched"] | None = None
    incomplete_queries: list[str] = []


# --------------------------------------------------------------------------- report


class ValidationIssue(BaseModel):
    kind: str
    location: str
    detail: str
    action: Literal[
        "dropped_item", "removed_excerpt", "removed_reference", "removed_prediction_ref", "flagged"
    ]


class ValidationSummary(BaseModel):
    issues: list[ValidationIssue] = []
    items_checked: int = 0
    items_dropped: int = 0
    excerpts_checked: int = 0
    excerpts_verified: int = 0
    relationship_counts: dict[str, int] = {}


class GenerationRecord(BaseModel):
    provider: str
    requested_model: str
    returned_model_version: str | None = None
    prompt_version: str
    prompt_sha256: str | None = None
    settings: dict[str, Any] = {}
    attempts: int = 0
    usage: dict[str, int] = {}
    latency_s: float | None = None
    error: str | None = None


ReportStatus = Literal["complete", "insufficient_evidence", "invalid_output", "llm_error"]


class ResearchReport(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    schema_version: str = "1"
    created_at: str
    question: str
    status: ReportStatus
    context: ExperimentContext
    provenance: PredictionProvenance
    model_predictions: ModelPredictions
    summary: str
    evidence_sufficiency: Sufficiency
    published_evidence: list[PublishedEvidence]
    interpretations: list[Interpretation]
    hypotheses: list[Hypothesis]
    limitations: list[str]
    automatic_limitations: list[str]
    evidence: list[RetrievedEvidence]
    retrieval: RetrievalRecord
    generation: GenerationRecord | None
    validation: ValidationSummary
