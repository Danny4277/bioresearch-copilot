"""Phase 6B: the selected prediction decides the context, the retrieval and the report.

Every test here drives the real `run_research` with a mock provider and a store holding
only the evidence it was given. Nothing reaches a network, a model or a key.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import phase6a_fixtures as fx  # noqa: E402

from app import limits, resources  # noqa: E402
from src.models.embeddings import HashingEmbedder  # noqa: E402
from src.models.llm import MockLLMProvider  # noqa: E402
from src.pipelines import prediction_selection as ps  # noqa: E402
from src.pipelines import research_pipeline as rp  # noqa: E402
from src.pipelines.evidence import build_retrieval_plan, vocabulary_for  # noqa: E402
from src.pipelines.prediction_artifacts import MANIFEST_NAME, PredictionRegistry  # noqa: E402
from src.pipelines.schemas import LLMReport  # noqa: E402
from src.retrieval.europe_pmc import Paper  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402

QUESTION = "What does this prediction suggest, and what does the literature say?"

PAPERS = [
    Paper(
        id="1",
        source="MED",
        title="Erythroid gene regulation in cultured cells",
        abstract=(
            "We profiled erythroid transcription after perturbation and observed changes in "
            "globin gene expression across the conditions tested in this study."
        ),
        authors="A",
        journal="J",
        year=2024,
        pmid="1",
        doi="10.1/p1",
    ),
    Paper(
        id="2",
        source="MED",
        title="Ribosome biogenesis factors under stress",
        abstract=(
            "Depletion of ribosome biogenesis factors reduced nucleolar size and slowed "
            "proliferation in the cell lines examined here."
        ),
        authors="B",
        journal="J",
        year=2023,
        pmid="2",
        doi="10.1/p2",
    ),
]


def _store():
    embedder = HashingEmbedder(256)
    store = VectorStore(embedder.model_id, embedder.dim)
    store.add_papers(PAPERS, embedder)
    return store, embedder


def _responder(prompt: str, schema) -> str:
    """A minimal valid report that cites whatever evidence id the pipeline assigned."""
    import re

    ids = re.findall(r'id="(E\d+)"', prompt)
    quote = "globin gene expression across the conditions tested"
    if ids and "Ribosome" in prompt.split(f'id="{ids[0]}"')[1][:400]:
        quote = "reduced nucleolar size and slowed proliferation"
    report = LLMReport(
        summary="A short summary of what the abstracts say.",
        evidence_sufficiency="limited",
        published_evidence=[
            {
                "statement": "One abstract reports erythroid expression changes.",
                "relationship": "contextual",
                "related_predictions": [],
                "excerpts": [{"evidence_id": ids[0], "quote": quote}] if ids else [],
            }
        ]
        if ids
        else [],
        interpretations=[
            {
                "statement": "The retrieved abstracts only partly address the question.",
                "related_predictions": [],
                "evidence_ids": ids[:1],
            }
        ],
        hypotheses=[],
        limitations=["Few abstracts were retrieved."],
    )
    return report.model_dump_json()


def _run(selection, *, provider=None, question=QUESTION):
    store, embedder = _store()
    provider = provider or MockLLMProvider(responder=_responder)
    config = rp.PipelineConfig(
        fetch=False, k=len(PAPERS), min_evidence=1, prompt_variant=selection.prompt_variant
    )
    return rp.run_research(
        question,
        predictions=selection.predictions,
        provenance=selection.provenance,
        context=selection.context,
        store=store,
        embedder=embedder,
        provider=provider,
        config=config,
        vocabulary=selection.vocabulary,
        prediction_limitations=(None if selection.origin == "reference" else selection.limitations),
        # The same guard the app and the CLI run under: these fixtures may run here only
        # because the provider, the embedder and the store are all offline.
        synthetic=selection.synthetic,
    )


def _registry(tmp_path, *names, allow_synthetic=True):
    registry = PredictionRegistry(tmp_path)
    ids = []
    for name in names:
        folder = fx.BUILDERS[name](tmp_path)
        ids.append(registry.register(folder, registered_utc="2026-12-18T00:00:00Z").prediction_id)
    return registry, ids


# --------------------------------------------------------- the reference, unchanged


def test_the_reference_prediction_is_the_default_everywhere():
    assert ps.select_prediction().prediction_id == ps.REFERENCE_ID
    assert ps.select_prediction(None).origin == "reference"
    assert ps.select_prediction("").origin == "reference"
    assert ps.reference_selection().prompt_variant == "research-report-v2"


def test_the_reference_retrieval_plan_is_byte_identical():
    """The released queries and ranking texts, pinned as exact strings.

    `vocabulary=None` is the released path. If a future change derives these from a
    vocabulary instead, this test is what fails.
    """
    selection = ps.reference_selection()
    plan = build_retrieval_plan(
        QUESTION, selection.predictions, selection.context, 8, vocabulary=selection.vocabulary
    )
    assert plan.europe_pmc_queries[0] == "MYC AND K562"
    assert plan.europe_pmc_queries[1] == (
        'MYC AND (knockdown OR CRISPRi OR depletion OR "loss of function" OR inhibition)'
    )
    context_text = next(t for t in plan.ranking_texts if t.label == "context")
    assert context_text.text == "Transcriptional effects of MYC knockdown in K562 cells"
    neutral = next(t for t in plan.ranking_texts if t.label == "neutral:up")
    assert " by MYC in K562 cells" in neutral.text
    contrary = next(t for t in plan.ranking_texts if t.label == "contrary:up")
    assert contrary.text.startswith("Loss of MYC decreases expression of ")


def test_the_reference_report_keeps_its_own_limitations_and_prompt():
    report = _run(ps.reference_selection())
    assert report.generation.prompt_version == "research-report-v2"
    assert report.generation.prompt_sha256
    joined = " ".join(report.automatic_limitations)
    assert "one greedy CellGemma run" in joined
    assert "The perturbation is a CRISPRi knockdown; findings from knockout or" in joined
    assert "Decoded expression values are experimental" in joined


def test_the_v2_template_hash_is_unchanged():
    assert rp.prompt_template_sha256() == (
        "7eb77e883156601d9856cc216ad3b8ba69c2f593d6cfb9b1aca79744099d5856"
    )


def test_the_sampled_run_is_still_refused_through_the_selection():
    from src.pipelines.perturbation import GPU_REFERENCE

    sampled = GPU_REFERENCE / "sampled"
    if not sampled.is_dir():
        pytest.skip("no sampled run in this checkout")
    with pytest.raises(ps.PredictionSelectionError, match="not allowed for reports"):
        ps.select_prediction(run_dir=sampled)


# --------------------------------------------------------- artifacts get their own context


def test_a_genetic_artifact_yields_its_own_retrieval_and_report(tmp_path):
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    selection = ps.artifact_selection(registry, pid, allow_synthetic=True)
    plan = build_retrieval_plan(
        QUESTION, selection.predictions, selection.context, 8, vocabulary=selection.vocabulary
    )
    assert plan.europe_pmc_queries[0] == "MYC AND K562"
    assert "CRISPRi" in plan.europe_pmc_queries[1]
    context_text = next(t for t in plan.ranking_texts if t.label == "context")
    assert context_text.text == (
        "Transcriptional effects of CRISPRi knockdown of MYC in K562 cells"
    )
    report = _run(selection)
    assert report.generation.prompt_version == "research-report-v2-context"
    assert report.model_predictions.up[0].symbol == "HBZ"


def test_a_chemical_artifact_is_never_described_as_a_knockdown(tmp_path):
    registry, (pid,) = _registry(tmp_path, "drug_perturbation")
    selection = ps.artifact_selection(registry, pid, allow_synthetic=True)
    plan = build_retrieval_plan(
        QUESTION, selection.predictions, selection.context, 8, vocabulary=selection.vocabulary
    )
    blob = " ".join(plan.europe_pmc_queries + [t.text for t in plan.ranking_texts]).lower()
    for forbidden in ("knockdown", "knockout", "crispri", "depletion", "loss of function"):
        assert forbidden not in blob, forbidden
    assert "treatment" in blob
    assert '"JQ1 (BRD4 inhibitor)" AND HepG2' == plan.europe_pmc_queries[0]

    report = _run(selection)
    prompt = report.generation.prompt_version
    assert prompt == "research-report-v2-context"
    sent = " ".join(report.automatic_limitations).lower()
    assert "knockdown" not in sent
    assert "0.5 uM" in " ".join(report.automatic_limitations) or "0.5 uM" in (report.context.notes)


def test_a_chemical_query_does_not_assert_the_compounds_molecular_target(tmp_path):
    """The compound is named as recorded. Rewriting "JQ1 (BRD4 inhibitor)" into "inhibition
    of BRD4" would assert a mechanism and then retrieve evidence as if it were established."""
    vocab = vocabulary_for(
        kind="chemical",
        perturbation_type="small-molecule inhibition",
        target="JQ1 (BRD4 inhibitor)",
        cell_line="HepG2",
    )
    assert vocab.effect_phrase == "treatment with JQ1 (BRD4 inhibitor)"
    assert "inhibition of BRD4" not in vocab.effect_phrase
    assert vocab.query_target == '"JQ1 (BRD4 inhibitor)"'


