"""scripts/doctor.py: actionable setup checks that never reveal a credential, never send a
Gemini request and, without --network, never touch the network."""

from __future__ import annotations

import socket
import sys
from types import SimpleNamespace

import pytest
from scripts import doctor

FAKE_GEMINI = "AIzaSyFAKEdoctorTEST000000000000000000000"
FAKE_HF = "hf_FABRICATEDdoctorTOKEN0000000000000000"


@pytest.fixture
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"the doctor opened a network connection: {args!r}")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def no_gemini(monkeypatch):
    """Any attempt to build a Gemini client fails the test."""
    from src.models import llm

    def refuse(*args, **kwargs):
        raise AssertionError("the doctor tried to build a Gemini client")

    monkeypatch.setattr(llm.GeminiProvider, "__init__", refuse)
    try:
        from google import genai

        monkeypatch.setattr(genai, "Client", refuse)
    except ImportError:
        pass


def by_name(checks, name):
    return next(c for c in checks if c.name == name)


# ----------------------------------------------------------------------------- whole run


def test_offline_run_reveals_nothing_and_sends_nothing(offline, no_gemini, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_GEMINI)
    monkeypatch.setenv("HF_TOKEN", FAKE_HF)
    code = doctor.main([])
    out = capsys.readouterr()
    text = out.out + out.err
    assert FAKE_GEMINI not in text and FAKE_HF not in text
    assert FAKE_GEMINI[:12] not in text and FAKE_HF[:12] not in text
    assert "GEMINI_API_KEY (environment)" in text
    assert "token found (environment)" in text
    assert "no request or quota was used" in text
    assert "--network" in text  # says the network checks were skipped
    assert code in (0, 1)


def test_exit_code_follows_failures(monkeypatch):
    monkeypatch.setattr(
        doctor, "run_checks", lambda network=False: [doctor.Check("S", "x", "warn", "w")]
    )
    assert doctor.main([]) == 0
    monkeypatch.setattr(
        doctor, "run_checks", lambda network=False: [doctor.Check("S", "x", "fail", "f", "do y")]
    )
    assert doctor.main([]) == 1


def test_render_prints_a_fix_for_every_problem():
    text = doctor.render(
        [
            doctor.Check("S", "a", "ok", "fine", "never shown"),
            doctor.Check("S", "b", "fail", "broken", "run this"),
        ]
    )
    assert "never shown" not in text
    assert "Fix: run this" in text and "1 problem(s)" in text


# ----------------------------------------------------------------------------- system


@pytest.mark.parametrize(
    "version, status",
    [((3, 9, 18), "fail"), ((3, 10, 0), "warn"), ((3, 12, 8), "ok"), ((3, 14, 3), "warn")],
)
def test_python_versions(version, status):
    assert doctor.check_python(version)[0].status == status


@pytest.mark.parametrize(
    "system, machine, status",
    [
        ("Darwin", "arm64", "ok"),
        ("Linux", "x86_64", "ok"),
        ("Windows", "AMD64", "ok"),
        ("Darwin", "x86_64", "warn"),
        ("Linux", "aarch64", "warn"),
    ],
)
def test_platforms(system, machine, status):
    assert doctor.check_platform(system, machine)[0].status == status


def test_missing_packages_name_the_extra_to_install():
    checks = doctor.check_packages(
        found=lambda m: m != "sentence_transformers", version=lambda d: "1"
    )
    st = by_name(checks, "sentence-transformers")
    assert st.status == "warn" and '".[embeddings]"' in st.fix
    checks = doctor.check_packages(found=lambda m: m != "streamlit", version=lambda d: "1")
    assert by_name(checks, "streamlit").status == "fail"


def test_prediction_files_are_verified():
    check = doctor.check_prediction()[0]
    assert check.status == "ok" and "unmodified" in check.detail


def test_resources_report_memory_and_model_download(monkeypatch):
    low = doctor.check_resources(ram_gb=lambda: 2.0, cached=lambda: None)
    assert by_name(low, "Memory").status == "warn"
    assert by_name(low, "Disk").status in ("ok", "fail")
    cached = doctor.check_resources(ram_gb=lambda: 16.0, cached=lambda: 1.26)
    assert by_name(cached, "Memory").status == "ok"
    assert "no download needed" in by_name(cached, "Embedding model").detail


