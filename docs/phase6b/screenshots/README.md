# Phase 6B — local application screenshots

Taken against the local Streamlit app on this branch (01–03 on 2026-12-17, 04 on
2026-12-18), at commit
`23f7c6dbc83aa781f5e72b9cdcfb53327b3260f4` plus this branch's changes, with no API key,
no network and no model download. The reference states and the engineering-test states
are two different runs of the app, listed separately below.

## Approved reference prediction

`01-reference-prediction.jpg` — the app started as it is normally started and as it is
deployed: no `BIOCOPILOT_REGISTRY`, so there is no registry, no prediction selector and
nothing to select. The banner is the released one, unchanged:

> Precomputed CellGemma prediction · CRISPRi knockdown of MYC · K562 control cell 0 ·
> greedy decoding on Tesla T4 · files at commit 458913848454

Below it, the historical example report and its annotations are exactly as released.

## Engineering-test state — NOT a reference prediction and NOT a scientific result

`02-engineering-test-selector.jpg` and `03-engineering-test-synthetic-selected.jpg` —
the same app started with `BIOCOPILOT_REGISTRY` pointing at a throwaway registry holding
two synthetic fixtures, and with `BIOCOPILOT_ALLOW_SYNTHETIC_PREDICTIONS=1`. Both
variables are off by default and neither can be set in the hosted app, which has no
registry at all. This state exists to show the integration working on a second
prediction; no second real prediction exists.

The two fixtures were built by `scripts/phase6a_fixtures.py`. Their numbers are invented.
They are not predictions of anything, and nothing in them is evidence about JQ1, BRD4,
GATA1, HepG2 or HUDEP-2.

* `02` — the selector listing the reference prediction and both fixtures. Each fixture is
  prefixed `SYNTHETIC —` in the list itself, before anything is selected.
* `03` — the synthetic drug fixture selected. Every field comes from that artifact's
  manifest: the perturbation is "small-molecule inhibition of JQ1 (BRD4 inhibitor)", the
  cell line is HepG2, the dataset is the synthetic fixture dataset, the concentration is
  0.5 uM and the exposure 6 hours, the model is `synthetic/test-model`, and the identity
  is that artifact's. None of them is a MYC/K562 default. The banner leads with
  "SYNTHETIC TEST FIXTURE — not a model prediction of anything", and the recorded
  limitations say the prediction is invented and supports no scientific claim.
  The offline historical example — a real report about the reference prediction — is
  withheld rather than shown under this heading, with a line saying why.

## Fail-closed selection — 2026-12-18

`04-fail-closed-modified-artifact.jpg` — the synthetic drug fixture was selected and
loading normally; four bytes of its `decoded_values.npy` were then changed on disk, and the
page was re-run. The page refuses to continue: it names the artifact, gives the exact
mismatch (`manifest says 6a68b6461f0c…, file is c8eb041cfdb0…`), says plainly that nothing
has been substituted, and offers a picker that starts on a placeholder so that nothing is
selected until somebody selects it. There is no report, no tab and no way to generate one
until a prediction that verifies is chosen.

The ordinary selector is deliberately not reused here: a list whose current value has just
disappeared falls back to its first entry, which is the reference prediction — the exact
substitution this page exists to refuse.