def test_missing_metadata_stays_unknown_end_to_end(tmp_path):
    registry, (pid,) = _registry(tmp_path, "signed_tokens_only")
    selection = ps.artifact_selection(registry, pid, allow_synthetic=True)
    described = selection.describe()
    assert described["dataset"] == "not recorded"
    assert described["available_data"].startswith("signed gene tokens only")
    report = _run(selection)
    notes = report.context.notes
    assert "Organism: not recorded." in notes
    assert "dataset: not recorded" in notes
    assert all(
        g.lfc is None and g.residual is None
        for g in report.model_predictions.up + report.model_predictions.down
    )
    # Nothing anywhere in the report supplies a value for what was not recorded.
    assert "human" not in notes.lower()


def test_an_artifact_without_a_decoder_is_told_the_signs_are_an_ordering(tmp_path):
    registry, (pid,) = _registry(tmp_path, "signed_tokens_only")
    selection = ps.artifact_selection(registry, pid, allow_synthetic=True)
    assert selection.direction_reference_known is False
    provider = MockLLMProvider(responder=_responder)
    _run(selection, provider=provider)
    prompt = provider.calls[0]["prompt"]
    assert "no stated numeric reference" in prompt
    assert "must not be described as up- or downregulation" in prompt
    assert "mean-shift baseline" not in prompt


