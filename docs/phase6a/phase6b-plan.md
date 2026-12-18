# What Phase 6B would have to do

Documented, **not implemented**. Phase 6A changes the loading and identity layer only.

## 1. Cache migration

`app/limits.prediction_version` hashes the model id, the decoding, the commit and the file
digests, and no biology, so two artifacts with identical files and different declared cell
lines share a cache key. `artifact_identity` includes the biology and separates them.

The migration is not a drop-in substitution:

- `CacheIdentity` would take the artifact identity in place of (or beside) `prediction_version`.
- `CACHE_VERSION` must be bumped, because every existing key becomes wrong rather than stale.
- Every cached report for the reference prediction is invalidated. That is the cost, and it is
  the reason this is not in 6A: the fix is cheap, the invalidation is not, and it should land
  with the integration that needs it rather than on its own.
- The reference run has no artifact manifest, so either one is written for it or the cache key
  keeps two shapes during the transition. Writing one is cleaner and is a small, checkable
  piece of work; keeping two shapes is how a cache key quietly grows a second meaning.

## 2. Retrieval generalization

`build_retrieval_plan` has three knockdown assumptions, and one of them is a correctness bug
for any other perturbation:

- The context ranking text is `Transcriptional effects of {target} knockdown in {cell} cells`
  — **the word "knockdown" is hardcoded**, so a drug artifact would be described as a
  knockdown in the text used to rank its evidence.
- Query 2 is loss-of-function vocabulary (`knockdown OR CRISPRi OR depletion OR "loss of
  function" OR inhibition`) regardless of `perturbation_type`.
- The contrary probes read "Loss of {target} …".

6B must derive the vocabulary from `perturbation.kind` and `perturbation.type` — a mapping
from kind to query terms and to a phrase for the ranking text — and must decide whether dose
and exposure belong in the query at all (they probably do not: the literature rarely matches
on a concentration, and adding it would narrow retrieval for no gain).

**Any change here changes retrieval behaviour**, so it needs its own evaluation. The Phase 4,
5A and 5B reserved question sets are spent and cannot be reused for selection; a new reserved
split would have to be drawn before anything is tuned.

## 3. Prompt and limitations

- v2 rule 6 names "a knockdown (not a knockout) when stated", and rule 5 states the
  mean-shift baseline as *the* interpretation of a sign. Both are per-decoder, per-perturbation
  statements written for one artifact.
- `DECODER_CAVEAT` is appended unconditionally and is about the k562 decoder and the 25-gene
  list. It must become per-artifact, from the manifest's `decoder` and
  `scientific_limitations`.
- The automatic limitations say nothing about a drug's concentration or exposure, and must say
  the value **or** that it was not recorded.
- Changing the prompt changes `prompt_template_sha256`, which Phase 4's baseline pins. A new
  version is a new `prompt_variant`, not an edit to v2.

## 4. Application integration

The app imports `MYC_K562_CONTEXT`, passes it to the banner and both `run_research` calls, and
offers no artifact picker; all four cache-eligible suggested questions name MYC, knockdown or
K562. A picker means per-artifact questions, which means the suggested-question gate and the
cache key both change. A synthetic artifact must never be selectable in the deployed app —
6A's fixtures are generated on demand and never committed, and 6B should keep a hard filter
on `synthetic: true` rather than relying on that.

## 5. Context schema

`ExperimentContext.cell_index` is an integer, so a named control cell becomes `-1` with the
real id in the notes. 6B should widen it to a string, which touches the prompt builder, the
app banner and the cache key together.

## Ordering

Cache migration and the context schema first (they are mechanical and they gate the rest),
then retrieval generalization with its own fresh evaluation, then the prompt variant, then the
app. Retrieval before prompt, because a prompt measured against the wrong evidence tells you
nothing.

---

**Status (2026-12-17).** Implemented on the `phase6b-context-aware-research` branch: the
three mandatory gates, the prediction-selection abstraction, context-aware retrieval, the
`research-report-v2-context` prompt, and app and CLI integration. See
`docs/phase6b/cache-migration.md`, `docs/phase6b/limitations.md` and
`tests/test_phase6b_integration.py`.
