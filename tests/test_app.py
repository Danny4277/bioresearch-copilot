import json
import re
from pathlib import Path

import pytest

from app import content
from app import view_models as vm
from src.models.embeddings import HashingEmbedder
from src.pipelines.examples import DEFAULT_EXAMPLE, load_example, strip_abstracts
from src.pipelines.perturbation import load_prediction
from src.retrieval.europe_pmc import Paper
from src.retrieval.vector_store import VectorStore

PREDICTIONS, _ = load_prediction()
EXAMPLE = load_example()
APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")

# ----------------------------------------------------------------------------- example file


def test_example_is_historical_and_has_no_restricted_content():
    raw = DEFAULT_EXAMPLE.read_text(encoding="utf-8")
    assert EXAMPLE.kind == "historical_example"
    assert all(e.abstract == "" for e in EXAMPLE.report.evidence)
    assert not re.search(r"AIza[0-9A-Za-z_-]{20,}|GEMINI_API_KEY=\S|hf_[A-Za-z0-9]{20,}", raw)
    assert EXAMPLE.report.generation.prompt_version == "research-report-v1"
    texts = " ".join(a.text for a in EXAMPLE.annotations)
    assert "mean-shift baseline" in texts and "research-report-v2" in texts
    assert vm.same_tokens(EXAMPLE.report.model_predictions, PREDICTIONS)


def test_strip_abstracts_keeps_everything_else():
    report = EXAMPLE.report.model_copy(deep=True)
    report.evidence[0].abstract = "full text"
    stripped = strip_abstracts(report)
    assert stripped.evidence[0].abstract == "" and report.evidence[0].abstract == "full text"
    assert stripped.evidence[0].title == report.evidence[0].title


# ----------------------------------------------------------------------------- view models


def test_token_rows_are_the_ranked_tokens():
    rows = vm.token_rows(PREDICTIONS)
    assert [r["rank"] for r in rows] == list(range(1, 26))
    assert rows[0] == {"rank": 1, "token": "+GYPB", "gene": "GYPB", "direction": vm.POSITIVE}
    assert rows[1]["direction"] == vm.NEGATIVE


def test_decoder_summary_separates_residual_and_lfc_checks():
    s = vm.decoder_summary(PREDICTIONS)
    assert (s.total, s.residual_known, s.residual_disagree) == (25, 25, 25)
    assert (s.lfc_known, s.lfc_disagree) == (25, 14)
    # A historical report without residuals reports them as unknown, not as agreement.
    s_old = vm.decoder_summary(EXAMPLE.report.model_predictions)
    assert s_old.residual_known == 0 and s_old.lfc_known == 25


def test_top_lfc_rows_mark_cellgemma_tokens():
    rows = vm.top_lfc_rows(PREDICTIONS)
    assert len(rows) == 10 and rows[0]["gene"] == "TXNIP"
    assert all("cellgemma_token" in r for r in rows)


def test_publication_cards_link_quotes_and_flags():
    cards = {c.evidence_id: c for c in vm.publication_cards(EXAMPLE.report)}
    assert len(cards) == 12
    e7 = cards["E7"]
    assert e7.cited and e7.citations[0].relationship == "supports"
    assert "DCTPP1-MYC positive feedback loop" in e7.citations[0].quotes[0]
    assert e7.links["PubMed"] == "https://pubmed.ncbi.nlm.nih.gov/42062634/"
    assert cards["E3"].contrary_probe
    assert not cards["E1"].cited and cards["E1"].abstract == ""


def test_notices_include_known_limitations():
    notices = vm.report_notices(EXAMPLE.report)
    texts = [n.text for n in notices]
    assert any("No contradicting" in t for t in texts)
    assert any("Evidence was rated limited" in t for t in texts)
    assert notices[-1].level == "info" and "not independently verified" in texts[-1]


def test_request_key_ignores_whitespace_but_not_settings():
    s = {"k": 12, "fetch": True}
    assert vm.request_key("Is MYC  needed?", s) == vm.request_key(" Is MYC needed? ", s)
    assert vm.request_key("Is MYC needed?", s) != vm.request_key("Is MYC needed?", {**s, "k": 8})


# ----------------------------------------------------------------------------- app


def widget(at, kind: str, key: str):
    """Select a widget by key: indices shift whenever the layout gains a control."""
    matches = [w for w in at.get(kind) if (w.key or "").endswith(key)]
    assert matches, f"no {kind} with key ending {key!r}"
    return matches[0]


def generate_button(at, accept_terms=True):
    """The Generate button. On a hosted page it first ticks the terms box, as a visitor
    must; ``tests/test_terms.py`` covers the gate itself with ``accept_terms=False``."""
    if accept_terms:
        for box in at.checkbox:
            if box.key == "terms_box" and not box.value:
                box.check()
    return next(b for b in at.get("button") if b.label == "Generate report")


def question_box(at):
    return next(t for t in at.text_area if t.label == "Research question")


@pytest.fixture
def app_test():
    from streamlit.testing.v1 import AppTest

    return lambda: AppTest.from_file(APP, default_timeout=60)


@pytest.fixture
def hashing_index(tmp_path):
    embedder = HashingEmbedder(256)
    store = VectorStore(embedder.model_id, embedder.dim)
    papers = [
        Paper(
            id=str(i),
            source="MED",
            pmid=str(i),
            title=f"MYC and K562 study {i}",
            abstract=f"MYC knockdown in K562 cells altered erythroid genes, study {i}.",
        )
        for i in range(1, 6)
    ]
    store.add_papers(papers, embedder)
    store.save(tmp_path)
    return tmp_path


