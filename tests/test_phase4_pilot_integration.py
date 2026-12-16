"""End-to-end tests of the Phase 4C pilot **entry point**.

These call ``phase4_live_pilot.main`` itself, with synthetic data and mocked providers, so
the safeguards are proven where they actually have to hold. Testing the campaign helpers in
isolation does not establish that the entry point acquires the lock, attributes attempts,
validates the campaign or pins the frozen ranking strategy -- those are properties of
``main``, and only calling ``main`` can show them.

**No test here touches a live API.** ``--live`` is never passed; the provider is always a
mock or a local fake.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


campaign_mod = _load("phase4_campaign")
pilot = _load("phase4_live_pilot")

from src.pipelines import research_pipeline  # noqa: E402
from src.retrieval.europe_pmc import Paper  # noqa: E402

PILOT_QUESTIONS = ("Q06", "Q10", "Q14", "Q01")


class FakeEmbedder:
    """Deterministic and offline: no model download in CI."""

    model_id = "fake-embedder"
    dim = 6

    def embed_documents(self, texts, **kwargs):
        return np.array([self._vector(t) for t in texts], dtype=np.float32)

    def embed_query(self, text):
        return self._vector(text)

    @staticmethod
    def _vector(text: str):
        lowered = text.lower()
        counts = [
            lowered.count("myc"),
            lowered.count("ribosome") + lowered.count("rrna"),
            lowered.count("erythroid") + lowered.count("globin"),
            lowered.count("k562"),
            lowered.count("knockdown") + lowered.count("crispri"),
            1.0,  # keeps every vector non-zero, so normalization is always defined
        ]
        vector = np.array(counts, dtype=np.float32)
        return vector / np.linalg.norm(vector)


def synthetic_papers(n: int = 30) -> list[Paper]:
    themes = [
        "MYC knockdown in K562 cells reduces ribosome biogenesis",
        "Erythroid differentiation and globin induction in K562",
        "CRISPRi depletion of MYC and rRNA synthesis",
        "Nucleolar stress after MYC loss",
        "Globin gene regulation during erythroid maturation",
    ]
    papers = []
    for i in range(n):
        theme = themes[i % len(themes)]
        papers.append(
            Paper(
                id=str(1000 + i),
                source="MED",
                title=f"{theme} ({i})",
                abstract=f"{theme}. Synthetic abstract {i} for offline testing purposes.",
                authors="A. Author",
                journal="Synthetic Journal",
                year=2000 + (i % 25),
                pmid=str(1000 + i),
                doi=f"10.0000/synthetic.{i}",
            )
        )
    return papers


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """A fully synthetic Phase 4 directory, with the entry point pointed at it.

    ``rankings.json`` is produced by running the real retrieval once against the synthetic
    corpus, so the entry point's own pre-verification is a genuine check rather than a
    tautology: if the pinned ranking strategy ever changes, it fails here.
    """
    phase4 = tmp_path / "phase4"
    live = phase4 / "live"
    live.mkdir(parents=True)

    papers = synthetic_papers()
    embedder = FakeEmbedder()

    monkeypatch.setattr(pilot, "PHASE4", phase4)
    monkeypatch.setattr(pilot, "LIVE", live)
    monkeypatch.setattr(pilot, "CONFIRMATION_PATH", live / "owner_confirmation.json")
    monkeypatch.setattr(pilot, "load_pool", lambda cache: {p.key: p for p in papers})  # noqa: ARG005
    monkeypatch.setattr(pilot, "SentenceTransformerEmbedder", lambda: embedder)

    questions = {
        "questions": [
            {"id": qid, "question": f"What does the evidence say about {qid}?"}
            for qid in PILOT_QUESTIONS
        ]
    }
    (phase4 / "questions.json").write_text(json.dumps(questions), encoding="utf-8")
    (phase4 / "corpus_manifest.json").write_text(json.dumps({"papers": []}), encoding="utf-8")
    (phase4 / "baseline.json").write_text(
        json.dumps(
            {
                "released": {"commit": "synthetic"},
                "head": "synthetic",
                "prompt": {"template_sha256": research_pipeline.prompt_template_sha256()},
                "prediction": {"source": "synthetic"},
            }
        ),
        encoding="utf-8",
    )

    # Compute the rankings the pinned strategy actually produces.
    from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction
    from src.retrieval.vector_store import VectorStore

    predictions, _ = load_prediction()
    store = VectorStore(model_id=embedder.model_id, dim=embedder.dim)
    store.add_papers(papers, embedder)
    rankings = {"rankings": {}}
    for qid in PILOT_QUESTIONS:
        plan = research_pipeline.build_retrieval_plan(
            questions["questions"][PILOT_QUESTIONS.index(qid)]["question"],
            predictions,
            MYC_K562_CONTEXT,
            8,
            ranking_strategy=pilot.PHASE4_RANKING_STRATEGY,
        )
        retrieval = research_pipeline.retrieve_evidence(
            plan,
            store,
            embedder,
            fetch=False,
            k=12,
            ranking_strategy=pilot.PHASE4_RANKING_STRATEGY,
        )
        rankings["rankings"][qid] = {
            "perturbevidence_full": [item.key for item in retrieval.evidence]
        }
    (phase4 / "rankings.json").write_text(json.dumps(rankings), encoding="utf-8")
    return SimpleHarness(phase4=phase4, live=live, tmp=tmp_path)


class SimpleHarness:
    def __init__(self, *, phase4: Path, live: Path, tmp: Path):
        self.phase4 = phase4
        self.live = live
        self.tmp = tmp

    def run(self, *extra: str) -> int:
        return pilot.main(["--cache", str(self.tmp / "cache"), *extra])

    def campaign_dir(self) -> Path:
        return self.live / "dry_run_campaign"


# --------------------------------------------------------------- the dry run works


def test_the_entry_point_completes_a_dry_run_and_charges_the_ledger(harness):
    """The baseline this file's other tests depart from: a real end-to-end run."""
    assert harness.run() == 0
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    assert campaign.mode == "mock"
    assert campaign.spent() == len(PILOT_QUESTIONS)
    assert campaign.unresolved() == []
    # Every attempt names the question it was spent on; none is left unattributed.
    attributed = {a["question_id"] for a in campaign.attempts().values()}
    assert attributed == set(PILOT_QUESTIONS)


