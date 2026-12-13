# Demo recording and narration script

- **Recording:** [`demo.mp4`](demo.mp4) — 89 seconds, 1280 x 800, silent screen capture, no cuts.
  Re-recorded for v0.1.2 with the PerturbEvidence interface.
- **Short loop:** [`demo.gif`](demo.gif) — a 15-second condensed loop of the same recording,
  used in the README.
- **What is shown:** the app in **Historical example** mode throughout, then a switch to
  **Live report** mode. No Gemini request is made in the recording; the live panel is shown
  with no API key set, which is what a first-time visitor sees.

## How it was recorded

[`scripts/record_demo.mjs`](../../scripts/record_demo.mjs) drives the running app in
headless Chrome at a 1440 x 900 viewport through the DevTools protocol and writes one PNG
per frame; ffmpeg assembles them at 12 fps. The sequence is scripted — scroll positions,
three tab clicks, the mode switch and one suggested-question click are the only
interactions — so the recording can be reproduced:

```bash
streamlit run app/streamlit_app.py --server.port 8504     # in another shell
mkdir -p /tmp/rec && node scripts/record_demo.mjs /tmp/rec
ffmpeg -framerate 12 -i /tmp/rec/f%05d.png -vf scale=1280:-2 \
       -c:v libx264 -pix_fmt yuv420p -crf 26 docs/media/demo.mp4
```

The script never sets an API key and never presses **Generate report**, so recording makes
no Gemini request.

## Narration script

Read at an unhurried pace; the timings are the cues in the recording, not a hard sync.
Total read time is about 85 seconds.

| Time | On screen | Narration |
|---|---|---|
| 0:00–0:08 | Title and introduction | "PerturbEvidence turns a single-cell perturbation prediction into a research report you can check." |
| 0:08–0:18 | The four value cards | "It takes CellGemma's predicted response to a gene knockdown, searches the published literature, and asks a language model to write up the agreement, the tension and the open questions. Citations to papers that were not retrieved are removed before you see the report." |
| 0:18–0:28 | The two mode cards | "There are two modes. The historical example opens a complete report with no API key and no network. Live report asks your own question about the same prediction." |
| 0:28–0:34 | Prediction banner | "The prediction itself is precomputed: a CRISPRi knockdown of MYC in a K562 cell, decoded on a GPU and committed to the repository. This version does not run CellGemma again." |
| 0:34–0:46 | Report tab, summary and evidence | "The report opens with its own evidence strength, the counts of supporting, contradicting and contextual papers, and the caveat that an absent contradiction is not an absence of one. Every quotation is checked against the abstract it is attributed to before it is shown; the interpretations themselves are the model's, for you to check." |
| 0:46–0:56 | Publications tab | "The Publications tab lists the papers that were retrieved and ranked, with their scores and identifiers, so you can see what the model had in front of it — including the papers it chose not to cite." |
| 0:56–1:10 | Prediction tab | "The Prediction tab shows CellGemma's own output: twenty-five ranked signed gene tokens. The signs are residuals against a dataset-wide baseline, not changes against the untreated control. The decoded expression values below are marked experimental: every decoded residual disagrees in sign with its token, which is a suspected and unconfirmed issue, and those values are not given to the language model." |
| 1:10–1:20 | Provenance tab | "Everything needed to audit a report travels with it: the prediction files and their checksums, the source commit, model and prompt versions, the exact queries, latency, token usage and the validation log." |
| 1:20–1:29 | Live mode | "Switching to live mode shows what a new report needs — a Gemini key, the embedding extras and a network connection for the per-report search — and offers suggested questions that fill the box without sending anything. Nothing is sent until you press Generate report." |

## Closing line, if a voiceover needs one

"PerturbEvidence is a literature-grounded research assistant for interpreting
perturbation predictions. It is not a virtual-cell simulator and not a clinical tool."
