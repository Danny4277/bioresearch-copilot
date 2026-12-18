# Importing a verified prediction artifact

For someone who has a precomputed prediction and wants it loadable here. Everything is local
and offline: nothing in this path fetches, uploads or runs a model.

## 1. Lay out the folder

```
my-registry/
  my-prediction/
    manifest.json
    genes.npy            # fixed-width strings, not an object array
    decoded_values.npy   # optional
    baseline.npy         # optional, same shape as decoded_values
```

The artifact lives inside the registry root. Registration records where it is; it copies
nothing and writes nothing into the artifact.

## 2. Write the manifest

`docs/phase6a/manifest-spec.md` has every field. The three that cause the most trouble:

- **`metadata_not_recorded`.** Anything optional you are leaving out goes in this list. Leaving
  a field silently absent is refused, because silence reads as "not applicable" and absence
  usually means "nobody wrote it down".
- **`decoded_values_available`.** Set it to `false` if you have only signed tokens. The loader
  then returns genes with `lfc=None`, and nothing estimates a magnitude from a rank.
- **`decoded_values_representation`.** If you do ship values, say what they are:
  `log2_fold_change`, `expression` or `residual`. There is no default, because guessing wrong
  turns an absolute expression level into a reported fold change. A baseline is subtracted
  only when the values and the baseline are both `expression`, and only then does `residual`
  get filled.
- **The organism.** It has no default either. State it, or list `organism` in
  `metadata_not_recorded`.
- **Gene arrays.** `np.save(path, np.array(genes, dtype="<U16"))`, one-dimensional. An object
  array needs pickling to load, pickling executes code, and the loader refuses it rather than
  making an exception for a file you say is fine. `|S` bytes work too and are decoded as
  UTF-8.

Checksums, for every file you list:

```bash
python -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" genes.npy
```

## 3. Register and load

```python
from src.pipelines.prediction_artifacts import PredictionRegistry

registry = PredictionRegistry("my-registry")
registry.register("my-registry/my-prediction", registered_utc="2026-12-17T00:00:00Z")
predictions, provenance, context, manifest = registry.load("my-prediction")
```

`context` comes from your manifest. There is no `context` argument to pass and no default to
fall back to. `register` **loads** the artifact before writing anything, so a malformed array
is refused at registration rather than at first use.

## 4. What will reject your artifact

Every check and its message is in the spec's last section. In short: a digest that does not
match, a file that is missing, a path that leaves the folder, an object array, a string array
where numbers belong, a gene list of the wrong length or shape, an undeclared gap in the
metadata, a dose without units, a blank identifier, decoded values with no declared
representation, or a manifest you edited after registering it.

The guiding assumption is that an imported artifact is **untrusted data**. It is validated
before it is believed, and a failure says what failed rather than falling back to something
that loads.

## 5. Using a registered artifact (Phase 6B)

An artifact in a registry is selectable in the CLI and in the locally run application. The
registry is a local folder you name; there is no upload path, and the hosted application has
no registry at all.

```
python scripts/research_report.py --registry ~/predictions --list-predictions
python scripts/research_report.py --registry ~/predictions --prediction my-artifact-id \
    --question "What does this prediction suggest?"
```

```
BIOCOPILOT_REGISTRY=~/predictions streamlit run app/streamlit_app.py
```

With `BIOCOPILOT_REGISTRY` set, a **Prediction** panel appears above the report with a
selector; without it the application behaves exactly as released. The reference prediction is
always the default and always listed first. Selecting an artifact re-verifies it: a modified,
missing or invalid artifact is refused with its reason and never silently replaced by the
reference prediction. Switching predictions clears the current report rather than relabelling
it; reports you already have keep their own experiment context.

Synthetic fixtures are hidden from both lists unless you also set
`BIOCOPILOT_ALLOW_SYNTHETIC_PREDICTIONS=1`, which exists for engineering tests. When it is
set, every synthetic prediction is prefixed `SYNTHETIC —` in the selector and its banner says,
before anything else, that it is not a model prediction of anything.

An imported artifact is reported with the `research-report-v2-context` prompt, not the frozen
`research-report-v2` used for the reference prediction, and its retrieval queries are built
from its own perturbation kind, type, target and cell line. A chemical perturbation is never
described as a knockdown, and the compound's molecular target is never asserted unless the
manifest states it. See `docs/phase6b/limitations.md` for what that does and does not
establish, and `docs/phase6b/cache-migration.md` for why the cache version changed.
