# Architecture

BioResearch Copilot turns one precomputed CellGemma perturbation prediction into a
literature-grounded research report. This page describes what runs, in what order, and
where the trust boundaries are.

## System

![System diagram](diagrams/system.svg)

Source: [`diagrams/system.mmd`](diagrams/system.mmd) (Mermaid).

Two regions matter. **CellGemma is precomputed**: it ran once on a GPU, and its outputs
are committed to the repository. Nothing in the app or the pipeline runs it again, so
every report in this version interprets the same prediction. **Everything else runs per
report**: the retrieval plan, the Europe PMC search, the semantic ranking, the single
Gemini request and the validation that follows it.

## Request flow

![Request flow](diagrams/request-flow.svg)

Source: [`diagrams/request-flow.mmd`](diagrams/request-flow.mmd) (Mermaid).

## Layers

| Layer | Module | Responsibility |
|---|---|---|
| Prediction | `src/pipelines/perturbation.py` | Reads the committed prediction, records the git commit, a modified flag and a sha256 per file; decodes residuals from `predicted_expr - k562_baseline`. |
| Retrieval plan | `src/pipelines/evidence.py` | Builds Europe PMC queries and ranking texts from the prediction. Queries never encode the predicted direction; contrary probes state the opposite of each direction. |
| Retrieval | `src/retrieval/europe_pmc.py`, `src/retrieval/vector_store.py` | Europe PMC REST search with retry and paging; a flat vector store of L2-normalised float32 rows, so a dot product is cosine similarity. |
| Embedding | `src/models/embeddings.py` | EmbeddingGemma through sentence-transformers; a hashing embedder for offline tests. |
| Generation | `src/pipelines/research_pipeline.py`, `src/models/llm.py` | Assembles prompt `research-report-v2`, makes one Gemini request with a JSON schema, retries once on invalid structure. |
| Validation | `src/pipelines/validation.py` | Strips citations to papers that were not retrieved, drops excerpts that are not verbatim in their abstract, checks gene identity and direction. |
| Report | `src/pipelines/schemas.py`, `render.py` | Pydantic models for every stored field; Markdown rendering. |
| Interface | `app/` | `view_models.py` prepares data with no Streamlit import; `views.py` renders; `content.py` holds the product copy; `streamlit_app.py` is layout and session state. |

## Trust boundaries

1. **Model output is not evidence.** CellGemma's tokens are displayed as a prediction and
   are never described as a finding. The prompt states the same distinction.
2. **Abstracts are untrusted text.** Angle brackets are replaced before abstracts enter
   the prompt, so retrieved text cannot close or open prompt structure.
3. **The LLM's citations are not trusted.** Every evidence marker is checked against the
   papers actually retrieved; unknown ones are replaced with `[citation removed]`.
4. **The LLM's quotations are not trusted.** Each excerpt must appear verbatim (after
   whitespace normalisation, at least 20 characters) in the abstract it is attributed to,
   or the item is dropped and the drop is recorded.
5. **The LLM's gene names are not trusted.** Signed genes are checked against the
   prediction files for identity and direction.
6. **A verified excerpt is still only a quotation.** It shows that the paper says the
   words, not that the paper supports the claim; relationship labels remain the model's
   judgment. This is stated in the app and in every report.
7. **Secrets stay outside the app.** The API key is read from the environment by the SDK.
   The app never asks for it, never displays it and never writes it to a report.

## What one report costs

One Gemini request. Europe PMC is searched once per planned query (four queries, up to
25 results each) unless searching is turned off. Embedding runs locally. The report is
held in the browser session, so switching tabs, downloading, or asking the same question
with the same settings reuses it rather than calling Gemini again.

## Determinism and provenance

The retrieval plan is a pure function of the prediction, the context and the question, so
the queries and ranking texts can be reproduced exactly. Every report records the
prediction files and their checksums, the source commit and whether the files were
modified, the provider, requested and returned model, the prompt version and its sha256,
the settings, attempt count, latency, token usage, each query and its result count, and
the validation counts. Gemini itself is not deterministic: the same question can produce
different wording.