def test_example_mode_renders_offline(app_test, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    at = app_test().run()
    assert not at.exception
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]
    assert len(at.get("download_button")) == 2
    banner = " ".join(i.value for i in at.info)
    assert "Precomputed CellGemma prediction" in banner and "does **not** run CellGemma" in banner
    assert any("Historical report" in w.value for w in at.warning)
    assert any("Decoded expression values are experimental" in e.value for e in at.error)
    assert at.session_state.generation_count == 0


def test_live_mode_without_key_is_disabled(app_test, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "gemini")
    at = app_test()
    at.query_params["mode"] = "live"
    at.run()
    assert not at.exception
    assert any("No Gemini API key" in w.value for w in at.warning)
    assert generate_button(at).disabled
    assert all(b.disabled for b in at.get("button") if (b.key or "").startswith("suggest_"))
    assert not at.tabs  # no report without a key


def test_live_mode_generates_once_and_reuses_the_report(app_test, monkeypatch, hashing_index):
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(hashing_index))
    at = app_test()
    at.query_params["mode"] = "live"
    at.run()
    widget(at, "toggle", "fetch").set_value(False).run()  # no Europe PMC (offline)
    question_box(at).set_value("Does MYC knockdown change erythroid genes?")
    generate_button(at).click().run()
    assert not at.exception
    assert at.session_state.generation_count == 1
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]

    widget(at, "slider", "k").set_value(12).run()  # unrelated interaction: no new LLM call
    assert at.session_state.generation_count == 1 and at.tabs

    generate_button(at).click().run()  # same question and settings: reuse
    assert at.session_state.generation_count == 1

    widget(at, "checkbox", "regenerate").check()
    generate_button(at).click().run()  # explicit regenerate
    assert at.session_state.generation_count == 2
    assert not at.exception
    report = next(iter(at.session_state.reports.values()))
    assert report.generation.prompt_version == "research-report-v2"
    assert json.loads(report.model_dump_json())["retrieval"]["added_to_index"] == 0


# ----------------------------------------------------------------------------- product copy


def test_glossary_covers_every_term_the_views_explain():
    import re

    used = set(
        re.findall(r'explain\(\s*"([a-z_]+)"', Path("app/views.py").read_text(encoding="utf-8"))
    )
    assert used, "no glossary terms are surfaced in the UI"
    assert used <= set(content.GLOSSARY)
    assert all(content.GLOSSARY[t].strip() for t in used)


def test_how_it_works_names_the_four_components_with_sources():
    names = [s.name for s in content.HOW_IT_WORKS]
    assert names == ["CellGemma", "EmbeddingGemma", "Europe PMC", "Gemini"]
    assert all(s.source.startswith("https://") and s.detail for s in content.HOW_IT_WORKS)
    assert all(h for h in content.TAB_HELP.values())
    assert set(content.TAB_HELP) == {"Report", "Publications", "Prediction", "Provenance"}


def test_copy_states_that_predictions_are_precomputed():
    assert "no live CellGemma inference" in content.NO_LIVE_INFERENCE
    joined = " ".join(content.SCIENTIFIC_LIMITATIONS)
    assert "not a measurement" in joined and "residuals" in joined
    assert len(content.SUGGESTED_QUESTIONS) == 4
    assert all(len(q) > 40 for _, q in content.SUGGESTED_QUESTIONS)


def test_example_mode_shows_onboarding_and_about(app_test, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    at = app_test().run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert content.TAGLINE in text and content.NO_LIVE_INFERENCE in text
    assert "Checked citations and quotations" in text  # value proposition
    assert content.FORMER_NAME_NOTICE in text  # transition notice
    labels = [e.label for e in at.get("expander")]
    assert "How it works" in labels and "About, licence and limitations" in labels
    assert "Advanced settings" in labels
    # The onboarding never adds a Gemini call or disturbs the report.
    assert at.session_state.generation_count == 0
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]


def test_suggested_question_fills_the_box_without_calling_gemini(
    app_test, monkeypatch, hashing_index
):
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(hashing_index))
    at = app_test()
    at.query_params["mode"] = "live"
    at.run()
    label, text = content.SUGGESTED_QUESTIONS[2]
    widget(at, "button", f"suggest_{label}").click().run()
    assert not at.exception
    assert question_box(at).value == text
    assert at.session_state.generation_count == 0
    assert not at.tabs  # still no report


def test_advanced_settings_still_drive_the_pipeline(app_test, monkeypatch, hashing_index):
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(hashing_index))
    at = app_test()
    at.query_params["mode"] = "live"
    at.run()
    widget(at, "toggle", "fetch").set_value(False).run()
    widget(at, "slider", "k").set_value(5).run()
    generate_button(at).click().run()
    assert not at.exception
    report = next(iter(at.session_state.reports.values()))
    assert report.generation.settings["k"] == 5
    assert report.retrieval.added_to_index == 0


def test_live_requirements_and_pipeline_wording_are_accurate():
    live = next(c for c in content.MODE_CARDS if c.title.startswith("Live"))
    for needed in ("GEMINI_API_KEY", "embeddings", "embeddinggemma-300m", "index"):
        assert needed in live.needs
    # The live run does retrieval, ranking, synthesis and validation; CellGemma does not run.
    for stage in ("retrieval", "ranking", "synthesis", "validation"):
        assert stage in content.LIVE_PIPELINE
    assert "CellGemma does not run" in content.LIVE_PIPELINE


def test_privacy_notice_names_what_is_sent_and_what_not_to_submit():
    note = content.PRIVACY_NOTE
    assert "Gemini API" in note and "retrieved abstracts" in note
    for forbidden in ("patient data", "confidential", "unpublished"):
        assert forbidden in note