def test_the_reference_prompt_still_states_its_own_baseline():
    provider = MockLLMProvider(responder=_responder)
    _run(ps.reference_selection(), provider=provider)
    prompt = provider.calls[0]["prompt"]
    assert "dataset-wide mean-shift baseline" in prompt


# --------------------------------------------------------- isolation


def test_identical_tokens_in_two_contexts_do_not_share_a_cache_key(tmp_path):
    # These two doubles are byte-identical in every respect the version-3 key looked at:
    # the same model, the same decoding, the same arrays with the same checksums, the same
    # signed tokens. They differ only in the biology. That is the collision, built on
    # purpose. (The pair matters: an earlier version of this test used two fixtures whose
    # tokens differ, and a vacuous assertion hid it.)
    registry, (a, b) = _registry(tmp_path, "import_double_a", "import_double_b")
    first = ps.artifact_selection(registry, a, allow_synthetic=True)
    second = ps.artifact_selection(registry, b, allow_synthetic=True)
    # The premise of the test: byte-identical signed tokens.
    assert first.predictions.generated_text == second.predictions.generated_text
    assert [g.signed for g in first.predictions.genes] == [
        g.signed for g in second.predictions.genes
    ]
    assert first.context.cell_line != second.context.cell_line
    assert first.provenance.file_sha256 == second.provenance.file_sha256
    assert first.identity != second.identity
    assert first.cache_fields() != second.cache_fields()

    suggestions = (("q1", QUESTION),)
    shared = {"k": 12, "fetch": True, "save": False, "key_source": "shared"}

    def identity(selection):
        return limits.cache_identity(
            question=QUESTION,
            settings=shared,
            suggestions=suggestions,
            provenance=selection.provenance,
            selection=selection,
            prompt_version=selection.prompt_variant,
            prompt_sha256="h",
            pipeline_config=rp.PipelineConfig(),
            embedding_model="e",
            index_version="i",
            gemini_model="g",
        )

    one, two = identity(first), identity(second)
    assert one is not None and two is not None
    # The old key: same files, same model, same decoding -> identical.
    assert one.prediction_version == two.prediction_version
    # The new key: different biology -> different.
    assert one.digest() != two.digest()


