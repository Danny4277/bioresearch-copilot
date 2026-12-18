# Audit: where MYC, K562, CRISPRi and the reference run are assumed

Every place the code assumes *this* prediction rather than *a* prediction. Read with
`src/pipelines/prediction_artifacts.py`, which removes the assumptions in the loading layer;
the rest are listed here with what Phase 6B would have to do, and are **not changed in this
phase**.

Status key: **removed** — Phase 6A no longer assumes it; **documented** — still assumed,
named here, deferred to 6B; **intentional** — correct to keep.

## 1. The loader — `src/pipelines/perturbation.py`

| Line of assumption | What it does | Status |
|---|---|---|
| `MYC_K562_CONTEXT` module constant | The one hardcoded `ExperimentContext`: cell line K562, CRISPRi knockdown, target MYC, cell index 0, dataset string naming the k562 decoder | **removed** for artifacts: a registry artifact's context comes from its own verified manifest. The constant stays as the reference run's context |
| `load_prediction(run_dir, context=MYC_K562_CONTEXT, ...)` | **The sharpest edge in the old code.** The context is a *default argument*, so calling it on any other folder returns that folder's numbers labelled MYC/K562 | **removed** for artifacts; the registry never takes a context argument. `load_prediction` keeps its default for the reference run |
| `context_for_run` | Fails closed, but its `expected` dict compares the manifest against `MYC_K562_CONTEXT` field by field, so it can only ever *return* that context | **documented**: correct as a guard for the committed runs, replaced by manifest-derived context for artifacts |
| `run_dir.parent / "k562_baseline.npy"` | The baseline filename is hardcoded, K562-specific | **removed**: an artifact names its own baseline file and its decoder identity |
| `SHARED_PREDICTION_FILES = ("genes.npy", "k562_baseline.npy")` | Same, in the checksum gate | **removed** for artifacts |
| `K562_DECODER_SHA256`, `CELLGEMMA_REVISION` | One decoder, one revision | **removed**: each artifact records its own decoder identity and revision |
| `np.load(genes_path, allow_pickle=True)` | **Executes arbitrary code** if the `.npy` is a pickled object array. Acceptable for a committed, checksum-pinned file; unacceptable for anything imported | **removed** for artifacts: every array load is `allow_pickle=False`, and a test asserts it |
| `DECODER_CAVEAT` | A paragraph about the k562 decoder, the 25-gene list and that decoder's training statistics, appended to every report's automatic limitations | **documented**: text specific to one decoder on one artifact. 6B must make it per-artifact |
| 25-gene assumption inside `DECODER_CAVEAT` | "CellGemma's output here is a 25-gene list" | **documented** |

## 2. Schemas — `src/pipelines/schemas.py`

| Assumption | Status |
|---|---|
| `DIRECTION_REFERENCE` names "the dataset-wide mean-shift baseline" as *the* reference | **documented**: true of this decoder; an artifact may have another baseline or none |
| `ExperimentContext` has no fields for a drug: no concentration, exposure, units | **removed** at the artifact layer: the manifest carries them and the loader renders them, the organism, the decoded representation and the artifact's limitations into `notes`, which is what a report shows. `ExperimentContext` itself is unchanged, and 6B must decide whether to extend it or keep rendering |
| `ModelPredictions.top_abs_lfc` assumes decoded values exist **and that they are fold changes** | **removed** for artifacts: filled only when the manifest declares `log2_fold_change`, and empty for signed-token-only, residual or expression artifacts rather than filled with numbers of another kind |
| `PredictedGene.lfc` / `.residual` optional | **intentional**, and the reason signed-token-only artifacts work at all |

## 3. Retrieval planner — `src/pipelines/evidence.py`

| Assumption | Status |
|---|---|
| Query 2 is `{target} AND (knockdown OR CRISPRi OR depletion OR "loss of function" OR inhibition)` — loss-of-function vocabulary regardless of the perturbation | **documented**: wrong for an overexpression or drug artifact. 6B must choose the vocabulary from `perturbation_type` |
| The context ranking text is `Transcriptional effects of {target} knockdown in {cell} cells` — the word "knockdown" is **hardcoded**, not taken from `perturbation_type` | **documented**: a drug artifact would be described as a knockdown. This is a correctness bug for any non-knockdown artifact and is the single most important 6B change in this file |
| Contrary probes read "Loss of {target} decreases …" | **documented**: same issue |
| Queries use `target` with no concentration or exposure | **documented** |

## 4. Prompts — `src/pipelines/research_pipeline.py`, `prompt_v3_experimental.py`

| Assumption | Status |
|---|---|
| The EXPERIMENT block renders `perturbation_type`, `cell_line`, `cell_index` from the context | **intentional**: already parameterized |
| v2 rule 6 names "a knockdown (not a knockout) when stated" | **documented**: conditional wording, so it degrades to harmless on a drug artifact, but it is still knockdown-shaped |
| v2 rule 5 / v3 rule 7 state the mean-shift baseline as *the* interpretation of a sign | **documented**: per-decoder, not universal |
| Decoded magnitudes excluded from the prompt | **intentional**, and preserved in this phase |
| `prompt_template_sha256()` | **intentional**: unchanged this phase, still `7eb77e88…9d5856` |

## 5. Application — `app/streamlit_app.py`, `app/content.py`

| Assumption | Status |
|---|---|
| `MYC_K562_CONTEXT` imported and passed to `prediction_banner` and both `run_research` calls | **documented**: the app shows one prediction by design. 6B integration |
| All four suggested questions name MYC, knockdown or K562 | **documented**: they are the cache-eligible questions, so changing them changes cache identity |
| `app/content.py` limitation text names "one K562 control cell, one greedy run" and "a CRISPRi knockdown, a partial loss of expression" | **documented** |
| The app loads exactly one run and offers no choice | **intentional** for now; multi-artifact selection is 6B |

## 6. Cache identity — `app/limits.py`

| Assumption | Status |
|---|---|
| `prediction_version(provenance)` hashes `model_id`, `decoding`, `source_commit`, `file_sha256` — and **no biological context** | **the finding of this audit.** Two artifacts with identical files and different declared biology produce the **same** `prediction_version`, so a cached report for one could be served for the other. Demonstrated in `tests/test_phase6a_artifacts.py`. Phase 6A's `artifact_identity` includes the context; migrating `cache_identity` to use it is 6B, because changing it invalidates every cached report |
| `CACHE_VERSION = "3"` | **documented**: 6B must bump it when identity changes |
| `APPROVED_SETTINGS` and the suggested-question gate | **intentional** |

## 7. Automatic limitations — `research_pipeline.automatic_limitations`

| Assumption | Status |
|---|---|
| "a single {cell_line} control cell (index {cell_index})" | **intentional**: parameterized |
| "The perturbation is a {perturbation_type}; findings from knockout or overexpression studies may not transfer" | **documented**: the clause names the alternatives from a knockdown's point of view |
| `DECODER_CAVEAT` appended unconditionally | **documented**: see §1 |
| Nothing states a drug's concentration or exposure | **documented**: 6B must add it when the manifest has it, and say it is missing when it does not |

## What Phase 6A changes, and what it does not

Phase 6A touches the **loading and identity** layer only: a versioned artifact manifest, a
validated registry and loader that take their biology from the manifest, and an identity that
includes it. It changes no production default, no prompt, no retrieval behaviour and no cache
key. The reference run still loads through the same `load_prediction` path, byte for byte.

Everything marked **documented** above is a real assumption that remains in the code. The
honest summary is that Phase 6A makes it *possible* to carry a second prediction's biology
correctly; it does not make the rest of the system use it.
