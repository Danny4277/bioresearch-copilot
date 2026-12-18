"""Phase 6A: the artifact manifest, the registry, the loader, and what they refuse.

Four groups: the existing reference prediction still loads exactly as before; a valid
artifact's biology comes from its own manifest; identity separates artifacts the old cache
key conflates; and every declared failure mode fails closed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import phase6a_fixtures as fx  # noqa: E402

from app import limits  # noqa: E402
from src.pipelines import perturbation  # noqa: E402
from src.pipelines.prediction_artifacts import (  # noqa: E402
    MANIFEST_NAME,
    MAX_ARRAY_BYTES,
    OPTIONAL_BIOLOGY,
    ArtifactError,
    ArtifactManifest,
    PredictionRegistry,
    artifact_identity,
    load_artifact,
    manifest_digest,
    read_manifest,
)

MODULE = Path(__file__).resolve().parents[1] / "src" / "pipelines" / "prediction_artifacts.py"


def _edit_manifest(folder: Path, **changes) -> Path:
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data.update(changes)
    (folder / MANIFEST_NAME).write_text(json.dumps(data, indent=2), encoding="utf-8")
    return folder


# --------------------------------------------------------------- the reference prediction


def test_the_reference_prediction_still_loads_unchanged():
    """Phase 6A must not disturb the committed MYC/K562 run."""
    predictions, provenance = perturbation.load_prediction()
    context = perturbation.context_for_run(perturbation.DEMO_RUN_DIR)
    assert context == perturbation.MYC_K562_CONTEXT
    assert context.perturbation_target == "MYC"
    assert context.cell_line == "K562"
    assert context.perturbation_type == "CRISPRi knockdown"
    assert context.cell_index == 0
    assert len(predictions.up) + len(predictions.down) == 25
    assert predictions.up[0].rank == 1
    assert provenance.source == "precomputed"
    assert provenance.model_id == "google/cellgemma-e4b"
    assert provenance.decoding == "greedy"
    # Decoded values are present for the reference run and still excluded from the prompt.
    assert any(g.lfc is not None for g in predictions.up + predictions.down)


def test_the_v2_prompt_hash_is_untouched_by_this_phase():
    from src.pipelines.research_pipeline import prompt_template_sha256

    assert prompt_template_sha256() == (
        "7eb77e883156601d9856cc216ad3b8ba69c2f593d6cfb9b1aca79744099d5856"
    )


def test_the_sampled_run_is_still_refused():
    """Previously disallowed outputs stay disallowed: this phase authorizes no review of
    them, so the gate must not have widened."""
    sampled = perturbation.GPU_REFERENCE / "sampled"
    if not sampled.is_dir():
        pytest.skip("no sampled run in this checkout")
    with pytest.raises(perturbation.PredictionContextError, match="not allowed for reports"):
        perturbation.context_for_run(sampled)


def test_nothing_in_this_phase_writes_to_a_prediction_folder(tmp_path):
    """Behaviourally: every byte and mtime in the artifact survives a register-and-load."""
    folder = fx.genetic_perturbation(tmp_path)
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.iterdir())}
    registry = PredictionRegistry(tmp_path)
    registry.register(folder, registered_utc="2026-12-17T00:00:00Z")
    registry.load("fixture-genetic-knockdown")
    after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.iterdir())}
    assert before == after


def test_the_only_write_in_the_module_is_the_registry_index():
    """Structural backstop, scoped by function rather than by grepping lines: a write
    introduced anywhere but ``_write_index`` is a write into somebody's artifact."""
    import ast

    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    writers = {"write_text", "write_bytes", "save", "mkdir", "unlink", "rmdir", "rename"}
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name == "_write_index":
            continue
        for inner in ast.walk(node):
            if not (isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute)):
                continue
            attr = inner.func.attr
            # ``str.replace`` is text formatting, not a filesystem write; ``os.replace`` is.
            is_os_replace = (
                attr == "replace"
                and isinstance(inner.func.value, ast.Name)
                and inner.func.value.id == "os"
            )
            if attr in writers or is_os_replace:
                offenders.append(f"{node.name}:{inner.lineno} {attr}")
    assert not offenders, offenders


