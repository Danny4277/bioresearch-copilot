"""Which prediction a report is about: one object carrying everything that follows from it.

Before this module, a report's prediction arrived as three loosely related values -- the
predictions, a provenance record, and an ``ExperimentContext`` that defaulted to the
MYC/K562 constant. Anything that forgot the third got MYC/K562 labels on someone else's
numbers. A ``PredictionSelection`` keeps them together with the limitations they imply and
the identity that distinguishes them, so there is nothing left to forget.

Two origins, one type:

* **reference** -- the committed MYC/K562 run, validated as before through
  ``perturbation.context_for_run``. This is the default everywhere and its behaviour is
  unchanged: same context, same limitations, same retrieval path, same v2 prompt.
* **artifact** -- a local artifact registered in a ``PredictionRegistry``, validated by
  Phase 6A's loader. Its biology comes from its own manifest.

Three rules the callers rely on:

**Fail closed.** A named artifact that is missing, invalid, modified since registration or
not registered at all raises ``PredictionSelectionError``. There is no fallback: falling back
to the reference would answer a question about one experiment with another experiment's
numbers, under the first one's name.

**Synthetic artifacts are test material.** ``available_selections`` omits them and
``select_prediction`` refuses them unless the caller passes ``allow_synthetic=True``, which
the application and the CLI never do.

**Identity covers what a report depends on.** ``cache_fields`` carries the verified contents,
the full biological context, the model revision, the decoder metadata and what the decoded
numbers represent, so two artifacts that differ only in how their numbers should be read
cannot share a cached report.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from src.pipelines import perturbation
from src.pipelines.evidence import PerturbationVocabulary, vocabulary_for
from src.pipelines.prediction_artifacts import (
    ArtifactError,
    ArtifactManifest,
    PredictionRegistry,
    artifact_identity,
)
from src.pipelines.schemas import ExperimentContext, ModelPredictions, PredictionProvenance

#: The prompt the committed reference prediction has always used, and still uses.
REFERENCE_PROMPT_VARIANT = "research-report-v2"
#: The context-aware prompt for imported artifacts. v2 is frozen, so an artifact whose
#: biology v2's wording does not fit gets its own version rather than an edited v2.
ARTIFACT_PROMPT_VARIANT = "research-report-v2-context"
REFERENCE_ID = "reference-myc-k562-greedy"


class PredictionSelectionError(ValueError):
    """A prediction that cannot be selected. Never resolved by substituting another."""


@dataclass(frozen=True)
class PredictionSelection:
    """One prediction and everything a report about it needs."""

    prediction_id: str
    #: Short human label for a selector; never a scientific claim.
    label: str
    origin: Literal["reference", "artifact"]
    predictions: ModelPredictions
    context: ExperimentContext
    provenance: PredictionProvenance
    #: Limitations that come from the prediction itself, not from retrieval or validation.
    limitations: tuple[str, ...]
    #: Distinguishes this prediction from every other, contents and biology included.
    identity: str
    prompt_variant: str
    #: How this artifact's retrieval should speak about its perturbation. ``None`` means the
    #: released MYC/K562 phrasing, byte for byte.
    vocabulary: PerturbationVocabulary | None
    synthetic: bool
    manifest: ArtifactManifest | None = None

    @property
    def decoded_values_available(self) -> bool:
        if self.manifest is not None:
            return self.manifest.decoded_values_available
        return any(g.lfc is not None for g in self.predictions.up + self.predictions.down)

    @property
    def direction_reference_known(self) -> bool:
        """Whether a token's sign has a documented numeric reference.

        False for an artifact with no decoder recorded, and the reason the context-aware
        prompt is told to treat direction as ordering only in that case.
        """
        if self.manifest is None:
            return True  # the reference run's decoder and baseline are documented
        return self.manifest.decoder is not None

    def cache_fields(self) -> tuple[tuple[str, str], ...]:
        """Report-affecting provenance, for the cache key.

        Everything here can change a report without changing the question: the biology, the
        model revision, the decoder and baseline a sign is read against, and what the decoded
        numbers represent. A cache that ignores any of them can serve one prediction's report
        for another.
        """
        decoder = self.manifest.decoder if self.manifest else None
        pert = self.manifest.perturbation if self.manifest else None
        bio = self.manifest.context if self.manifest else None

        def _amount(value: float | None, units: str | None) -> str:
            # "not recorded" and "0" must not collide, so an absent value is its own string
            # rather than an empty one.
            return "not recorded" if value is None else f"{value} {units or ''}".strip()

        fields = {
            "prediction_id": self.prediction_id,
            "origin": self.origin,
            "identity": self.identity,
            "model_id": self.provenance.model_id,
            "model_revision": (self.manifest.model.revision if self.manifest else ""),
            "decoding": self.provenance.decoding,
            "cell_line": self.context.cell_line,
            "dataset": self.context.dataset,
            "perturbation_type": self.context.perturbation_type,
            "perturbation_target": self.context.perturbation_target,
            "cell_index": str(self.context.cell_index),
            "context_notes": self.context.notes,
            "decoder_name": decoder.name if decoder else "",
            "decoder_revision": decoder.revision if decoder else "",
            "direction_reference": self.predictions.direction_reference,
            "decoded_values_representation": (
                self.manifest.decoded_values_representation if self.manifest else "log2_fold_change"
            )
            or "",
            "perturbation_kind": pert.kind if pert else "genetic",
            "concentration": _amount(
                pert.drug_concentration if pert else None,
                pert.drug_concentration_units if pert else None,
            ),
            "exposure": _amount(
                pert.exposure_duration if pert else None,
                pert.exposure_duration_units if pert else None,
            ),
            "organism": (bio.organism if bio else None) or "not recorded",
            "control_cell": (bio.control_cell_id if bio else None) or "not recorded",
            # The declared-missing list and the source provenance are report-affecting too:
            # both are printed, and a change to either is a different report.
            "metadata_not_recorded": "\u001f".join(
                sorted(self.manifest.metadata_not_recorded) if self.manifest else ()
            ),
            "source_provenance": "\u001f".join(
                f"{k}={v}"
                for k, v in sorted((self.manifest.source if self.manifest else {}).items())
            ),
            "limitations": "\u001f".join(self.limitations),
            "prompt_variant": self.prompt_variant,
            "synthetic": str(self.synthetic),
        }
        return tuple(sorted((k, str(v)) for k, v in fields.items()))

    def cache_digest(self) -> str:
        """One short string standing for every report-affecting field.

        The session's per-request key and the shared cache identity both need "which
        prediction is this report about", and they must agree. Deriving both from
        ``cache_fields()`` means a field added there cannot be forgotten in one of them.
        """
        blob = json.dumps(self.cache_fields(), sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:32]

    def describe(self) -> dict[str, str]:
        """What a selector shows. Unknown stays "not recorded", never blank and never
        guessed."""
        m = self.manifest
        p = m.perturbation if m else None
        dose = "not applicable"
        exposure = "not applicable"
        if p is not None and p.kind == "chemical":
            dose = (
                f"{p.drug_concentration:g} {p.drug_concentration_units}"
                if p.drug_concentration is not None
                else "not recorded"
            )
            exposure = (
                f"{p.exposure_duration:g} {p.exposure_duration_units}"
                if p.exposure_duration is not None
                else "not recorded"
            )
        if self.decoded_values_available:
            available = "signed gene tokens and decoded " + (
                (m.decoded_values_representation or "values").replace("_", " ")
                if m
                else "log2 fold change"
            )
        else:
            available = "signed gene tokens only (no decoded magnitudes)"
        return {
            "prediction_id": self.prediction_id,
            "label": self.label,
            "perturbation_type": self.context.perturbation_type,
            "perturbation_target": self.context.perturbation_target,
            "cell_line": self.context.cell_line,
            "dataset": self.context.dataset,
            "control_cell": (
                str(self.context.cell_index) if self.context.cell_index >= 0 else "see notes"
            ),
            "drug_concentration": dose,
            "exposure_duration": exposure,
            "model": self.provenance.model_id,
            "model_revision": m.model.revision if m else perturbation.CELLGEMMA_REVISION,
            "decoding": self.provenance.decoding,
            "available_data": available,
            "identity": self.identity[:16],
            "synthetic": "yes" if self.synthetic else "no",
        }


def _digest(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def reference_selection(run_dir: str | Path | None = None) -> PredictionSelection:
    """The committed MYC/K562 reference prediction, validated as it always was.

    ``context_for_run`` still gates it: a folder the provenance manifest does not list, or
    does not allow for reports, or whose files have changed, is refused here exactly as
    before -- including the sampled run.
    """
    run_dir = Path(run_dir) if run_dir else perturbation.DEMO_RUN_DIR
    try:
        context = perturbation.context_for_run(run_dir)
    except perturbation.PredictionContextError as e:
        raise PredictionSelectionError(str(e)) from e
    predictions, provenance = perturbation.load_prediction(run_dir, context)
    identity = _digest(
        {
            "origin": "reference",
            "run_dir": provenance.run_dir,
            "model_id": provenance.model_id,
            "decoding": provenance.decoding,
            "source_commit": provenance.source_commit,
            "file_sha256": dict(sorted(provenance.file_sha256.items())),
            "context": context.model_dump(),
        }
    )
    return PredictionSelection(
        prediction_id=REFERENCE_ID,
        label="MYC CRISPRi knockdown, K562 cell 0 (reference run)",
        origin="reference",
        predictions=predictions,
        context=context,
        provenance=provenance,
        limitations=(perturbation.DECODER_CAVEAT,),
        identity=identity,
        prompt_variant=REFERENCE_PROMPT_VARIANT,
        # None: the released retrieval path, unchanged and reproducible.
        vocabulary=None,
        synthetic=False,
        manifest=None,
    )


def artifact_selection(
    registry: PredictionRegistry, prediction_id: str, *, allow_synthetic: bool = False
) -> PredictionSelection:
    """A registered local artifact, or ``PredictionSelectionError``.

    Every refusal from the Phase 6A loader -- unregistered, missing, invalid, changed since
    registration -- arrives here as a refusal, not as a reason to use something else.
    """
    try:
        predictions, provenance, context, manifest = registry.load(prediction_id)
    except ArtifactError as e:
        raise PredictionSelectionError(f"cannot select {prediction_id!r}: {e}") from e
    if manifest.synthetic and not allow_synthetic:
        raise PredictionSelectionError(
            f"{prediction_id!r} is a synthetic fixture and is not offered as a prediction; it "
            "is test material and must not be presented as a model output"
        )
    perturbation_label = f"{context.perturbation_type} of {context.perturbation_target}"
    return PredictionSelection(
        prediction_id=manifest.prediction_id,
        label=(
            f"{'SYNTHETIC — ' if manifest.synthetic else ''}{perturbation_label}, "
            f"{context.cell_line}"
        ),
        origin="artifact",
        predictions=predictions,
        context=context,
        provenance=provenance,
        limitations=tuple(manifest.scientific_limitations),
        identity=artifact_identity(manifest),
        prompt_variant=ARTIFACT_PROMPT_VARIANT,
        vocabulary=vocabulary_for(
            kind=manifest.perturbation.kind,
            perturbation_type=manifest.perturbation.type,
            target=manifest.perturbation.target,
            cell_line=context.cell_line,
        ),
        synthetic=manifest.synthetic,
        manifest=manifest,
    )


def select_prediction(
    prediction_id: str | None = None,
    *,
    registry_root: str | Path | None = None,
    run_dir: str | Path | None = None,
    allow_synthetic: bool = False,
) -> PredictionSelection:
    """The selected prediction. ``None`` or the reference id means the committed run.

    Naming an artifact without a registry root, or naming one the registry does not hold, is
    an error. It is never the reference prediction in disguise.
    """
    if prediction_id in (None, "", REFERENCE_ID):
        return reference_selection(run_dir)
    if registry_root is None:
        raise PredictionSelectionError(
            f"{prediction_id!r} is not the reference prediction and no registry was given; "
            "pass the registry holding it rather than falling back to MYC/K562"
        )
    return artifact_selection(
        PredictionRegistry(registry_root), prediction_id, allow_synthetic=allow_synthetic
    )


def available_selections(
    registry_root: str | Path | None = None, *, allow_synthetic: bool = False
) -> list[dict[str, str]]:
    """What a selector may offer: the reference prediction first, then registered artifacts.

    Synthetic artifacts are left out unless explicitly allowed, so a fixture cannot appear in
    a genuine prediction list even if one is registered beside real work. An artifact that no
    longer loads is listed as unavailable with the reason, never silently dropped and never
    quietly replaced.
    """
    entries = [
        {
            "prediction_id": REFERENCE_ID,
            "label": "MYC CRISPRi knockdown, K562 cell 0 (reference run)",
            "origin": "reference",
            "status": "available",
            "synthetic": "no",
        }
    ]
    if registry_root is None:
        return entries
    registry = PredictionRegistry(registry_root)
    try:
        registered = registry.list_artifacts()
    except ArtifactError as e:
        entries.append(
            {
                "prediction_id": "(registry)",
                "label": "registry index unreadable",
                "origin": "artifact",
                "status": f"unavailable: {e}",
                "synthetic": "no",
            }
        )
        return entries
    for entry in registered:
        if entry.synthetic and not allow_synthetic:
            continue
        try:
            selection = artifact_selection(
                registry, entry.prediction_id, allow_synthetic=allow_synthetic
            )
        except PredictionSelectionError as e:
            entries.append(
                {
                    "prediction_id": entry.prediction_id,
                    "label": entry.prediction_id,
                    "origin": "artifact",
                    "status": f"unavailable: {e}",
                    "synthetic": "yes" if entry.synthetic else "no",
                }
            )
            continue
        entries.append(
            {
                "prediction_id": selection.prediction_id,
                "label": selection.label,
                "origin": "artifact",
                "status": "available",
                "synthetic": "yes" if selection.synthetic else "no",
            }
        )
    return entries