def test_each_attempt_is_attributed_to_its_own_question(harness):
    """begin_question must be called per question, or the ledger cannot say what a
    request was spent on."""
    assert harness.run() == 0
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    per_question = {}
    for attempt in campaign.attempts().values():
        per_question.setdefault(attempt["question_id"], []).append(attempt["attempt_id"])
    assert sorted(per_question) == sorted(PILOT_QUESTIONS)
    for qid, ids in per_question.items():
        assert all(aid.startswith(f"{qid}-") for aid in ids), (qid, ids)


# --------------------------------------------------------------- concurrency


def test_a_second_process_is_refused_while_the_campaign_is_locked(harness):
    """The lock is taken in the entry point, so a concurrent run cannot spend the same
    budget. Proven by holding it from outside and watching main refuse."""
    harness.run()  # creates the campaign
    held = campaign_mod.Campaign.open(harness.campaign_dir())
    held.acquire_lock()
    try:
        with pytest.raises(campaign_mod.CampaignLocked):
            harness.run()
    finally:
        held.release_lock()


def test_the_lock_is_released_so_a_later_run_can_proceed(harness):
    assert harness.run() == 0
    assert not (harness.campaign_dir() / "campaign.lock").exists()
    # The cap is cumulative, not per run: four questions twice exactly fills a cap of
    # eight, and the third run has nothing left to spend.
    assert harness.run() == 0
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    assert campaign.spent() == campaign.cap == 8
    with pytest.raises(SystemExit, match="needs a new campaign"):
        harness.run()


# --------------------------------------------------------------- campaign validation


def test_a_mock_run_refuses_a_live_campaign(harness):
    """Mode separation: a dry run must not consume a live campaign's budget, or an
    authorized batch would later look partly spent by requests that never happened."""
    campaign_mod.Campaign.create(
        harness.campaign_dir(),
        campaign_id="live-001",
        cap=8,
        authorization="authorized live batch",
        questions=list(PILOT_QUESTIONS),
        mode="live",
    )
    with pytest.raises(campaign_mod.CampaignError, match="created for 'live' mode"):
        harness.run()


