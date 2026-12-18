"""Versioned prediction artifacts: the manifest, the registry, the validated loader.

A *prediction artifact* is a folder holding one precomputed prediction and a manifest that
says what it is. The point of the manifest is that the biology comes from the artifact and
nothing is inferred: `src/pipelines/perturbation.py` takes its experimental context from a
module constant and a default argument, so any folder loaded through it is labelled
MYC/K562. An artifact's context comes from its own manifest or the artifact does not load.

Three rules shape everything here.

**Imported artifacts are untrusted data.** Every array load is ``allow_pickle=False``: a
pickled object array executes code on load, and the only reason the committed reference run
may be read with ``allow_pickle=True`` is that it is checksum-pinned in a committed manifest.
Paths are resolved and required to stay inside the registry root, symlinks included. Every
file the loader reads must have a checksum in the manifest, and must match it.

**Missing biological metadata is missing, never inferred.** An optional field left out must
be named in ``metadata_not_recorded``. Silence is rejected: a manifest with no drug
concentration and no statement that it was not recorded does not validate. The distinction
between "this was a 10 µM exposure" and "nobody wrote down the concentration" survives into
the report rather than being quietly filled in.

**Source files are never modified.** Nothing in this module writes to an artifact folder.
Registering an artifact writes one line to the registry index, outside the artifact.

What this module does *not* do: it does not change retrieval, prompts, the cache key or the
app. Those still assume one prediction; `docs/phase6a/context-assumption-audit.md` lists each
assumption and what Phase 6B must do about it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.pipelines.schemas import (
    ExperimentContext,
    GeneLFC,
    ModelPredictions,
    PredictedGene,
    PredictionProvenance,
)

MANIFEST_SCHEMA = "perturbevidence.prediction-artifact/1"
MANIFEST_NAME = "manifest.json"
#: Field names that may be absent only if they are declared absent.
OPTIONAL_BIOLOGY = (
    "control_cell_id",
    "drug_concentration",
    "drug_concentration_units",
    "exposure_duration",
    "exposure_duration_units",
    "dataset",
    "decoder",
    "baseline",
)
PERTURBATION_KINDS = ("genetic", "chemical", "other")
MAX_ARRAY_BYTES = 256 * 1024 * 1024


class ArtifactError(ValueError):
    """An artifact that cannot be trusted. The message says what failed, never a guess."""


# --------------------------------------------------------------------------- manifest


class ModelIdentity(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str = Field(description="Model identifier, e.g. google/cellgemma-e4b.")
    revision: str = Field(description="Exact revision. Part of the artifact's identity.")
    decoding: str = Field(description="greedy, sampled(temperature=...), etc.")
    generation_settings: dict[str, str | int | float | bool | None] = {}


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


class Perturbation(BaseModel):
    kind: Literal["genetic", "chemical", "other"]
    #: Free text, e.g. "CRISPRi knockdown", "small-molecule inhibition". Rendered as given.
    type: str
    target: str
    #: Chemical perturbations only. A value without units, or units without a value, is
    #: rejected: a bare number is not a concentration.
    drug_concentration: float | None = None
    drug_concentration_units: str | None = None
    exposure_duration: float | None = None
    exposure_duration_units: str | None = None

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
    organism: str = "human"
    notes: str = ""


class ArtifactFile(BaseModel):
    """One file the loader may read, with the digest it must have."""

    role: Literal["signed_tokens", "genes", "decoded_values", "baseline", "run_info", "other"]
    path: str = Field(description="Relative to the artifact folder. No absolute paths, no '..'.")
    sha256: str


class PredictedToken(BaseModel):
    symbol: str
    direction: Literal["up", "down"]
    rank: int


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

    @model_validator(mode="after")
    def _check(self):
        if self.manifest_schema != MANIFEST_SCHEMA:
            raise ValueError(
                f"unsupported manifest_schema {self.manifest_schema!r}; expected "
                f"{MANIFEST_SCHEMA!r}"
            )
        if not self.prediction_id.strip():
            raise ValueError("prediction_id must not be empty")
        if not self.signed_tokens:
            raise ValueError("signed_tokens must not be empty")
        ranks = [t.rank for t in self.signed_tokens]
        if ranks != list(range(1, len(ranks) + 1)):
            raise ValueError("signed_tokens ranks must be 1..n in order")
        symbols = [t.symbol.upper() for t in self.signed_tokens]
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
        if self.synthetic and not self.synthetic_note.strip():
            raise ValueError("a synthetic artifact must say so in synthetic_note")
        return self

    @property
    def experiment_context(self) -> ExperimentContext:
        """The manifest's own biology, as the pipeline's context type.

        Unrecorded fields are rendered as "not recorded" rather than dropped, so a reader
        sees the gap instead of an apparently complete description.
        """
        p = self.perturbation
        bits = [f"{p.type} of {p.target}"]
        if p.drug_concentration is not None:
            bits.append(f"{p.drug_concentration:g} {p.drug_concentration_units}")
        elif p.kind == "chemical":
            bits.append("concentration not recorded")
        if p.exposure_duration is not None:
            bits.append(f"for {p.exposure_duration:g} {p.exposure_duration_units}")
        elif p.kind == "chemical":
            bits.append("exposure duration not recorded")
        notes = [self.context.notes] if self.context.notes else []
        if self.synthetic:
            notes.insert(0, f"SYNTHETIC FIXTURE — not a real prediction. {self.synthetic_note}")
        for field in sorted(self.metadata_not_recorded):
            notes.append(f"{field}: not recorded.")
        return ExperimentContext(
            cell_line=self.context.cell_line,
            dataset=self.context.dataset or "not recorded",
            perturbation_type=p.type,
            perturbation_target=p.target,
            perturbation_prompt=self.source.get("perturbation_prompt", "not recorded"),
            # The pipeline's context carries an integer index. A non-numeric control cell id
            # is kept in the notes instead of being coerced into a number it is not.
            cell_index=int(self.context.control_cell_id)
            if (self.context.control_cell_id or "").lstrip("-").isdigit()
            else -1,
            modality_sources=[v for k, v in sorted(self.source.items()) if v.startswith("http")],
            notes=" ".join(
                [
                    *notes,
                    ""
                    if (self.context.control_cell_id or "").lstrip("-").isdigit()
                    else f"Control cell id: {self.context.control_cell_id or 'not recorded'}.",
                ]
            ).strip(),
        )


# --------------------------------------------------------------------------- identity


def artifact_identity(manifest: ArtifactManifest) -> str:
    """A stable identity over the verified contents, the model revision and the biology.

    `app/limits.prediction_version` hashes the model id, the decoding and the files, and
    **not** the biological context. Two artifacts with identical files and different declared
    biology therefore share that value, which is how a cached report for one could be served
    for the other. This identity includes the context, so they cannot collide; wiring it into
    the cache key is Phase 6B, because doing so invalidates every cached report.
    """
    p, c = manifest.perturbation, manifest.context
    fields = {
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
            {"symbol": t.symbol.upper(), "direction": t.direction, "rank": t.rank}
            for t in manifest.signed_tokens
        ],
        "decoded_values_available": manifest.decoded_values_available,
        "files": sorted((f.role, f.path, f.sha256) for f in manifest.files),
        "synthetic": manifest.synthetic,
    }
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


# --------------------------------------------------------------------------- loading


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    try:
        return np.load(path, allow_pickle=False)
    except ValueError as e:  # numpy raises ValueError for a pickled array with pickling off
        raise ArtifactError(
            f"{relative!r} could not be read without pickling ({e}); an object array is not "
            "accepted from an imported artifact"
        ) from e
    except (OSError, EOFError) as e:
        raise ArtifactError(f"{relative!r} is not a readable .npy file ({e})") from e


def _load_array(path: Path, relative: str) -> np.ndarray:
    """A numeric array from the artifact, size- and finiteness-checked.

    Pickling an imported file open is arbitrary code execution at load time, so every load
    goes through ``_load_raw``; a test parses this module and asserts that no ``np.load``
    call in it enables pickling.
    """
    if path.stat().st_size > MAX_ARRAY_BYTES:
        raise ArtifactError(f"{relative!r} is larger than the {MAX_ARRAY_BYTES} byte limit")
    array = _load_raw(path, relative)
    if array.dtype == object:
        raise ArtifactError(f"{relative!r} is an object array")
    if not np.isfinite(array.astype("float64", copy=False)).all() if array.size else False:
        raise ArtifactError(f"{relative!r} contains NaN or infinity")
    return array


def _load_strings(path: Path, relative: str) -> list[str]:
    """Gene symbols from a ``.npy`` of fixed-width strings, or a UTF-8 text file.

    An object-dtype ``.npy`` is how gene names are usually stored, and it is exactly what
    pickling off refuses, so an artifact stores them as ``<U``/``|S`` or as one name a line.
    """
    if path.suffix == ".npy":
        array = _load_raw(path, relative)
        if array.dtype.kind not in ("U", "S"):
            raise ArtifactError(
                f"{relative!r} must hold fixed-width strings (dtype <U or |S), not "
                f"{array.dtype}; object arrays need pickling, which is not accepted"
            )
        names = [str(x) for x in array.tolist()]
    else:
        names = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
        names = [n for n in names if n]
    if not names:
        raise ArtifactError(f"{relative!r} holds no gene names")
    return [n.upper() for n in names]


def verify_files(root: Path, manifest: ArtifactManifest) -> dict[str, Path]:
    """``role -> path`` for every file in the manifest, each digest checked.

    A file with no checksum never reaches this function: the manifest schema requires one.
    """
    resolved: dict[str, Path] = {}
    for entry in manifest.files:
        path = _safe_member(root, entry.path)
        if not entry.sha256 or len(entry.sha256) != 64:
            raise ArtifactError(f"{entry.path!r} has no usable sha256 in the manifest")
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
    root = Path(root)
    path = root / MANIFEST_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ArtifactError(f"{root} has no {MANIFEST_NAME}") from e
    except (OSError, json.JSONDecodeError) as e:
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
        values = _load_array(files["decoded_values"], "decoded_values")
        if values.ndim != 1:
            raise ArtifactError(f"decoded_values must be one-dimensional, got shape {values.shape}")
        if len(genes) != values.shape[0]:
            raise ArtifactError(
                f"gene dimension mismatch: {len(genes)} gene names, {values.shape[0]} decoded "
                "values"
            )
        if len(set(genes)) != len(genes):
            raise ArtifactError("the gene list repeats a symbol")
        lfc_by_symbol = {g: float(v) for g, v in zip(genes, values.tolist(), strict=True)}
        if "baseline" in files:
            baseline = _load_array(files["baseline"], "baseline")
            if baseline.shape != values.shape:
                raise ArtifactError(
                    f"baseline shape {baseline.shape} does not match decoded_values {values.shape}"
                )
            residual_by_symbol = {
                g: float(v) for g, v in zip(genes, (values - baseline).tolist(), strict=True)
            }
        order = np.argsort(-np.abs(values), kind="stable")[:top_lfc]
        top = [GeneLFC(symbol=genes[i], lfc=float(values[i])) for i in order]

    up: list[PredictedGene] = []
    down: list[PredictedGene] = []
    for token in manifest.signed_tokens:
        symbol = token.symbol.upper()
        gene = PredictedGene(
            symbol=symbol,
            direction=token.direction,
            rank=token.rank,
            # Absent decoded values stay None. Nothing is estimated from the rank.
            lfc=lfc_by_symbol.get(symbol),
            residual=residual_by_symbol.get(symbol),
        )
        (up if token.direction == "up" else down).append(gene)

    generated = " ".join(
        ("+" if t.direction == "up" else "-") + t.symbol.upper() for t in manifest.signed_tokens
    )
    predictions = ModelPredictions(
        source=(
            f"{'SYNTHETIC FIXTURE: ' if manifest.synthetic else ''}"
            f"{manifest.model.name} rev {manifest.model.revision[:12]}, "
            f"precomputed artifact {manifest.prediction_id}"
        ),
        direction_reference=(
            manifest.decoder.baseline_description
            if manifest.decoder
            else "No decoder is recorded for this artifact; a token's sign has no stated "
            "numeric reference."
        ),
        generated_text=generated,
        up=up,
        down=down,
        top_abs_lfc=top,
    )
    provenance = PredictionProvenance(
        source="precomputed",
        run_dir=manifest.source.get("run_dir", str(root.name)),
        model_id=manifest.model.name,
        accelerator=manifest.source.get("accelerator", "not recorded"),
        framework=manifest.source.get("framework", "not recorded"),
        decoding=manifest.model.decoding,
        max_new_tokens=(
            int(manifest.model.generation_settings["max_new_tokens"])
            if isinstance(manifest.model.generation_settings.get("max_new_tokens"), int | float)
            else None
        ),
        source_commit=manifest.source.get("source_commit"),
        modified_since_commit=False,
        file_sha256={entry.path: entry.sha256 for entry in manifest.files},
    )
    return predictions, provenance, manifest.experiment_context, manifest


# --------------------------------------------------------------------------- registry


class RegistryEntry(BaseModel):
    prediction_id: str
    path: str
    identity: str
    registered_utc: str
    synthetic: bool


class PredictionRegistry:
    """Authorized local artifacts, listed in an index beside them.

    Only local folders: nothing here fetches anything. Registration records a path and the
    identity computed from the verified manifest; it copies nothing and writes nothing into
    the artifact.
    """

    INDEX_NAME = "registry.json"

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.index_path = self.root / self.INDEX_NAME

    # -- index ------------------------------------------------------------------
    def _read_index(self) -> dict[str, RegistryEntry]:
        if not self.index_path.is_file():
            return {}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ArtifactError(f"{self.index_path} is not readable JSON: {e}") from e
        entries = {}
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
        self.root.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "perturbevidence.prediction-registry/1",
            "about": (
                "Authorized local prediction artifacts. Paths are relative to this file. "
                "Registration never copies or modifies an artifact."
            ),
            "artifacts": [entries[k].model_dump() for k in sorted(entries)],
        }
        self.index_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    # -- operations -------------------------------------------------------------
    def list_artifacts(self) -> list[RegistryEntry]:
        return [self._read_index()[k] for k in sorted(self._read_index())]

    def resolve(self, prediction_id: str) -> Path:
        entries = self._read_index()
        if prediction_id not in entries:
            raise ArtifactError(
                f"{prediction_id!r} is not a registered artifact; registered: "
                f"{sorted(entries) or 'none'}"
            )
        return _safe_member(self.root, entries[prediction_id].path).parent

    def register(self, path: str | Path, *, registered_utc: str) -> RegistryEntry:
        """Validate an artifact and add it to the index. Nothing is written to the artifact.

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
        manifest = read_manifest(folder)
        verify_files(folder, manifest)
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
            registered_utc=registered_utc,
            synthetic=manifest.synthetic,
        )
        entries[entry.prediction_id] = entry
        self._write_index(entries)
        return entry

    def load(self, prediction_id: str, *, top_lfc: int = 10):
        """Load a registered artifact, re-verifying it: the index records an identity, and a
        file that changed after registration must not load as if it had not."""
        folder = self.resolve(prediction_id)
        loaded = load_artifact(folder, top_lfc=top_lfc)
        recorded = self._read_index()[prediction_id].identity
        actual = artifact_identity(loaded[3])
        if actual != recorded:
            raise ArtifactError(
                f"{prediction_id!r} no longer matches the identity it was registered with "
                f"({recorded[:12]}… vs {actual[:12]}…); the manifest changed since "
                "registration"
            )
        return loaded
