# Cache migration: version 3 to version 4

## What was wrong with version 3

Through v0.1.4 the application served exactly one prediction, so the cache key did not need
to say which prediction a report was about. `CacheIdentity` covered the question, the
settings, the suggested questions, the prompt version and its template hash, the pipeline
configuration, the embedding model, the index version, the Gemini model, and a
`prediction_version` built from the model id, the decoding settings, the source commit and
the prediction files' SHA-256.

Every one of those is about the *files and the model*. None of them is about the *biology*.
Two artifacts can hold byte-identical signed tokens — the same gene symbols in the same
order with the same signs — while describing different experiments: a different cell line,
a different control, a different compound at a different dose, a different decoder, or no
decoder at all. Under version 3 those two artifacts produce the same `prediction_version`
and therefore the same key. The second one to ask a question would have been served the
first one's report, under its own heading. That is the failure this phase exists to prevent,
and `tests/test_phase6b_integration.py::test_identical_tokens_in_two_contexts_do_not_share_a_cache_key`
pins it: the two fixtures still share a `prediction_version` and no longer share a digest.

## What version 4 adds

`CacheIdentity` gained one field, `prediction_identity`: the sorted tuple that
`PredictionSelection.cache_fields()` returns. It carries, for the selected prediction:

| Field | Why it changes the report |
|---|---|
| `identity` | the verified content identity of the artifact (contents + model revision + context) |
| `model_name`, `model_revision` | a different revision is a different model's output |
| `cell_line`, `dataset`, `control_cell` | the retrieval queries and the report's context |
| `perturbation_kind`, `perturbation_type`, `perturbation_target` | the queries, the vocabulary, the prompt |
| `concentration`, `exposure` | stated in the report; absent means unknown, not zero |
| `organism` | stated in the report; absent means unknown, not human |
| `context_notes` | shown in the report and sent in the prompt |
| `decoder_name`, `decoder_revision`, `direction_reference` | what a sign and a magnitude mean |
| `decoded_values_representation` | LFC, expression or residual: different claims |
| `limitations` | printed in the report |
| `prompt_variant` | which prompt produced the text |
| `synthetic` | a fixture's report must never be served for a real artifact |

Version 4 is a *correction*, not an expiry. Every version-3 key was computed without the
biology, so a version-3 entry is not a stale answer to the right question; it is an answer
to a question the key failed to ask. Bumping `CACHE_VERSION` from `"3"` to `"4"` abandons
all of them at once, which is the only safe migration. Nothing reads, rewrites or
revalidates a version-3 entry.

## The session's own keys

The shared cache is not the only place a report is kept. Each browser session holds its
reports, its failure records and its "served from cache" markers in a dictionary keyed by
`request_key(question, settings)` — which, through v0.1.4, also had no idea which
prediction a report was about. Two experiments asked the same question with the same
settings therefore shared one session slot, and switching predictions would have shown the
first one's report under the second one's banner without any cache being involved at all.

`request_key` now takes the selection's `cache_digest()`: the same `cache_fields()` the
shared identity uses, hashed. Both keys are derived from one list, so a field added to
`cache_fields()` cannot be remembered in one place and forgotten in the other.
`tests/test_phase6b_app.py` drives the real application through Streamlit's AppTest to
prove it: generate a report for one artifact, switch to another whose signed tokens, files
and model are byte-identical, ask the same question, and a second report is generated
rather than the first being relabelled — then switching back finds the first again without
regenerating it.

## What this costs

The shared hosted cache starts empty after the bump. The first visitor to ask each question
about the reference prediction pays one Gemini request for it, as on the day it was
deployed. The hosted application serves the reference prediction only, so once that set of
questions has been asked again the hit rate returns to where it was. There is no backfill:
backfilling would mean writing version-4 keys from reports whose keys were computed without
the biology, and the mapping from old key to new is exactly what is missing.

## Operational steps

None. `CACHE_VERSION` is part of the key, not a schema the store has to be told about:
old entries are simply never looked up again and age out under the existing TTL
(`BIOCOPILOT_CACHE_TTL_HOURS`). There is no migration script, no downtime, and no manual
clear; deploying this branch is the whole migration. If an operator wants the storage back
immediately rather than at expiry, deleting the cache directory is safe and loses nothing
that is still reachable.

## For a future phase

`cache_fields()` is the one place that decides what counts as report-affecting. Anything
added later that reaches the prompt, the queries or the printed report — a new manifest
field, a new decoder property, a new automatic limitation — must be added there, and
`CACHE_VERSION` bumped in the same change. A field that reaches the report but not
`cache_fields()` reintroduces exactly the version-3 defect for that field.
