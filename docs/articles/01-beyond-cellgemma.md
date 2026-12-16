# Beyond CellGemma: Literature-Grounded Interpretation of Single-Cell Perturbation Predictions with PerturbEvidence

*By Daniel Hernandez*

> **A technical research write-up, not a peer-reviewed publication.** Figures are
> measurements with their dates. CellGemma's prediction is precomputed; "live" in this
> article always means a live Gemini request, never live CellGemma inference. Live Gemini
> results and mock (no Gemini) results are labelled separately.

> **Correction, 14 December 2026.** As first published on 13 December, this article said
> the decoder's sign disagreement "points to a possible direction-encoding issue". A
> follow-up investigation points instead to the decoder being applied to a 25-gene list,
> far shorter than the average list lengths in the decoder's stored training statistics:
> raising both list-length inputs to synthetic lengths of 200 genes or more brings all 25
> signs into agreement. That explanation is still unconfirmed. In "The
> prediction, and what it is not", the decoder paragraph has been revised and a note on
> the prediction's length added; the closing next step on the decoder was updated to
> match. Nothing else in the article changed.

> **Correction, 15 December 2026.** A follow-up experiment generated a full-length
> prediction for the same cell on local hardware: 512 signed gene entries (507 distinct
> genes), ending on the model's own end-of-sequence token. Decoded inside that list, the
> first 25 entries agree in sign with their tokens, which supports the truncated-list
> explanation for the original disagreement. It does not validate the decoder: agreement
> falls to zero in the bottom quarter of each list, and no decoded value has been
> compared with measured expression. The application still interprets the original
> 25-gene prediction. The decoder paragraph, the note on the prediction's length and the
> closing next steps were updated to match, and a reference was added. Nothing else in
> the article changed.

A single-cell foundation model can tell you how it expects a cell to respond when you knock
a gene down. That is where a researcher's work starts, not where it ends. The next questions
are the ones a reviewer would ask: does the published literature agree with this prediction,
where does it disagree, and what experiment would settle it?

PerturbEvidence (formerly BioResearch Copilot) is an open-source tool that tries to answer
those questions without pretending to more certainty than it has. It takes one CellGemma
prediction, retrieves
papers from Europe PMC, ranks them with EmbeddingGemma, and asks Gemini to write a
structured report — then checks its citations, quotations and signed gene references
before anyone reads it. (Those checks cover only those three things, as described below.) This article describes
how it is built, what its checks prove, and, just as important, what they do not.

## The prediction, and what it is not

CellGemma is an open biological foundation model built on Gemma 4 E4B [1]. It takes a cell's
baseline gene expression and a perturbation and predicts how the transcriptome shifts,
writing its answer as a ranked list of gene tokens, each signed up or down.

The prediction this project interprets is a **CRISPRi knockdown of MYC in one K562 control
cell** [2]. It was computed once, in advance, on an NVIDIA Tesla T4 GPU: a single greedy run
that produced 25 signed gene tokens. The outputs are committed to the repository with their
checksums, and every report records them.

Three properties of that prediction shape everything downstream:

- **It is precomputed.** The tool never runs CellGemma: there is no live inference. A user's question changes which
  papers are read and how the report is written; it does not change the prediction, and
  the tool cannot answer questions about other genes or cell lines.
- **It is one cell and one run.** Nothing here averages over cells or seeds.
- **Its signs are residuals.** CellGemma predicts the shift relative to a dataset-wide
  average perturbation response. "+GENE" means above that average response, not
  necessarily above the untreated control.
- **It is short.** The prediction is 25 genes, generated with a 50-token budget (the
  official notebook says to use far more for a full prediction), so it covers only the top of
  CellGemma's ranked list. A later experimental run for the same cell, with a large
  budget, stopped on its own after 512 entries; that run is a research record, not what
  the tool interprets [13].

There is also a known problem we have not fully resolved. CellGemma's expression decoder turns
the tokens into estimated expression changes. Reproducing the official decoder (within
numerical tolerance), we found that all 25 decoded residuals have the opposite sign to
their tokens. The decoder's stored training-feature statistics average about 1,000 `+` and
600 `−` genes per list. When both list-length inputs are raised together to synthetic
lengths of 200 genes or more, the same 25 genes decode with their tokens' signs, although
on such long synthetic lists agreement deteriorates toward the bottom [8]. The likeliest
explanation is therefore a 25-gene list far shorter than those averages, not a
direction-encoding error. A later full-length prediction supports this for the top of the
list: decoded inside it, the first 25 entries agree with their tokens. Further down,
agreement collapses, reaching zero in the bottom quarter of each list [13]. Matching
signs would not by themselves make the decoded numbers reliable, and none has been
compared with measured expression.
Our response was conservative: the token direction is treated as the prediction,
decoded values are shown only in a separate experimental section, and from the second
version of the prompt onward they are not given to the language model at all.

## Retrieval that does not lead the witness

