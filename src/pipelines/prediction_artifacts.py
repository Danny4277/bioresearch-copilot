"""Versioned prediction artifacts: the manifest, the registry, the validated loader.

A *prediction artifact* is a folder holding one precomputed prediction and a manifest that
says what it is. The point of the manifest is that the biology comes from the artifact and
nothing is inferred: `src/pipelines/perturbation.py` takes its experimental context from a
module constant and a default argument, so any folder loaded through it is labelled
MYC/K562. An artifact's context comes from its own manifest or the artifact does not load.

Four rules shape everything here.

**Imported artifacts are untrusted data.** Every array load sets ``allow_pickle=False``: a
pickled object array executes code on load, and the only reason the committed reference run
may be read with ``allow_pickle=True`` is that it is checksum-pinned in a committed manifest.
Paths are resolved and required to stay inside the artifact, symlinks included. Size is
checked before a file is hashed or read. Dtypes and shapes are checked before an array is
believed. Every file the loader reads must have a checksum in the manifest, and must match
it -- and a correct checksum only proves a file is the one the manifest meant, never that
its contents are usable, so the arrays are read before an artifact is registered.

**Missing biological metadata is missing, never inferred.** An optional field left out must
be named in ``metadata_not_recorded``. Silence is rejected, and so is an empty string: a
manifest with no drug concentration and no statement that none was recorded does not
validate, and neither does one whose cell line is ``""``. That includes the organism, which
has no default here -- most of this work is human, which is exactly why assuming it is the
kind of error that survives review.

**Decoded numbers say what they are.** An artifact shipping decoded values declares their
representation: log2 fold change, expression, or a residual. Nothing is converted unless the
manifest states both representations involved, and an unknown magnitude stays absent rather
than being filed under a field that means something else.

**Source files are never modified.** Nothing in this module writes to an artifact folder.
Registering an artifact replaces the registry index, outside the artifact, atomically.

What this module does *not* do: it does not change retrieval, prompts, the cache key or the
app. Those still assume one prediction; `docs/phase6a/context-assumption-audit.md` lists each
assumption and what Phase 6B must do about it.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.pipelines.schemas import (
    ExperimentContext,
    GeneLFC,
    ModelPredictions,
    PredictedGene,
    PredictionProvenance,
)

MANIFEST_SCHEMA = "perturbevidence.prediction-artifact/1"
MANIFEST_NAME = "manifest.json"
#: Field names that may be absent only if they are declared absent. ``organism`` is here
#: because a default of "human" is an inference, not a record.
OPTIONAL_BIOLOGY = (
    "control_cell_id",
    "organism",
    "drug_concentration",
    "drug_concentration_units",
    "exposure_duration",
    "exposure_duration_units",
    "dataset",
    "decoder",
    "baseline",
)
PERTURBATION_KINDS = ("genetic", "chemical", "other")
#: What a decoded array holds. There is no default: an undeclared array is not interpreted.
VALUE_REPRESENTATIONS = ("log2_fold_change", "expression", "residual")
MAX_ARRAY_BYTES = 256 * 1024 * 1024
#: Numeric kinds a decoded array may have: float, signed integer, unsigned integer.
NUMERIC_KINDS = ("f", "i", "u")


class ArtifactError(ValueError):
    """An artifact that cannot be trusted. The message says what failed, never a guess."""


def _non_blank(value: str, field: str) -> str:
    if not value or not value.strip():
        raise ValueError(f"{field} must not be blank")
    return value.strip()


# --------------------------------------------------------------------------- manifest


class ModelIdentity(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str = Field(description="Model identifier, e.g. google/cellgemma-e4b.")
    revision: str = Field(description="Exact revision. Part of the artifact's identity.")
    decoding: str = Field(description="greedy, sampled(temperature=...), etc.")
    generation_settings: dict[str, str | int | float | bool | None] = {}

    @field_validator("name", "revision", "decoding")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        return _non_blank(v, info.field_name)


class DecoderIdentity(BaseModel):
    """Which decoder produced any decoded values, and against which baseline.

    Dataset-specific on purpose: a decoder trained on one cell line's screens says nothing
    about another's, and the sign of a decoded residual is only interpretable against the
    baseline named here.
    """

    name: str
    revision: str
    files_sha256: dict[str, str] = {}
    baseline_description: str = Field(
        description="What a sign is relative to, e.g. the dataset-wide mean-shift baseline."
    )

    @field_validator("name", "revision", "baseline_description")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        return _non_blank(v, info.field_name)


class Perturbation(BaseModel):
    kind: Literal["genetic", "chemical", "other"]
    #: Free text, e.g. "CRISPRi knockdown", "small-molecule inhibition". Rendered as given.
    type: str
    target: str
    #: Chemical perturbations only. A value without units, or units without a value, is
    #: rejected: a bare number is not a concentration, and a blank unit string is not a unit.
    drug_concentration: float | None = None
    drug_concentration_units: str | None = None
    exposure_duration: float | None = None
    exposure_duration_units: str | None = None

    @field_validator("type", "target")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        return _non_blank(v, info.field_name)

    @field_validator("drug_concentration_units", "exposure_duration_units")
    @classmethod
    def _unit_filled(cls, v: str | None, info) -> str | None:
        return None if v is None else _non_blank(v, info.field_name)

    @model_validator(mode="after")
    def _units_travel_with_values(self):
        pairs = (
            ("drug_concentration", "drug_concentration_units"),
            ("exposure_duration", "exposure_duration_units"),
        )
        for value_field, unit_field in pairs:
            value, unit = getattr(self, value_field), getattr(self, unit_field)
            if (value is None) != (unit is None):
                raise ValueError(
                    f"{value_field} and {unit_field} must be given together: a quantity "
                    "without units is not a measurement"
                )
            if value is not None and not (value > 0):
                raise ValueError(f"{value_field} must be positive")
        return self


class BiologicalContext(BaseModel):
    cell_line: str
    dataset: str | None = None
    #: Which control cell the prediction is for: an index, a barcode, or an id from the
    #: source dataset. Kept as a string so a barcode is not coerced into an integer.
    control_cell_id: str | None = None
    #: No default. An unrecorded organism must be declared unrecorded.
    organism: str | None = None
    notes: str = ""

    @field_validator("cell_line")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        return _non_blank(v, info.field_name)

    @field_validator("dataset", "control_cell_id", "organism")
    @classmethod
    def _optional_filled(cls, v: str | None, info) -> str | None:
        return None if v is None else _non_blank(v, info.field_name)


class ArtifactFile(BaseModel):
    """One file the loader may read, with the digest it must have."""

    role: Literal["signed_tokens", "genes", "decoded_values", "baseline", "run_info", "other"]
    path: str = Field(description="Relative to the artifact folder. No absolute paths, no '..'.")
    sha256: str

    @field_validator("path")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        return _non_blank(v, info.field_name)

    @field_validator("sha256")
    @classmethod
    def _digest(cls, v: str) -> str:
        v = _non_blank(v, "sha256").lower()
        if len(v) != 64 or any(c not in "0123456789abcdef" for c in v):
            raise ValueError("sha256 must be 64 hexadecimal characters")
        return v


class PredictedToken(BaseModel):
    symbol: str
    direction: Literal["up", "down"]
    rank: int

    @field_validator("symbol")
    @classmethod
    def _filled(cls, v: str) -> str:
        return _non_blank(v, "symbol").upper()


class ArtifactManifest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    manifest_schema: str = MANIFEST_SCHEMA
    #: Stable, caller-chosen, unique within a registry. Not derived from the contents: the
    #: content-derived value is ``artifact_identity``, which is computed, not declared.
    prediction_id: str
    created_utc: str
    model: ModelIdentity
    perturbation: Perturbation
    context: BiologicalContext
    decoder: DecoderIdentity | None = None
    #: Signed tokens in rank order. Inline rather than in a file so that the prediction
    #: itself is covered by the manifest's own digest.
    signed_tokens: list[PredictedToken]
    #: False means signed-token-only, declared. The loader then returns genes with no
    #: magnitudes rather than inventing any.
    decoded_values_available: bool
    #: What the decoded array holds. Required when values are available, refused when they
    #: are not, so a manifest cannot describe numbers it does not ship.
    decoded_values_representation: Literal["log2_fold_change", "expression", "residual"] | None = (
        None
    )
    #: What a baseline file holds, when there is one. A residual is computed only when the
    #: values and the baseline are both expression: subtracting a baseline from a fold change
    #: is arithmetic without a meaning.
    baseline_representation: Literal["log2_fold_change", "expression", "residual"] | None = None
    files: list[ArtifactFile] = []
    source: dict[str, str] = Field(
        default_factory=dict,
        description="Where it came from: notebook, upstream revision, run folder, operator.",
    )
    scientific_limitations: list[str] = Field(
        default_factory=list,
        description="What weakens conclusions from this artifact. Rendered, never summarized.",
    )
    #: Every optional biological field deliberately absent. Explicit beats inferred.
    metadata_not_recorded: list[str] = []
    #: Marks a fixture. The app must never present one as a genuine CellGemma prediction.
    synthetic: bool = False
    synthetic_note: str = ""

    @field_validator("prediction_id", "created_utc")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        return _non_blank(v, info.field_name)

    @model_validator(mode="after")
    def _check(self):
        if self.manifest_schema != MANIFEST_SCHEMA:
            raise ValueError(
                f"unsupported manifest_schema {self.manifest_schema!r}; expected "
                f"{MANIFEST_SCHEMA!r}"
            )
        if not self.signed_tokens:
            raise ValueError("signed_tokens must not be empty")
        ranks = [t.rank for t in self.signed_tokens]
        if ranks != list(range(1, len(ranks) + 1)):
            raise ValueError("signed_tokens ranks must be 1..n in order")
        symbols = [t.symbol for t in self.signed_tokens]
        if len(set(symbols)) != len(symbols):
            raise ValueError("signed_tokens repeats a gene symbol")

        # Missing optional biology must be declared missing, not left silent.
        declared = set(self.metadata_not_recorded)
        unknown = declared - set(OPTIONAL_BIOLOGY)
        if unknown:
            raise ValueError(
                f"metadata_not_recorded names fields that are not optional biology: "
                f"{sorted(unknown)}"
            )
        absent = set()
        if self.context.dataset is None:
            absent.add("dataset")
        if self.context.control_cell_id is None:
            absent.add("control_cell_id")
        if self.context.organism is None:
            absent.add("organism")
        if self.decoder is None:
            absent.update({"decoder", "baseline"})
        if self.perturbation.kind == "chemical":
            if self.perturbation.drug_concentration is None:
                absent.update({"drug_concentration", "drug_concentration_units"})
            if self.perturbation.exposure_duration is None:
                absent.update({"exposure_duration", "exposure_duration_units"})
        undeclared = absent - declared
        if undeclared:
            raise ValueError(
                "these fields are absent but not declared in metadata_not_recorded: "
                f"{sorted(undeclared)}. State that they were not recorded rather than "
                "leaving a reader to infer a value"
            )
        # The reverse: do not claim a field is unrecorded while supplying it.
        supplied = declared - absent
        if supplied:
            raise ValueError(
                f"metadata_not_recorded claims {sorted(supplied)} is unrecorded, but the "
                "manifest supplies a value"
            )

        roles = [f.role for f in self.files]
        if self.decoded_values_available:
            for role in ("decoded_values", "genes"):
                if role not in roles:
                    raise ValueError(
                        f"decoded_values_available is true but no file has role {role!r}"
                    )
            if self.decoded_values_representation is None:
                raise ValueError(
                    "decoded_values_available is true but decoded_values_representation is "
                    f"not declared; expected one of {list(VALUE_REPRESENTATIONS)}. An "
                    "undeclared array is not interpreted"
                )
        elif self.decoded_values_representation is not None:
            raise ValueError(
                "decoded_values_representation is declared but decoded_values_available is "
                "false: the manifest describes numbers it does not ship"
            )
        if "baseline" in roles and self.baseline_representation is None:
            raise ValueError(
                "a baseline file is listed but baseline_representation is not declared"
            )
        if self.baseline_representation is not None and "baseline" not in roles:
            raise ValueError("baseline_representation is declared but no file has role 'baseline'")
        if self.synthetic and not self.synthetic_note.strip():
            raise ValueError("a synthetic artifact must say so in synthetic_note")
        return self

    @property
    def experiment_context(self) -> ExperimentContext:
        """The manifest's own biology, as the pipeline's context type.

        Unrecorded fields are rendered as "not recorded" rather than dropped, so a reader
        sees the gap instead of an apparently complete description. The dose and exposure,
        the organism, what the decoded numbers represent, and the artifact's own scientific
        limitations all travel into the notes, because the notes are what a report renders.
        """
        p = self.perturbation
        bits = [f"{p.type} of {p.target}"]
        if p.drug_concentration is not None:
            bits.append(f"at {p.drug_concentration:g} {p.drug_concentration_units}")
        elif p.kind == "chemical":
            bits.append("at a concentration that was not recorded")
        if p.exposure_duration is not None:
            bits.append(f"for {p.exposure_duration:g} {p.exposure_duration_units}")
        elif p.kind == "chemical":
            bits.append("for an exposure duration that was not recorded")

        notes: list[str] = []
        if self.synthetic:
            notes.append(f"SYNTHETIC FIXTURE — not a real prediction. {self.synthetic_note}")
        notes.append(" ".join(bits) + ".")
        notes.append(
            f"Organism: {self.context.organism}."
            if self.context.organism
            else "Organism: not recorded."
        )
        numeric_cell_id = (self.context.control_cell_id or "").lstrip("-").isdigit()
        if not numeric_cell_id:
            notes.append(f"Control cell id: {self.context.control_cell_id or 'not recorded'}.")
        if self.decoded_values_available:
            assert self.decoded_values_representation is not None  # enforced by _check
            notes.append(
                f"Decoded values are {self.decoded_values_representation.replace('_', ' ')}."
            )
        else:
            notes.append("Signed tokens only: no decoded magnitudes are available.")
        if self.context.notes:
            notes.append(self.context.notes)
        for field in sorted(set(self.metadata_not_recorded) - {"organism", "control_cell_id"}):
            notes.append(f"{field}: not recorded.")
        notes.extend(self.scientific_limitations)

        return ExperimentContext(
            cell_line=self.context.cell_line,
            dataset=self.context.dataset or "not recorded",
            perturbation_type=p.type,
            perturbation_target=p.target,
            perturbation_prompt=self.source.get("perturbation_prompt", "not recorded"),
            # The pipeline's context carries an integer index. A non-numeric control cell id
            # is kept in the notes instead of being coerced into a number it is not.
            cell_index=int(self.context.control_cell_id) if numeric_cell_id else -1,
            modality_sources=[v for k, v in sorted(self.source.items()) if v.startswith("http")],
            notes=" ".join(notes).strip(),
        )


# --------------------------------------------------------------------------- identity


def _identity_fields(manifest: ArtifactManifest) -> dict:
    p, c = manifest.perturbation, manifest.context
    return {
        "manifest_schema": manifest.manifest_schema,
        "model": {
            "name": manifest.model.name,
            "revision": manifest.model.revision,
            "decoding": manifest.model.decoding,
            "generation_settings": dict(sorted(manifest.model.generation_settings.items())),
        },
        "perturbation": {
            "kind": p.kind,
            "type": p.type,
            "target": p.target,
            "drug_concentration": p.drug_concentration,
            "drug_concentration_units": p.drug_concentration_units,
            "exposure_duration": p.exposure_duration,
            "exposure_duration_units": p.exposure_duration_units,
        },
        "context": {
            "cell_line": c.cell_line,
            "dataset": c.dataset,
            "control_cell_id": c.control_cell_id,
            "organism": c.organism,
            # The notes reach the report, so they belong in the identity: a report written
            # against one set of caveats is not the report for another.
            "notes": c.notes,
        },
        "decoder": None
        if manifest.decoder is None
        else {
            "name": manifest.decoder.name,
            "revision": manifest.decoder.revision,
            "files_sha256": dict(sorted(manifest.decoder.files_sha256.items())),
            "baseline_description": manifest.decoder.baseline_description,
        },
        "signed_tokens": [
            {"symbol": t.symbol, "direction": t.direction, "rank": t.rank}
            for t in manifest.signed_tokens
        ],
        "decoded_values_available": manifest.decoded_values_available,
        "decoded_values_representation": manifest.decoded_values_representation,
        "baseline_representation": manifest.baseline_representation,
        "files": sorted((f.role, f.path, f.sha256) for f in manifest.files),
        # Report-affecting metadata: both are rendered into the context notes.
        "scientific_limitations": list(manifest.scientific_limitations),
        "metadata_not_recorded": sorted(manifest.metadata_not_recorded),
        "synthetic": manifest.synthetic,
        "synthetic_note": manifest.synthetic_note,
    }


def artifact_identity(manifest: ArtifactManifest) -> str:
    """A stable identity over the verified contents, the model revision and the biology.

    Everything that can change a report is in it: the tokens, the file digests, what the
    decoded values represent, the full perturbation including dose and exposure, the
    biological context and its notes, the decoder, the stated limitations and the declared
    gaps. Bookkeeping that cannot change a report -- ``prediction_id``, ``created_utc``,
    ``source`` -- is deliberately left out, so the same prediction filed under two ids is
    recognised as the same prediction. ``manifest_digest`` covers the rest.

    `app/limits.prediction_version` hashes the model id, the decoding and the files, and
    **not** the biological context. Two artifacts with identical files and different declared
    biology therefore share that value, which is how a cached report for one could be served
    for the other. This identity includes the context, so they cannot collide; wiring it into
    the cache key is Phase 6B, because doing so invalidates every cached report.
    """
    return hashlib.sha256(
        json.dumps(_identity_fields(manifest), sort_keys=True).encode()
    ).hexdigest()


def manifest_digest(manifest: ArtifactManifest) -> str:
    """A digest of the **whole** manifest, for registration integrity.

    Distinct from ``artifact_identity`` on purpose. Identity answers "is this the same
    prediction?", and ignores bookkeeping by design. Integrity answers "is this the same
    manifest I registered?", and ignores nothing: a rewritten ``source`` block or a changed
    ``created_utc`` leaves the prediction identical, but the record is no longer what was
    registered, and a registry that cannot tell is not recording what it claims to.
    """
    canonical = json.dumps(manifest.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


# --------------------------------------------------------------------------- loading


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _checked_size(path: Path, relative: str) -> Path:
    """Refuse an oversized file **before** it is hashed or read into memory."""
    size = path.stat().st_size
    if size > MAX_ARRAY_BYTES:
        raise ArtifactError(
            f"{relative!r} is {size} bytes, over the {MAX_ARRAY_BYTES} byte limit; refusing "
            "to read or hash it"
        )
    return path


def _safe_member(root: Path, relative: str) -> Path:
    """``root/relative``, or ``ArtifactError``. Blocks absolute paths, ``..`` and symlinks
    that leave the artifact, including links whose target is outside it."""
    if not relative or relative != relative.strip():
        raise ArtifactError(f"invalid file path {relative!r}")
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or candidate.parts[0] == "~":
        raise ArtifactError(f"unsafe file path {relative!r}: must stay inside the artifact")
    root = root.resolve()
    target = (root / candidate).resolve()
    if not target.is_relative_to(root):
        raise ArtifactError(f"unsafe file path {relative!r}: resolves outside the artifact")
    if not target.is_file():
        raise ArtifactError(f"{relative!r} is missing from the artifact")
    return target


def _load_raw(path: Path, relative: str) -> np.ndarray:
    """``np.load`` with pickling off, failures named. The only array entry point."""
    _checked_size(path, relative)
    try:
        return np.load(path, allow_pickle=False)
    except ValueError as e:  # numpy raises ValueError for a pickled array with pickling off
        raise ArtifactError(
            f"{relative!r} could not be read without pickling ({e}); an object array is not "
            "accepted from an imported artifact"
        ) from e
    except (OSError, EOFError) as e:
        raise ArtifactError(f"{relative!r} is not a readable .npy file ({e})") from e


def _as_float64(array: np.ndarray) -> np.ndarray:
    """Widen to float64 before any arithmetic or ranking.

    Decoded values may legitimately be stored as integers, and integer arithmetic here is a
    trap in both directions. ``uint8(2) - uint8(5)`` **wraps** to 253, turning a decrease
    into a large increase; ``int8(-128)`` has no positive counterpart, so ``abs`` of it is
    still ``-128`` and ranking by magnitude puts the largest decrease last. Neither raises.
    Both produce a plausible wrong number, which is the worst failure shape for a pipeline
    whose output is read as biology, so no subtraction or ``abs`` in this module runs in the
    stored dtype.
    """
    return array.astype("float64", copy=False)


def _load_values(path: Path, relative: str) -> np.ndarray:
    """A one-dimensional numeric array, dtype and finiteness checked.

    A correct checksum proves a file is the one the manifest meant. It proves nothing about
    whether the bytes are a usable array, so both checks have to happen.
    """
    array = _load_raw(path, relative)
    if array.dtype.kind not in NUMERIC_KINDS:
        raise ArtifactError(
            f"{relative!r} has dtype {array.dtype} (kind {array.dtype.kind!r}); decoded "
            "values must be floating point or integer"
        )
    if array.ndim != 1:
        raise ArtifactError(
            f"{relative!r} has shape {array.shape}; decoded values must be one-dimensional"
        )
    if array.size == 0:
        raise ArtifactError(f"{relative!r} is empty")
    if not np.isfinite(_as_float64(array)).all():
        raise ArtifactError(f"{relative!r} contains NaN or infinity")
    return array


def _load_strings(path: Path, relative: str) -> list[str]:
    """Gene symbols from a ``.npy`` of fixed-width strings, or a UTF-8 text file.

    An object-dtype ``.npy`` is how gene names are usually stored, and it is exactly what
    pickling off refuses, so an artifact stores them as ``<U``/``|S`` or as one name a line.
    A ``|S`` array holds **bytes**, which must be decoded: ``str(b"HBZ")`` is ``"b'HBZ'"``, a
    gene symbol that matches nothing and silently drops every magnitude.
    """
    if path.suffix == ".npy":
        array = _load_raw(path, relative)
        if array.dtype.kind not in ("U", "S"):
            raise ArtifactError(
                f"{relative!r} must hold fixed-width strings (dtype <U or |S), not "
                f"{array.dtype}; object arrays need pickling, which is not accepted"
            )
        if array.ndim != 1:
            raise ArtifactError(
                f"{relative!r} has shape {array.shape}; the gene list must be one-dimensional"
            )
        if array.dtype.kind == "S":
            try:
                names = [item.decode("utf-8") for item in array.tolist()]
            except UnicodeDecodeError as e:
                raise ArtifactError(f"{relative!r} holds bytes that are not UTF-8 ({e})") from e
        else:
            names = [str(item) for item in array.tolist()]
    else:
        _checked_size(path, relative)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as e:
            raise ArtifactError(f"{relative!r} is not UTF-8 text ({e})") from e
        names = [line.strip() for line in text.splitlines() if line.strip()]
    if not names:
        raise ArtifactError(f"{relative!r} holds no gene names")
    names = [name.strip().upper() for name in names]
    if any(not name for name in names):
        raise ArtifactError(f"{relative!r} holds a blank gene name")
    return names


def verify_files(root: Path, manifest: ArtifactManifest) -> dict[str, Path]:
    """``role -> path`` for every file in the manifest, each size- and digest-checked.

    A file with no checksum never reaches this function: the manifest schema requires a
    64-character hexadecimal digest. Size is checked before hashing, so an oversized file is
    refused without being read.
    """
    resolved: dict[str, Path] = {}
    for entry in manifest.files:
        path = _checked_size(_safe_member(root, entry.path), entry.path)
        actual = _sha256(path)
        if actual != entry.sha256:
            raise ArtifactError(
                f"checksum mismatch for {entry.path!r}: manifest says {entry.sha256[:12]}…, "
                f"file is {actual[:12]}…"
            )
        if entry.role in resolved and entry.role != "other":
            raise ArtifactError(f"two files claim the role {entry.role!r}")
        resolved[entry.role] = path
    return resolved


def read_manifest(root: str | Path) -> ArtifactManifest:
    root = Path(root).resolve()
    path = root / MANIFEST_NAME
    # The manifest gets the same path treatment as the files it names: a symlinked
    # manifest.json pointing out of the artifact is how someone supplies the rules.
    if path.is_symlink() and not path.resolve().is_relative_to(root):
        raise ArtifactError(f"{MANIFEST_NAME} is a symlink pointing outside the artifact")
    try:
        _checked_size(path, MANIFEST_NAME)
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ArtifactError(f"{root} has no {MANIFEST_NAME}") from e
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ArtifactError(f"{path} is not readable JSON: {e}") from e
    if not isinstance(data, dict):
        raise ArtifactError(f"{path} must contain a JSON object")
    try:
        return ArtifactManifest.model_validate(data)
    except Exception as e:  # pydantic ValidationError, or a validator's ValueError
        raise ArtifactError(f"{path} is not a valid artifact manifest: {e}") from e


def load_artifact(
    root: str | Path, *, top_lfc: int = 10
) -> tuple[ModelPredictions, PredictionProvenance, ExperimentContext, ArtifactManifest]:
    """Load one artifact: predictions, provenance, **its own** context, and its manifest.

    There is no ``context`` parameter, and that is the design: a caller cannot label an
    artifact with biology it does not declare.
    """
    root = Path(root).resolve()
    manifest = read_manifest(root)
    files = verify_files(root, manifest)

    lfc_by_symbol: dict[str, float] = {}
    residual_by_symbol: dict[str, float] = {}
    top: list[GeneLFC] = []
    if manifest.decoded_values_available:
        genes = _load_strings(files["genes"], "genes")
        values = _load_values(files["decoded_values"], "decoded_values")
        if len(genes) != values.shape[0]:
            raise ArtifactError(
                f"gene dimension mismatch: {len(genes)} gene names, {values.shape[0]} decoded "
                "values"
            )
        if len(set(genes)) != len(genes):
            raise ArtifactError("the gene list repeats a symbol")
        # Widened once, here: every magnitude, subtraction and ranking below is float64.
        wide = _as_float64(values)
        by_symbol = dict(zip(genes, (float(v) for v in wide.tolist()), strict=True))

        # The numbers are what the manifest says they are. Nothing is converted unless the
        # manifest states both representations, and an unconverted magnitude is left absent
        # rather than filed under a field that means something else. ``lfc`` is a log2 fold
        # change; an expression level is not one, and neither is a residual.
        representation = manifest.decoded_values_representation
        if representation == "log2_fold_change":
            lfc_by_symbol = by_symbol
            order = np.argsort(-np.abs(wide), kind="stable")[:top_lfc]
            top = [GeneLFC(symbol=genes[i], lfc=float(wide[i])) for i in order]
        elif representation == "residual":
            residual_by_symbol = by_symbol
        elif representation == "expression" and "baseline" in files:
            if manifest.baseline_representation != "expression":
                raise ArtifactError(
                    "decoded values are expression but the baseline is "
                    f"{manifest.baseline_representation!r}; a residual needs both in the "
                    "same representation"
                )
            baseline = _load_values(files["baseline"], "baseline")
            if baseline.shape != values.shape:
                raise ArtifactError(
                    f"baseline shape {baseline.shape} does not match decoded_values {values.shape}"
                )
            # float64 on both sides: unsigned subtraction must go negative, not wrap.
            residuals = wide - _as_float64(baseline)
            if not np.isfinite(residuals).all():
                raise ArtifactError(
                    "subtracting the baseline produced a non-finite residual; the values and "
                    "the baseline are not usable together"
                )
            residual_by_symbol = dict(
                zip(genes, (float(v) for v in residuals.tolist()), strict=True)
            )
        # Expression with no baseline: an absolute level, so no residual and no fold change.

    up: list[PredictedGene] = []
    down: list[PredictedGene] = []
    for token in manifest.signed_tokens:
        gene = PredictedGene(
            symbol=token.symbol,
            direction=token.direction,
            rank=token.rank,
            # Absent magnitudes stay None. Nothing is estimated from the rank.
            lfc=lfc_by_symbol.get(token.symbol),
            residual=residual_by_symbol.get(token.symbol),
        )
        (up if token.direction == "up" else down).append(gene)

    generated = " ".join(
        ("+" if t.direction == "up" else "-") + t.symbol for t in manifest.signed_tokens
    )
    if manifest.decoder is not None:
        reference = manifest.decoder.baseline_description
    else:
        reference = (
            "No decoder is recorded for this artifact; a token's sign has no stated numeric "
            "reference."
        )
    predictions = ModelPredictions(
        source=(
            f"{'SYNTHETIC FIXTURE: ' if manifest.synthetic else ''}"
            f"{manifest.model.name} rev {manifest.model.revision[:12]}, "
            f"precomputed artifact {manifest.prediction_id}"
        ),
        direction_reference=reference,
        generated_text=generated,
        up=up,
        down=down,
        top_abs_lfc=top,
    )
    settings = manifest.model.generation_settings
    provenance = PredictionProvenance(
        source="precomputed",
        run_dir=manifest.source.get("run_dir", root.name),
        model_id=manifest.model.name,
        accelerator=manifest.source.get("accelerator", "not recorded"),
        framework=manifest.source.get("framework", "not recorded"),
        decoding=manifest.model.decoding,
        max_new_tokens=(
            int(settings["max_new_tokens"])
            if isinstance(settings.get("max_new_tokens"), int | float)
            else None
        ),
        source_commit=manifest.source.get("source_commit"),
        # Not False: nothing here verifies repository history for an imported artifact, and
        # "not modified since its commit" is a claim about history. Unknown stays unknown.
        modified_since_commit=None,
        file_sha256={entry.path: entry.sha256 for entry in manifest.files},
    )
    return predictions, provenance, manifest.experiment_context, manifest


# --------------------------------------------------------------------------- registry


class RegistryEntry(BaseModel):
    prediction_id: str
    path: str
    #: "Is this the same prediction?" -- contents, model revision, biology, caveats.
    identity: str
    #: "Is this the same manifest file?" -- everything, bookkeeping included.
    manifest_sha256: str
    registered_utc: str
    synthetic: bool


class PredictionRegistry:
    """Authorized local artifacts, listed in an index beside them.

    Only local folders: nothing here fetches anything. Registration validates an artifact by
    **loading it**, then records a path, a content identity and a manifest digest; it copies
    nothing and writes nothing into the artifact.
    """

    INDEX_NAME = "registry.json"

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.index_path = self.root / self.INDEX_NAME

    def _checked_index_path(self) -> Path:
        """The index path, or ``ArtifactError`` if it is a symlink leaving the registry.

        The artifact's files and its manifest are contained; the index was not. A symlinked
        ``registry.json`` would have the atomic replace land on a path the registry does not
        own -- a write outside the root by way of a file the root appears to hold.
        """
        if self.index_path.is_symlink() and not self.index_path.resolve().is_relative_to(self.root):
            raise ArtifactError(
                f"{self.INDEX_NAME} is a symlink pointing outside the registry root; refusing "
                "to read or replace it"
            )
        return self.index_path

    # -- index ------------------------------------------------------------------
    def _read_index(self) -> dict[str, RegistryEntry]:
        index_path = self._checked_index_path()
        if not index_path.is_file():
            return {}
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ArtifactError(f"{self.index_path} is not readable JSON: {e}") from e
        entries: dict[str, RegistryEntry] = {}
        for raw in data.get("artifacts", []):
            entry = RegistryEntry.model_validate(raw)
            if entry.prediction_id in entries:
                raise ArtifactError(
                    f"the registry index lists {entry.prediction_id!r} twice; refusing to "
                    "guess which one is meant"
                )
            entries[entry.prediction_id] = entry
        return entries

    def _write_index(self, entries: dict[str, RegistryEntry]) -> None:
        """Replace the index atomically: a half-written index is a registry that lists
        artifacts it cannot load, or loses ones it could."""
        self.root.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "perturbevidence.prediction-registry/1",
            "about": (
                "Authorized local prediction artifacts. Paths are relative to this file. "
                "Registration never copies or modifies an artifact."
            ),
            "artifacts": [entries[k].model_dump() for k in sorted(entries)],
        }
        index_path = self._checked_index_path()
        # A securely created temporary file in the registry root: mkstemp opens with
        # O_CREAT|O_EXCL, so a pre-planted symlink at a predictable ".tmp" name is refused
        # rather than followed, and the name cannot be guessed and raced.
        handle, tmp_name = tempfile.mkstemp(
            dir=self.root, prefix=self.INDEX_NAME + ".", suffix=".tmp"
        )
        tmp = Path(tmp_name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, indent=2) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, index_path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    # -- operations -------------------------------------------------------------
    def list_artifacts(self) -> list[RegistryEntry]:
        entries = self._read_index()
        return [entries[k] for k in sorted(entries)]

    def resolve(self, prediction_id: str) -> Path:
        entries = self._read_index()
        if prediction_id not in entries:
            raise ArtifactError(
                f"{prediction_id!r} is not a registered artifact; registered: "
                f"{sorted(entries) or 'none'}"
            )
        return _safe_member(self.root, entries[prediction_id].path).parent

    def register(self, path: str | Path, *, registered_utc: str) -> RegistryEntry:
        """Validate an artifact **by loading it**, then add it to the index.

        Reading the manifest and checking the digests is not enough. A correctly checksummed
        file can still hold a string array where numbers belong, a two-dimensional gene list,
        a gene list of the wrong length, or values that are not finite -- and those surface
        only when the arrays are actually read. A registry that lists an artifact nobody can
        load is worse than one that refused it, so the full load runs first.

        The artifact must sit inside the registry root: registering a path elsewhere would
        make the index a list of arbitrary filesystem locations.
        """
        folder = Path(path).resolve()
        if not folder.is_dir():
            raise ArtifactError(f"{path} is not a directory")
        if not folder.is_relative_to(self.root):
            raise ArtifactError(
                f"{path} is outside the registry root {self.root}; artifacts are registered "
                "where they live"
            )
        _, _, _, manifest = load_artifact(folder)
        identity = artifact_identity(manifest)

        entries = self._read_index()
        existing = entries.get(manifest.prediction_id)
        if existing is not None:
            raise ArtifactError(
                f"prediction_id {manifest.prediction_id!r} is already registered at "
                f"{existing.path}; ids are unique within a registry"
            )
        clash = next((e for e in entries.values() if e.identity == identity), None)
        if clash is not None:
            raise ArtifactError(
                f"this artifact has the same identity as {clash.prediction_id!r}: same "
                "contents, model revision and biological context"
            )
        rel = (folder / MANIFEST_NAME).relative_to(self.root).as_posix()
        entry = RegistryEntry(
            prediction_id=manifest.prediction_id,
            path=rel,
            identity=identity,
            manifest_sha256=manifest_digest(manifest),
            registered_utc=registered_utc,
            synthetic=manifest.synthetic,
        )
        entries[entry.prediction_id] = entry
        self._write_index(entries)
        return entry

    def load(self, prediction_id: str, *, top_lfc: int = 10):
        """Load a registered artifact, re-verifying both recorded digests.

        Identity catches a changed prediction; the manifest digest catches a changed
        manifest, which is not the same thing: rewriting ``source`` or ``created_utc`` leaves
        the prediction identical and the record wrong.
        """
        folder = self.resolve(prediction_id)
        loaded = load_artifact(folder, top_lfc=top_lfc)
        entry = self._read_index()[prediction_id]
        actual_identity = artifact_identity(loaded[3])
        if actual_identity != entry.identity:
            raise ArtifactError(
                f"{prediction_id!r} no longer matches the identity it was registered with "
                f"({entry.identity[:12]}… vs {actual_identity[:12]}…); the prediction, its "
                "context or its files changed since registration"
            )
        actual_manifest = manifest_digest(loaded[3])
        if actual_manifest != entry.manifest_sha256:
            raise ArtifactError(
                f"{prediction_id!r}'s manifest changed since registration "
                f"({entry.manifest_sha256[:12]}… vs {actual_manifest[:12]}…); the prediction "
                "is unchanged, but the record is not what was registered"
            )
        return loaded
