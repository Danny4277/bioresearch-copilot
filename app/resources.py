"""Cached, expensive app resources: prediction, example, index, embedder and LLM provider.

Everything here is built once per process with ``st.cache_resource`` and reused across
reruns, so interacting with a finished report never reloads models or calls Gemini.
"""

from __future__ import annotations

import importlib.util
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import streamlit as st

from app import hosting_mode
from app.limits import Hosting, LimitsConfig
from src.models.embeddings import Embedder, get_embedder
from src.models.llm import (
    API_KEY_ENV_VARS,
    DEFAULT_MODELS,
    DEFAULT_PROVIDER,
    ENV_MODEL,
    ENV_PROVIDER,
    GeminiProvider,
    LLMProvider,
    get_provider,
)
from src.pipelines.examples import DEFAULT_EXAMPLE, HistoricalExample, load_example
from src.pipelines.perturbation import load_prediction
from src.pipelines.schemas import ModelPredictions, PredictionProvenance
from src.retrieval.vector_store import VectorStore

REPO_ROOT = Path(__file__).resolve().parents[1]
ENV_INDEX = "BIOCOPILOT_INDEX"


def index_dir() -> Path:
    return Path(os.environ.get(ENV_INDEX) or REPO_ROOT / "data" / "index")


def secrets() -> object | None:
    """Streamlit's secrets, or ``None`` when there is no secrets file."""
    try:
        return st.secrets
    except Exception:
        return None


def hosted() -> bool:
    return hosting_mode.is_hosted(os.environ, secrets())


def secret_values() -> list[str]:
    """Every configured credential value, only so error text can be scrubbed of them."""
    names = (*hosting_mode.GEMINI_KEY_NAMES, hosting_mode.HF_TOKEN_NAME)
    return [v for n in names if (v := hosting_mode.setting(n, os.environ, secrets()))]


@dataclass
class IndexHandle:
    store: VectorStore
    path: Path
    lock: threading.Lock = field(default_factory=threading.Lock)


@st.cache_resource(show_spinner=False)
def prediction() -> tuple[ModelPredictions, PredictionProvenance]:
    return load_prediction()


@st.cache_resource(show_spinner=False)
def _reference_selection():
    """The committed reference prediction. Cached: it is read from files in this repository
    that the running process cannot change."""
    from src.pipelines.prediction_selection import reference_selection

    return reference_selection()


def selection(
    prediction_id: str | None = None,
    registry_root: str | None = None,
    allow_synthetic: bool = False,
):
    """The selected prediction, as one object, re-verified on every run.

    **Not cached for an imported artifact.** ``st.cache_resource`` would hand back an
    artifact that passed its checksums once and has since been deleted, edited or
    unregistered, which is precisely the integrity check the registry exists to perform.
    Re-running it costs a few file hashes and is what makes a later modification fail
    closed. The reference prediction is cached, because its files ship with the app.

    Errors are never cached and never answered with a fallback: ``select_prediction``
    raises, and the caller shows the reason rather than quietly selecting MYC/K562.
    """
    from src.pipelines.prediction_selection import select_prediction

    if not prediction_id:
        return _reference_selection()
    return select_prediction(
        prediction_id, registry_root=registry_root, allow_synthetic=allow_synthetic
    )


def registry_root() -> str | None:
    """The local artifact registry, from the environment. Unset in the hosted app, which
    serves only its approved reference prediction and offers no selector at all."""
    # The legacy BIOCOPILOT_ prefix is the project's convention for every environment
    # variable and is kept deliberately; a second spelling would be a second thing to get
    # wrong, and a test asserts the names are unchanged.
    return os.environ.get("BIOCOPILOT_REGISTRY") or None


def allow_synthetic_predictions() -> bool:
    """Whether synthetic fixtures may be listed, for an engineering-test state only.

    Off unless explicitly set, and unreachable in the hosted app, which has no registry at
    all. When it is on, every synthetic prediction is labelled as a fixture in the selector
    and the page banner says, before anything else, that it is not a model prediction of
    anything. It exists so that the integration can be *shown* working on a second
    prediction without a second real prediction existing.
    """
    return os.environ.get("BIOCOPILOT_ALLOW_SYNTHETIC_PREDICTIONS") == "1"


