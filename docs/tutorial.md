# Tutorial: interpreting a CellGemma prediction against the literature

This tutorial is for researchers who want to use PerturbEvidence on their own
computer. It assumes you can open a terminal and run commands, and nothing else: no
machine-learning background is needed.

You will:

1. read a complete, recorded report (**Walkthrough A**, offline, no key);
2. check your install and run the whole pipeline without Gemini (**Walkthrough B**, a
   mock language model in place of Gemini);
3. generate a live report with your own Gemini API key (**Walkthrough C**);
4. learn how to read a report critically and what to do with it.

Allow about 30 minutes, plus a few minutes for each live report.

> **Two kinds of results appear in this tutorial, always labelled.**
> **Live Gemini result**: produced by the real Gemini API, recorded on the date given.
> **Mock result**: produced by the offline stand-in for Gemini, which writes an empty
> placeholder report; it shows that everything around Gemini works, and says nothing
> about the science.

## What the tool does, and what it does not

PerturbEvidence takes **one precomputed CellGemma prediction** — CellGemma's predicted
transcriptional response of K562 cells to CRISPRi knockdown of *MYC* — and asks: *what does
the published literature say about it?* For each question you ask it:

1. builds four Europe PMC searches from the prediction (the target, the cell line,
   knockdown terms, and the predicted genes; **your question is not sent to Europe PMC**);
2. ranks up to about a hundred abstracts against your question with EmbeddingGemma, on
   your computer;
3. sends your question, the prediction and the top-ranked abstracts (12 by default) to
   Gemini, which writes a structured report;
4. checks the report before you see it: every citation must point to a retrieved paper,
   every quotation must appear word for word in its abstract, and every gene it mentions
   must be in the prediction. Anything that fails is removed and listed. These checks do
   not verify the report's prose or its scientific interpretations.

It does **not** run CellGemma (the prediction is precomputed), cover other genes or cell
lines, search beyond Europe PMC abstracts, or give clinical or medical advice. It is a
reading aid for researchers: every claim in a report is something you are meant to check
against its source. [limitations.md](limitations.md) lists what can go wrong.

## Before you start

Install the app as described in [install.md](install.md). For Walkthroughs A and B the
example-only install is enough:

```bash
pip install -e ".[dev,app]"
```

Walkthrough C needs the full install, a Hugging Face login and a Gemini API key; that guide
covers all three.

---

## Walkthrough A: the historical example (offline)

```bash
streamlit run app/streamlit_app.py
```

Your browser opens at http://localhost:8501 in **Historical example (offline)** mode.
Nothing is sent anywhere in this mode.

> **Live Gemini result**, recorded on 2026-12-05 with `gemini-3.8-flash` and prompt
> `research-report-v1`, and shown exactly as recorded. Its question: *"What does
> CellGemma's prediction for MYC knockdown in K562 cells suggest about erythroid
> differentiation and ribosome biogenesis, and how well does published evidence support or
> contradict it?"*

### A1. The Report tab

- **Summary and evidence sufficiency.** Gemini judged the evidence *limited*: relevant
  papers exist, but none tests this exact prediction. The three possible labels are
  *sufficient*, *limited* and *insufficient*.
- **Published evidence.** Four items, each labelled *supports* (2), *contextual* (2),
  *contradicts* (0) or *inconclusive* (0), with the signed genes it relates to and one or
  more verbatim excerpts. **The labels are Gemini's judgment, not a measurement.** One of
  the two notes added to this example explains a case where the label is generous.
- **Interpretations** (3) and **hypotheses** (2): what the prediction might mean, and
  experiments that would test it. These go beyond the literature by design; treat them as
  ideas to evaluate.
- **Validation.** 5 of 5 excerpts were found word for word in their abstracts, and no item
  had to be removed. A verified excerpt proves the words are in the paper, not that the
  paper supports the claim.

### A2. The Publications tab

The 12 abstracts given to Gemini, out of 173 papers in the index used that day, with
title, authors, journal, year, links and ranking score. The committed example keeps only
bibliographic details and the short excerpts quoted in the report: its abstracts were
removed before it was published, so follow the links to read them.

### A3. The Prediction tab

The 25 genes CellGemma generated, in rank order, each signed **+** (predicted up) or
**−** (predicted down). This list of signed tokens is the prediction.