def test_model_cache_size_follows_linked_blobs(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    blob = tmp_path / "blobs" / "weights"
    blob.parent.mkdir()
    blob.write_bytes(b"x" * 1000)
    snap = tmp_path / "models--google--embeddinggemma-300m" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    try:
        (snap / "model.safetensors").symlink_to(blob)
    except OSError:
        pytest.skip("symlinks not available")
    assert doctor.model_cached_gb() == pytest.approx(1000 / 1e9)


# ----------------------------------------------------------------------------- retrieval


def test_runtime_retrieval_needs_no_index(tmp_path):
    env = {"BIOCOPILOT_RETRIEVAL": "runtime", "BIOCOPILOT_INDEX": str(tmp_path / "none")}
    check = by_name(doctor.check_mode(env, {}), "Retrieval")
    assert check.status == "ok" and check.detail.startswith("runtime")


def test_index_retrieval_without_an_index_fails_with_both_fixes(tmp_path):
    env = {"BIOCOPILOT_RETRIEVAL": "index", "BIOCOPILOT_INDEX": str(tmp_path / "none")}
    check = by_name(doctor.check_mode(env, {}), "Retrieval")
    assert check.status == "fail"
    assert "BIOCOPILOT_RETRIEVAL=runtime" in check.fix and "literature_index.py" in check.fix


def test_hosted_mode_on_a_local_install_is_flagged():
    checks = doctor.check_mode({"BIOCOPILOT_HOSTED": "1"}, {})
    assert by_name(checks, "Hosted mode").status == "warn"


def test_an_unknown_retrieval_value_is_flagged(tmp_path):
    env = {"BIOCOPILOT_RETRIEVAL": "fast", "BIOCOPILOT_INDEX": str(tmp_path / "none")}
    checks = doctor.check_mode(env, {})
    assert any(c.status == "warn" and "fast" in c.detail for c in checks)


# ----------------------------------------------------------------------------- credentials


def test_credentials_are_reported_by_location_only(monkeypatch):
    monkeypatch.setattr(doctor, "hf_token_source", lambda env, secrets: "hf auth login")
    env = {"GEMINI_API_KEY": FAKE_GEMINI}
    secrets = {"GOOGLE_API_KEY": FAKE_GEMINI}
    checks = doctor.check_credentials(env, secrets)
    text = " ".join(c.detail + c.fix for c in checks)
    assert FAKE_GEMINI not in text
    gemini = by_name(checks, "Gemini API key")
    assert "GEMINI_API_KEY (environment)" in gemini.detail
    assert "GOOGLE_API_KEY (.streamlit/secrets.toml)" in gemini.detail
    assert "uses GOOGLE_API_KEY" in gemini.detail


def test_no_gemini_key_is_a_warning_with_three_ways_to_fix_it(monkeypatch):
    monkeypatch.setattr(doctor, "hf_token_source", lambda env, secrets: None)
    checks = doctor.check_credentials({}, {})
    gemini = by_name(checks, "Gemini API key")
    assert gemini.status == "warn"
    assert "GEMINI_API_KEY" in gemini.fix and "secrets.toml" in gemini.fix
    assert "Personal API key" in gemini.fix and "eligible" in gemini.fix
    hf = by_name(checks, "Hugging Face")
    assert hf.status == "warn" and "hf auth login" in hf.fix


def test_unreadable_secrets_file_is_a_failure():
    checks = doctor.check_credentials({}, {"__unreadable__": True})
    assert by_name(checks, "secrets.toml").status == "fail"


def test_secrets_file_is_parsed_without_showing_values(tmp_path):
    path = tmp_path / "secrets.toml"
    path.write_text(f'GEMINI_API_KEY = "{FAKE_GEMINI}"\n', encoding="utf-8")
    if sys.version_info < (3, 11):
        assert doctor.read_secrets_file(path) == {}
        return
    secrets = doctor.read_secrets_file(path)
    assert doctor.where_set("GEMINI_API_KEY", {}, secrets) == ".streamlit/secrets.toml"
    path.write_text("GEMINI_API_KEY = no quotes\n", encoding="utf-8")
    assert doctor.read_secrets_file(path) == {"__unreadable__": True}


# ----------------------------------------------------------------------------- network


def test_europe_pmc_check(monkeypatch):
    seen = {}

    def get(url, params, headers, timeout):
        seen.update(params=params, headers=headers)
        return SimpleNamespace(status_code=200)

    assert doctor.check_europe_pmc(get)[0].status == "ok"
    assert seen["params"]["pageSize"] == 1  # one tiny search
    assert "User-Agent" in seen["headers"]
    assert (
        doctor.check_europe_pmc(lambda *a, **k: SimpleNamespace(status_code=503))[0].status
        == "warn"
    )

    def down(*a, **k):
        raise ConnectionError("unreachable")

    assert doctor.check_europe_pmc(down)[0].status == "fail"


class _HTTPError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} Client Error")
        self.response = SimpleNamespace(status_code=code)


class GatedRepoError(_HTTPError):
    pass


@pytest.mark.parametrize(
    "error, token, words",
    [
        (None, "hf auth login", "can download it"),
        (GatedRepoError(403), "hf auth login", "accept the terms"),
        (GatedRepoError(401), "environment", "hf auth login"),
        (GatedRepoError(401), None, "hf auth login"),
        (ConnectionError("down"), "hf auth login", "internet connection"),
    ],
)
def test_model_access_check_is_a_metadata_request(error, token, words):
    pytest.importorskip("huggingface_hub")
    urls = []

    def metadata(url):
        urls.append(url)
        if error is not None:
            raise error

    check = doctor.check_model_access(token, metadata=metadata)[0]
    assert words in check.detail + check.fix
    assert check.status == ("ok" if error is None else "fail")
    assert len(urls) == 1 and urls[0].endswith("/config.json")  # no weights requested