@st.cache_resource(show_spinner=False)
def example(path: str = str(DEFAULT_EXAMPLE)) -> HistoricalExample:
    return load_example(path)


@st.cache_resource(show_spinner="Loading the literature index…")
def index(path: str) -> IndexHandle:
    return IndexHandle(store=VectorStore.load(path), path=Path(path))


@st.cache_resource(
    show_spinner="Loading the embedding model (first use after a start can take minutes)…"
)
def embedder(model_id: str) -> Embedder:
    """Loaded on the first live report, never at startup. The Hugging Face token is read
    here, passed to the download only, and is not an argument (arguments are cache keys)."""
    token = hosting_mode.setting(hosting_mode.HF_TOKEN_NAME, os.environ, secrets())
    if hosted() or live_status().runtime:  # the measured runtime-retrieval batch size
        return get_embedder(model_id, token=token, batch_size=hosting_mode.EMBED_BATCH_SIZE)
    return get_embedder(model_id, token=token)


@st.cache_resource(show_spinner=False)
def provider(name: str, model: str) -> LLMProvider:
    """The shared provider, with the key from the server's environment. Process-wide.

    Exceptions (e.g. no API key) are not cached, so fixing the setup and retrying works.
    The Gemini key comes from the environment or a top-level Streamlit secret and goes to
    this provider's client only; it is read here, never passed as an argument.
    """
    if name == "gemini":
        key = hosting_mode.first_setting(hosting_mode.GEMINI_KEY_NAMES, os.environ, secrets())
        return GeminiProvider(model, api_key=key) if key else GeminiProvider(model)
    return get_provider(name, model)


def personal_provider(model: str, api_key: str) -> LLMProvider:
    """A provider for **one request** made with a visitor's own key.

    Deliberately not cached: ``st.cache_resource`` is shared by every session in the
    process, and its arguments would become a cache key. The caller builds this per
    Generate press and drops it; the key goes to this provider's own client and nowhere
    else, and the environment is neither read nor written.
    """
    return GeminiProvider(model, api_key=api_key)


@st.cache_resource(show_spinner=False)
def started() -> float:
    """Logs one ``startup`` metrics line per process (cold start), then does nothing."""
    import time

    from app import diagnostics

    diagnostics.emit("startup", hosted=hosted(), **diagnostics.snapshot())
    return time.time()


def diagnostics_enabled() -> bool:
    from app import diagnostics

    value = hosting_mode.setting(diagnostics.ENV_DIAGNOSTICS, os.environ, secrets()) or ""
    return value.lower() in ("1", "true", "on", "yes")


@st.cache_resource(show_spinner=False)
def hosting() -> Hosting:
    """The process's limits, counters, shared-key pause and report cache.

    One object per process, shared by every session. It lives in memory only: a restart,
    redeploy or sleep of the hosting process starts every counter and the cache from zero.
    """
    return Hosting(LimitsConfig.from_env())


def index_version(path: Path, hosted_: bool = False) -> str:
    """Identity of the literature index: with runtime retrieval (``hosted_`` True), the
    retrieval bounds; with an index on disk, a hash of its metadata file."""
    import hashlib

    if hosted_:
        return hosting_mode.HOSTED_BOUNDS.version

    meta = path / "meta.json"
    return hashlib.sha256(meta.read_bytes()).hexdigest() if meta.exists() else "none"