The tab also shows decoded expression changes (log fold change). **Read the caveat
there:** for all 25 generated genes, the decoded value has the opposite sign to the token
in the reference run. The likeliest explanation is that this 25-gene prediction is far
shorter than the average list lengths in the decoder's stored training statistics. A
full-length research prediction for the same cell (v0.1.4) supports that for the top of
the list, but the decoder is not validated, and its signs fail at the bottom of a long
list. The token direction is
treated as the prediction and the decoded values are shown for context only
([decoder-direction-caveat.md](decoder-direction-caveat.md)). Decoded values are not sent
to Gemini.

Genes alternate `+` and `−` in CellGemma's output, so the rank shown is the overall
position, not a measure of size; the tokens carry no magnitudes.

### A4. The Provenance tab

Everything needed to trace the report: the prediction files and their SHA-256 checksums,
the git commit they came from, the Europe PMC queries and how many papers each returned,
the embedding model, the Gemini model requested and returned, the prompt version and its
checksum, token usage (4,687 prompt, 1,572 output and 2,899 thinking tokens), and the
validation record. If two reports disagree, this tab is where you find out why.

### A5. Download

**Download JSON** and **Download Markdown** save the report with its provenance. Both are
generated on your computer.

---

## Walkthrough B: check the install, then run without Gemini

### B1. The offline check (no network at all)

```bash
python scripts/verify_offline.py
```

It loads the prediction and checks its checksums, loads and renders the historical
example, runs the whole pipeline with a **mock language model** on five fabricated papers
and an offline embedder, and renders the app. Expected output (macOS, 2026-12-11):

```text
- committed CellGemma prediction
  prediction: 25 ranked tokens, 10 decoded genes, files at 458013840454, unmodified
- historical example report
  example: 12 publications, 4 evidence items, prompt research-report-v1, renders to 10,473 characters of Markdown
- research pipeline (mock LLM, hashing index)
  pipeline: status complete, prompt research-report-v2, 5 papers ranked, 7 automatic limitations, 0 network calls
- Streamlit app in example mode
  app: example mode renders four tabs with no LLM call

OK: the clone verifies offline — no API key, index, model download or network.
```

The same check passes on clean Linux and Windows installs in CI.

### B2. The setup doctor

```bash
python scripts/doctor.py
```

It lists what is ready and what is missing, with a fix for each problem: Python version,
packages, prediction files, memory and disk, retrieval mode, Hugging Face login and whether
a Gemini key is configured. It never sends a Gemini request and never prints a key. With
`--network` it also checks Europe PMC and your access to EmbeddingGemma, without
downloading it. Two warnings are normal at this point: no Gemini key, and no Hugging Face
login.

### B3. A mock dry run with real retrieval (network, no Gemini)

This runs everything a live report does except the Gemini call: the real Europe PMC
searches and the real EmbeddingGemma ranking, then a placeholder in place of Gemini's
answer. It needs the full install and a Hugging Face login, but no Gemini key, and costs
nothing.

From the command line:

```bash
python scripts/research_report.py --provider mock
```

> **Mock result** (macOS on Apple silicon, Python 3.12, 2026-12-11; EmbeddingGemma already
> downloaded): runtime retrieval ran all four queries and ranked 98 papers in 55 s, most of
> it spent waiting for Europe PMC; peak memory 1.07 GB. The report's status was *complete*
> with evidence *insufficient* and 0 excerpts — the placeholder says nothing, by design.

Or in the app: start it with the mock provider, choose **Live report (Gemini)**, pick a
suggested question and press **Generate report**.

```bash
BIOCOPILOT_LLM_PROVIDER=mock streamlit run app/streamlit_app.py
```

(PowerShell: `$env:BIOCOPILOT_LLM_PROVIDER = "mock"`, then `streamlit run app/streamlit_app.py`.)

The status box shows each step as it happens: the four Europe PMC queries, embedding,
ranking, the (mock) generation and validation. The Publications tab lists the real
retrieved papers; the Report tab shows the placeholder. If this works, a live report needs
only a Gemini key.

---

## Walkthrough C: a live report with your own key

### C1. Before your first live report

- **The key is yours.** Live reports use your own Gemini API key, under your own
  agreement with Google. Check that you are eligible to use the Gemini API where you are
  and for your purpose; using your own key does not exempt you from any of Google's terms.
  Depending on how your Google project is set up (for example, with billing enabled),
  requests may incur charges. With an unpaid (free-tier) key, Google may use what you send
  to improve its products, and human reviewers may read it
  ([data-privacy.md](data-privacy.md)).
- **What is sent to Gemini:** your question, verbatim; the prediction; and the top-ranked
  abstracts. **Do not put patient information, confidential or unpublished research, or
  anything else sensitive in your question.**