The most direct way to make a language model agree with a prediction is to search for
papers that confirm it. The retrieval plan is built to avoid that.

**Four Europe PMC queries** [4], built deterministically from the prediction: the target with
the cell line; the target with knockdown-type terms (knockdown, CRISPRi, depletion, loss of
function, inhibition); and the target with the predicted-up genes and with the
predicted-down genes. None of the queries encodes a direction, and none uses the user's
question, so the question never leaves the user's computer except in the request to
Gemini. Each query returns up to 25 papers.

**Ranking on the user's computer.** EmbeddingGemma [3] embeds every title and abstract and
scores it against several texts: the user's question; a context text ("transcriptional
effects of MYC knockdown in K562 cells"); neutral texts naming the up and down genes; and
**contrary probes** — sentences that state the *opposite* of each predicted direction. A
paper reporting that MYC loss *decreases* a gene the model predicts goes up would tend to
score well against a contrary probe, which gives it a better chance of reaching the
shortlist.

**A diverse shortlist.** Each ranking text first contributes its best paper not already
chosen, so every contrary probe places its closest match on the shortlist — though that
paper may turn out not to contradict anything. The remaining places go to the best scores
overall. Twelve abstracts go to the model.

Every report records the exact queries, how many papers each returned, and whether
literature coverage was complete. "Complete" means that the planned queries all ran
successfully and returned their results; it does not mean that all relevant published
literature was examined. If a search fails or is cut short, the report says so; if
nothing is found, Gemini is not called at all.

![System diagram. Precomputed: CellGemma ran once on a GPU and its prediction files are committed. Per report: the retrieval plan feeds the Europe PMC search, EmbeddingGemma ranks the results, Gemini writes a structured report, and validation checks citations, quotations and signed gene references before the report, its provenance and exports are shown.](../diagrams/system.svg "System overview: what is precomputed, and what happens for each report.")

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

The schema keeps the model's prediction and the literature in separate fields, which makes
it harder for a reader to mistake one for the other. It does not stop the model from
misreading a paper, or a reader from over-reading a report.

## Validation: what it proves

Language models invent citations and misquote. The pipeline does not trust any of the
model's references:

1. **Citations.** Every evidence marker is checked against the papers actually retrieved.
   A citation to anything else is replaced with "[citation removed]".
2. **Quotations.** Each excerpt must appear word for word in the title or abstract it is
   attributed to, ignoring differences in whitespace, letter case and quote or dash
   characters, and must be at least 20 characters long. An excerpt that fails is removed;
   an evidence item left with no verified excerpt is dropped, and every removal is
   recorded.
3. **Signed gene references.** References written as a signed gene — `+GENE` or `-GENE` —
   are checked against the genes and directions in the prediction files. In the report's
   structured fields a mismatch is removed; in its prose it is flagged. Gene names written
   without a sign, and everything else the prose says about genes, are not checked.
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
and is not independently verified; only citations, quotations and signed gene references
are checked.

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

Every report carries its audit trail [7], in the app and in both exports: the prediction files
and their SHA-256 checksums, the commit they came from and whether they were modified; the
embedding model; the requested and returned Gemini model; the prompt version and its
checksum; settings, attempt count, timings and token usage; each query and its result count;
literature coverage; and the validation record. The retrieval plan is deterministic.
Gemini is not, so the same question can produce different wording and labels; when two
reports disagree, provenance is where you find out why.

![The Provenance tab of the historical example: checksums, models, prompt version, timings and validation record.](../screenshots/05-provenance.png "Provenance of the historical example: prediction checksums, models, prompt version, settings, timings and the validation record.")

## A worked example

The project ships a recorded report as its historical example [9]. It is a **live Gemini
result** — a real Gemini request about the same precomputed CellGemma prediction —
recorded on 2026-12-05 with `gemini-3.8-flash`, and shown exactly as recorded (abstracts
removed before publication; bibliographic details and the short verified excerpts kept).

It used the **first version of the prompt (v1)**, which still gave the model the
experimental decoded expression values next to the gene tokens. Reports made today use
prompt v2, which excludes those values because of the decoder caveat above; a report
records its prompt version and checksum, so the two can be told apart. The question asked what the prediction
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

![The Report tab of the historical example: summary, evidence judgment, evidence items with labels and verified excerpts.](../screenshots/02-report.png "The historical example's report: the summary judgment, then evidence items with their labels, linked genes and verified excerpts.")

## What it costs to run, and where it runs

The tool is local-first: researchers install it on macOS, Linux or Windows and use their own
credentials. Researchers must check that they are eligible to use the Gemini API where they
are, under its terms [5], and accept the Gemma terms [6] to download EmbeddingGemma.
Installing it needs an internet connection; once installed, the historical
example runs offline with no API key. **A live report still depends on three
external services**: Europe PMC for the search, Hugging Face for the one-time EmbeddingGemma
download, and the Gemini API for the report.

