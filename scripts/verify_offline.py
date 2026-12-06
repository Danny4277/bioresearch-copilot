"""Verify a clean clone with no API key, no network, no index and no model download.

    python scripts/verify_offline.py

Checks, in order:

1. the committed CellGemma prediction loads and matches its recorded checksums;
2. the historical example report loads, validates and renders to Markdown;
3. the full pipeline runs end to end on the mock LLM and an in-memory hashing index,
   producing a validated report with prompt ``research-report-v2``;
4. the Streamlit app renders in example mode (only if the ``app`` extra is installed).

Everything it needs is in the repository. It never reaches the network: it uses the
offline hashing embedder, the mock LLM provider and ``fetch=False``. Exit code 0 means
the clone is good.
"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.models.embeddings import HashingEmbedder  # noqa: E402
from src.models.llm import MockLLMProvider  # noqa: E402
from src.pipelines.examples import load_example  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.pipelines.render import render_markdown  # noqa: E402
from src.pipelines.research_pipeline import (  # noqa: E402
    PROMPT_VERSION,
    PipelineConfig,
    run_research,
)
from src.pipelines.schemas import (  # noqa: E402
    Excerpt,
    Hypothesis,
    Interpretation,
    LLMReport,
    PublishedEvidence,
)
from src.retrieval.europe_pmc import Paper  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402

QUESTION = "Does MYC knockdown shift K562 cells towards erythroid differentiation?"


def check_prediction() -> tuple[object, object]:
    predictions, provenance = load_prediction()
    assert len(predictions.genes) == 25, f"expected 25 ranked genes, got {len(predictions.genes)}"
    assert provenance.file_sha256, "no file checksums recorded"
    assert not provenance.modified_since_commit, (
        "the committed prediction files differ from the recorded commit: "
        f"{provenance.source_commit}"
    )
    print(
        f"  prediction: {len(predictions.genes)} ranked tokens, {len(predictions.top_abs_lfc)} "
        f"decoded genes, files at {(provenance.source_commit or '?')[:12]}, unmodified"
    )
    return predictions, provenance


def check_example() -> None:
    example = load_example()
    report = example.report
    assert example.kind == "historical_example"
    assert all(e.abstract == "" for e in report.evidence), "the example still carries abstracts"
    markdown = render_markdown(report)
    assert report.question in markdown and "## Limitations" in markdown
    print(
        f"  example: {len(report.evidence)} publications, {len(report.published_evidence)} "
        f"evidence items, prompt {report.generation.prompt_version}, "
        f"renders to {len(markdown):,} characters of Markdown"
    )


def check_pipeline(predictions, provenance) -> None:
    embedder = HashingEmbedder(256)
    store = VectorStore(embedder.model_id, embedder.dim)
    papers = [
        Paper(
            id=str(i),
            source="MED",
            pmid=str(i),
            title=f"MYC and erythroid differentiation in K562 cells, study {i}",
            abstract=(
                f"Study {i}: CRISPRi knockdown of MYC in K562 cells increased erythroid "
                "markers and reduced ribosome biogenesis transcripts."
            ),
        )
        for i in range(1, 6)
    ]
    store.add_papers(papers, embedder)

    # A response that exercises validation: a real evidence id, a verbatim excerpt and
    # signed genes that must match the prediction files.
    quote = papers[0].abstract.split(": ", 1)[1]
    answer = LLMReport(
        summary="Offline check: MYC knockdown is predicted to raise erythroid markers.",
        evidence_sufficiency="limited",
        published_evidence=[
            PublishedEvidence(
                statement="MYC knockdown raised erythroid markers in K562 cells.",
                relationship="supports",
                related_predictions=["+GYPB"],
                excerpts=[Excerpt(evidence_id="E1", quote=quote)],
            )
        ],
        interpretations=[
            Interpretation(
                statement="The positive residuals are consistent with de-repressed "
                "erythroid programs.",
                related_predictions=["+GYPB", "+HBZ"],
                evidence_ids=["E1"],
            )
        ],
        hypotheses=[
            Hypothesis(
                statement="MYC knockdown is sufficient to raise GYPB in K562 cells.",
                rationale="GYPB carries the strongest positive residual.",
                related_predictions=["+GYPB"],
                evidence_ids=["E1"],
                proposed_experiment="CRISPRi MYC in K562 and measure GYPB by flow cytometry.",
            )
        ],
        limitations=["Offline check with a mock model: the text is not a real analysis."],
    )
    llm = MockLLMProvider(responses=[answer.model_dump_json()])
    report = run_research(
        QUESTION,
        predictions=predictions,
        provenance=provenance,
        context=MYC_K562_CONTEXT,
        store=store,
        embedder=embedder,
        provider=llm,
        config=PipelineConfig(k=5, fetch=False),
    )
    assert report.generation.prompt_version == PROMPT_VERSION, "unexpected prompt version"
    assert report.retrieval.added_to_index == 0, "the offline run tried to add papers"
    assert not report.retrieval.errors, f"retrieval errors: {report.retrieval.errors}"
    assert report.validation.items_dropped == 0, f"validation dropped items: {report.validation}"
    assert report.validation.excerpts_verified == 1, "the verbatim excerpt was not verified"
    assert report.published_evidence and report.published_evidence[0].excerpts
    assert report.automatic_limitations, "the pipeline recorded no limitations"
    render_markdown(report)
    print(
        f"  pipeline: status {report.status}, prompt {report.generation.prompt_version}, "
        f"{len(report.evidence)} papers ranked, {len(report.automatic_limitations)} "
        "automatic limitations, 0 network calls"
    )


def check_app() -> bool:
    try:
        from streamlit.testing.v1 import AppTest
    except ModuleNotFoundError:
        print('  app: skipped (install the "app" extra to check the interface)')
        return False
    at = AppTest.from_file(str(REPO_ROOT / "app" / "streamlit_app.py"), default_timeout=120).run()
    assert not at.exception, f"the app raised: {at.exception}"
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]
    assert at.session_state.generation_count == 0, "example mode called the LLM"
    print("  app: example mode renders four tabs with no LLM call")
    return True


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__.split("\n")[0]).parse_args(argv)
    print(f"Verifying {REPO_ROOT} offline\n")
    try:
        print("- committed CellGemma prediction")
        predictions, provenance = check_prediction()
        print("- historical example report")
        check_example()
        print("- research pipeline (mock LLM, hashing index)")
        check_pipeline(predictions, provenance)
        print("- Streamlit app in example mode")
        check_app()
    except Exception:  # a failed check should print why, not just a traceback line
        traceback.print_exc()
        print("\nFAILED: this clone is not self-contained. See the error above.")
        return 1
    print("\nOK: the clone verifies offline — no API key, index, model download or network.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
