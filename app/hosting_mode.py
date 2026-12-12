"""Hosted mode (v0.1.1 Step 5): what changes when the app runs on Streamlit Community Cloud.

``BIOCOPILOT_HOSTED=1`` (in the environment or as a top-level Streamlit secret) turns it on.
Hosted mode **enforces**, on the server, whatever the browser sends:

- **No persistent index.** Nothing is read from or written to ``data/index``. Each report
  builds a fresh in-memory index from a bounded live Europe PMC search, ranks it with
  EmbeddingGemma on CPU, and discards it with the report. Index saving is off and cannot
  be turned on: the setting is forced, not defaulted.
- **Bounded retrieval.** At most 25 papers per query, 2 result pages per query, a 30 s
  timeout per request with 1 retry (after a timeout too), and 150 s of search time for one
  report. A query that fails, is cut short or runs past the budget is recorded in the
  report's retrieval record, never raised.
- **Fixed settings.** Search stays on and the number of abstracts stays within 4–20.

**Runtime retrieval locally (v0.1.1).** The same per-report search and in-memory index are
the recommended local workflow too (``BIOCOPILOT_RETRIEVAL``, see ``retrieval_mode``). Only
retrieval is shared: a local install does not become hosted, so the hosted wording, terms
gate and cache stay off.

Secrets are read from the environment first, then from Streamlit's secrets as top-level
keys. The values are handed to the client that needs them and never stored elsewhere.

No Streamlit import: every rule here is unit-testable.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from src.models.api_errors import redact
from src.models.embeddings import DEFAULT_MODEL_ID
from src.retrieval import europe_pmc

ENV_HOSTED = "BIOCOPILOT_HOSTED"
#: Local installs: ``runtime`` (search Europe PMC for each report and keep no index),
#: ``index`` (the index on disk, built with scripts/literature_index.py) or ``auto`` (the
#: default: the index if ``BIOCOPILOT_INDEX`` is set or an index exists at the default
#: path, else runtime). Hosted is always runtime.
ENV_RETRIEVAL = "BIOCOPILOT_RETRIEVAL"
RETRIEVAL_CHOICES = ("auto", "runtime", "index")
#: The embedding model for the runtime index. Plan A is EmbeddingGemma on CPU; this exists
#: so tests can use the offline hashing embedder. Changing it on the hosted app is a
#: retrieval change that needs its own evaluation and approval (hosting plan, 2.4).
ENV_EMBEDDING_MODEL = "BIOCOPILOT_EMBEDDING_MODEL"
GEMINI_KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
HF_TOKEN_NAME = "HF_TOKEN"
K_MIN, K_MAX, K_DEFAULT = 4, 20, 12
#: Embedding batch size on the hosted app. Measured in a 2-CPU, 2.7 GB Linux container
#: (docs/hosting.md): 8 keeps one report's peak near 1.7 GB, against 2.1 GB at the library
#: default of 32, at about the same speed. It does not change the embeddings.
EMBED_BATCH_SIZE = 8
_TRUE = ("1", "true", "on", "yes")


def setting(name: str, env: Mapping[str, str], secrets: Any = None) -> str | None:
    """A non-empty string from the environment, else a top-level Streamlit secret.

    ``st.secrets`` raises on any access when no secrets file exists; that is "not set".
    """
    value = env.get(name)
    if value is not None and str(value).strip():
        return str(value).strip()
    if secrets is None:
        return None
    try:
        value = secrets.get(name)
    except Exception:
        return None
    if isinstance(value, (str, int, float, bool)) and str(value).strip():
        return str(value).strip()
    return None


def first_setting(names: Sequence[str], env: Mapping[str, str], secrets: Any = None):
    for name in names:
        value = setting(name, env, secrets)
        if value:
            return value
    return None


def is_hosted(env: Mapping[str, str], secrets: Any = None) -> bool:
    return (setting(ENV_HOSTED, env, secrets) or "").lower() in _TRUE


def retrieval_choice(env: Mapping[str, str], secrets: Any = None) -> str:
    """The configured choice, ``auto`` when unset or not one of ``RETRIEVAL_CHOICES``."""
    value = (setting(ENV_RETRIEVAL, env, secrets) or "auto").lower()
    return value if value in RETRIEVAL_CHOICES else "auto"


def retrieval_mode(
    env: Mapping[str, str],
    secrets: Any = None,
    *,
    hosted: bool,
    index_present: bool,
    index_configured: bool = False,
) -> str:
    """``runtime`` or ``index``: how this process finds papers for a report.

    Hosted deployments always use runtime retrieval. Locally an explicit choice wins;
    ``auto`` keeps indexed retrieval for an install that has an index or names one with
    ``BIOCOPILOT_INDEX`` (so existing setups behave as before) and otherwise uses runtime
    retrieval, so a new install needs no index-building step."""
    if hosted:
        return "runtime"
    choice = retrieval_choice(env, secrets)
    if choice == "auto":
        return "index" if index_present or index_configured else "runtime"
    return choice


def embedding_model(env: Mapping[str, str], secrets: Any = None) -> str:
    return setting(ENV_EMBEDDING_MODEL, env, secrets) or DEFAULT_MODEL_ID


def enforce_settings(settings: Mapping[str, Any], hosted: bool) -> dict[str, Any]:
    """The settings a request actually runs with. Whatever the widgets or session state
    say, ``k`` stays in range, and on the hosted app search is on and saving is off."""
    out = dict(settings)
    try:
        k = int(out.get("k", K_DEFAULT))
    except (TypeError, ValueError):
        k = K_DEFAULT
    out["k"] = min(K_MAX, max(K_MIN, k))
    out["fetch"] = bool(out.get("fetch", True))
    out["save"] = bool(out.get("save", False)) and out["fetch"]
    if hosted:
        out["fetch"] = True
        out["save"] = False
    return out


# ----------------------------------------------------------------------------- retrieval


@dataclass(frozen=True)
class RetrievalBounds:
    max_results_per_query: int = 25
    max_pages: int = 2
    #: Per request. Europe PMC answered in 0.9–21 s during deployment testing.
    timeout_s: float = 30.0
    #: One retry per request, after a 429/5xx answer or a timeout.
    retries: int = 1
    #: Time spent searching per report (requests, pages, retries and waits), not counting
    #: embedding between queries. Past it the remaining queries are recorded as not run.
    deadline_s: float = 150.0

    @property
    def version(self) -> str:
        """Part of the cache identity: a change to the bounds is a different retrieval."""
        return (
            f"runtime-europepmc(results={self.max_results_per_query},pages={self.max_pages},"
            f"timeout={self.timeout_s},retries={self.retries},timeout_retry=True,"
            f"search_budget={self.deadline_s})"
        )


HOSTED_BOUNDS = RetrievalBounds()


class RetrievalDeadline(TimeoutError):
    pass


def bounded_search(
    bounds: RetrievalBounds = HOSTED_BOUNDS,
    clock: Callable[[], float] = time.monotonic,
) -> Callable[..., list]:
    """A ``search_fn`` for one report. Every query is capped, every request times out after
    ``timeout_s`` and is retried once, and the time spent searching across all queries,
    pages, retries and waits is bounded by ``deadline_s`` (time embedding between queries
    is not counted). Past the budget a query raises ``europe_pmc.DeadlineReached``, which
    the pipeline records as a query not run (``fetch_into_index`` never raises)."""
    spent = [0.0]

    def search(query: str, max_results: int = 25) -> list:
        left = bounds.deadline_s - spent[0]
        if left <= 0:
            raise europe_pmc.DeadlineReached(
                f"search time budget of {bounds.deadline_s:.0f} s used up"
            )
        start = clock()
        try:
            return europe_pmc.search(
                query,
                max_results=min(max_results, bounds.max_results_per_query),
                timeout=bounds.timeout_s,
                retries=bounds.retries,
                max_pages=bounds.max_pages,
                retry_timeouts=True,
                deadline=start + left,
                clock=clock,
            )
        finally:
            spent[0] += clock() - start

    return search


def runtime_store(embedder: Any):
    """An empty in-memory index for one report. Never saved."""
    from src.retrieval.vector_store import VectorStore

    return VectorStore(embedder.model_id, int(embedder.dim))


# ----------------------------------------------------------------------------- errors


def _chain(e: BaseException) -> list[BaseException]:
    out, seen = [], set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        out.append(e)
        e = e.__cause__ or e.__context__
    return out


def _scrub(text: str, secrets: Sequence[str]) -> str:
    for value in secrets:
        if value and len(value) >= 8:
            text = text.replace(value, "[redacted]")
    return redact(text, 300)


def resource_problem(
    e: BaseException, model_id: str, secrets: Sequence[str] = (), hosted: bool = True
) -> str:
    """A visitor-safe message for a failure to load a live resource.

    ``hosted=False`` words the fixes for someone running their own install.

    Classifies Hugging Face access failures, download/network failures, memory and missing
    packages by exception type name and message (no import of the libraries needed), and
    scrubs every configured secret value as well as credential-shaped text.
    """
    chain = _chain(e)
    names = {type(x).__name__ for x in chain}
    text = " ".join(str(x) for x in chain).lower()
    refused = ("gated repo", "401 client error", "403 client error", "unauthorized", "forbidden")
    if names & {"GatedRepoError"} or any(w in text for w in refused):
        if not hosted:
            return (
                f"The embedding model `{model_id}` could not be downloaded: Hugging Face "
                "refused access. Accept the model's terms on its Hugging Face page while "
                "signed in, then run `hf auth login` (or set `HF_TOKEN`) and check with "
                "`python scripts/doctor.py --network`."
            )
        return (
            f"The embedding model `{model_id}` could not be downloaded: Hugging Face refused "
            "access. The administrator needs a valid read token (`HF_TOKEN`) for an account "
            "that has accepted the model's terms."
        )
    if names & {"RepositoryNotFoundError"} or "repository not found" in text:
        return f"The embedding model `{model_id}` was not found on Hugging Face."
    if names & {"MemoryError"} or "out of memory" in text:
        return (
            "The app ran out of memory loading the live resources. The historical example "
            "and the local install still work."
        )
    if names & {"ModuleNotFoundError", "ImportError"}:
        return f"A package needed for live reports is missing ({_scrub(str(e), secrets)})."
    if names & {
        "LocalEntryNotFoundError",
        "ConnectionError",
        "ConnectTimeout",
        "ReadTimeout",
        "Timeout",
    } or any(w in text for w in ("connection", "timed out", "offline", "resolve")):
        return (
            f"The embedding model `{model_id}` could not be downloaded (network problem). "
            "Try again in a few minutes."
        )
    return f"Could not load the live resources ({type(e).__name__}): {_scrub(str(e), secrets)}"
