# Prediction artifact manifest — `perturbevidence.prediction-artifact/1`

One prediction per folder, with a `manifest.json` that says what it is. The manifest is the
artifact's only source of biology: `src/pipelines/prediction_artifacts.load_artifact` takes
**no** `context` argument, so a caller cannot label an artifact with biology it does not
declare. (`src/pipelines/perturbation.load_prediction` does take one, defaulting to
MYC/K562, which is why any folder passed to it is labelled MYC/K562. That is the assumption
this format exists to remove.)

## Required fields

| Field | Meaning |
|---|---|
| `manifest_schema` | Exactly `perturbevidence.prediction-artifact/1`. Any other value is refused, not migrated |
| `prediction_id` | Stable, caller-chosen, unique within a registry. **Not** content-derived — the content-derived value is `artifact_identity`, which is computed |
| `created_utc` | When the artifact was assembled |
| `model.name`, `model.revision`, `model.decoding` | Which model, which exact revision, how it was sampled. The revision is part of the identity |
| `model.generation_settings` | Token budget, temperature, whatever the run set |
| `perturbation.kind` | `genetic`, `chemical` or `other` |
| `perturbation.type` | Free text as it should be rendered: "CRISPRi knockdown", "small-molecule inhibition" |
| `perturbation.target` | Gene, compound, or whatever was perturbed |
| `context.cell_line` | Required: there is no default cell line |
| `context.organism` | Defaults to `human`, stated rather than assumed |
| `signed_tokens` | The prediction: `symbol`, `direction`, `rank`, ranks exactly `1..n`, no repeats. Inline, so the manifest's own digest covers the prediction itself |
| `decoded_values_available` | `false` means signed-token-only, **declared** |
| `metadata_not_recorded` | Every optional biological field deliberately absent |

## Optional, and what "optional" means here

`context.dataset`, `context.control_cell_id`, `decoder`, and — for a chemical perturbation —
`drug_concentration`, `drug_concentration_units`, `exposure_duration`,
`exposure_duration_units`.

**An optional field that is absent must be named in `metadata_not_recorded`.** A manifest
with no drug concentration and no statement that none was recorded does not validate. The
reverse is also refused: naming a field there while supplying a value. The distinction
between *this was a 0.5 µM exposure* and *nobody wrote down the concentration* is a
scientific distinction, and the format keeps it rather than letting a reader fill the gap.
Unrecorded fields are rendered as "not recorded" in the context notes, where a report will
carry them.

A quantity and its units travel together: a concentration without units is refused, because
a bare number is not a measurement.

`control_cell_id` is a **string**, so a barcode or a named vehicle control (`DMSO-control-7`)
is not coerced into an integer. The pipeline's `ExperimentContext.cell_index` is an integer,
so a non-numeric id becomes `-1` there and the real id goes into the notes — a visible
compromise, not a silent cast. Phase 6B should widen that field.

## Files

Each entry has a `role` (`signed_tokens`, `genes`, `decoded_values`, `baseline`, `run_info`,
`other`), a `path` relative to the artifact folder, and a `sha256`. Every file the loader
reads must be listed, and must match its digest.

`decoded_values_available: true` requires both a `genes` and a `decoded_values` file. Gene
names are stored as **fixed-width strings** (`<U`/`|S`) or one per line in a text file, never
an object array: an object `.npy` loads only with pickling, and pickling an imported file is
arbitrary code execution. A `baseline` file, when present, must match the decoded values'
shape, and the decoder's `baseline_description` is what a sign means — per decoder, per
dataset, never assumed.

## Identity

`artifact_identity(manifest)` is a sha256 over the schema, the model name, revision, decoding
and settings, the full perturbation (dose and exposure included), the biological context, the
decoder identity, the signed tokens, the decoded-values flag, the file digests, and the
synthetic flag.

It exists because `app/limits.prediction_version` hashes the model id, the decoding, the
commit and the file digests, and **no biology at all**. Two artifacts with identical files and
different declared cell lines collide there — demonstrated in
`tests/test_phase6a_artifacts.py::test_the_existing_cache_key_cannot_tell_two_contexts_apart`,
which also shows `artifact_identity` separating them. Wiring it into the cache key is Phase
6B, because the change invalidates every cached report.

A registry refuses a second artifact with the same identity: same contents, same model
revision, same biology is the same prediction under another name.

## Synthetic artifacts

`synthetic: true` requires a non-empty `synthetic_note`. A synthetic artifact's predictions
carry `SYNTHETIC FIXTURE:` in `ModelPredictions.source` and the same warning at the front of
the context notes, so it cannot be presented as a real prediction anywhere downstream. The
fixtures in `scripts/phase6a_fixtures.py` are written on demand into a caller-supplied
directory and are **not committed as data**, so no synthetic `.npy` sits in the repository.

## What validation refuses

Unsupported schema; unreadable JSON; an empty or duplicate `prediction_id`; empty
`signed_tokens`; ranks that are not `1..n`; a repeated symbol; undeclared missing metadata; a
field claimed unrecorded but supplied; a quantity without units; absent checksums; checksum
mismatches; missing files; absolute paths, `..` segments and symlinks leaving the artifact;
object-dtype arrays; arrays over 256 MiB; non-finite values; a gene list whose length differs
from the decoded values; two files claiming one role; `decoded_values_available: true` with no
such file; a synthetic artifact with no note; and a registered artifact whose manifest changed
after registration.
