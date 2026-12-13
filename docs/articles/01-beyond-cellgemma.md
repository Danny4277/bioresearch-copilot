# Beyond CellGemma: Building a Literature-Grounded Research Copilot for Single-Cell Perturbation Predictions

> **Draft for review, not published.** The title predates the rename to PerturbEvidence
> and is kept for review. Figures are measurements with their dates. Live
> Gemini results and mock (no Gemini) results are labelled separately.

A single-cell foundation model can tell you how it expects a cell to respond when you knock
a gene down. That is where a researcher's work starts, not where it ends. The next questions
are the ones a reviewer would ask: does the published literature agree with this prediction,
where does it disagree, and what experiment would settle it?

PerturbEvidence (formerly BioResearch Copilot) is an open-source tool that tries to answer
those questions without pretending to more certainty than it has. It takes one CellGemma
prediction, retrieves
papers from Europe PMC, ranks them with EmbeddingGemma, and asks Gemini to write a
structured report — then checks its citations, quotations and gene names before anyone
reads it. (Those checks cover only those three things, as described below.) This article describes
how it is built, what its checks prove, and, just as important, what they do not.

## The prediction, and what it is not

CellGemma is an open biological foundation model built on Gemma 4 E4B. It takes a cell's
baseline gene expression and a perturbation and predicts how the transcriptome shifts,
writing its answer as a ranked list of gene tokens, each signed up or down.

The prediction this project interprets is a **CRISPRi knockdown of MYC in one K562 control
cell**. It was computed once, in advance, on an NVIDIA Tesla T4 GPU: a single greedy run
that produced 25 signed gene tokens. The outputs are committed to the repository with their
checksums, and every report records them.

Three properties of that prediction shape everything downstream:

- **It is precomputed.** The tool never runs CellGemma. A user's question changes which
  papers are read and how the report is written; it does not change the prediction, and
  the tool cannot answer questions about other genes or cell lines.
- **It is one cell and one run.** Nothing here averages over cells or seeds.
- **Its signs are residuals.** CellGemma predicts the shift relative to a dataset-wide
  average perturbation response. "+GENE" means above that average response, not
  necessarily above the untreated control.

There is also a known problem we have not resolved. CellGemma's expression decoder turns
the tokens into estimated expression changes. Reproducing the official decoder exactly, we
found that all 25 decoded residuals have the opposite sign to their tokens; flipping one
flag, as a diagnostic only, brings 22 of 25 into agreement. That points to a possible
direction-encoding issue but does not prove one. Our response was conservative: the token
direction is treated as the prediction, decoded values are shown only in a separate
experimental section, and from the second version of the prompt onward they are not given
to the language model at all.

## Retrieval that does not lead the witness

The most direct way to make a language model agree with a prediction is to search for
papers that confirm it. The retrieval plan is built to avoid that.

**Four Europe PMC queries**, built deterministically from the prediction: the target with
the cell line; the target with knockdown-type terms (knockdown, CRISPRi, depletion, loss of
function, inhibition); and the target with the predicted-up genes and with the
predicted-down genes. None of the queries encodes a direction, and none uses the user's
question, so the question never leaves the user's computer except in the request to
Gemini. Each query returns up to 25 papers.

**Ranking on the user's computer.** EmbeddingGemma embeds every title and abstract and
scores it against several texts: the user's question; a context text ("transcriptional
effects of MYC knockdown in K562 cells"); neutral texts naming the up and down genes; and
**contrary probes** — sentences that state the *opposite* of each predicted direction. A
paper reporting that MYC loss *decreases* a gene the model predicts goes up should score
well against a contrary probe and reach the shortlist.

**A diverse shortlist.** Each ranking text first contributes its best paper not already
chosen, so the contrary probes are always represented; the remaining places go to the best
scores overall. Twelve abstracts go to the model.

Every report records the exact queries, how many papers each returned, and whether
literature coverage was complete. If a search fails or is cut short, the report says so;
if nothing is found, Gemini is not called at all.

## A schema instead of an essay

Gemini receives the signed tokens and their ranks, the experimental context, and the twelve
abstracts, and must answer in a fixed JSON schema:

- a summary with an overall judgment of the evidence: *sufficient*, *limited* or
  *insufficient*;
- evidence items, each labelled *supports*, *contradicts*, *contextual* or *inconclusive*,
  tied to specific signed genes, with one or more verbatim excerpts as support;
- interpretations of what the prediction might mean;
- hypotheses, each with a proposed experiment;
- limitations.

The schema keeps the model's prediction and the literature in separate places, so that a
reader can never mistake one for the other.

## Validation: what it proves

Language models invent citations and misquote. The pipeline does not trust any of the
model's references:

1. **Citations.** Every evidence marker is checked against the papers actually retrieved.
   A citation to anything else is replaced with "[citation removed]".
2. **Quotations.** Each excerpt must appear word for word (after whitespace normalisation,
   and at least 20 characters long) in the abstract it is attributed to. If it does not,
   the item is dropped and the drop is recorded.
3. **Genes.** Gene names and directions are checked against the prediction files.
4. **Untrusted text.** Abstracts are treated as untrusted input: angle brackets are
   replaced before they enter the prompt, so retrieved text cannot open or close the tags
   that delimit it. That reduces interference with the prompt's structure; it does **not**
   eliminate prompt-injection risk. An abstract can still contain ordinary sentences that
   read like instructions, and the model may follow them. The fixed schema and the checks
   above limit what such text could change in a report, but they cannot rule it out.

## Validation: what it does not prove

This is the point most easily lost. **A verified quotation is a quotation, not a verified
conclusion.** Verification shows that a paper contains those words. It does not show that
the paper supports the claim the report attaches to them, that the experiment behind it
transfers to K562 cells, or that the conclusion is scientifically right. More generally,
the report's prose — its summary, interpretations and hypotheses — is the model's writing
and is not independently verified; only citations, quotations and signed genes are
checked.

The relationship labels are the model's judgment, and in our runs they skew generous: a
paper from another cell type or another kind of perturbation can be called *supports* when
*contextual* is accurate. No report so far has returned a *contradicts* item — which is not
evidence that contradicting literature does not exist; the contrary probes widen the search
but cannot create disagreement that the retrieved abstracts do not contain. And relevant
papers can be retrieved and still go uncited: in two separate live runs, a K562 CRISPRi
single-cell screen was ranked first by retrieval and not cited by the model.

The tool states these limits in the interface and writes them into every report, because a
report that hides them is more dangerous than no report at all.

## Provenance: so two reports can be compared

Every report carries its audit trail, in the app and in both exports: the prediction files
and their SHA-256 checksums, the commit they came from and whether they were modified; the
embedding model; the requested and returned Gemini model; the prompt version and its
checksum; settings, attempt count, timings and token usage; each query and its result count;
literature coverage; and the validation record. The retrieval plan is deterministic.
Gemini is not, so the same question can produce different wording and labels; when two
reports disagree, provenance is where you find out why.

## A worked example

The project ships a recorded report as its historical example. It is a **live Gemini
result**, recorded on 2026-12-05 with `gemini-3.8-flash` and the first version of the
prompt, and shown exactly as recorded (abstracts removed before publication; bibliographic
details and the short verified excerpts kept). The question asked what the prediction
suggests about erythroid differentiation and ribosome biogenesis.

- Twelve abstracts, from 173 papers in the literature index used that day, went to the
  model.
- Gemini judged the evidence **limited**: relevant papers exist, but none tests this exact
  prediction.
- It returned four evidence items — two labelled *supports*, two *contextual*, none
  *contradicts* or *inconclusive* — three interpretations and two hypotheses.
- All five excerpts were found word for word in their abstracts, and no item had to be
  removed.

Read with the caveats above, that is a useful shape for a first look: a clear statement
that the literature does not directly test the prediction, a short list of papers to read,
and hypotheses to evaluate — not a verdict.

## What it costs to run, and where it runs

The tool is local-first: researchers install it on macOS, Linux or Windows and use their own
credentials. Installing it needs an internet connection; once installed, the historical
example runs offline with no API key. **A live report still depends on three
external services**: Europe PMC for the search, Hugging Face for the one-time EmbeddingGemma
download, and the Gemini API for the report.