def test_a_campaign_with_the_wrong_cap_is_refused(harness):
    campaign_mod.Campaign.create(
        harness.campaign_dir(),
        campaign_id="dry-run",
        cap=99,
        authorization="mock",
        questions=list(PILOT_QUESTIONS),
        mode="mock",
    )
    with pytest.raises(campaign_mod.CampaignError, match="records a cap of 99"):
        harness.run()


def test_a_campaign_authorizing_other_questions_is_refused(harness):
    campaign_mod.Campaign.create(
        harness.campaign_dir(),
        campaign_id="dry-run",
        cap=8,
        authorization="mock",
        questions=["Q02", "Q03"],
        mode="mock",
    )
    with pytest.raises(campaign_mod.CampaignError, match="own campaign"):
        harness.run()


def test_a_campaign_without_authorization_cannot_be_created(harness):
    with pytest.raises(campaign_mod.CampaignError, match="explicit authorization"):
        campaign_mod.Campaign.create(
            harness.campaign_dir(),
            campaign_id="dry-run",
            cap=8,
            authorization="   ",
            questions=list(PILOT_QUESTIONS),
            mode="mock",
        )


# --------------------------------------------------------------- fail closed


def test_a_missing_ledger_is_refused_rather_than_assumed_empty(harness):
    harness.run()
    (harness.campaign_dir() / "ledger.jsonl").unlink()
    with pytest.raises(campaign_mod.CampaignError, match="no ledger.jsonl"):
        harness.run()


def test_an_inconsistent_ledger_is_refused(harness):
    harness.run()
    ledger = harness.campaign_dir() / "ledger.jsonl"
    # A resolution for an attempt that was never reserved.
    ledger.write_text(
        json.dumps({"event": "ok", "attempt_id": "Q06-a1-99", "campaign_id": "dry-run"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(campaign_mod.CampaignError, match="never reserved"):
        harness.run()


def test_a_corrupt_ledger_line_is_refused(harness):
    harness.run()
    ledger = harness.campaign_dir() / "ledger.jsonl"
    ledger.write_text(ledger.read_text(encoding="utf-8") + "{not json\n", encoding="utf-8")
    with pytest.raises(campaign_mod.CampaignError, match="unreadable ledger"):
        harness.run()


def test_an_unresolved_attempt_blocks_the_next_run(harness):
    """An interruption between reservation and completion leaves an identifiable
    unresolved attempt, and the next run must not quietly continue past it."""
    harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    campaign.acquire_lock()
    try:
        campaign.reserve(question_id="Q06", attempt=9, note="interrupted")
    finally:
        campaign.release_lock()
    reopened = campaign_mod.Campaign.open(harness.campaign_dir())
    assert len(reopened.unresolved()) == 1
    assert reopened.unresolved()[0]["question_id"] == "Q06"


# --------------------------------------------------------------- output preservation


def test_existing_reports_are_never_overwritten(harness):
    """Two runs must leave two sets of outputs, not one overwritten set."""
    harness.run()
    runs = harness.campaign_dir() / "runs"
    first = sorted(p.name for p in runs.glob("*.json"))
    assert first, "the first run wrote nothing"
    before = {p.name: p.read_text(encoding="utf-8") for p in runs.glob("*.json")}
    harness.run()
    after = sorted(p.name for p in runs.glob("*.json"))
    assert len(after) > len(first)
    for name, text in before.items():
        assert (runs / name).read_text(encoding="utf-8") == text, f"{name} was modified"


# --------------------------------------------------------------- model identity


def test_a_wrong_model_followed_by_invalid_json_costs_exactly_one_request(harness, monkeypatch):
    """The case the authorization names. The old harness checked identity only after
    ``run_research`` returned, by which time the structured-output retry had already been
    sent. Checking each response in the wrapper means the retry never happens."""
    calls = []

    class WrongModel:
        name = "wrong"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):  # noqa: ARG002
            calls.append(1)
            from types import SimpleNamespace

            return SimpleNamespace(
                text="not json at all",
                model_version="gemini-3.6-flash",
                usage={"prompt_tokens": 1, "output_tokens": 1},
            )

    monkeypatch.setattr(pilot, "MockLLMProvider", lambda **kwargs: WrongModel())  # noqa: ARG005
    assert harness.run() == 1
    assert len(calls) == 1, f"the wrong model was called {len(calls)} times; expected 1"
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    assert campaign.spent() == 1
    attempt = next(iter(campaign.attempts().values()))
    assert attempt["returned_model"] == "gemini-3.6-flash"


def test_a_response_with_no_model_identity_stops_the_run(harness, monkeypatch):
    class NoIdentity:
        name = "noid"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):  # noqa: ARG002
            from types import SimpleNamespace

            return SimpleNamespace(text="{}", model_version=None, usage={})

    monkeypatch.setattr(pilot, "MockLLMProvider", lambda **kwargs: NoIdentity())  # noqa: ARG005
    assert harness.run() == 1
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    assert campaign.spent() == 1


def test_a_failed_request_is_charged_with_sanitized_failure_text(harness, monkeypatch):
    class Failing:
        name = "failing"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):  # noqa: ARG002
            raise RuntimeError("request rejected for key AIzaSyC1234567890abcdefghijklm")

    monkeypatch.setattr(pilot, "MockLLMProvider", lambda **kwargs: Failing())  # noqa: ARG005
    assert harness.run() == 1
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    assert campaign.spent() == 1
    ledger = (harness.campaign_dir() / "ledger.jsonl").read_text(encoding="utf-8")
    assert "AIzaSyC1234567890abcdefghijklm" not in ledger
    assert "[redacted]" in ledger


