# Scientific limitations

Everything here is also stated in the app and written into every report. This page is
the single consolidated list; the app's `SCIENTIFIC_LIMITATIONS` and the pipeline's
`automatic_limitations` are shorter renderings of the same facts. Revised 2026-12-15
(v0.1.4).

**No quantitative evaluation of the reports exists yet.** The weaknesses below come from
the code, the committed prediction, and two recorded reports on one question. They are
observations, not measured rates.

## The prediction

- **It is a model output, not a measurement.** One K562 control cell (index 0), one
  greedy CellGemma run with `max_new_tokens=50`, computed in advance on a Tesla T4 and
  committed to the repository. No experiment was performed.
- **It is a short list: 25 genes.** The notebook's walkthrough value of
  `max_new_tokens=50` was kept; the official notebook says to use 8192 for full
  predictions. The
  committed text holds 13 `+` and 12 `−` genes.
  - **Termination:** whether generation stopped on the token budget or on an end-of-turn
    token was not recorded ([provenance](../benchmarks/gpu_reference/provenance.json)).
  - **Scope:** they say nothing about genes further down the list. An experimental local
    run in v0.1.4 (Apple M4 Pro, same pinned model and prompt, greedy) stopped on its own
    at EOS after 512 signed entries naming 507 distinct genes; the 25 entries here are its
    first 4.9%. That run did not reproduce this one exactly: they share 22 of 25 genes,
    and both direction lists differ in membership
    ([Phase 3 findings](phase3/findings.md)).
  - **The application still uses this 25-entry prediction.** The longer prediction is a
    research artifact in `benchmarks/phase3/`; the app does not generate, import or
    interpret new predictions.
  - **Queries:** literature queries use the first 8 genes of each sign.
- **One cell, one run.** Single-cell stochasticity and run-to-run variation are not
  sampled; nothing here is an average over cells or seeds.
  - A second, **sampled** run (temperature 0.7, no seed recorded) is kept for comparison
    only. It shares 11 of the 25 genes, including the first three, with no sign
    conflicts.