**Live Gemini results**, from three full-coverage reports on a private test deployment
(2026-12-10 and 11; a Linux container with a 3 GB memory limit, the same retrieval as a
local install): Europe PMC search took 21–36 s, ranking 98 papers with EmbeddingGemma on CPU
27–43 s, and Gemini 45–131 s (one report needed two requests), for 110–198 s end to end,
including about 30 s to load EmbeddingGemma on a cold start. Every excerpt was verified.
The app process peaked at 1.68–1.78 GB of resident memory; the container's own memory
counter, which also counts file cache, reached its 3 GB limit, with no confirmed out-of-memory
restart. Across all testing, a single Gemini request took up to 230 s.

**Mock result**, with an offline stand-in for Gemini (macOS on Apple silicon, 2026-12-11):
real retrieval and ranking of 98 papers took 55 s with a peak process memory of 1.07 GB. That shows the
machinery around Gemini works; it says nothing about report quality.

Building and testing the project cost $0: free hosting, a free-tier Gemini project with no
billing account, and free continuous integration. A researcher's live reports are a
separate matter: they use the researcher's own Gemini key and count against their own
Google project, which may incur charges depending on how it is set up.

## Limits and next steps

The obvious next step is the one this version deliberately leaves out: live CellGemma
inference, so that a question can be asked about any gene and cell line rather than one
precomputed prediction. Verifying CellGemma on TPU is pending; no TPU result is claimed
here. Other directions: stricter evidence labelling, reading full text where article
licences allow, and settling the decoder question with the model's maintainers.

Until then, the tool does one narrow thing carefully: it turns one prediction into a short,
checkable reading list with its reasoning attached, and it tells you exactly how far to
trust it.

## Getting started

The installation guide, a tutorial that starts with the offline example, and the setup
check are in the repository:
**<https://github.com/Danny4277/bioresearch-copilot#quickstart>**. Install it, read the
historical example, then try a dry run without Gemini before your first live report.

## References

Models and data

1. CellGemma model card. <https://gemma.ai/models/cellgemma/model-card/>; weights:
   <https://huggingface.co/google/cellgemma-e4b>
2. Replogle et al., *Cell* (2022): the K562 genome-scale CRISPRi Perturb-seq screen, the
   most likely source of the control cell (the model card names "Nadig & Replogle
   Perturb-seq"). Processed data (CC BY 4.0): <https://doi.org/10.25452/figshare.plus.20029387>
3. EmbeddingGemma. <https://gemma.ai/models/embeddinggemma/>; weights:
   <https://huggingface.co/google/embeddinggemma-300m>

Services and terms

4. Europe PMC RESTful Web Service. <https://europepmc.org/RestfulWebService>
5. Gemini API Additional Terms of Service. <https://aistudio.google.com/docs/terms>
6. Gemma Terms of Use. <https://gemma.ai/resources/terms/>

Project records (the source of every figure in this article)

7. Architecture and trust boundaries:
   <https://github.com/Danny4277/bioresearch-copilot/blob/main/docs/architecture.md>
8. Decoder direction caveat:
   <https://github.com/Danny4277/bioresearch-copilot/blob/main/docs/decoder-direction-caveat.md>
9. The historical example as recorded:
   <https://github.com/Danny4277/bioresearch-copilot/blob/main/docs/step3-live-demo.md>
10. Deployment test measurements:
    <https://github.com/Danny4277/bioresearch-copilot/blob/main/docs/step6-deployment-testing.md>
11. Installation measurements:
    <https://github.com/Danny4277/bioresearch-copilot/blob/main/docs/install.md>
12. Limitations: <https://github.com/Danny4277/bioresearch-copilot/blob/main/docs/limitations.md>

---

*PerturbEvidence is open source under Apache-2.0:
<https://github.com/Danny4277/bioresearch-copilot>. It is an independent research project,
not affiliated with, sponsored by or endorsed by Google, EMBL-EBI or Hugging Face. It is not
a clinical tool, and nothing it produces is medical advice.*