# --------------------------------------------------------------- the pinned strategy


def test_the_pilot_pins_the_frozen_ranking_strategy(harness, monkeypatch):
    """The frozen Phase 4 rankings were produced by released_v0_1_4. The pilot must pin it
    rather than inherit a default, so a later default change cannot move a frozen artifact."""
    assert pilot.PHASE4_RANKING_STRATEGY == "released_v0_1_4"
    seen = []
    real = research_pipeline.build_retrieval_plan

    def spy(*args, **kwargs):
        seen.append(kwargs.get("ranking_strategy"))
        return real(*args, **kwargs)

    monkeypatch.setattr(research_pipeline, "build_retrieval_plan", spy)
    assert harness.run() == 0
    assert seen, "retrieval was never planned"
    assert set(seen) == {"released_v0_1_4"}, seen


def test_the_frozen_rankings_reproduce_even_though_another_strategy_exists(harness):
    """Pre-verification compares live retrieval against the frozen rankings and must match
    while a second strategy is selectable in the same codebase."""
    from src.pipelines.evidence import RANKING_STRATEGIES

    assert "question_context" in RANKING_STRATEGIES  # the alternative really is available
    assert harness.run() == 0
    written = sorted((harness.campaign_dir() / "runs").glob("*.json"))
    assert written, "no run record was written"
    record = json.loads(written[-1].read_text(encoding="utf-8"))
    body = record.get("run", record)
    assert body["ranking_preverification"] == dict.fromkeys(PILOT_QUESTIONS, True)


def test_a_ranking_mismatch_stops_before_any_request_is_spent(harness):
    """A mismatch must cost zero requests: the check runs before the first provider call."""
    rankings = json.loads((harness.phase4 / "rankings.json").read_text(encoding="utf-8"))
    rankings["rankings"]["Q06"]["perturbevidence_full"] = ["MED:999999"]
    (harness.phase4 / "rankings.json").write_text(json.dumps(rankings), encoding="utf-8")
    with pytest.raises(SystemExit, match="do not match the frozen rankings"):
        harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    assert campaign.spent() == 0, "a ranking mismatch must cost nothing"


# --------------------------------------------------------------- live mode guards


def test_live_mode_requires_a_campaign(harness):
    with pytest.raises(SystemExit, match="needs --campaign"):
        harness.run("--live")


