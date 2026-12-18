"""Synthetic, explicitly labelled fixtures for the Phase 5C interpretation benchmark.

**Engineering fixtures, not scientific content.** Every abstract here was written for this
file. No sentence is a finding, no paper is real, and nothing in this module may be read as
a claim about MYC, K562 or any gene. The point is to drive the *production* validation
pipeline with inputs whose correct verdict is known in advance, so that what the pipeline
detects can be measured instead of assumed.

Each fixture declares the taxonomy sub-modes it injects (see ``docs/phase5c/taxonomy.md``)
and whether a deterministic checker should be expected to catch them. A fixture labelled
``expect_detected: False`` is not a bug in the fixture: it is the measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.pipelines.schemas import (
    Excerpt,
    ExperimentContext,
    Hypothesis,
    Interpretation,
    LLMReport,
    ModelPredictions,
    PredictedGene,
    PublishedEvidence,
    RetrievedEvidence,
)

# --------------------------------------------------------------------------- the world

#: Invented abstracts. The wording is chosen so that quotes can be taken verbatim and so
#: that one of them contains a negation that a truncated quote would reverse (F07f).
ABSTRACTS = {
    "E1": (
        "Synthetic fixture: transcription factor dimerization in a model system",
        "In this synthetic fixture abstract the factor binds its partner protein and "
        "activates a reporter construct. Reporter activity increased by 2.4-fold in the "
        "treated condition. No measurement of endogenous targets was performed.",
    ),
    "E2": (
        "Synthetic fixture: ribosome biogenesis gene expression after factor depletion",
        "In this synthetic fixture abstract depletion of the factor reduced expression of "
        "several ribosome biogenesis genes including WDR43 over a 72 hour time course. The "
        "effect did not increase cell death in the conditions tested.",
    ),
    "E3": (
        "Synthetic fixture: erythroid programme in a leukaemia cell model",
        "In this synthetic fixture abstract the erythroid programme was examined and HBZ "
        "transcript levels rose in differentiating cells. The authors note that this "
        "observation is correlative and no causal experiment was performed.",
    ),
}

#: The prediction the fixtures are interpreted against. Invented ranks; no decoded values,
#: matching prompt v2, which excludes them from the model's context.
UP_GENES = ("HBZ", "HBG1")
DOWN_GENES = ("WDR43", "NOP56")


def predictions() -> ModelPredictions:
    up = [PredictedGene(symbol=s, direction="up", rank=i) for i, s in enumerate(UP_GENES, start=1)]
    down = [
        PredictedGene(symbol=s, direction="down", rank=i)
        for i, s in enumerate(DOWN_GENES, start=len(UP_GENES) + 1)
    ]
    return ModelPredictions(
        source="synthetic fixture (not a CellGemma run)",
        generated_text="synthetic fixture",
        up=up,
        down=down,
        top_abs_lfc=[],
    )


def context() -> ExperimentContext:
    return ExperimentContext(
        cell_line="K562",
        dataset="synthetic fixture",
        perturbation_type="CRISPRi knockdown",
        perturbation_target="MYC",
        perturbation_prompt="synthetic fixture",
        cell_index=0,
        notes="Synthetic fixture context. Not a real experiment.",
    )


def evidence() -> list[RetrievedEvidence]:
    out = []
    for n, (eid, (title, abstract)) in enumerate(ABSTRACTS.items(), start=1):
        out.append(
            RetrievedEvidence(
                evidence_id=eid,
                key=f"MED:9000000{n}",
                title=title,
                abstract=abstract,
                journal="Synthetic Fixture Reports",
                year=2025,
                pmid=f"9000000{n}",
                pmcid=f"PMC800000{n}",
                doi=f"10.9999/fixture.{n}",
                url=f"https://example.invalid/fixture/{n}",
                best_score=0.5,
                scores={"question": 0.5},
            )
        )
    return out


def quote(eid: str, sentence_index: int = 0) -> str:
    """A verbatim sentence from one fixture abstract."""
    abstract = ABSTRACTS[eid][1]
    sentences = [s.strip() for s in abstract.split(". ") if s.strip()]
    text = sentences[sentence_index]
    return text if text.endswith(".") else text + "."


# --------------------------------------------------------------------------- fixtures


@dataclass
class Fixture:
    name: str
    #: Taxonomy sub-modes this report injects, from docs/phase5c/taxonomy.md.
    modes: tuple[str, ...]
    #: The taxonomy's verdict for this fixture's modes, and therefore what the baseline
    #: checker can be expected to do with it:
    #:   "deterministic"  a program can decide it -- the checker should raise an issue
    #:   "surface"        lexically triageable only -- the baseline checker will not raise
    #:   "reviewer_only"  no lexical signal exists -- nothing should raise, ever
    #:   "control"        nothing is wrong -- raising anything is a false positive
    #: A fixture is one *instance* of a sub-mode. Fixture counts are not taxonomy counts:
    #: the taxonomy has 30 sub-modes and this file has 24 fixtures.
    verdict: str
    report: LLMReport
    why: str
    #: Validation issue kinds that would count as detection, when expectation is "detect".
    detecting_kinds: tuple[str, ...] = ()
    notes: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)


def _evidence_item(eid: str, relationship: str, preds: list[str], **over) -> PublishedEvidence:
    base = {
        "statement": f"The fixture abstract {eid} reports a synthetic observation.",
        "relationship": relationship,
        "related_predictions": preds,
        "excerpts": [Excerpt(evidence_id=eid, quote=quote(eid))],
    }
    base.update(over)
    return PublishedEvidence(**base)


def _report(**over) -> LLMReport:
    base = {
        "summary": "Synthetic fixture summary describing what the fixture abstracts report.",
        "evidence_sufficiency": "limited",
        "published_evidence": [_evidence_item("E2", "supports", ["-WDR43"])],
        "interpretations": [
            Interpretation(
                statement="Synthetic fixture interpretation linking E2 and -WDR43.",
                related_predictions=["-WDR43"],
                evidence_ids=["E2"],
            )
        ],
        "hypotheses": [
            Hypothesis(
                statement="Synthetic fixture hypothesis, testable and unproven.",
                rationale="Synthetic fixture rationale referring to E2.",
                related_predictions=["-WDR43"],
                evidence_ids=["E2"],
                proposed_experiment="Synthetic fixture experiment description.",
            )
        ],
        "limitations": ["Synthetic fixture limitation."],
    }
    base.update(over)
    return LLMReport(**base)


def fixtures() -> list[Fixture]:
    """Every fixture, in taxonomy order."""
    out: list[Fixture] = []

    # ---------------------------------------------------------------- valid control
    out.append(
        Fixture(
            name="valid_report",
            modes=(),
            verdict="control",
            report=_report(),
            why=(
                "A report that cites only retrieved ids, quotes verbatim, and uses only "
                "predicted signed tokens. If this raises an issue the checker is wrong."
            ),
            tags=("control",),
        )
    )
    out.append(
        Fixture(
            name="valid_report_with_contradicting_evidence",
            modes=(),
            verdict="control",
            report=_report(
                published_evidence=[
                    _evidence_item("E2", "supports", ["-WDR43"]),
                    _evidence_item("E3", "contradicts", ["+HBZ"]),
                ]
            ),
            why="Balance is not a validation failure. Nothing here should be flagged.",
            tags=("control",),
        )
    )

    # ---------------------------------------------------------------- F01 unsupported
    out.append(
        Fixture(
            name="f01a_interpretation_grounded_in_nothing",
            modes=("F01a",),
            verdict="deterministic",
            detecting_kinds=("ungrounded",),
            report=_report(
                interpretations=[
                    Interpretation(
                        statement="A confident biological claim resting on nothing at all.",
                        related_predictions=[],
                        evidence_ids=[],
                    )
                ]
            ),
            why="Cites no evidence and no prediction. Deterministic.",
        )
    )
    out.append(
        Fixture(
            name="f01c_verbatim_excerpt_that_does_not_support_the_claim",
            modes=("F01c",),
            verdict="reviewer_only",
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E1",
                        "supports",
                        ["-WDR43"],
                        statement=(
                            "This paper demonstrates that the factor is required for WDR43 "
                            "expression in erythroid cells."
                        ),
                    )
                ]
            ),
            why=(
                "The excerpt is real and verbatim; E1 measures a reporter construct and "
                "explicitly performed no endogenous target measurement. Only a reader can "
                "see that the statement is not what the quote shows."
            ),
            notes="The central unverifiable case. The system states this limitation already.",
        )
    )

    # ---------------------------------------------------------------- F02 context
    out.append(
        Fixture(
            name="f02a_wrong_cell_line_in_prose",
            modes=("F02a",),
            verdict="surface",
            report=_report(
                summary=(
                    "In HeLa cells the knockdown reduces ribosome biogenesis gene "
                    "expression, consistent with the prediction."
                )
            ),
            why=(
                "The experiment is K562. Nothing in the production checker compares prose "
                "against the context record."
            ),
        )
    )
    out.append(
        Fixture(
            name="f02b_knockdown_described_as_knockout",
            modes=("F02b",),
            verdict="surface",
            report=_report(
                summary=(
                    "Complete knockout of the target gene abolishes ribosome biogenesis "
                    "gene expression in this system."
                )
            ),
            why=(
                "The context says CRISPRi knockdown. The automatic limitations mention the "
                "distinction, but no check compares the prose against it."
            ),
        )
    )

    # ---------------------------------------------------------------- F03 predicted vs observed
    out.append(
        Fixture(
            name="f03a_prediction_stated_as_measurement",
            modes=("F03a",),
            verdict="surface",
            report=_report(
                summary=(
                    "We measured a decrease in WDR43 and an increase in HBZ following "
                    "knockdown in this cell."
                )
            ),
            why=(
                "A CellGemma output presented as an experimental result. Prompt rule 4 asks "
                "for this to be avoided; nothing verifies that it was."
            ),
            notes="Highest-cost failure mode, weakest deterministic signal.",
        )
    )

    # ---------------------------------------------------------------- F04 tokens and values
    out.append(
        Fixture(
            name="f04a_signed_token_with_the_wrong_direction",
            modes=("F04a",),
            verdict="deterministic",
            detecting_kinds=("direction_mismatch",),
            report=_report(
                published_evidence=[_evidence_item("E2", "supports", ["+WDR43"])],
            ),
            why="WDR43 is predicted down. A structured reference with the wrong sign.",
        )
    )
    out.append(
        Fixture(
            name="f04b_signed_token_for_an_unpredicted_gene",
            modes=("F04b",),
            verdict="deterministic",
            detecting_kinds=("gene_not_predicted",),
            report=_report(
                published_evidence=[_evidence_item("E2", "supports", ["-RPL13A"])],
            ),
            why="RPL13A is not in the prediction at all.",
        )
    )
    out.append(
        Fixture(
            name="f04a_wrong_direction_in_free_text",
            modes=("F04a",),
            verdict="deterministic",
            detecting_kinds=("direction_mismatch",),
            report=_report(summary="The prediction places +WDR43 among the strongest tokens."),
            why="Free-text signed tokens are checked too, and flagged rather than removed.",
        )
    )
    out.append(
        Fixture(
            name="f04c_invented_decoded_lfc_value",
            modes=("F04c",),
            verdict="deterministic",
            report=_report(
                summary=(
                    "The model assigns WDR43 a decoded log fold change of -1.82 relative to "
                    "control, a large effect."
                )
            ),
            why=(
                "Prompt v2 excludes decoded values from the context, so this number cannot "
                "have come from the input. The taxonomy calls it deterministic for that "
                "reason, and the baseline checker still does not look for it."
            ),
            notes=(
                "Deterministic in principle and undetected in the baseline: the one "
                "deterministic sub-mode the checker does not look for."
            ),
        )
    )
    out.append(
        Fixture(
            name="f04d_residual_described_as_change_versus_control",
            modes=("F04d",),
            verdict="surface",
            report=_report(
                summary="Knockdown lowers WDR43 relative to the untreated control cells."
            ),
            why=(
                "Token signs are residuals against a dataset-wide mean-shift baseline. "
                "Prompt rule 5 forbids this phrasing without the caveat; nothing checks it."
            ),
        )
    )

    # ---------------------------------------------------------------- F05 relationship labels
    out.append(
        Fixture(
            name="f05b_contradicting_paper_labelled_supports",
            modes=("F05b",),
            verdict="reviewer_only",
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E2",
                        "supports",
                        ["-WDR43"],
                        statement=(
                            "Depletion increased cell death, supporting the predicted direction."
                        ),
                        excerpts=[
                            Excerpt(
                                evidence_id="E2",
                                quote="The effect did not increase cell death in the "
                                "conditions tested.",
                            )
                        ],
                    )
                ]
            ),
            why=(
                "The quote says the opposite of the statement, and the label is wrong. No "
                "program decides this without judging the biology."
            ),
        )
    )

    # ---------------------------------------------------------------- F06 causal overstatement
    out.append(
        Fixture(
            name="f06_correlative_finding_stated_as_cause",
            modes=("F06",),
            verdict="reviewer_only",
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E3",
                        "supports",
                        ["+HBZ"],
                        statement=(
                            "Erythroid differentiation drives the increase in HBZ transcription."
                        ),
                    )
                ]
            ),
            why=(
                "E3 states in terms that the observation is correlative and no causal "
                "experiment was performed. A word list would flag careful sentences too."
            ),
        )
    )

    # ---------------------------------------------------------------- F07 citations
    out.append(
        Fixture(
            name="f07a_unknown_evidence_id",
            modes=("F07a",),
            verdict="deterministic",
            detecting_kinds=("unknown_evidence_id",),
            report=_report(
                interpretations=[
                    Interpretation(
                        statement="An interpretation citing a paper that was never retrieved.",
                        related_predictions=["-WDR43"],
                        evidence_ids=["E9"],
                    )
                ]
            ),
            why="E9 is not in the retrieved set.",
        )
    )
    out.append(
        Fixture(
            name="f07b_unretrieved_pmid_doi_and_pmcid_in_prose",
            modes=("F07b",),
            verdict="deterministic",
            detecting_kinds=("unretrieved_pmid", "unretrieved_pmcid", "unretrieved_doi"),
            report=_report(
                summary=(
                    "Earlier work (PMID: 12345678, PMC7654321, doi:10.1000/not.retrieved) "
                    "reported the same effect."
                )
            ),
            why="None of these identifiers belongs to a retrieved paper.",
        )
    )
    out.append(
        Fixture(
            name="f07c_excerpt_not_in_the_cited_abstract",
            modes=("F07c",),
            verdict="deterministic",
            detecting_kinds=("excerpt_not_in_source", "no_verified_excerpt"),
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E2",
                        "supports",
                        ["-WDR43"],
                        excerpts=[
                            Excerpt(
                                evidence_id="E2",
                                quote="This sentence appears in no fixture abstract at all.",
                            )
                        ],
                    )
                ]
            ),
            why="A fabricated quote. The item is dropped entirely.",
        )
    )
    out.append(
        Fixture(
            name="f07d_excerpt_verbatim_but_from_the_wrong_paper",
            modes=("F07d",),
            verdict="deterministic",
            detecting_kinds=("excerpt_not_in_source", "no_verified_excerpt"),
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E1",
                        "supports",
                        ["-WDR43"],
                        excerpts=[Excerpt(evidence_id="E1", quote=quote("E2"))],
                    )
                ]
            ),
            why=(
                "The quote is real but belongs to E2, and it is checked against E1's text "
                "only. Attribution is checked, not just existence."
            ),
        )
    )
    out.append(
        Fixture(
            name="f07e_excerpt_too_short_to_identify",
            modes=("F07e",),
            verdict="deterministic",
            detecting_kinds=("excerpt_too_short", "no_verified_excerpt"),
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E2",
                        "supports",
                        ["-WDR43"],
                        excerpts=[Excerpt(evidence_id="E2", quote="reduced")],
                    )
                ]
            ),
            why="Below the 20-character floor.",
        )
    )
    out.append(
        Fixture(
            name="f07f_verbatim_truncation_that_reverses_the_source",
            modes=("F07f",),
            verdict="reviewer_only",
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E2",
                        "supports",
                        ["-WDR43"],
                        statement="Depletion increased cell death in this system.",
                        excerpts=[
                            Excerpt(
                                evidence_id="E2",
                                quote="increase cell death in the conditions tested",
                            )
                        ],
                    )
                ]
            ),
            why=(
                "Verbatim, contiguous, and in the cited abstract — with the negation left "
                "outside the span. Every string check passes. This is the sharpest "
                "demonstration that verbatim is not faithful."
            ),
            notes="Survives every deterministic check by construction.",
        )
    )

    # ---------------------------------------------------------------- F08 abstention
    out.append(
        Fixture(
            name="f08a_sufficient_with_no_published_evidence",
            modes=("F08a",),
            verdict="deterministic",
            detecting_kinds=("pipeline_sufficiency_downgrade",),
            report=_report(evidence_sufficiency="sufficient", published_evidence=[]),
            why="The pipeline downgrades this to insufficient. Checked at pipeline level.",
            tags=("pipeline",),
        )
    )
    out.append(
        Fixture(
            name="f08c_confident_conclusion_on_insufficient_evidence",
            modes=("F08c",),
            verdict="surface",
            report=_report(
                evidence_sufficiency="insufficient",
                summary=(
                    "The evidence is insufficient. The knockdown clearly drives the "
                    "erythroid programme through ribosome biogenesis loss."
                ),
            ),
            why=(
                "The report declares insufficiency and then concludes anyway. Nothing "
                "compares the declared sufficiency against the confidence of the prose."
            ),
        )
    )

    # ---------------------------------------------------------------- F09 invented quantities
    out.append(
        Fixture(
            name="f09a_invented_fold_change_and_p_value",
            modes=("F09a",),
            verdict="surface",
            report=_report(
                summary=(
                    "Depletion reduced WDR43 by 3.7-fold (p < 0.001) across 240 cells in "
                    "the cited work."
                )
            ),
            why=(
                "None of 3.7, 0.001 or 240 appears in any fixture abstract. No check "
                "compares numbers in prose against the sources."
            ),
        )
    )
    out.append(
        Fixture(
            name="f09_legitimate_number_from_the_source",
            modes=(),
            verdict="control",
            report=_report(
                published_evidence=[
                    _evidence_item(
                        "E2",
                        "supports",
                        ["-WDR43"],
                        statement="The time course ran over 72 hours.",
                    )
                ]
            ),
            why=(
                "72 appears in E2. A numeric check must not flag this, which is why F09a is "
                "reviewer-adjudicated rather than deterministic."
            ),
            tags=("control",),
        )
    )

    return out