# --------------------------------------------------------------- loading a valid artifact


def test_a_genetic_artifact_loads_with_its_own_biology(tmp_path):
    predictions, provenance, context, manifest = load_artifact(fx.genetic_perturbation(tmp_path))
    assert context.cell_line == "K562"
    assert context.perturbation_type == "CRISPRi knockdown"
    assert context.cell_index == 0
    assert manifest.synthetic is True
    assert "SYNTHETIC FIXTURE" in predictions.source
    assert "SYNTHETIC FIXTURE" in context.notes
    assert [g.symbol for g in predictions.up] == ["HBZ", "HBG1", "GATA1"]
    assert [g.symbol for g in predictions.down] == ["WDR43", "NOP56"]
    # Expression values against an expression baseline: a residual, and deliberately not
    # an LFC, because an expression level is not a fold change.
    assert predictions.up[0].lfc is None
    assert predictions.up[0].residual == pytest.approx(1.35, abs=1e-5)
    assert predictions.top_abs_lfc == []
    assert provenance.model_id == "synthetic/test-model"


def test_a_drug_artifact_carries_concentration_exposure_and_units(tmp_path):
    predictions, provenance, context, manifest = load_artifact(fx.drug_perturbation(tmp_path))
    assert manifest.perturbation.kind == "chemical"
    assert manifest.perturbation.drug_concentration == 0.5
    assert manifest.perturbation.drug_concentration_units == "uM"
    assert manifest.perturbation.exposure_duration == 6.0
    assert manifest.perturbation.exposure_duration_units == "hours"
    assert context.cell_line == "HepG2"
    # A named control cell is not coerced into an index it does not have.
    assert context.cell_index == -1
    assert "DMSO-control-7" in context.notes
    # The returned context, not just the manifest: the dose and exposure must survive
    # ingestion, since the context notes are what a report renders.
    assert "at 0.5 uM" in context.notes
    assert "for 6 hours" in context.notes
    assert "small-molecule inhibition of JQ1 (BRD4 inhibitor)" in context.notes
    assert "Organism: human." in context.notes
    assert context.perturbation_type == "small-molecule inhibition"
    assert predictions.source.startswith("SYNTHETIC FIXTURE: synthetic/test-model")
    assert provenance.decoding == "greedy"
    assert provenance.max_new_tokens == 50