**Live Gemini results**, from three full-coverage reports (every planned query completed)
on a private test deployment
(2026-12-10 and 11; a Linux container with a 3 GB memory limit, the same retrieval as a
local install) [10]: Europe PMC search took 21–36 s, ranking 98 papers with EmbeddingGemma on CPU
27–43 s, and Gemini 45–131 s (one report needed two requests), for 110–198 s end to end,
including about 30 s to load EmbeddingGemma on a cold start. Every excerpt was verified.
The app process peaked at 1.68–1.78 GB of resident memory; the container's own memory
counter, which also counts file cache, reached its 3 GB limit, with no confirmed out-of-memory
restart. Across all testing, a single Gemini request took up to 230 s.

**Mock result**, with an offline stand-in for Gemini (macOS on Apple silicon, 2026-12-11):
real retrieval and ranking of 98 papers took 55 s with a peak process memory of 1.07 GB [11]. That shows the
machinery around Gemini works; it says nothing about report quality.

Building and testing the project cost $0: free hosting, a free-tier Gemini project with no
billing account, and free continuous integration. A researcher's live reports are a
separate matter: they use the researcher's own Gemini key and count against their own
Google project, which may incur charges depending on how it is set up.

## Limits and next steps

The obvious next step is the one this version deliberately leaves out: live CellGemma
inference, so that questions could cover additional perturbations and cell lines, within
the scope CellGemma supports, rather than one precomputed prediction. Running or verifying CellGemma on TPU has not been done; no TPU
result is claimed here. The full list of known limitations is in the repository [12]. Other directions: stricter evidence labelling, reading full text where article
licences allow, finding out why the decoder's signs fail toward the bottom of a
full-length list, and comparing predictions with measured expression, bearing in mind that
the most accessible K562 data come from CellGemma's own training-data family.

Until then, the tool does one narrow thing carefully: it turns one prediction into a short,
checkable reading list with its reasoning attached, and it tells you exactly how far to
trust it.

## Getting started

The installation guide, a tutorial that starts with the offline example, and the setup
check are in the repository:
**<https://github.com/Danny4277/perturbevidence#quickstart>**. Install it, read the
historical example, then try a dry run without Gemini before your first live report.

- Project page: <https://danny4277.github.io/perturbevidence/>
- Installation guide: <https://github.com/Danny4277/perturbevidence/blob/main/docs/install.md>
- Release v0.1.2, current when this article was first published:
  <https://github.com/Danny4277/perturbevidence/releases/tag/v0.1.2>
- Release v0.1.3, with the first decoder correction:
  <https://github.com/Danny4277/perturbevidence/releases/tag/v0.1.3>
- Current release, v0.1.4, with the full-length follow-up:
  <https://github.com/Danny4277/perturbevidence/releases/tag/v0.1.4>

## References

### Models and data

1. CellGemma model card. <https://gemma.ai/models/cellgemma/model-card/>; weights:
   <https://huggingface.co/google/cellgemma-e4b>
2. Replogle et al., *Cell* (2022): the K562 genome-scale CRISPRi Perturb-seq screen, the
   most likely source of the control cell (the model card names "Nadig & Replogle
   Perturb-seq"). Processed data (CC BY 4.0): <https://doi.org/10.25452/figshare.plus.20029387>
3. EmbeddingGemma. <https://gemma.ai/models/embeddinggemma/>; weights:
   <https://huggingface.co/google/embeddinggemma-300m>

### Services and terms

4. Europe PMC RESTful Web Service. <https://europepmc.org/RestfulWebService>
5. Gemini API Additional Terms of Service. <https://aistudio.google.com/docs/terms>
6. Gemma Terms of Use. <https://gemma.ai/resources/terms/>

### Project records (the source of every figure in this article)

7. Architecture and trust boundaries:
   <https://github.com/Danny4277/perturbevidence/blob/main/docs/architecture.md>
8. Decoder direction caveat:
   <https://github.com/Danny4277/perturbevidence/blob/main/docs/decoder-direction-caveat.md>
9. The historical example as recorded:
   <https://github.com/Danny4277/perturbevidence/blob/main/docs/step3-live-demo.md>
10. Deployment test measurements:
    <https://github.com/Danny4277/perturbevidence/blob/main/docs/step6-deployment-testing.md>
11. Installation measurements:
    <https://github.com/Danny4277/perturbevidence/blob/main/docs/install.md>
12. Limitations: <https://github.com/Danny4277/perturbevidence/blob/main/docs/limitations.md>
13. Full-length generation and decoder follow-up (experimental):
    <https://github.com/Danny4277/perturbevidence/blob/main/docs/phase3/findings.md>

---

*PerturbEvidence is open source under Apache-2.0:
<https://github.com/Danny4277/perturbevidence>. It is an independent research project,
not affiliated with, sponsored by or endorsed by Google, EMBL-EBI or Hugging Face. It is not
a clinical tool, and nothing it produces is medical advice.*
