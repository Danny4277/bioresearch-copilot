# Scientific limitations

Everything here is also stated in the app and written into every report. This page is
the single consolidated list; the app's `SCIENTIFIC_LIMITATIONS` and the pipeline's
`automatic_limitations` are shorter renderings of the same facts.

## The prediction

- **It is a model output, not a measurement.** One K562 control cell (index 0), one
  greedy CellGemma run with `max_new_tokens=50`, computed in advance on a Tesla T4 and
  committed to the repository. No experiment was performed.
- **One cell, one run.** Single-cell stochasticity and run-to-run variation are not
  sampled; nothing here is an average over cells or seeds.
- **Token signs are residuals.** CellGemma predicts the residual from a dataset-wide
  mean-shift baseline, so `+GENE` means *above the average perturbation response*, not
  necessarily above the untreated control
  ([model card](https://huggingface.co/google/cellgemma-e4b)).
- **CRISPRi is a knockdown.** The perturbation is a partial loss of expression, not a
  knockout. Knockout and overexpression results transfer only in part, and the Step 3
  and Step 4 reports both lean in places on an overexpression study.
- **Decoded expression values are experimental.** Reproducing the official notebook's
  k562 decoder on CPU matches the committed `predicted_expr` and `k562_baseline`
  exactly, yet every one of the 25 decoded residuals has the opposite sign to its token.
  Flipping the notebook's `is_up` flag, as a diagnostic only, makes 22 of 25 agree. This
  is a **suspected, unconfirmed** direction-encoding issue; see
  [decoder-direction-caveat.md](decoder-direction-caveat.md). Decoded LFC can legitimately
  differ in sign from a token, because it also carries the mean shift: that check
  disagrees for 14 of 25 and is not by itself evidence of an error. Since prompt
  `research-report-v2`, decoded values are not given to the language model.

## The evidence

- **Titles and abstracts only.** Full texts, figures and supplementary data are never
  read. A paper whose abstract omits the relevant result cannot be used properly.
- **Only what the queries returned.** Four deterministic Europe PMC queries, up to 25
  results each, ranked against the question, a context text, neutral gene texts and
  contrary probes. Papers outside that are invisible to the report.
- **Relationship labels are the model's judgment.** `supports`, `contradicts`,
  `contextual` and `inconclusive` are not independently verified. Observed failure mode:
  the labels are generous, calling a paper from another cell type or another perturbation
  "supports" when "contextual" is accurate.
- **A verified excerpt is a quotation, not an endorsement.** Verification shows that the
  words appear in that abstract, nothing more.
- **Absence of contradiction is not evidence of absence.** No report so far has returned
  a `contradicts` item. The contrary probes broaden the search; they cannot manufacture
  contradicting literature or prove there is none.
- **Relevant retrieved papers can go uncited.** In both live runs, the most directly
  relevant paper — a K562 CRISPRi single-cell screen — was retrieved and ranked first but
  not cited by the model.
- **Cross-tissue generalization.** Much of the ribosome-biogenesis evidence comes from
  non-erythroid cancers (medulloblastoma, NSCLC, colorectal).

## The report

- **The language model writes the prose.** Summaries, interpretations and hypotheses are
  generated text constrained by a schema and by validation, not derived results.
- **Hypotheses are untested.** They are stated as hypotheses with proposed experiments
  precisely because nothing here tests them.
- **Reports are not reproducible word for word.** The retrieval plan is deterministic,
  but Gemini is not; the same question can produce different wording and different
  labels.
- **No clinical use.** The CellGemma model card states the model "must not be used for
  clinical diagnosis, patient care, or medical decision-making"
  ([model card](https://huggingface.co/google/cellgemma-e4b)). Nothing in this project
  is medical advice.

## Scope of this version

- One prediction (MYC CRISPRi knockdown, K562 cell 0). No live CellGemma inference: the
  app cannot answer a question about a different gene or cell line.
- Reports live in the browser session; there is no account system and no persistence of
  generated reports. The hosted app (an early-access research preview) keeps a small
  in-memory cache of complete reports for the suggested questions.
- **Hosted deployment.** Live reports depend on Europe PMC, Hugging Face and Gemini being
  available, and take several minutes. Budgets, session allowances and the cache are held in
  memory and reset on every restart or wake from sleep. In testing the app restarted twice in
  about ten hours without action from us, cause not established, and the container's memory
  counter reached its limit during reports while the app's own memory peaked at about
  1.8 GB. Details: [step6-deployment-testing.md](step6-deployment-testing.md).
- TPU verification of CellGemma (Step 1.4) is incomplete, blocked on v6e capacity, so the
  prediction has only been produced on a GPU.
