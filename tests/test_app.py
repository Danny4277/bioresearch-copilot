import json
import re
from pathlib import Path

import pytest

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
    raw = DEFAULT_EXAMPLE.read_text()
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
    assert at.button[0].disabled if at.button else True
    assert not at.tabs  # no report without a key


def test_live_mode_generates_once_and_reuses_the_report(app_test, monkeypatch, hashing_index):
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(hashing_index))
    at = app_test()
    at.query_params["mode"] = "live"
    at.run()
    at.sidebar.toggle[0].set_value(False).run()  # no Europe PMC (offline)
    at.text_area[0].set_value("Does MYC knockdown change erythroid genes?")
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state.generation_count == 1
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]

    at.sidebar.slider[0].set_value(12).run()  # unrelated interaction: no new LLM call
    assert at.session_state.generation_count == 1 and at.tabs

    at.button[0].click().run()  # same question and settings: reuse
    assert at.session_state.generation_count == 1

    at.checkbox[0].check()
    at.button[0].click().run()  # explicit regenerate
    assert at.session_state.generation_count == 2
    assert not at.exception
    report = next(iter(at.session_state.reports.values()))
    assert report.generation.prompt_version == "research-report-v2"
    assert json.loads(report.model_dump_json())["retrieval"]["added_to_index"] == 0