- **What it costs in requests:** one Gemini request per report; a transient error is retried,
  up to four attempts in all, each counted. Switching tabs, downloading or asking the same
  question again with the same settings reuses the report you already have.

### C2. Set the key and check

Choose one of the three ways in [install.md](install.md#gemini-api-key-live-reports): an
environment variable, `.streamlit/secrets.toml`, or **Personal API key** mode in the app.
Then:

```bash
python scripts/doctor.py --network
streamlit run app/streamlit_app.py
```

The sidebar's **Live setup** shows where the key was found
(*Your API key (environment or .streamlit/secrets.toml): detected*) and that the index is
built for each report from Europe PMC. On your own computer the app sets **no daily or
per-session limit** of its own; only your Google project's quota applies.

### C3. Generate

1. Choose **Live report (Gemini)** (or **Personal API key** if you paste the key in the
   app).
2. Pick a suggested question, such as **Erythroid differentiation**, or write your own.
3. Leave **Advanced settings** at their defaults the first time (12 abstracts).
4. Press **Generate report** and watch the status box.

The first live report also downloads EmbeddingGemma (about 1.26 GB, once).

> **Live Gemini results** from deployment testing (2026-12-10 and 11, the private hosted
> deployment: a Linux container with a 3 GB memory limit, runtime retrieval, the same code
> as a local install). Three full-coverage reports, each ranking 98 papers:
>
> | | Search Europe PMC | Embed 98 abstracts | Gemini | End to end | Validation |
> | --- | --- | --- | --- | --- | --- |
> | Shared key, cold start | 35.8 s | 26.9 s | 59.3 s (2 requests) | 151 s | 2 of 2 excerpts verified, 0 issues |
> | Personal key, cold start | 20.8 s | 42.9 s | 45.1 s (1 request) | 110 s | 3 of 3 excerpts verified, 0 issues |
> | Shared key, next report | 24.4 s | 41.8 s | 130.8 s (1 request) | 198 s | 3 of 3 excerpts verified, 0 issues |
>
> "Cold start" includes no model download (about 30 s more). Gemini's response time
> varied from 45 s to 230 s across testing, and Europe PMC from under a second to 21 s per
> request. No live report has been timed on a local install for this release: expect the
> search and Gemini steps to take about as long, and the embedding step to depend on your
> computer.

### C4. If something goes wrong

The app tells you what happened and whether anything was sent. The common cases are in
[troubleshooting.md](troubleshooting.md). In short: an incomplete literature search
produces a report that says so on every page; a Gemini quota error pauses live reports
until the quota resets (the app shows when, if Google says); and a bad key is reported as
such and never retried.

---

## Reading a report critically

A report is a structured starting point for reading the literature, not a conclusion.
Before you rely on any part of it:

1. **Check the coverage.** The Provenance tab shows whether all four Europe PMC queries
   completed. If coverage is *incomplete*, the report says so in a warning at the top, and
   relevant papers may be missing.
2. **Read the excerpts in context.** Open the paper. An excerpt can be verbatim and still
   be about a different cell type, a different perturbation or the opposite direction.
3. **Question the labels.** *Supports* and *contradicts* are Gemini's judgments. Ask
   whether the paper tested the same perturbation in the same cells, and in the same
   direction as the signed token.
4. **Mind the decoder caveat.** Use the signed tokens, not the decoded fold changes.
5. **Treat hypotheses as hypotheses.** They are proposals for experiments, generated from
   limited evidence.
6. **Look for what is absent.** Use **Look for disagreement** to make the model search for
   contrary evidence. A report that finds no contradicting paper is not evidence that none
   exists.
7. **Re-run.** A different question, or the same question later, can retrieve different
   papers and produce a different report. The Provenance tab records why.

## Saving and sharing

- Reports live in your browser session until you download them; the command line writes
  them to `data/reports/` (git-ignored).
- **Exports from your own live reports contain the full abstracts Europe PMC returned.**
  Those abstracts belong to their publishers or authors. Keep exports for your own
  research; before publishing one, remove the abstracts or check each article's licence
  ([licensing.md](licensing.md)).
- To cite the software, use [CITATION.cff](../CITATION.cff). Cite the papers a report
  relies on directly, from their own pages, not the report.

## Where next

- [install.md](install.md): platforms, measured requirements and the retrieval options,
  including building your own index for repeatable retrieval.
- [troubleshooting.md](troubleshooting.md): problems and fixes.
- [architecture.md](architecture.md): how the pipeline is put together.
- [limitations.md](limitations.md): what the tool cannot do.
- [CONTRIBUTING.md](../CONTRIBUTING.md): reporting problems and contributing.
