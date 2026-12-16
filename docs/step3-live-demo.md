# Step 3 live demonstration (Gemini)

Run on 2026-12-05 against `main` at the Step 3 commit (`37e6061`, merged in `91062d7`).
The full Markdown output is in
[`examples/step3_myc_k562_gemini_report.md`](examples/step3_myc_k562_gemini_report.md).
The JSON report (which contains the retrieved abstracts in full) and the expanded
literature index stay local in git-ignored `data/`.

> **Annotation (added 2026-12-05, after Step 3).** This run used prompt
> `research-report-v1`, which showed the model decoded LFC values next to the gene
> tokens. A later check found a suspected, unconfirmed direction-encoding issue in the
> notebook's decoder, and that token signs are residuals relative to the dataset-wide
> mean-shift baseline, not changes versus the untreated control
> ([decoder-direction-caveat.md](decoder-direction-caveat.md)). The report below is
> preserved unchanged. Its statements describe "upregulation" and "downregulation" of
> the tokens and should be read as residual directions. Reports from
> `research-report-v2` on leave decoded values out of the prompt and state the caveat.

> **Update (2026-12-14, v0.1.3).** The decoder's sign disagreement is now most likely
> explained by decoding a truncated 25-gene list, far shorter than the average list
> lengths in the decoder's stored training statistics, not by a direction-encoding issue; this is unconfirmed. See
> [decoder-direction-caveat.md](decoder-direction-caveat.md). The text above is kept as
> written at the time.

> **Update (2026-12-15, v0.1.4).** An experimental full-length prediction for the same
> cell supports the truncated-list explanation for the top of the list; the decoder is
> still not validated. See
> [decoder-direction-caveat.md](decoder-direction-caveat.md).

## Command

```bash
export GEMINI_API_KEY=...   # set in the shell only; never committed
.venv/bin/python scripts/research_report.py
```

The question was the default one: what CellGemma's MYC knockdown prediction in K562
suggests about erythroid differentiation and ribosome biogenesis, and how well
published evidence supports or contradicts it.

## Setup

| | |
|---|---|
| Prediction | precomputed MYC CRISPRi knockdown, K562 control cell 0, greedy, Tesla T4 (`benchmarks/gpu_reference/greedy`, commit `458013840454`) |
| Environment | arm64 Python 3.14.3; google-genai 3.7.0, sentence-transformers 6.3.0, torch 2.15.0 (Apple MPS) |
| Embedder | `google/embeddinggemma-300m` |
| LLM | requested `gemini-3.8-flash`; returned `gemini-3.8-flash`; prompt `research-report-v1`; temperature = model default; max_output_tokens 8192 |

## Results

| | |
|---|---|
| Status | `complete`, evidence sufficiency `limited` |
| Retrieval | 4 Europe PMC queries x 25 results, 83 new papers (index 90 -> 173), no errors; 12 abstracts given to the LLM |
| Validation | 5/5 excerpts verified in their cited abstracts; 0 items dropped; 0 issues |
| Relationships | supports 2, contextual 2, contradicts 0, inconclusive 0 |
| Usage | 4,687 prompt + 1,572 output + 2,899 thinking = 9,158 tokens; 1 attempt; 77 s |

What worked: sections stayed separate; gene directions were reasoned correctly (MYC
activates DCTPP1, linked to the predicted -DCTPP1); both hypotheses propose CRISPRi
experiments in K562; the model's limitations were specific (no abstract tests the
ribosome factors directly in K562; some evidence is from other cancers). Every
reference is one of the retrieved papers.

## Known evidence-labeling limitations

These are properties of the current design, not of this run alone:

1. **Relationship labels are the LLM's judgment and are not verified.** In this run
   the ribosome-biogenesis item was labelled *supports* on the strength of a CDK8
   depletion study (E4) and a colorectal-cancer correlation (E10); *contextual* would
   be more accurate, because neither perturbs MYC in K562.
2. **A verified excerpt shows that the paper says it, not that it supports the
   claim.** Validation checks that each quote occurs in the cited abstract; no second
   model or rule checks that the quote backs the statement or the label.
3. **Contradicting evidence is under-retrieved.** Contrary probes reached a MYC
   overexpression paper (E3), which was labelled contextual; no item was labelled
   contradicts or inconclusive. The report states this automatically instead of
   implying consensus.
4. **Relevant papers can go unused.** A 2026 pooled CRISPRi screen in K562 (E1) was
   retrieved but not cited, possibly because its abstract does not mention MYC.
5. **Prose is only partly checked.** Signed tokens (`+HBZ`) are checked for gene and
   direction; plain statements such as "HBZ decreases" are not.

Planned follow-up (separate, small): stricter classification rules, e.g. *supports*
or *contradicts* only when the cited study perturbs the same factor in a comparable
system, otherwise *contextual*; released as a new prompt version.