@dataclass
class LiveStatus:
    provider: str
    model: str
    key_present: bool
    sdk_installed: bool
    index_path: Path
    index_present: bool
    index_model: str
    index_size: int
    embeddings_installed: bool
    hosted: bool = False
    hf_token_present: bool = False
    #: ``runtime`` (a fresh in-memory index per report) or ``index`` (the index on disk).
    retrieval: str = "index"

    @property
    def runtime(self) -> bool:
        return self.hosted or self.retrieval == "runtime"

    @property
    def problems(self) -> list[str]:
        """What stops a report with the server's own (shared) provider."""
        out = []
        if self.provider == "gemini":
            if not self.key_present:
                out.append(
                    "No Gemini API key is configured on the server. The administrator sets "
                    "`GEMINI_API_KEY` in the app's secrets."
                    if self.hosted
                    else "No Gemini API key found. Set `GEMINI_API_KEY` in the shell that "
                    "starts Streamlit, then restart the app."
                )
            if not self.sdk_installed:
                out.append('The Gemini SDK is missing: `pip install -e ".[llm]"`.')
        return out + self.pipeline_problems

    @property
    def pipeline_problems(self) -> list[str]:
        """What stops retrieval, whichever key writes the report."""
        out = []
        if self.runtime:  # a runtime index: no files, but the model must be loadable
            if self.index_model.startswith("hashing"):
                return out
            if not self.embeddings_installed:
                out.append(
                    "sentence-transformers is missing from the hosted dependencies."
                    if self.hosted
                    else 'sentence-transformers is missing: `pip install -e ".[embeddings]"`.'
                )
            elif self.hosted and not self.hf_token_present:
                out.append(
                    f"No Hugging Face token is configured, so the embedding model "
                    f"`{self.index_model}` cannot be downloaded. The administrator sets "
                    "`HF_TOKEN` in the app's secrets."
                )
            return out
        if not self.index_present:
            out.append(
                f"No literature index at `{self.index_path}`. Build one with "
                "`python scripts/literature_index.py build ...`."
            )
        elif not self.index_model.startswith("hashing") and not self.embeddings_installed:
            out.append('sentence-transformers is missing: `pip install -e ".[embeddings]"`.')
        return out

    @property
    def ready(self) -> bool:
        return not self.problems

    @property
    def personal_model(self) -> str:
        """Personal keys are Gemini keys, whatever the shared provider is configured as."""
        return os.environ.get(ENV_MODEL) or DEFAULT_MODELS["gemini"]

    @property
    def personal_problems(self) -> list[str]:
        """What stops a personal-key report here. The shared key is irrelevant to it."""
        out = []
        if not self.sdk_installed:
            out.append('The Gemini SDK is missing: `pip install -e ".[llm]"`.')
        return out + self.pipeline_problems

    @property
    def personal_ready(self) -> bool:
        return not self.personal_problems


def live_status() -> LiveStatus:
    """Cheap checks only: never loads models or reads the key's value."""
    name = (os.environ.get(ENV_PROVIDER) or DEFAULT_PROVIDER).lower()
    model = os.environ.get(ENV_MODEL) or DEFAULT_MODELS.get(name, "")
    is_hosted = hosted()
    path = index_dir()
    meta = path / "meta.json"
    retrieval = hosting_mode.retrieval_mode(
        os.environ,
        secrets(),
        hosted=is_hosted,
        index_present=meta.exists(),
        index_configured=bool(os.environ.get(ENV_INDEX)),
    )
    index_model, size = "", 0
    if is_hosted or retrieval == "runtime":  # the files on disk, if any, are ignored
        index_model = hosting_mode.embedding_model(os.environ, secrets())
    elif meta.exists():
        import json

        info = json.loads(meta.read_text(encoding="utf-8"))
        index_model, size = info.get("model_id", ""), int(info.get("count", 0))
    return LiveStatus(
        provider=name,
        model=model,
        key_present=bool(hosting_mode.first_setting(API_KEY_ENV_VARS, os.environ, secrets())),
        sdk_installed=importlib.util.find_spec("google") is not None
        and importlib.util.find_spec("google.genai") is not None,
        index_path=path,
        index_present=retrieval == "runtime" or meta.exists(),
        index_model=index_model,
        index_size=size,
        embeddings_installed=importlib.util.find_spec("sentence_transformers") is not None,
        hosted=is_hosted,
        hf_token_present=bool(
            hosting_mode.setting(hosting_mode.HF_TOKEN_NAME, os.environ, secrets())
        ),
        retrieval=retrieval,
    )