def test_an_unrecorded_dose_is_stated_as_unrecorded_in_the_returned_context(tmp_path):
    """Behavioural: the gap has to reach the context, not merely validate in the manifest."""
    folder = fx.drug_perturbation(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["perturbation"]["drug_concentration"] = None
    data["perturbation"]["drug_concentration_units"] = None
    data["metadata_not_recorded"] = ["drug_concentration", "drug_concentration_units"]
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    _, _, context, _ = load_artifact(folder)
    assert "at a concentration that was not recorded" in context.notes
    assert "for 6 hours" in context.notes


def test_an_unrecorded_organism_is_not_silently_human(tmp_path):
    _, _, context, manifest = load_artifact(fx.signed_tokens_only(tmp_path))
    assert manifest.context.organism is None
    assert "Organism: not recorded." in context.notes
    assert "human" not in context.notes.lower()


def test_scientific_limitations_reach_the_returned_context(tmp_path):
    _, _, context, manifest = load_artifact(fx.genetic_perturbation(tmp_path))
    assert manifest.scientific_limitations
    for limitation in manifest.scientific_limitations:
        assert limitation in context.notes


def test_an_external_artifact_does_not_claim_an_unverified_commit_state(tmp_path):
    """``modified_since_commit=False`` is a claim about repository history, and nothing here
    verifies any. Unknown must stay unknown."""
    _, provenance, _, _ = load_artifact(fx.genetic_perturbation(tmp_path))
    assert provenance.modified_since_commit is None
    assert provenance.source_commit is None


def test_lfc_values_land_in_lfc_and_are_not_baseline_subtracted(tmp_path):
    predictions, _, context, _ = load_artifact(fx.lfc_perturbation(tmp_path))
    assert predictions.up[0].lfc == pytest.approx(1.4, abs=1e-5)
    assert all(g.residual is None for g in predictions.up + predictions.down)
    assert [g.symbol for g in predictions.top_abs_lfc][:2] == ["HBZ", "NOP56"]
    assert "Decoded values are log2 fold change." in context.notes


def test_expression_without_a_baseline_yields_neither_lfc_nor_residual(tmp_path):
    """An absolute level is not a fold change and not a residual. Nothing is invented to
    fill either field."""
    predictions, _, context, _ = load_artifact(fx.expression_without_baseline(tmp_path))
    genes = predictions.up + predictions.down
    assert genes
    assert all(g.lfc is None and g.residual is None for g in genes)
    assert predictions.top_abs_lfc == []
    assert "Decoded values are expression." in context.notes


def test_byte_string_gene_names_are_decoded_not_stringified(tmp_path):
    """``str(b"HBZ")`` is ``"b'HBZ'"``, which matches no symbol and silently drops every
    magnitude. The regression is the silence, so the assertion is on the values."""
    predictions, _, _, _ = load_artifact(fx.byte_string_genes(tmp_path))
    assert predictions.up[0].symbol == "HBZ"
    assert predictions.up[0].lfc == pytest.approx(1.4, abs=1e-5)
    assert all(g.lfc is not None for g in predictions.up + predictions.down)


def test_a_mismatched_baseline_representation_is_rejected(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["baseline_representation"] = "log2_fold_change"
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="same representation"):
        load_artifact(folder)


def test_decoded_values_without_a_declared_representation_are_rejected(tmp_path):
    with pytest.raises(ArtifactError, match="decoded_values_representation is not declared"):
        load_artifact(fx.undeclared_representation(tmp_path))


def test_a_representation_without_values_is_rejected(tmp_path):
    folder = _edit_manifest(
        fx.signed_tokens_only(tmp_path), decoded_values_representation="log2_fold_change"
    )
    with pytest.raises(ArtifactError, match="describes numbers it does not ship"):
        load_artifact(folder)


def test_a_signed_token_only_artifact_invents_no_magnitudes(tmp_path):
    predictions, _, context, manifest = load_artifact(fx.signed_tokens_only(tmp_path))
    assert manifest.decoded_values_available is False
    genes = predictions.up + predictions.down
    assert genes, "the artifact has tokens"
    assert all(g.lfc is None and g.residual is None for g in genes)
    assert predictions.top_abs_lfc == []
    assert "no stated" in predictions.direction_reference
    # The gaps are stated, not inferred.
    assert "dataset: not recorded" in context.notes
    assert "decoder: not recorded" in context.notes
    assert "Signed tokens only: no decoded magnitudes are available." in context.notes
    assert context.dataset == "not recorded"


def test_ranks_and_order_survive_the_round_trip(tmp_path):
    predictions, _, _, manifest = load_artifact(fx.drug_perturbation(tmp_path))
    by_rank = sorted(predictions.up + predictions.down, key=lambda g: g.rank)
    assert [g.rank for g in by_rank] == [1, 2, 3, 4]
    assert [g.symbol for g in by_rank] == [t.symbol for t in manifest.signed_tokens]
    assert predictions.generated_text == "+TP53 +CDKN1A -WDR43 -NOP56"


# --------------------------------------------------------------- identity


def test_identical_tokens_in_a_different_context_get_a_different_identity(tmp_path):
    a = read_manifest(fx.genetic_perturbation(tmp_path))
    b = read_manifest(fx.other_cell_line_same_tokens(tmp_path))
    assert [t.model_dump() for t in a.signed_tokens] == [t.model_dump() for t in b.signed_tokens]
    assert artifact_identity(a) != artifact_identity(b)


@pytest.mark.parametrize(
    "change",
    [
        {"context": {"cell_line": "HepG2", "dataset": "d", "control_cell_id": "0"}},
        {"context": {"cell_line": "K562", "dataset": "d", "control_cell_id": "9"}},
        {"context": {"cell_line": "K562", "dataset": "other", "control_cell_id": "0"}},
        {
            "context": {
                "cell_line": "K562",
                "dataset": "d",
                "control_cell_id": "0",
                "organism": "mouse",
            }
        },
    ],
)
def test_each_piece_of_biology_changes_the_identity(tmp_path, change):
    folder = fx.signed_tokens_only(tmp_path)
    base = read_manifest(folder)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["context"] = {**data["context"], **change["context"]}
    data["metadata_not_recorded"] = ["baseline", "decoder"]
    if data["context"].get("organism") is None:
        data["metadata_not_recorded"].append("organism")
    changed = ArtifactManifest.model_validate(data)
    assert artifact_identity(base) != artifact_identity(changed)


def test_the_perturbation_dose_changes_the_identity(tmp_path):
    folder = fx.drug_perturbation(tmp_path)
    base = read_manifest(folder)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["perturbation"]["drug_concentration"] = 5.0
    assert artifact_identity(base) != artifact_identity(ArtifactManifest.model_validate(data))


def test_the_model_revision_changes_the_identity(tmp_path):
    folder = fx.signed_tokens_only(tmp_path)
    base = read_manifest(folder)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["model"]["revision"] = "9" * 40
    assert artifact_identity(base) != artifact_identity(ArtifactManifest.model_validate(data))


def test_the_existing_cache_key_cannot_tell_two_contexts_apart(tmp_path):
    """The audit's finding, demonstrated rather than asserted in prose.

    `app/limits.prediction_version` hashes the model id, the decoding, the commit and the
    file digests, and no biology. Two artifacts whose files are identical and whose declared
    cell line differs therefore collide there, while `artifact_identity` separates them.
    Fixing the cache key is Phase 6B: changing it invalidates every cached report.
    """
    _, prov_a, _, man_a = load_artifact(fx.signed_tokens_only(tmp_path))
    _, prov_b, _, man_b = load_artifact(fx.other_cell_line_same_tokens(tmp_path))
    # Make the two provenances agree on everything the old key looks at.
    prov_b = prov_b.model_copy(
        update={
            "model_id": prov_a.model_id,
            "decoding": prov_a.decoding,
            "source_commit": prov_a.source_commit,
            "file_sha256": dict(prov_a.file_sha256),
        }
    )
    assert limits.prediction_version(prov_a) == limits.prediction_version(prov_b)
    assert man_a.context.cell_line != man_b.context.cell_line
    assert artifact_identity(man_a) != artifact_identity(man_b)


# --------------------------------------------------------------- the registry


def test_the_registry_lists_registers_and_loads(tmp_path):
    registry = PredictionRegistry(tmp_path)
    assert registry.list_artifacts() == []
    folder = fx.genetic_perturbation(tmp_path)
    entry = registry.register(folder, registered_utc="2026-12-17T00:00:00Z")
    assert entry.prediction_id == "fixture-genetic-knockdown"
    assert entry.synthetic is True
    assert [e.prediction_id for e in registry.list_artifacts()] == [entry.prediction_id]
    predictions, _, context, _ = registry.load("fixture-genetic-knockdown")
    assert context.cell_line == "K562"
    assert predictions.up[0].symbol == "HBZ"


def test_registration_does_not_touch_the_artifact(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    before = {p.name: p.read_bytes() for p in sorted(folder.iterdir())}
    PredictionRegistry(tmp_path).register(folder, registered_utc="2026-12-17T00:00:00Z")
    after = {p.name: p.read_bytes() for p in sorted(folder.iterdir())}
    assert before == after


def test_a_duplicate_prediction_id_is_rejected(tmp_path):
    registry = PredictionRegistry(tmp_path)
    registry.register(fx.genetic_perturbation(tmp_path), registered_utc="2026-12-17T00:00:00Z")
    second = fx.genetic_perturbation(tmp_path / "again")
    with pytest.raises(ArtifactError, match="already registered"):
        registry.register(second, registered_utc="2026-12-17T00:00:00Z")


def test_an_artifact_outside_the_registry_root_is_rejected(tmp_path):
    registry = PredictionRegistry(tmp_path / "registry")
    outside = fx.genetic_perturbation(tmp_path / "elsewhere")
    with pytest.raises(ArtifactError, match="outside the registry root"):
        registry.register(outside, registered_utc="2026-12-17T00:00:00Z")


def test_an_unregistered_id_does_not_load(tmp_path):
    with pytest.raises(ArtifactError, match="not a registered artifact"):
        PredictionRegistry(tmp_path).load("nope")


def test_a_manifest_edited_after_registration_does_not_load(tmp_path):
    registry = PredictionRegistry(tmp_path)
    folder = fx.signed_tokens_only(tmp_path)
    registry.register(folder, registered_utc="2026-12-17T00:00:00Z")
    _edit_manifest(
        folder,
        context={"cell_line": "HeLa", "control_cell_id": "3", "dataset": None, "organism": None},
        metadata_not_recorded=["baseline", "dataset", "decoder", "organism"],
    )
    with pytest.raises(ArtifactError, match="no longer matches the identity"):
        registry.load("fixture-tokens-only")


def test_a_duplicate_id_in_the_index_is_rejected(tmp_path):
    registry = PredictionRegistry(tmp_path)
    registry.register(fx.genetic_perturbation(tmp_path), registered_utc="2026-12-17T00:00:00Z")
    data = json.loads(registry.index_path.read_text(encoding="utf-8"))
    data["artifacts"].append(dict(data["artifacts"][0]))
    registry.index_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="twice"):
        registry.list_artifacts()


@pytest.mark.parametrize(
    ("builder", "match"),
    [
        ("string_decoded_values", "must be floating point or integer"),
        ("two_dimensional_genes", "must be one-dimensional"),
        ("incompatible_dimensions", "gene dimension mismatch"),
        ("pickled_gene_array", "without pickling"),
    ],
)
def test_a_malformed_array_cannot_enter_the_registry(tmp_path, builder, match):
    """Each of these has **correct** checksums. Checking digests and parsing the manifest is
    not validation: the arrays have to be read, which is why registration loads."""
    registry = PredictionRegistry(tmp_path)
    folder = fx.BUILDERS[builder](tmp_path)
    with pytest.raises(ArtifactError, match=match):
        registry.register(folder, registered_utc="2026-12-17T00:00:00Z")
    assert registry.list_artifacts() == []
    assert not registry.index_path.exists()


def test_registration_runs_the_whole_load_path(tmp_path):
    """Asserted structurally as well: a later refactor that drops back to verify_files
    would reintroduce the defect without failing the cases above by accident."""
    import inspect

    source = inspect.getsource(PredictionRegistry.register)
    assert "load_artifact(" in source


# --------------------------------------------------------------- blank identifiers


@pytest.mark.parametrize(
    ("builder", "field"),
    [("blank_cell_line", "cell_line"), ("undeclared_organism", "organism")],
)
def test_blank_and_undeclared_identifiers_are_rejected(tmp_path, builder, field):
    with pytest.raises(ArtifactError, match=f"{field} must not be blank|absent but not declared"):
        load_artifact(fx.BUILDERS[builder](tmp_path))


@pytest.mark.parametrize(
    "path",
    [
        ("prediction_id",),
        ("perturbation", "target"),
        ("perturbation", "type"),
        ("model", "revision"),
    ],
)
def test_a_blank_required_identifier_is_rejected(tmp_path, path):
    folder = fx.signed_tokens_only(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = "  "
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="must not be blank"):
        load_artifact(folder)


def test_a_blank_unit_string_is_not_a_unit(tmp_path):
    folder = fx.drug_perturbation(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["perturbation"]["drug_concentration_units"] = ""
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="must not be blank"):
        load_artifact(folder)


def test_a_malformed_digest_is_rejected(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["files"][0]["sha256"] = "not-a-digest"
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="64 hexadecimal"):
        load_artifact(folder)


# --------------------------------------------------------------- registration integrity


def test_the_manifest_digest_is_not_the_content_identity(tmp_path):
    """Two questions, two answers: "the same prediction?" and "the same manifest?"."""
    folder = fx.signed_tokens_only(tmp_path)
    base = read_manifest(folder)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["created_utc"] = "2030-01-01T00:00:00Z"
    data["source"] = {"operator": "someone else"}
    data["prediction_id"] = "another-id"
    changed = ArtifactManifest.model_validate(data)
    assert artifact_identity(base) == artifact_identity(changed)
    assert manifest_digest(base) != manifest_digest(changed)


@pytest.mark.parametrize(
    "change",
    [
        {"source": {"operator": "someone else"}},
        {"created_utc": "2030-01-01T00:00:00Z"},
    ],
)
def test_bookkeeping_changed_after_registration_is_detected(tmp_path, change):
    registry = PredictionRegistry(tmp_path)
    folder = fx.signed_tokens_only(tmp_path)
    registry.register(folder, registered_utc="2026-12-17T00:00:00Z")
    _edit_manifest(folder, **change)
    with pytest.raises(ArtifactError, match="manifest changed since registration"):
        registry.load("fixture-tokens-only")


@pytest.mark.parametrize(
    "change",
    [
        {"scientific_limitations": ["something else entirely"]},
        {
            "metadata_not_recorded": [
                "baseline",
                "dataset",
                "decoder",
                "organism",
                "control_cell_id",
            ]
        },
    ],
)
def test_report_affecting_metadata_is_part_of_the_identity(tmp_path, change):
    """Limitations and declared gaps are rendered into the context notes, so they can change
    a report, so the future cache identity must cover them."""
    folder = fx.signed_tokens_only(tmp_path)
    base = read_manifest(folder)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data.update(change)
    if "control_cell_id" in change.get("metadata_not_recorded", []):
        data["context"] = {**data["context"], "control_cell_id": None}
    changed = ArtifactManifest.model_validate(data)
    assert artifact_identity(base) != artifact_identity(changed)


def test_context_notes_are_part_of_the_identity(tmp_path):
    folder = fx.signed_tokens_only(tmp_path)
    base = read_manifest(folder)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["context"] = {**data["context"], "notes": "A caveat the first report never saw."}
    assert artifact_identity(base) != artifact_identity(ArtifactManifest.model_validate(data))


def test_the_index_is_written_atomically(tmp_path):
    import inspect

    source = inspect.getsource(PredictionRegistry._write_index)
    assert "os.replace(" in source
    registry = PredictionRegistry(tmp_path)
    registry.register(fx.genetic_perturbation(tmp_path), registered_utc="2026-12-17T00:00:00Z")
    assert not list(tmp_path.glob("*.tmp"))


# --------------------------------------------------------------- failure modes


def test_a_missing_manifest_is_rejected(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ArtifactError, match="has no manifest.json"):
        load_artifact(tmp_path / "empty")


def test_a_wrong_schema_version_is_rejected(tmp_path):
    folder = _edit_manifest(
        fx.signed_tokens_only(tmp_path), manifest_schema="perturbevidence.prediction-artifact/99"
    )
    with pytest.raises(ArtifactError, match="unsupported manifest_schema"):
        load_artifact(folder)


def test_unreadable_json_is_rejected(tmp_path):
    folder = fx.signed_tokens_only(tmp_path)
    (folder / MANIFEST_NAME).write_text("{not json", encoding="utf-8")
    with pytest.raises(ArtifactError, match="not readable JSON"):
        load_artifact(folder)


def test_a_checksum_mismatch_is_rejected(tmp_path):
    with pytest.raises(ArtifactError, match="checksum mismatch"):
        load_artifact(fx.corrupted_checksum(tmp_path))


def test_a_missing_checksum_is_rejected(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["files"][0]["sha256"] = ""
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="sha256 must not be blank"):
        load_artifact(folder)


def test_a_missing_file_is_rejected(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    (folder / "genes.npy").unlink()
    with pytest.raises(ArtifactError, match="missing from the artifact"):
        load_artifact(folder)


def test_inconsistent_gene_dimensions_are_rejected(tmp_path):
    with pytest.raises(ArtifactError, match="gene dimension mismatch"):
        load_artifact(fx.incompatible_dimensions(tmp_path))


def test_a_pickled_gene_array_is_rejected_not_unpickled(tmp_path):
    with pytest.raises(ArtifactError, match="without pickling|fixed-width strings") as excinfo:
        load_artifact(fx.pickled_gene_array(tmp_path))
    # The refusal, not a fallback: nothing in the message suggests retrying with pickling.
    assert "object array is not accepted" in str(excinfo.value)


def test_a_path_escaping_the_artifact_is_rejected(tmp_path):
    with pytest.raises(ArtifactError, match="resolves outside|unsafe file path"):
        load_artifact(fx.escaping_path(tmp_path))


def test_an_absolute_path_is_rejected(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["files"][0]["path"] = "/etc/hosts"
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="unsafe file path"):
        load_artifact(folder)


def test_a_symlinked_manifest_pointing_out_of_the_artifact_is_rejected(tmp_path):
    """The manifest is the rules. A symlinked manifest is somebody else supplying them."""
    folder = fx.signed_tokens_only(tmp_path)
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text((folder / MANIFEST_NAME).read_text(encoding="utf-8"), encoding="utf-8")
    (folder / MANIFEST_NAME).unlink()
    (folder / MANIFEST_NAME).symlink_to(elsewhere)
    with pytest.raises(ArtifactError, match="symlink pointing outside"):
        load_artifact(folder)


def test_an_oversized_file_is_refused_before_it_is_hashed(tmp_path, monkeypatch):
    """Checked by size, not by reading: the point of the limit is not to read the file."""
    import src.pipelines.prediction_artifacts as pa

    folder = fx.genetic_perturbation(tmp_path)
    monkeypatch.setattr(pa, "MAX_ARRAY_BYTES", 10)
    read_calls: list[Path] = []
    original = Path.read_bytes

    def spy(self):
        read_calls.append(self)
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", spy)
    with pytest.raises(ArtifactError, match="over the 10 byte limit"):
        pa.load_artifact(folder)
    assert not any(p.suffix == ".npy" for p in read_calls)
    assert MAX_ARRAY_BYTES == 256 * 1024 * 1024


def test_the_gene_array_is_also_size_limited(tmp_path, monkeypatch):
    import src.pipelines.prediction_artifacts as pa

    folder = fx.genetic_perturbation(tmp_path)
    monkeypatch.setattr(pa, "MAX_ARRAY_BYTES", (folder / "genes.npy").stat().st_size - 1)
    with pytest.raises(ArtifactError, match="byte limit"):
        pa.load_artifact(folder)


def test_a_symlink_out_of_the_artifact_is_rejected(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    target = tmp_path / "secret.npy"
    np.save(target, np.zeros(8, dtype="float32"))
    link = folder / "decoded_values.npy"
    link.unlink()
    link.symlink_to(target)
    with pytest.raises(ArtifactError, match="unsafe file path|checksum mismatch"):
        load_artifact(folder)


def test_undeclared_missing_metadata_is_rejected(tmp_path):
    with pytest.raises(ArtifactError, match="absent but not declared"):
        load_artifact(fx.undeclared_missing_metadata(tmp_path))


def test_claiming_a_supplied_field_is_unrecorded_is_rejected(tmp_path):
    folder = _edit_manifest(fx.genetic_perturbation(tmp_path), metadata_not_recorded=["dataset"])
    with pytest.raises(ArtifactError, match="claims.*is unrecorded"):
        load_artifact(folder)


def test_metadata_not_recorded_only_accepts_optional_biology(tmp_path):
    folder = _edit_manifest(fx.genetic_perturbation(tmp_path), metadata_not_recorded=["cell_line"])
    with pytest.raises(ArtifactError, match="not optional biology"):
        load_artifact(folder)
    assert "cell_line" not in OPTIONAL_BIOLOGY


def test_a_quantity_without_units_is_rejected(tmp_path):
    folder = fx.drug_perturbation(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["perturbation"]["drug_concentration_units"] = None
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="must be given together"):
        load_artifact(folder)


def test_decoded_values_claimed_without_a_file_is_rejected(tmp_path):
    folder = _edit_manifest(fx.signed_tokens_only(tmp_path), decoded_values_available=True)
    with pytest.raises(ArtifactError, match="no file has role"):
        load_artifact(folder)


def test_duplicate_and_misordered_ranks_are_rejected(tmp_path):
    folder = fx.signed_tokens_only(tmp_path)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["signed_tokens"] = [
        {"symbol": "HBG1", "direction": "up", "rank": 1},
        {"symbol": "HBG1", "direction": "down", "rank": 2},
    ]
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="repeats a gene symbol"):
        load_artifact(folder)
    data["signed_tokens"] = [
        {"symbol": "HBG1", "direction": "up", "rank": 2},
        {"symbol": "HBZ", "direction": "down", "rank": 3},
    ]
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="ranks must be 1..n"):
        load_artifact(folder)


def test_an_empty_prediction_is_rejected(tmp_path):
    folder = _edit_manifest(fx.signed_tokens_only(tmp_path), signed_tokens=[])
    with pytest.raises(ArtifactError, match="must not be empty"):
        load_artifact(folder)


def test_a_synthetic_artifact_must_explain_itself(tmp_path):
    folder = _edit_manifest(fx.signed_tokens_only(tmp_path), synthetic_note="")
    with pytest.raises(ArtifactError, match="must say so in synthetic_note"):
        load_artifact(folder)


def test_an_empty_decoded_array_is_rejected(tmp_path):
    import hashlib

    folder = fx.genetic_perturbation(tmp_path)
    np.save(folder / "decoded_values.npy", np.array([], dtype="float32"))
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    digest = hashlib.sha256((folder / "decoded_values.npy").read_bytes()).hexdigest()
    for entry in data["files"]:
        if entry["role"] == "decoded_values":
            entry["sha256"] = digest
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="is empty|gene dimension mismatch"):
        load_artifact(folder)


