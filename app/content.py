"""Static product copy for the Streamlit app.

Plain data, no Streamlit import, so the wording is unit-testable and lives in one
place. Scientific caveats that also appear in reports are imported from the
pipeline rather than restated here, so the two can never drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.pipelines.perturbation import DECODER_CAVEAT

PRODUCT_NAME = "PerturbEvidence"
TAGLINE = "From perturbation predictions to scientific evidence."
# Temporary, for the transition from the old name (remove after a few releases).
FORMER_NAME_NOTICE = (
    "Formerly BioResearch Copilot: internal version v0.1.0 and v0.1.1, the first public release."
)
REPO_URL = "https://github.com/Danny4277/perturbevidence"
LICENSE = "Apache-2.0"

# Shown wherever someone might assume the app runs the model on their question.
NO_LIVE_INFERENCE = "Precomputed predictions · no live CellGemma inference"

INTRO = (
    "**PerturbEvidence** turns a single-cell perturbation prediction into a research "
    "report you can check. It takes CellGemma's predicted response to a gene knockdown, "
    "searches the published literature for papers that bear on it, and asks a language "
    "model to write up the agreement, the tension and the open questions. Before you see "
    "the report, citations to papers that were not retrieved are removed, quotations are "
    "checked word for word against their abstracts, and gene names and directions are "
    "checked against the prediction. The report's prose and scientific interpretations "
    "are the model's and are not independently verified."
)
AUDIENCE = (
    "It is built for computational and wet-lab researchers reading perturbation screens: "
    "people who want to know whether a model's prediction is consistent with what has "
    "already been published, and what experiment would settle it."
)
VALUE = [
    (
        "Checked citations and quotations",
        "Citations to anything not retrieved are removed before display. Each quotation "
        "must appear word for word in its abstract, and signed genes are checked against "
        "the prediction. The prose and interpretations are not independently verified.",
    ),
    (
        "Prediction and evidence kept apart",
        "CellGemma's output is shown as the model's output. Published findings are shown as "
        "published findings, labelled supports, contradicts, contextual or inconclusive.",
    ),
    (
        "Auditable",
        "Model versions, prompt version and hash, settings, latency, token usage, the exact "
        "queries run and the validation log travel with every report and every export.",
    ),
    (
        "Honest about its limits",
        "Known weaknesses — residual direction, the experimental decoder, unverified "
        "evidence labels — are stated in the app and written into every report.",
    ),
]

FIRST_STEPS = (
    "New here? Stay in **Historical example** mode: it opens a complete report that was "
    "generated on 2026-12-05, works with no API key and no network, and shows exactly what "
    "a live run produces. Switch to **Live report** once the requirements below are met, to "
    "**Personal API key** to use your own Gemini key in this app, or to **Install locally** "
    "to run it on your own machine."
)


@dataclass(frozen=True)
class ModeCard:
    title: str
    needs: str
    cost: str
    body: str
    icon: str


MODE_CARDS = (
    ModeCard(
        title="Historical example (offline)",
        needs="Nothing: no API key, no network, no model download.",
        cost="Opens instantly.",
        body=(
            "A real report from the first live Gemini run, shown as recorded with the "
            "annotations added since. Nothing is regenerated, so what you read is what was "
            "produced that day."
        ),
        icon=":material/history:",
    ),
    ModeCard(
        title="Live report (Gemini)",
        needs=(
            "Four things: a Gemini API key, in `GEMINI_API_KEY` in the shell that starts "
            "Streamlit or in the git-ignored `.streamlit/secrets.toml` (the app never "
            "displays it); the embedding "
            'extras, `pip install -e ".[embeddings,llm,app]"`; access to the '
            "`google/embeddinggemma-300m` weights, a gated Hugging Face repository you must "
            "accept and be logged in for, downloaded once on first use; and a network "
            "connection: each report searches Europe PMC (runtime retrieval), so no index is "
            "needed, although an index built with `scripts/literature_index.py` can be used "
            "instead. `python scripts/doctor.py` and the sidebar report anything missing."
        ),
        cost=(
            "One Gemini request per report, on your own Google project's quota; depending "
            "on its billing setup, requests may incur charges. A report can take several "
            "minutes, depending on Europe PMC and Gemini."
        ),
        body=(
            "Ask your own question about the same precomputed prediction. The question "
            "changes which papers are retrieved and how the report is written."
        ),
        icon=":material/bolt:",
    ),
    ModeCard(
        title="Personal API key",
        needs=(
            "A Gemini API key from Google AI Studio, entered in a masked field and held for "
            "this browser session only. It is sent to the server hosting the app and from "
            "there to Google; your own project's terms and billing apply."
        ),
        cost="One Gemini request per report, on your own project's quota.",
        body=(
            "Ask your own question with your own key, separately from the shared key's "
            "quota. A failure with your key never falls back to the shared one."
        ),
        icon=":material/key:",
    ),
    ModeCard(
        title="Install locally",
        needs="Python 3.10+, git, and your own Gemini API key for live reports.",
        cost="A few minutes to install; your own key's quota.",
        body=(
            "Run the app on your own machine. The historical example works with no key; "
            "the quickstart on GitHub covers live reports."
        ),
        icon=":material/terminal:",
    ),
)


#: The live card as the hosted app shows it: there the key is ours, not the visitor's.
HOSTED_LIVE_CARD = ModeCard(
    title="Live report (shared free-tier key)",
    needs=(
        "Nothing from you: the app uses a shared Gemini free-tier key. Its capacity is "
        "limited and shared by every visitor, so it can run out; the app says so when it does."
    ),
    cost=(
        "One Gemini request per report. A live report takes several minutes and depends on "
        "Europe PMC and Gemini being available; cached suggested questions open at once."
    ),
    body=(
        "Ask your own question about the same precomputed prediction. The question "
        "changes which papers are retrieved and how the report is written."
    ),
    icon=":material/bolt:",
)


def mode_cards(hosted: bool) -> tuple[ModeCard, ...]:
    if not hosted:
        return MODE_CARDS
    return tuple(HOSTED_LIVE_CARD if c.title.startswith("Live report") else c for c in MODE_CARDS)


@dataclass(frozen=True)
class Stage:
    name: str
    role: str
    detail: str
    source: str


LIVE_PIPELINE = (
    "Generating a live report runs the last three components below: Europe PMC retrieval, "
    "semantic ranking with EmbeddingGemma, Gemini synthesis and the validation that "
    "follows it. "
    "CellGemma does not run: its prediction was computed in advance and is read from files "
    "in the repository, so the same prediction underlies every report."
)

HOW_IT_WORKS = (
    Stage(
        name="CellGemma",
        role="predicts the cellular response",
        detail=(
            "A single-cell foundation model that, given a control cell and a perturbation, "
            "generates a ranked list of signed gene tokens. In this version that prediction "
            "is precomputed and committed to the repository; the app reads it from disk."
        ),
        source="https://huggingface.co/google/cellgemma-e4b",
    ),
    Stage(
        name="EmbeddingGemma",
        role="indexes the literature",
        detail=(
            "A 300M-parameter embedding model that turns abstracts into vectors, so papers "
            "can be ranked by similarity to your question, to the experimental context and "
            "to deliberately contrary probes rather than by keyword overlap alone."
        ),
        source="https://huggingface.co/google/embeddinggemma-300m",
    ),
    Stage(
        name="Europe PMC",
        role="supplies the papers",
        detail=(
            "An open index of life-science literature. The app runs direction-neutral "
            "queries built from the perturbation and the predicted genes, and keeps titles, "
            "abstracts and identifiers for the highest-ranked results."
        ),
        source="https://europepmc.org/",
    ),
    Stage(
        name="Gemini",
        role="writes the report",
        detail=(
            "The model receives the ranked gene tokens, the experimental context and the "
            "retrieved abstracts, and must answer in a fixed JSON schema. Its output is then "
            "validated: unknown citations are stripped, unverifiable quotations dropped, and "
            "gene names and directions checked against the prediction files."
        ),
        source="https://aistudio.google.com/",
    ),
)

TAB_HELP = {
    "Report": (
        "The written report: a summary, the published evidence grouped by how it relates to "
        "the prediction, interpretations, testable hypotheses, limitations, and downloads."
    ),
    "Publications": (
        "Every paper that was retrieved, cited or not, with its links, its ranking score and "
        "the quotations verified against its abstract."
    ),
    "Prediction": (
        "CellGemma's own output: the ranked signed gene tokens, and separately the "
        "experimental decoded expression values."
    ),
    "Provenance": (
        "What produced this report: prediction files and their checksums, model and prompt "
        "versions, settings, latency, token usage, the queries run and the validation log."
    ),
}

GLOSSARY = {
    "residual": (
        "CellGemma predicts a **residual**: the part of the response specific to this cell "
        "and this perturbation, measured against the dataset-wide average response to a "
        "perturbation (the mean-shift baseline). A `+` token means the gene is predicted "
        "higher than that average response, which is not the same as higher than the "
        "untreated control."
    ),
    "lfc": (
        "**LFC** (log fold change) is the predicted expression minus the untreated control, "
        "so it includes the dataset-wide mean shift as well as the residual. A token's sign "
        "and its LFC sign can legitimately differ for that reason."
    ),
    "evidence_strength": (
        "**Evidence strength** is the model's own verdict on the retrieved papers: "
        "`sufficient` when they bear directly on the prediction, `limited` when they are "
        "indirect, from other cell types, or too few. It is a judgment, not a measurement."
    ),
    "citation_validation": (
        "Before a report is displayed, every citation marker is matched against the papers "
        "actually retrieved and anything unknown is removed; every quotation must appear "
        "verbatim in the abstract it is attributed to, or the item is dropped; and every "
        "gene name and direction is checked against the prediction files. The counts in the "
        "Provenance tab record what passed and what was removed. These checks do not "
        "verify the report's prose or its scientific interpretations."
    ),
    "relationships": (
        "Each piece of evidence is labelled **supports**, **contradicts**, **contextual** or "
        "**inconclusive** by the language model. These labels are its judgment and are not "
        "independently verified; a verified quotation shows that the paper says it, not that "
        "it supports the claim."
    ),
    "decoder": DECODER_CAVEAT,
}

SUGGESTED_QUESTIONS = (
    (
        "Erythroid differentiation",
        "What does CellGemma's prediction for MYC knockdown in K562 cells suggest about "
        "erythroid differentiation, and how well does published evidence support or "
        "contradict it?",
    ),
    (
        "Ribosome biogenesis",
        "Is the predicted downward shift in ribosome biogenesis and translation genes after "
        "MYC knockdown consistent with published work in K562 or other haematopoietic cells?",
    ),
    (
        "Look for disagreement",
        "Which parts of this MYC knockdown prediction are contradicted, unsupported or only "
        "indirectly addressed by the published literature?",
    ),
    (
        "Mechanism and next experiment",
        "What mechanism would explain the predicted gene changes after MYC knockdown in "
        "K562 cells, and what experiment would best distinguish the competing explanations?",
    ),
)

ACKNOWLEDGMENTS = (
    ("CellGemma, EmbeddingGemma and Gemini", "Google", "https://gemma.ai/models/cellgemma/"),
    ("Europe PMC", "EMBL-EBI and partners", "https://europepmc.org/"),
    ("Streamlit", "the Streamlit project", "https://streamlit.io/"),
)

#: Shown directly above the question box in both live modes.
DO_NOT_SUBMIT = (
    "Your question is sent verbatim to Google's Gemini API. Do not submit personal or "
    "patient information, confidential research or unpublished sensitive data."
)

PRIVACY_NOTE = (
    "**What a live report sends.** Your question, the experimental context, the ranked "
    "gene tokens and the retrieved abstracts are sent to the Gemini API; the Europe PMC "
    "queries are built from the prediction, not from your question. Do not submit "
    "patient data, confidential research material or unpublished findings. On a free "
    "API key, Google's terms say submitted content may be used to improve its products "
    "and may be read by human reviewers, and tell you not to send sensitive or "
    "confidential information."
)

ABOUT = (
    f"{PRODUCT_NAME} is an early-access research preview, released under the {LICENSE} "
    "licence, for professional or academic research by adults aged 18 or over. It is a "
    "tool for reading predictions against the literature, not a source of biological or "
    "clinical conclusions, and not for clinical use or medical advice. Hosted use is "
    "governed by the Terms of Use below, which include the Gemma use restrictions."
)

SCIENTIFIC_LIMITATIONS = (
    "The prediction is a model output, not a measurement: one K562 control cell, one greedy "
    "CellGemma run, computed in advance on a GPU.",
    "Token signs are residuals against the dataset-wide mean-shift baseline, not fold "
    "changes against the untreated control.",
    "The prediction is a short, 25-gene list (a 50-token generation budget); its order "
    "carries no magnitudes.",
    "Decoded expression values are experimental: every decoded residual of this 25-gene "
    "list disagrees in sign with its token. A separate full-length research prediction "
    "suggests the short list is the cause, but the decoder is not validated and its "
    "values are not used in reports.",
    "The perturbation is a CRISPRi knockdown, a partial loss of expression; results from "
    "knockout or overexpression studies transfer only in part.",
    "Evidence relationship labels are the language model's judgment and are not "
    "independently verified.",
    "Evidence is limited to Europe PMC titles and abstracts returned by the queries run; "
    "full texts and unretrieved papers are not considered.",
    "An absence of contradicting evidence in a report does not show that none exists.",
)