- **Token signs are residuals.** CellGemma predicts the residual from a dataset-wide
  mean-shift baseline, so `+GENE` means *above the average perturbation response*, not
  necessarily above the untreated control
  ([model card](https://huggingface.co/google/cellgemma-e4b)).
  - For 23 of the 25 greedy tokens, the gene's mean shift has the same sign as the token,
    so the direction versus the control follows arithmetically.
  - For `−VIM` and `+UROD` it does not: their direction versus the control is
    undetermined ([decoder caveat](decoder-direction-caveat.md#a-decoder-free-direction-check)).
- **Token order carries no magnitudes.** CellGemma's output strictly alternates `+` and
  `−` genes.
  - The app and the prompt number genes by their overall position (`+GYPB` 1, `−VIM` 2,
    `+BLVRB` 3, ...), and the prompt calls the list "ranked, strongest first". Only the
    order within each sign is what the notebook's decoder uses as rank.
  - No residual sizes are given to the language model, yet a recorded report still calls
    residuals "strong" and "high". Such words are not supported by the prediction.
- **CRISPRi is a knockdown.** The perturbation is a partial loss of expression, not a
  knockout. Knockout and overexpression results transfer only in part, and the Step 3
  and Step 4 reports both lean in places on an overexpression study.
- **Decoded expression values are experimental.**
  - **Observed:** the official notebook's k562 decoder, rebuilt on CPU, reproduces the
    committed `predicted_expr` within numerical tolerance (`np.allclose`), yet every one of
    the 25 decoded residuals has the opposite sign to its token.
  - **Explanation (v0.1.3):** the decoder's stored training-feature statistics
    (BatchNorm means) average about 1,022 `+` and 625 `−` genes per list; means and SDs do
    not show how often short lists occurred in training. With both list-length features
    raised together (62% `+`) to synthetic totals of 200 genes or more, the same 25 genes
    decode with their tokens' signs (25 of 25).
  - **Real full-length test (v0.1.4):** in the experimental 512-entry prediction above,
    the first 25 entries decode with their tokens' signs 25 of 25 inside the full list
    (0 of 25 when decoded alone), and so do the 25 genes of this reference. This supports
    truncation as the explanation for the top-of-list disagreement.
  - **The decoder is still not validated.** In that same full-length prediction, sign
    agreement falls to 273 of 512 overall and to 0 in the bottom quarter of each direction
    list. Matching signs would not validate magnitudes either, and no decoded value has
    been compared with measured expression
    ([decoder-direction-caveat.md](decoder-direction-caveat.md)).
  - **LFC differs by construction.** Decoded LFC can legitimately differ in sign from a
    token, because it also carries the mean shift (14 of 25 disagree).
  - **Not used in reports:** since prompt `research-report-v2`, decoded values are not
    given to the language model.

## The evidence

- **Titles and abstracts only.** Full texts, figures and supplementary data are never
  read. A paper whose abstract omits the relevant result cannot be used properly.
- **Only what the index holds after the queries.** Four deterministic Europe PMC
  queries, up to 25 results each, are ranked against the question, a context text,
  neutral gene texts and contrary probes. Papers that are never fetched are invisible to
  the report.
  - **Runtime retrieval** (the default for hosting, and a new local install) builds a fresh index
    per report, so the evidence comes only from that report's queries.
  - **Index retrieval** (a local install with an index on disk) ranks the *whole* index,
    including papers fetched for earlier questions. Evidence can then come from outside
    this report's queries, and depend on what was asked before. The report records the
    index size and how many papers this report added, but not which papers were already
    there.
  - Example: the historical Step 3 report ranked an index of 173 papers, 83 of them added
    by its own queries.
- **Relationship labels are the model's judgment.** `supports`, `contradicts`,
  `contextual` and `inconclusive` are not independently verified. Failure modes seen in
  the recorded reports:
  - Indirect or other-tissue evidence labelled `supports` where `contextual` is accurate.
    Ribosome biogenesis "supports" rested on a CDK8-depletion study in medulloblastoma, a
    NOP56 study in lung cancer and a colorectal-cancer correlation. MYC regulating
    DCTPP1 was labelled `supports` from a liver-cancer study.
  - Overexpression findings turned into knockdown conclusions. A MYC overexpression
    differentiation block was used to argue that MYC knockdown relieves a block.
  - Residuals described as changes versus the control. A hypothesis "upregulating ALAS2,
    GYPB, HBZ" from `+` tokens; another tested "below mean-shift baseline" levels with an
    assay that measures change versus the control.
  - Literature describes changes versus a control, while tokens are residuals.
    `supports` and `contradicts` therefore compare different quantities, except where the
    decoder-free check above fixes the direction.
- **A verified excerpt is a quotation, not an endorsement.** Verification shows that the
  words appear in that abstract, nothing more. It does not show that the interpretation
  built on it is correct.
- **Literature agreement is not experimental validation.** A prediction that agrees with
  published findings has not been tested.
- **Absence of contradiction is not evidence of absence.** No report so far has returned
  a `contradicts` item. The contrary probes broaden the search; they cannot manufacture
  contradicting literature or prove there is none.
- **Relevant retrieved papers can go uncited.** In both recorded runs, the most directly
  relevant paper — a K562 CRISPRi single-cell screen — was retrieved and ranked first but
  not cited by the model. The top negative token, `−VIM`, was not discussed in either.
- **Cross-tissue generalization.** Much of the ribosome-biogenesis evidence comes from
  non-erythroid cancers (medulloblastoma, NSCLC, colorectal).

## The report

- **The language model writes the prose.** Summaries, interpretations and hypotheses are
  generated text constrained by a schema and by validation, not derived results.
- **Validation checks form, not meaning.**
  - Citations must be retrieved papers, quotations must occur in the cited abstract (at
    least 20 characters), and signed tokens must match the prediction.
  - Unsigned gene names, labels, magnitude words and whether a cited paper bears on the
    claim are not checked.
  - Statements with no evidence or prediction are flagged, not removed.
- **Hypotheses are untested.** They are stated as hypotheses with proposed experiments
  precisely because nothing here tests them.
- **Reports are not reproducible word for word.** The retrieval plan is deterministic,
  but Gemini is not; the same question can produce different wording and different
  labels. Europe PMC results also change as literature is added.
- **No clinical use.** The CellGemma model card states the model "must not be used for
  clinical diagnosis, patient care, or medical decision-making"
  ([model card](https://huggingface.co/google/cellgemma-e4b)). Nothing in this project
  is medical advice.

## Scope of this version

- One prediction (MYC CRISPRi knockdown, K562 cell 0). No live CellGemma inference: the
  app cannot answer a question about a different gene or cell line.
  - `scripts/research_report.py --run-dir` accepts only runs that the provenance manifest
    lists with this context and allows for reports, and whose run files and shared files
    (`genes.npy`, `k562_baseline.npy`) still match their recorded checksums. It refuses
    anything else rather than labelling it MYC/K562. Only the greedy reference run (the
    default) is allowed; the sampled run is kept for run-to-run comparison.
  - The two saved drug outputs (Panobinostat) are text only, without metadata, and are
    not used.
- Reports live in the browser session; there is no account system and no persistence of
  generated reports. A hosted deployment keeps a small in-memory cache of complete
  reports for the suggested questions.
- **Hosted deployment.** The project's own hosted Streamlit deployment, an early-access
  test, has been discontinued; the software still supports hosting ([hosting.md](hosting.md)).
  Measured when it ran: live reports depend on Europe PMC, Hugging Face and Gemini being
  available, and take several minutes. Budgets, session allowances and the cache are held in
  memory and reset on every restart or wake from sleep. In testing the app restarted twice in
  about ten hours without action from us, cause not established, and the container's memory
  counter reached its limit during reports while the app's own memory peaked at about
  1.8 GB. Details: [step6-deployment-testing.md](step6-deployment-testing.md).
- TPU verification of CellGemma (Step 1.4) is incomplete, blocked on v6e capacity, so the
  prediction has only been produced on a GPU.