def test_identical_tokens_in_two_contexts_produce_isolated_reports(tmp_path):
    registry, (a, b) = _registry(tmp_path, "genetic_perturbation", "other_cell_line_same_tokens")
    first = _run(ps.artifact_selection(registry, a, allow_synthetic=True))
    second = _run(ps.artifact_selection(registry, b, allow_synthetic=True))
    assert first.context.cell_line == "K562"
    assert second.context.cell_line == "HepG2"
    assert first.context.notes != second.context.notes


def test_changing_only_a_note_or_a_declared_gap_changes_the_cache_key(tmp_path):
    """Context notes, declared-missing metadata and source provenance are printed in the
    report, so a change to any of them is a different report and must not reuse a key."""
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    selection = ps.artifact_selection(registry, pid, allow_synthetic=True)
    before = dict(selection.cache_fields())
    assert before["source_provenance"]
    for field in ("context_notes", "metadata_not_recorded", "source_provenance", "organism"):
        assert field in before, field

    import dataclasses

    changed = dataclasses.replace(
        selection, manifest=selection.manifest.model_copy(update={"source": {"operator": "x"}})
    )
    assert dict(changed.cache_fields())["source_provenance"] != before["source_provenance"]
    assert changed.cache_fields() != selection.cache_fields()


def test_the_cache_version_was_bumped():
    assert limits.CACHE_VERSION == "4"


def test_report_affecting_provenance_is_in_the_cache_fields(tmp_path):
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    selection = ps.artifact_selection(registry, pid, allow_synthetic=True)
    fields = dict(selection.cache_fields())
    for name in (
        "identity",
        "cell_line",
        "dataset",
        "perturbation_type",
        "perturbation_target",
        "model_revision",
        "decoder_name",
        "decoder_revision",
        "direction_reference",
        "decoded_values_representation",
        "prompt_variant",
        "limitations",
        "perturbation_kind",
        "organism",
        "control_cell",
        "source_provenance",
    ):
        assert fields.get(name), name


# --------------------------------------------------------- failing closed


def test_an_unregistered_artifact_is_an_error_not_the_reference(tmp_path):
    with pytest.raises(ps.PredictionSelectionError, match="not a registered artifact"):
        ps.select_prediction("nope", registry_root=tmp_path)


def test_a_modified_artifact_is_refused(tmp_path):
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    folder = registry.resolve(pid)
    np.save(folder / "decoded_values.npy", np.full(8, 9.9, dtype="float32"))
    with pytest.raises(ps.PredictionSelectionError, match="checksum mismatch"):
        ps.artifact_selection(registry, pid, allow_synthetic=True)


def test_a_missing_artifact_folder_is_refused(tmp_path):
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    (registry.resolve(pid) / MANIFEST_NAME).unlink()
    with pytest.raises(ps.PredictionSelectionError, match="manifest.json|cannot select"):
        ps.artifact_selection(registry, pid, allow_synthetic=True)


def test_naming_an_artifact_without_a_registry_is_refused(tmp_path):
    with pytest.raises(ps.PredictionSelectionError, match="no registry was given"):
        ps.select_prediction("fixture-genetic-knockdown")


@pytest.mark.parametrize("builder", ["string_decoded_values", "incompatible_dimensions"])
def test_an_invalid_artifact_cannot_be_selected(tmp_path, builder):
    registry = PredictionRegistry(tmp_path)
    folder = fx.BUILDERS[builder](tmp_path)
    from src.pipelines.prediction_artifacts import ArtifactError

    with pytest.raises(ArtifactError):  # refused at registration, before any selection
        registry.register(folder, registered_utc="2026-12-18T00:00:00Z")
    with pytest.raises(ps.PredictionSelectionError):
        ps.artifact_selection(registry, "whatever", allow_synthetic=True)


def test_nothing_falls_back_to_the_reference_context(tmp_path):
    """The failure mode this whole phase exists to prevent: another experiment's numbers
    under MYC/K562's name."""
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    np.save(registry.resolve(pid) / "decoded_values.npy", np.zeros(8, dtype="float32"))
    for call in (
        lambda: ps.artifact_selection(registry, pid, allow_synthetic=True),
        lambda: ps.select_prediction(pid, registry_root=tmp_path, allow_synthetic=True),
    ):
        with pytest.raises(ps.PredictionSelectionError):
            call()


# --------------------------------------------------------- synthetic containment