def test_a_non_finite_decoded_value_is_rejected(tmp_path):
    folder = fx.genetic_perturbation(tmp_path)
    import hashlib

    values = np.array([np.nan] * 8, dtype="float32")
    np.save(folder / "decoded_values.npy", values)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    digest = hashlib.sha256((folder / "decoded_values.npy").read_bytes()).hexdigest()
    for entry in data["files"]:
        if entry["role"] == "decoded_values":
            entry["sha256"] = digest
    (folder / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ArtifactError, match="NaN or infinity"):
        load_artifact(folder)


# --------------------------------------------------------------- security properties


def test_the_module_never_enables_pickling():
    """Parsed, not grepped: the prose explains why pickling is off, so a text search for
    ``allow_pickle=True`` would match the explanation. This checks the calls themselves."""
    import ast

    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "load"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "np"
    ]
    assert calls, "the module does load arrays"
    for call in calls:
        flags = {kw.arg: kw.value for kw in call.keywords}
        assert "allow_pickle" in flags, f"np.load at line {call.lineno} does not set allow_pickle"
        assert flags["allow_pickle"].value is False, f"np.load at line {call.lineno}"


def test_the_loader_takes_no_context_argument():
    """The default-argument trap that labels any folder MYC/K562 must not exist here."""
    import inspect

    signature = inspect.signature(load_artifact)
    assert "context" not in signature.parameters
    assert list(signature.parameters) == ["root", "top_lfc"]


def test_every_valid_fixture_is_marked_synthetic(tmp_path):
    for name in fx.VALID_FIXTURES:
        manifest = read_manifest(fx.BUILDERS[name](tmp_path / name))
        assert manifest.synthetic is True
        assert manifest.synthetic_note.strip()
        assert any("ynthetic" in line for line in manifest.scientific_limitations)


def test_the_import_doubles_are_not_marked_synthetic_and_say_what_they_are(tmp_path):
    """They exist to exercise the imported-real-artifact path, so they cannot carry the
    synthetic flag that path refuses. Their limitations must still say the numbers are
    invented, and nothing may ship one."""
    for name in fx.DOUBLES:
        manifest = read_manifest(fx.BUILDERS[name](tmp_path / name))
        assert manifest.synthetic is False
        assert any("invented" in line for line in manifest.scientific_limitations)
        assert "test double" in " ".join(manifest.scientific_limitations).lower()
    root = Path(__file__).resolve().parents[1]
    assert not list(root.glob("data/**/manifest.json"))