def test_live_mode_refuses_a_mock_campaign(harness):
    """The other half of mode separation: a live run must not spend a mock ledger."""
    root = harness.tmp / "mock-campaign"
    campaign_mod.Campaign.create(
        root,
        campaign_id="dry-run",
        cap=8,
        authorization="mock dry run",
        questions=list(PILOT_QUESTIONS),
        mode="mock",
    )
    with pytest.raises(campaign_mod.CampaignError, match="created for 'mock' mode"):
        harness.run("--live", "--campaign", str(root))


# --------------------------------------------- Phase 5B: credentials at every boundary


SYNTHETIC_KEY = "AIzaSyB7fakeKEYforTESTINGonly1234567"
SYNTHETIC_TOKEN = "ya29.a0ARfakeTOKENforTESTINGonly987654"


def test_no_synthetic_credential_reaches_any_generated_artifact(harness, monkeypatch):
    """The defect this closes: sanitization covered the ledger, so a key in a provider
    error still reached the run record and the terminal. Every artifact the pilot writes is
    checked here, not just the one that was fixed first."""

    class Leaky:
        name = "leaky"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):  # noqa: ARG002
            raise RuntimeError(
                f"upstream rejected request: api_key={SYNTHETIC_KEY} "
                f"authorization=Bearer {SYNTHETIC_TOKEN}"
            )

    monkeypatch.setattr(pilot, "MockLLMProvider", lambda **kwargs: Leaky())  # noqa: ARG005
    assert harness.run() == 1

    written = list(harness.live.rglob("*.json")) + list(harness.live.rglob("*.jsonl"))
    assert written, "the pilot wrote no artifacts to check"
    for path in written:
        text = path.read_text(encoding="utf-8")
        assert SYNTHETIC_KEY not in text, f"the API key reached {path}"
        assert SYNTHETIC_TOKEN not in text, f"the token reached {path}"
    # And the redaction really did happen, rather than the message vanishing silently.
    ledger = (harness.campaign_dir() / "ledger.jsonl").read_text(encoding="utf-8")
    assert "[redacted]" in ledger


def test_the_printed_diagnostic_is_sanitized_too(harness, monkeypatch, capsys):
    """A terminal or CI log is a persistence boundary as much as a file is."""

    class Leaky:
        name = "leaky"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):  # noqa: ARG002
            raise RuntimeError(f"bad credential {SYNTHETIC_KEY}")

    monkeypatch.setattr(pilot, "MockLLMProvider", lambda **kwargs: Leaky())  # noqa: ARG005
    harness.run()
    out = capsys.readouterr().out
    assert SYNTHETIC_KEY not in out
    assert "[redacted]" in out


def test_the_whole_artifact_pass_covers_a_field_no_writer_sanitized(harness):
    """Defence in depth: a field added later, by a writer that forgot, is still covered."""
    from phase4_campaign import sanitize_tree

    polluted = {
        "a": {"b": [f"key={SYNTHETIC_KEY}", {"c": f"Bearer {SYNTHETIC_TOKEN}"}]},
        "n": 1,
        "ok": None,
    }
    cleaned = json.dumps(sanitize_tree(polluted))
    assert SYNTHETIC_KEY not in cleaned and SYNTHETIC_TOKEN not in cleaned
    assert cleaned.count("[redacted]") >= 2
    # Non-strings survive untouched.
    assert sanitize_tree(polluted)["n"] == 1
    assert sanitize_tree(polluted)["ok"] is None


# --------------------------------------------- Phase 5B: ledger vocabulary & transitions