def test_a_synthetic_artifact_is_refused_as_a_prediction(tmp_path):
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    with pytest.raises(ps.PredictionSelectionError, match="synthetic fixture"):
        ps.artifact_selection(registry, pid)
    with pytest.raises(ps.PredictionSelectionError, match="synthetic fixture"):
        ps.select_prediction(pid, registry_root=tmp_path)


def test_synthetic_artifacts_are_absent_from_the_genuine_prediction_list(tmp_path):
    _registry(tmp_path, "genetic_perturbation", "drug_perturbation")
    genuine = ps.available_selections(tmp_path)
    assert [e["prediction_id"] for e in genuine] == [ps.REFERENCE_ID]
    assert all(e["synthetic"] == "no" for e in genuine)
    # Only an explicit test-only flag reveals them, and they are labelled where it does.
    with_fixtures = ps.available_selections(tmp_path, allow_synthetic=True)
    assert len(with_fixtures) == 3
    assert [e for e in with_fixtures if e["synthetic"] == "yes"]
    assert all(
        e["label"].startswith("SYNTHETIC — ") for e in with_fixtures if e["synthetic"] == "yes"
    )


def test_an_unavailable_artifact_is_listed_with_its_reason(tmp_path):
    registry, (pid,) = _registry(tmp_path, "genetic_perturbation")
    np.save(registry.resolve(pid) / "genes.npy", np.array(["X"] * 8, dtype="<U16"))
    listed = ps.available_selections(tmp_path, allow_synthetic=True)
    broken = [e for e in listed if e["prediction_id"] == pid]
    assert broken and broken[0]["status"].startswith("unavailable:")


def test_the_registry_root_is_read_from_the_legacy_environment_name(monkeypatch):
    """The only configuration this adds. Whether the app then shows a selector, and what
    switching does to an existing report, are behavioural questions answered by
    ``tests/test_phase6b_app.py`` through Streamlit's AppTest, not by reading source."""
    monkeypatch.setenv("BIOCOPILOT_REGISTRY", "/tmp/whatever")
    assert resources.registry_root() == "/tmp/whatever"
    monkeypatch.delenv("BIOCOPILOT_REGISTRY")
    assert resources.registry_root() is None


def test_the_synthetic_opt_in_is_off_unless_set(monkeypatch):
    monkeypatch.delenv("BIOCOPILOT_ALLOW_SYNTHETIC_PREDICTIONS", raising=False)
    assert resources.allow_synthetic_predictions() is False
    monkeypatch.setenv("BIOCOPILOT_ALLOW_SYNTHETIC_PREDICTIONS", "0")
    assert resources.allow_synthetic_predictions() is False
    monkeypatch.setenv("BIOCOPILOT_ALLOW_SYNTHETIC_PREDICTIONS", "1")
    assert resources.allow_synthetic_predictions() is True


# --------------------------------------------------------- compatibility


def test_existing_reports_still_load_and_render():
    """A report written before this phase must still parse and render."""
    from src.pipelines.render import render_markdown
    from src.pipelines.schemas import ResearchReport

    saved = sorted(Path("benchmarks/phase4/examples").glob("*.json")) or sorted(
        Path("data/reports").glob("*.json")
    )
    if not saved:
        pytest.skip("no saved report in this checkout")
    report = ResearchReport.model_validate_json(saved[0].read_text(encoding="utf-8"))
    assert report.context.perturbation_target
    assert render_markdown(report)


