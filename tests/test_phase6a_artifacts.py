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
    OPTIONAL_BIOLOGY,
    ArtifactError,
    ArtifactManifest,
    PredictionRegistry,
    artifact_identity,
    load_artifact,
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


def test_nothing_in_this_phase_writes_to_a_prediction_folder():
    source = MODULE.read_text(encoding="utf-8")
    for forbidden in ("write_text(", "write_bytes(", "np.save(", "shutil."):
        hits = [
            line for line in source.splitlines() if forbidden in line and "index_path" not in line
        ]
        assert not hits, f"{forbidden} appears outside the registry index: {hits}"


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
    assert predictions.up[0].lfc == pytest.approx(1.4, abs=1e-5)
    assert predictions.up[0].residual == pytest.approx(1.35, abs=1e-5)
    assert provenance.model_id == "synthetic/test-model"


def test_a_drug_artifact_carries_concentration_exposure_and_units(tmp_path):
    _, _, context, manifest = load_artifact(fx.drug_perturbation(tmp_path))
    assert manifest.perturbation.kind == "chemical"
    assert manifest.perturbation.drug_concentration == 0.5
    assert manifest.perturbation.drug_concentration_units == "uM"
    assert manifest.perturbation.exposure_duration == 6.0
    assert manifest.perturbation.exposure_duration_units == "hours"
    assert context.cell_line == "HepG2"
    # A named control cell is not coerced into an index it does not have.
    assert context.cell_index == -1
    assert "DMSO-control-7" in context.notes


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
    ],
)
def test_each_piece_of_biology_changes_the_identity(tmp_path, change):
    folder = fx.signed_tokens_only(tmp_path)
    base = read_manifest(folder)
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    data["context"] = {**data["context"], **change["context"]}
    data["metadata_not_recorded"] = ["baseline", "decoder"]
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
    _edit_manifest(folder, context={"cell_line": "HeLa", "control_cell_id": "3", "dataset": None})
    _edit_manifest(folder, metadata_not_recorded=["baseline", "dataset", "decoder"])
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
    with pytest.raises(ArtifactError, match="no usable sha256"):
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
    for name in fx.VALID:
        manifest = read_manifest(fx.BUILDERS[name](tmp_path / name))
        assert manifest.synthetic is True
        assert manifest.synthetic_note.strip()
        assert any("ynthetic" in line for line in manifest.scientific_limitations)


def test_the_application_cannot_reach_an_artifact():
    """The app loads one committed run; it must not have grown an artifact path in 6A."""
    app = (Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py").read_text("utf-8")
    assert "prediction_artifacts" not in app
    assert "PredictionRegistry" not in app
