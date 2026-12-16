# Step 4 live Streamlit demonstration (2026-12-05)

The Streamlit app was run live against the Gemini API, on the machine's own
terminal with `GEMINI_API_KEY` exported into that shell only. This is the first
live run of prompt `research-report-v2`.

Full export: [`docs/examples/step4_live_streamlit_report.md`](examples/step4_live_streamlit_report.md).

## Run

| | |
|---|---|
| Date | 2026-12-05T23:39:50Z |
| Mode | Live report (Gemini) |
| Question | the default: CellGemma's MYC-knockdown prediction, erythroid differentiation and ribosome biogenesis |
| Provider / model | gemini; requested `gemini-3.8-flash`, returned `gemini-3.8-flash` |
| Prompt | `research-report-v2`, sha256 `b66075a6…08b1b8` |
| Settings | k 12, max_output_tokens 8192, JSON response, `decoded_lfc_in_prompt: false` |
| Attempts | 1 |
| Latency | 64.1 s |
| Tokens | prompt 4,660 · output 1,814 · thinking 2,195 · total 8,669 |
| Retrieval | index 173 papers (`google/embeddinggemma-300m`), 0 added (saving off) |
| Validation | 9 items checked, 0 dropped, excerpts 7/7 verified, 0 issues |
| Status | complete; evidence rated limited |
| Labels | supports 2, contradicts 0, contextual 3, inconclusive 0 |

![Live report](screenshots/live_report_top.png)

## Checks performed before merging PR #5

- **Hypotheses render in full.** Both H1 and H2 show statement, rationale,
  proposed experiment, evidence ids and related tokens, in the app and in both
  exports. H2 proposes dCas9-KRAB MYC knockdown with benzidine staining and
  ALAS2/HBZ protein measurement, citing E2, E3 and E12 for +ALAS2, +GYPB, +HBZ.
- **Provenance is complete and live.** Experimental context, prediction files
  with their sha256 sums and source commit `458013840454`, model and prompt
  versions, settings, attempts, latency, token usage, retrieval counts and the
  validation summary are all present in the Provenance tab and in the JSON.
- **Downloads work.** The JSON (43 KB) parses and validates against
  `ResearchReport`; the Markdown (11 KB) contains every hypothesis field,
  the evidence, the limitations and the references.
- **Tab switching and downloads make no further Gemini calls.** The server
  process's outbound TCP connections were logged for four minutes while all
  four tabs were visited, the hypotheses expanded and both files downloaded:
  no outbound connection was opened, and the report's `created_at`, latency and
  token usage were unchanged throughout. Pressing Generate again with the same
  question and settings reuses the stored report.
- **No credentials anywhere.** The key was entered with `read -s`, so it was
  never echoed; it does not appear in the terminal output, the app UI (which
  shows only "API key: detected"), the JSON export, the Markdown export or the
  committed files. Both exports were scanned for API-key, bearer-token and
  Hugging Face token patterns, with no match.

![Hypotheses and limitations](screenshots/live_report_hypotheses.png)

## What the run shows about prompt v2

- Predictions are described as **residuals relative to the dataset-wide
  mean-shift baseline** throughout, in the summary, the interpretations and the
  limitations. No decoded LFC value appears in the report, and none was given
  to the model.
- The report's own limitation section repeats the residual caveat in its first
  item, so the distinction survives into the export rather than living only in
  the UI.
- Labelling is more conservative than in the Step 3 run: the ribosome-biogenesis
  item is still **supports** but now rests on three papers (E4, E5, E10), and
  the differentiation-block and ALAS2 items moved to **contextual**, which is
  the accurate label for them.

## Remaining scientific limitations

These are unchanged by the live run and are stated in the app and in every
export. The consolidated list is [`docs/limitations.md`](limitations.md):

- **The prediction is a model output, not a measurement.** One K562 control cell
  (index 0), one greedy CellGemma run, precomputed on a Tesla T4.
- **Token signs are residuals**, not fold changes against untreated control, so
  a positive token does not by itself predict an increase relative to control.
- **Decoded expression values remain experimental.** Every decoded residual has
  the opposite sign to its token (25/25), a suspected but unconfirmed
  direction-encoding issue; see
  [`docs/decoder-direction-caveat.md`](decoder-direction-caveat.md).
  *(Update 2026-12-14, v0.1.3: now most likely an artefact of decoding a truncated
  25-gene list far shorter than the average list lengths in the decoder's stored
  training statistics, not a direction-encoding issue; unconfirmed.)*
  *(Update 2026-12-15, v0.1.4: a full-length research prediction supports that
  explanation for the top of the list; the decoder is still not validated.)*
- **CRISPRi is a knockdown, not a knockout**, so knockout and overexpression
  results transfer only partly. The supporting differentiation evidence (E3) is
  in fact an overexpression study.
- **Evidence labels are the LLM's judgment** and are not independently verified.
  An excerpt is verified only to appear in the cited abstract, not to support
  the claim it is attached to. Stricter classification is a separate follow-up
  (prompt v3).
- **No contradicting evidence was returned.** The contrary probes broaden the
  search but cannot guarantee contradicting papers; absence here is not
  evidence of absence.
- **Evidence is titles and abstracts only**, from Europe PMC, limited to the
  queries run. The most directly relevant paper, the K562 CRISPRi single-cell
  screen (E1), was retrieved but not cited by the model, which is the same gap
  seen in the Step 3 run.
- **Cross-tissue generalization.** Most ribosome-biogenesis evidence comes from
  non-erythroid cancers (medulloblastoma, NSCLC, colorectal), as the report's
  own limitations note.
