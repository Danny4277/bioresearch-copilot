# Decoder direction caveat (suspected, unconfirmed)

Status: open. This is a follow-up investigation, separate from Steps 3 and 4. Nothing
here changes the committed GPU reference outputs, and the decoder flags are not reversed
anywhere in this repository.

See also the consolidated [scientific limitations](limitations.md).

## What CellGemma predicts

CellGemma's primary output is a ranked list of signed gene tokens (`+GYPB -VIM ...`). A
token's sign is the predicted **residual**: the perturbation-specific shift relative to
the dataset-wide **mean-shift baseline** (the control cell plus the average response
across perturbations). It is not necessarily a change relative to the untreated control.

The official notebook then turns the tokens into numbers with a small MLP, the
`ExpressionDecoder`:

- `residual` = decoder output
- `predicted_expr` = baseline + residual
- `LFC` = predicted_expr − control

## What we found

`scripts/check_decoder_signs.py` rebuilds the notebook's k562 decoder on CPU from the
published weights. It reproduces the committed `benchmarks/gpu_reference/greedy`
outputs and baseline exactly. On the MYC/K562 greedy run:

| Comparison | Agreement | Is it a problem? |
|---|---|---|
| Token sign vs decoded **residual** sign | 0 of 25 | Suspicious. The residual is meant to be the quantity the token describes. |
| Same, with the notebook's `is_up` flag flipped (diagnostic only) | 22 of 25 | Points to a possible direction encoding mismatch. |
| Token sign vs final **LFC** sign | 11 of 25 | Not necessarily an error. LFC also includes the dataset-wide mean shift, so it can legitimately differ from the residual. |

Also suspicious: in the notebook's encoding, the `-` genes' decoded residuals *grow*
with rank (+0.06 for rank 1 to +0.18 for rank 12). A ranked list would normally have
its largest shifts first.

## What we do not know

- How `is_up` was encoded when the decoder was trained. This is **not a confirmed
  upstream bug**. The notebook could be correct and our reading of the features wrong.
- Whether other datasets' decoders (e.g. `tahoe`) behave the same way.

## How the project handles it until resolved

- **Primary prediction:** the ranked signed tokens, labelled as residuals relative to the
  mean-shift baseline (app, reports and prompt v2).
- **Decoded values:** shown only in a secondary, experimental section of the app, with
  token-vs-residual and token-vs-LFC disagreement counted separately.
- **LLM context:** decoded LFC magnitudes and LFC-ranked genes are excluded from Gemini's
  prompt from `research-report-v2` on. Every new report states the caveat.
- **Step 3 report:** the historical `research-report-v1` report (which showed LFC values
  to the model) is preserved unchanged and annotated in `docs/step3-live-demo.md`.

## Possible next steps (follow-up)

1. Compare against the official CellGemma Hugging Face Space for the same cell and
   perturbation.
2. Ask the CellGemma maintainers how `is_up` is encoded in training.
3. Run the check on the `sampled` run and on a drug prediction with the `tahoe` decoder.