def test_the_frozen_phase_4_and_5_artifacts_are_unchanged():
    import subprocess

    out = subprocess.run(
        ["git", "diff", "--name-only", "main", "--", "benchmarks", "data"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert out.stdout.strip() == "", out.stdout


def test_both_ranking_strategies_remain_and_the_default_is_unchanged():
    from src.pipelines.evidence import DEFAULT_RANKING_STRATEGY, RANKING_STRATEGIES

    assert RANKING_STRATEGIES == ("released_v0_1_4", "question_context")
    assert DEFAULT_RANKING_STRATEGY == "released_v0_1_4"
    assert rp.PipelineConfig().ranking_strategy == "released_v0_1_4"
    assert rp.PipelineConfig().prompt_variant == "research-report-v2"


def test_the_three_prompt_variants_are_distinct():
    variants = rp.prompt_variants()
    assert set(variants) == {
        "research-report-v2",
        "research-report-v2-context",
        "research-report-v3-experimental",
    }
    hashes = {name: v["template_sha256"]() for name, v in variants.items()}
    assert len(set(hashes.values())) == 3
    assert hashes["research-report-v2"] == (
        "7eb77e883156601d9856cc216ad3b8ba69c2f593d6cfb9b1aca79744099d5856"
    )


# --------------------------------------------------------- the closed gates


def test_unsigned_subtraction_goes_negative_instead_of_wrapping(tmp_path):
    """``uint8(2) - uint8(5)`` is 253 in numpy. A decrease must not become an increase."""
    folder = tmp_path / "unsigned"
    folder.mkdir()
    genes = np.array(fx.GENES, dtype="<U16")
    np.save(folder / "genes.npy", genes)
    np.save(folder / "decoded_values.npy", np.full(len(fx.GENES), 2, dtype="uint8"))
    np.save(folder / "baseline.npy", np.full(len(fx.GENES), 5, dtype="uint8"))
    import hashlib

    def digest(name):
        return hashlib.sha256((folder / name).read_bytes()).hexdigest()

    manifest = {
        "manifest_schema": "perturbevidence.prediction-artifact/1",
        "prediction_id": "fixture-unsigned",
        "created_utc": "2026-12-18T00:00:00Z",
        "synthetic": True,
        "synthetic_note": "Invented; unsigned dtype on purpose.",
        "model": {
            "name": "synthetic/test-model",
            "revision": "0" * 40,
            "decoding": "greedy",
            "generation_settings": {},
        },
        "perturbation": {"kind": "genetic", "type": "CRISPRi knockdown", "target": "MYC"},
        "context": {
            "cell_line": "K562",
            "dataset": "synthetic",
            "control_cell_id": "0",
            "organism": "human",
            "notes": "",
        },
        "decoder": {
            "name": "d",
            "revision": "1" * 40,
            "files_sha256": {},
            "baseline_description": "Invented.",
        },
        "signed_tokens": [
            {"symbol": g, "direction": "down", "rank": i} for i, g in enumerate(fx.GENES, start=1)
        ],
        "decoded_values_available": True,
        "decoded_values_representation": "expression",
        "baseline_representation": "expression",
        "files": [
            {"role": "genes", "path": "genes.npy", "sha256": digest("genes.npy")},
            {
                "role": "decoded_values",
                "path": "decoded_values.npy",
                "sha256": digest("decoded_values.npy"),
            },
            {"role": "baseline", "path": "baseline.npy", "sha256": digest("baseline.npy")},
        ],
        "source": {},
        "scientific_limitations": ["Synthetic fixture."],
        "metadata_not_recorded": [],
    }
    (folder / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    from src.pipelines.prediction_artifacts import load_artifact

    predictions, _, _, _ = load_artifact(folder)
    residuals = [g.residual for g in predictions.down]
    assert residuals and all(r == pytest.approx(-3.0) for r in residuals), residuals


def test_narrow_signed_magnitudes_rank_correctly(tmp_path):
    """``abs(int8(-128))`` is still ``-128``. The largest decrease must rank first."""
    from src.pipelines.prediction_artifacts import _as_float64

    values = np.array([-128, 1, 127], dtype="int8")
    wide = _as_float64(values)
    assert np.abs(wide).tolist() == [128.0, 1.0, 127.0]
    assert np.argsort(-np.abs(wide), kind="stable").tolist()[0] == 0
    # The unwidened array gets it wrong, which is why the widening exists.
    assert np.abs(values).tolist()[0] == -128


def test_the_registry_index_cannot_be_a_symlink_out_of_the_root(tmp_path):
    from src.pipelines.prediction_artifacts import ArtifactError

    root = tmp_path / "registry"
    root.mkdir()
    outside = tmp_path / "elsewhere.json"
    outside.write_text('{"artifacts": []}', encoding="utf-8")
    (root / "registry.json").symlink_to(outside)
    registry = PredictionRegistry(root)
    with pytest.raises(ArtifactError, match="symlink pointing outside"):
        registry.list_artifacts()


def test_the_temporary_index_file_is_created_securely():
    import inspect

    source = inspect.getsource(PredictionRegistry._write_index)
    assert "tempfile.mkstemp(" in source
    assert "os.replace(" in source
