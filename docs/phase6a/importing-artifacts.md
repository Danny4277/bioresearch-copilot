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
- **Gene arrays.** `np.save(path, np.array(genes, dtype="<U16"))`. An object array needs
  pickling to load, pickling executes code, and the loader refuses it rather than making an
  exception for a file you say is fine.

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
fall back to.

## 4. What will reject your artifact

Every check and its message is in the spec's last section. In short: a digest that does not
match, a file that is missing, a path that leaves the folder, an object array, a gene list of
the wrong length, an undeclared gap in the metadata, a dose without units, or a manifest you
edited after registering it.

The guiding assumption is that an imported artifact is **untrusted data**. It is validated
before it is believed, and a failure says what failed rather than falling back to something
that loads.

## What this does not yet do

Loading an artifact does not make the rest of the system use it. Retrieval still builds
knockdown-shaped queries, the prompt still describes a knockdown, the cache key still ignores
biology, and the application still shows the one committed reference prediction and offers no
picker. `docs/phase6a/context-assumption-audit.md` lists each of those, and
`docs/phase6a/phase6b-plan.md` says what Phase 6B would have to change.