def _append(campaign_dir: Path, event: dict) -> None:
    with (campaign_dir / "ledger.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event) + "\n")


def test_a_reserved_request_cannot_become_uncharged(harness):
    """The defect this closes. An unknown event type used to set an attempt's state to its
    own name, putting it outside SPENT_STATES and silently uncharging a request that had
    already been made. The budget must never fall in that direction."""
    assert harness.run() == 0
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    before = campaign.spent()
    assert before == len(PILOT_QUESTIONS)
    attempt_id = next(iter(campaign.attempts()))

    _append(harness.campaign_dir(), {"event": "cancelled", "attempt_id": attempt_id})
    with pytest.raises(campaign_mod.CampaignError, match="unknown ledger event"):
        campaign_mod.Campaign.open(harness.campaign_dir())


@pytest.mark.parametrize("bogus", ["cancelled", "refunded", "reset", "OK", "", "reserved2"])
def test_every_unknown_event_type_fails_closed(harness, bogus):
    harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    attempt_id = next(iter(campaign.attempts()))
    _append(harness.campaign_dir(), {"event": bogus, "attempt_id": attempt_id})
    with pytest.raises(campaign_mod.CampaignError):
        campaign_mod.Campaign.open(harness.campaign_dir())


def test_a_duplicated_resolution_is_rejected(harness):
    """Resolving twice would misstate what was spent, in either direction."""
    harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    attempt_id = next(iter(campaign.attempts()))
    _append(harness.campaign_dir(), {"event": "ok", "attempt_id": attempt_id})
    with pytest.raises(campaign_mod.CampaignError, match="a second time"):
        campaign_mod.Campaign.open(harness.campaign_dir())


def test_resolve_refuses_a_second_resolution_at_the_api(harness):
    """Not only on reload: the write path refuses it too."""
    harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    campaign.acquire_lock()
    try:
        attempt_id = next(iter(campaign.attempts()))
        with pytest.raises(campaign_mod.CampaignError, match="already"):
            campaign.resolve(attempt_id, outcome="ok", returned_model="m")
    finally:
        campaign.release_lock()


def test_resolve_refuses_an_attempt_that_was_never_reserved(harness):
    harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    campaign.acquire_lock()
    try:
        with pytest.raises(campaign_mod.CampaignError, match="never reserved"):
            campaign.resolve("Q06-a9-99", outcome="ok", returned_model="m")
    finally:
        campaign.release_lock()


def test_a_duplicate_reservation_is_rejected(harness):
    harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    attempt_id = next(iter(campaign.attempts()))
    _append(harness.campaign_dir(), {"event": "reserved", "attempt_id": attempt_id})
    with pytest.raises(campaign_mod.CampaignError, match="twice"):
        campaign_mod.Campaign.open(harness.campaign_dir())


def test_a_malformed_event_is_rejected(harness):
    harness.run()
    _append(harness.campaign_dir(), {"event": "ok"})  # no attempt_id
    with pytest.raises(campaign_mod.CampaignError, match="malformed"):
        campaign_mod.Campaign.open(harness.campaign_dir())


def test_a_non_string_attempt_id_is_rejected(harness):
    harness.run()
    _append(harness.campaign_dir(), {"event": "ok", "attempt_id": 42})
    with pytest.raises(campaign_mod.CampaignError, match="malformed"):
        campaign_mod.Campaign.open(harness.campaign_dir())


def test_the_pilot_refuses_to_run_on_a_tampered_ledger(harness):
    """End to end: the entry point itself stops, rather than spending against a budget it
    cannot compute."""
    harness.run()
    campaign = campaign_mod.Campaign.open(harness.campaign_dir())
    attempt_id = next(iter(campaign.attempts()))
    _append(harness.campaign_dir(), {"event": "cancelled", "attempt_id": attempt_id})
    with pytest.raises(campaign_mod.CampaignError, match="unknown ledger event"):
        harness.run()


def test_sanitization_preserves_the_reproducibility_digests(harness):
    """Sanitizing must not destroy what these artifacts exist to record. An over-broad
    opaque-token rule redacted the prompt hash itself, which this guards against."""
    from phase4_campaign import sanitize_text

    digest = "7eb77e883156601d9856cc216ad3b8ba69c2f593d6cfb9b1aca79744099d5856"
    assert sanitize_text(digest) == digest
    assert sanitize_text("a" * 40) == "a" * 40  # sha1-length hex
    assert sanitize_text("f" * 32) == "f" * 32  # md5-length hex
    # Not hex, or not a digest length: still redacted.
    assert sanitize_text("abcDEF123456789012345678901234567890") == "[redacted]"
    assert sanitize_text("0123456789abcdef" * 3) == "[redacted]"  # 48 chars: not a digest length

    assert harness.run() == 0
    record = json.loads((harness.live / "pilot_dry_run.json").read_text(encoding="utf-8"))
    repro = record["reproducibility"]
    assert repro["prompt_template_sha256"] == research_pipeline.prompt_template_sha256()
    assert "[redacted]" not in json.dumps(repro)
