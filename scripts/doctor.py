"""Check a local BioResearch Copilot install and say what to fix.

    python scripts/doctor.py              # offline checks only
    python scripts/doctor.py --network    # also: Europe PMC and Hugging Face model access

Offline checks: Python, platform, virtual environment, packages, the committed prediction
files, memory and disk, the retrieval mode, the Hugging Face login and model cache, and
whether a Gemini API key is configured.

Network checks (``--network``): one tiny Europe PMC search, and one metadata request to
Hugging Face for the embedding model's config file, which shows whether your account can
download it. Nothing large is downloaded.

What this never does: send a Gemini request (a key is checked for presence only, so no
quota is used), download model weights, or print, log or save a credential. Values of
keys and tokens are never read into the output; only where they were found.

Exit code 0: nothing blocks the historical example or a live report (warnings may remain).
1: at least one check failed.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

RECOMMENDED_PYTHON = (3, 12)
MIN_PYTHON = (3, 10)
EMBEDDING_MODEL = "google/embeddinggemma-300m"
MODEL_PAGE = f"https://huggingface.co/{EMBEDDING_MODEL}"
AI_STUDIO = "https://aistudio.google.com/apikey"
GEMINI_KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
#: Measured, not estimated (docs/install.md, "Measured requirements"): peak resident memory of
#: one full report (98 abstracts, EmbeddingGemma on CPU, batch 8) was 1.78 GB, and
#: memory left free should cover that plus the operating system and a browser.
RECOMMENDED_RAM_GB = 8.0
MIN_RAM_GB = 4.0
#: Free disk needed for the model download, measured as the size of EmbeddingGemma in the
#: Hugging Face cache (docs/install.md).
MODEL_DISK_GB = 1.3

PACKAGES = {  # import name -> (distribution, extra, what needs it)
    "numpy": ("numpy", "", "everything"),
    "pydantic": ("pydantic", "", "everything"),
    "requests": ("requests", "", "everything"),
    "streamlit": ("streamlit", "app", "the app"),
    "pandas": ("pandas", "app", "the app"),
    "altair": ("altair", "app", "the app"),
    "sentence_transformers": ("sentence-transformers", "embeddings", "live reports"),
    "torch": ("torch", "embeddings", "live reports"),
    "huggingface_hub": ("huggingface_hub", "embeddings", "live reports"),
    "google.genai": ("google-genai", "llm", "live reports"),
}


@dataclass
class Check:
    section: str
    name: str
    status: str  # "ok", "warn", "fail", "info"
    detail: str
    fix: str = ""


SYMBOL = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL", "info": "INFO"}


def _found(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _version(dist: str) -> str | None:
    try:
        return md.version(dist)
    except md.PackageNotFoundError:
        return None


# ----------------------------------------------------------------------------- settings


def read_secrets_file(path: Path) -> dict:
    """Top-level keys of .streamlit/secrets.toml, the same place the app looks."""
    if not path.exists():
        return {}
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"__unreadable__": True}


def where_set(name: str, env: Mapping[str, str], secrets: Mapping) -> str | None:
    """Where a setting is configured — never its value."""
    if str(env.get(name) or "").strip():
        return "environment"
    value = secrets.get(name)
    if isinstance(value, (str, int, float)) and str(value).strip():
        return ".streamlit/secrets.toml"
    return None


# ----------------------------------------------------------------------------- offline


def check_python(version=sys.version_info) -> list[Check]:
    v = f"{version[0]}.{version[1]}.{version[2]}"
    if tuple(version[:2]) < MIN_PYTHON:
        return [
            Check(
                "System",
                "Python",
                "fail",
                f"Python {v} is too old.",
                "Install Python 3.12 (python.org or your package manager) and create the "
                "virtual environment with it.",
            )
        ]
    if tuple(version[:2]) != RECOMMENDED_PYTHON:
        return [
            Check(
                "System",
                "Python",
                "warn",
                f"Python {v}. It may work, but 3.12 is the version this release is tested on.",
                "For the tested setup, recreate the environment with Python 3.12.",
            )
        ]
    return [Check("System", "Python", "ok", f"Python {v}")]


def check_platform(system: str | None = None, machine: str | None = None) -> list[Check]:
    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    name = f"{system} {machine}"
    if system == "Darwin" and machine == "arm64":
        return [Check("System", "Platform", "ok", f"{name} (macOS, Apple silicon)")]
    if system == "Linux" and machine in ("x86_64", "amd64"):
        return [Check("System", "Platform", "ok", f"{name} (Linux x86-64)")]
    if system == "Windows" and machine in ("amd64", "x86_64"):
        return [Check("System", "Platform", "ok", f"{name} (Windows x86-64)")]
    if system == "Darwin":
        return [
            Check(
                "System",
                "Platform",
                "warn",
                f"{name}: Intel Macs are not supported, because current PyTorch releases "
                "publish no Intel macOS builds.",
                "The historical example still works. For live reports use an Apple silicon "
                "Mac, Linux or Windows.",
            )
        ]
    return [
        Check(
            "System",
            "Platform",
            "warn",
            f"{name} is not a tested platform.",
            "Tested: macOS on Apple silicon, Linux x86-64, Windows x86-64.",
        )
    ]


def check_venv() -> list[Check]:
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix) or os.environ.get("CONDA_PREFIX"):
        return [Check("System", "Environment", "ok", f"isolated environment at {sys.prefix}")]
    return [
        Check(
            "System",
            "Environment",
            "warn",
            "Not running in a virtual environment.",
            "Create one in the repository folder (python3.12 -m venv .venv) and activate it "
            "before installing, so these packages do not clash with others on your system.",
        )
    ]


def check_packages(found: Callable[[str], bool] = _found, version=_version) -> list[Check]:
    out = []
    for module, (dist, extra, needed_for) in PACKAGES.items():
        if found(module):
            out.append(Check("Packages", dist, "ok", f"{dist} {version(dist) or ''}".strip()))
            continue
        target = f'".[{extra}]"' if extra else "."
        status = "fail" if not extra or extra == "app" else "warn"
        out.append(
            Check(
                "Packages",
                dist,
                status,
                f"{dist} is not installed (needed for {needed_for}).",
                f"pip install -e {target}   (or everything: pip install -e "
                '".[embeddings,llm,app]")',
            )
        )
    torch_version = version("torch")
    if torch_version and platform.system() == "Linux" and "+cpu" not in torch_version:
        nvidia = [d for d in ("nvidia-cublas-cu12", "nvidia-cudnn-cu12") if version(d)]
        if nvidia:
            out.append(
                Check(
                    "Packages",
                    "torch build",
                    "info",
                    f"torch {torch_version} is the CUDA build (several GB). This app runs "
                    "on the CPU and does not need it.",
                    "Optional, to save disk: pip install torch --index-url "
                    "https://download.pytorch.org/whl/cpu --force-reinstall",
                )
            )
    return out


def check_prediction() -> list[Check]:
    try:
        from src.pipelines.perturbation import load_prediction

        predictions, provenance = load_prediction()
    except ModuleNotFoundError as e:
        return [
            Check(
                "Research data",
                "Prediction files",
                "fail",
                f"cannot load them: {e.name} is missing.",
                "pip install -e .",
            )
        ]
    except Exception as e:
        return [
            Check(
                "Research data",
                "Prediction files",
                "fail",
                f"cannot load them ({type(e).__name__}).",
                "Re-clone the repository; the files under benchmarks/gpu_reference/ must not be "
                "edited.",
            )
        ]
    if provenance.modified_since_commit:
        return [
            Check(
                "Research data",
                "Prediction files",
                "fail",
                "the committed CellGemma prediction files differ from their recorded commit.",
                "git checkout -- benchmarks/gpu_reference",
            )
        ]
    commit = (provenance.source_commit or "unknown")[:12]
    return [
        Check(
            "Research data",
            "Prediction files",
            "ok",
            f"{len(predictions.genes)} ranked CellGemma tokens (precomputed), files at "
            f"{commit}, unmodified",
        )
    ]


def total_ram_gb() -> float | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return status.ullTotalPhys / 1e9
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except (ValueError, OSError, AttributeError):
        return None


def hf_cache_dir() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    home = os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface"
    return Path(home) / "hub"


def model_cached_gb(model_id: str = EMBEDDING_MODEL) -> float | None:
    folder = hf_cache_dir() / ("models--" + model_id.replace("/", "--"))
    if not folder.exists():
        return None
    # Recent huggingface_hub versions keep large files in a shared blob store and link to
    # them, so follow the links and count each real file once.
    real = {f.resolve() for f in folder.rglob("*") if f.is_file()}
    return sum(f.stat().st_size for f in real if f.exists()) / 1e9


def check_resources(ram_gb=total_ram_gb, cached=model_cached_gb) -> list[Check]:
    out = []
    ram = ram_gb()
    if ram is None:
        out.append(Check("Resources", "Memory", "info", "could not read the installed memory."))
    elif ram < MIN_RAM_GB:
        out.append(
            Check(
                "Resources",
                "Memory",
                "warn",
                f"{ram:.1f} GB installed. A live report peaked at 1.8 GB of memory in our "
                "measurements, so this machine may run out.",
                "Close other programs before generating a report.",
            )
        )
    else:
        level = "ok" if ram >= RECOMMENDED_RAM_GB else "warn"
        out.append(
            Check(
                "Resources",
                "Memory",
                level,
                f"{ram:.1f} GB installed (a live report peaked at 1.8 GB in our measurements; "
                f"{RECOMMENDED_RAM_GB:.0f} GB recommended)",
            )
        )
    out.append(Check("Resources", "CPUs", "info", f"{os.cpu_count()} logical CPUs"))
    cache = hf_cache_dir()
    probe = cache if cache.exists() else Path.home()
    free = shutil.disk_usage(probe).free / 1e9
    have = cached()
    if have is not None:
        out.append(
            Check(
                "Resources",
                "Embedding model",
                "ok",
                f"{EMBEDDING_MODEL} is in the Hugging Face cache ({have:.2f} GB); no download "
                "needed.",
            )
        )
    elif free < MODEL_DISK_GB + 1:
        out.append(
            Check(
                "Resources",
                "Disk",
                "fail",
                f"{free:.1f} GB free; the first live report downloads about {MODEL_DISK_GB} GB.",
                "Free up disk space, or set HF_HOME to a folder on a larger disk.",
            )
        )
    else:
        out.append(
            Check(
                "Resources",
                "Disk",
                "ok",
                f"{free:.1f} GB free; the first live report downloads {EMBEDDING_MODEL} "
                f"(about {MODEL_DISK_GB} GB) once.",
            )
        )
    return out


def check_mode(env: Mapping[str, str], secrets: Mapping) -> list[Check]:
    from app import hosting_mode

    out = []
    if hosting_mode.is_hosted(env, secrets):
        out.append(
            Check(
                "Configuration",
                "Hosted mode",
                "warn",
                "BIOCOPILOT_HOSTED is on. That is for deployments: it adds a terms step, "
                "shared-key wording and a report cache.",
                "Unset BIOCOPILOT_HOSTED for a local install.",
            )
        )
    raw = hosting_mode.setting(hosting_mode.ENV_RETRIEVAL, env, secrets)
    if raw and raw.lower() not in hosting_mode.RETRIEVAL_CHOICES:
        out.append(
            Check(
                "Configuration",
                "Retrieval",
                "warn",
                f"BIOCOPILOT_RETRIEVAL={raw!r} is not one of runtime, index, auto; using auto.",
                "Set it to runtime (recommended), index or auto.",
            )
        )
    index_dir = Path(env.get("BIOCOPILOT_INDEX") or REPO_ROOT / "data" / "index")
    present = (index_dir / "meta.json").exists()
    mode = hosting_mode.retrieval_mode(
        env,
        secrets,
        hosted=hosting_mode.is_hosted(env, secrets),
        index_present=present,
        index_configured=bool(env.get("BIOCOPILOT_INDEX")),
    )
    if mode == "runtime":
        out.append(
            Check(
                "Configuration",
                "Retrieval",
                "ok",
                "runtime: each report searches Europe PMC (4 queries, up to 25 papers each) "
                "and ranks the results in memory. No index needed.",
            )
        )
    elif present:
        out.append(
            Check(
                "Configuration",
                "Retrieval",
                "ok",
                f"index: the literature index at {index_dir} (advanced workflow).",
            )
        )
    else:
        out.append(
            Check(
                "Configuration",
                "Retrieval",
                "fail",
                f"index retrieval is selected but there is no index at {index_dir}.",
                "Use runtime retrieval (unset BIOCOPILOT_INDEX, or set "
                "BIOCOPILOT_RETRIEVAL=runtime), or build one: python scripts/literature_index.py "
                'build "MYC AND K562" --max-results 100',
            )
        )
    return out


def hf_token_source(env: Mapping[str, str], secrets: Mapping) -> str | None:
    found = where_set("HF_TOKEN", env, secrets)
    if found:
        return found
    if not _found("huggingface_hub"):
        return None
    try:
        from huggingface_hub import get_token

        return "hf auth login" if get_token() else None
    except Exception:
        return None


def check_credentials(env: Mapping[str, str], secrets: Mapping) -> list[Check]:
    out = []
    if secrets.get("__unreadable__"):
        out.append(
            Check(
                "Credentials",
                "secrets.toml",
                "fail",
                ".streamlit/secrets.toml is not valid TOML.",
                'Each line should look like GEMINI_API_KEY = "..." (with quotes).',
            )
        )
    gemini = [(n, where_set(n, env, secrets)) for n in GEMINI_KEY_NAMES]
    gemini = [(n, w) for n, w in gemini if w]
    if gemini:
        where = ", ".join(f"{n} ({w})" for n, w in gemini)
        note = " Both are set; the Gemini SDK uses GOOGLE_API_KEY." if len(gemini) == 2 else ""
        out.append(
            Check(
                "Credentials",
                "Gemini API key",
                "ok",
                f"found: {where}. Presence only: it was not sent anywhere, so no request or "
                f"quota was used.{note}",
            )
        )
    else:
        out.append(
            Check(
                "Credentials",
                "Gemini API key",
                "warn",
                "no Gemini API key found. The historical example works without one; live "
                "reports need one.",
                f"Create a key at {AI_STUDIO} (check you are eligible to use the Gemini API "
                "where you are), then either set GEMINI_API_KEY in the shell that starts "
                "Streamlit, add it to .streamlit/secrets.toml, or paste it into Personal API "
                "key mode in the app.",
            )
        )
    if (REPO_ROOT / ".env").exists():
        out.append(
            Check(
                "Credentials",
                ".env file",
                "warn",
                "a .env file exists, but nothing loads it automatically.",
                "Move the settings to .streamlit/secrets.toml, or export them in your shell.",
            )
        )
    token = hf_token_source(env, secrets)
    if token:
        out.append(Check("Credentials", "Hugging Face", "ok", f"token found ({token})"))
    else:
        out.append(
            Check(
                "Credentials",
                "Hugging Face",
                "warn",
                f"not logged in. {EMBEDDING_MODEL} is a gated model: live reports need an "
                "account that has accepted its terms.",
                f"Accept the terms at {MODEL_PAGE} while signed in, then run: hf auth login",
            )
        )
    out.extend(check_secrets_ignored())
    return out


def check_secrets_ignored() -> list[Check]:
    path = REPO_ROOT / ".streamlit" / "secrets.toml"
    if not path.exists():
        return []
    try:
        ignored = (
            subprocess.run(
                ["git", "check-ignore", "-q", str(path)], cwd=REPO_ROOT, capture_output=True
            ).returncode
            == 0
        )
    except OSError:
        return []
    if ignored:
        return [Check("Credentials", "secrets.toml", "ok", "present and git-ignored")]
    return [
        Check(
            "Credentials",
            "secrets.toml",
            "fail",
            ".streamlit/secrets.toml is NOT ignored by git and could be committed.",
            "Restore the repository's .gitignore (git checkout -- .gitignore).",
        )
    ]


# ----------------------------------------------------------------------------- network


def check_europe_pmc(get=None) -> list[Check]:
    import requests

    get = get or requests.get
    try:
        r = get(
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
            params={"query": "MYC AND K562", "format": "json", "pageSize": 1},
            headers={"User-Agent": "bioresearch-copilot-doctor"},
            timeout=30,
        )
    except Exception as e:
        return [
            Check(
                "Network",
                "Europe PMC",
                "fail",
                f"not reachable ({type(e).__name__}).",
                "Check your internet connection or proxy; live reports search Europe PMC.",
            )
        ]
    if r.status_code == 200:
        return [Check("Network", "Europe PMC", "ok", "search service answered")]
    return [
        Check(
            "Network",
            "Europe PMC",
            "warn",
            f"search service answered HTTP {r.status_code}.",
            "Europe PMC may be temporarily unavailable; live reports would say their "
            "literature coverage is incomplete. Try again later.",
        )
    ]


def check_model_access(token_source: str | None, metadata=None) -> list[Check]:
    if not _found("huggingface_hub"):
        return [
            Check(
                "Network",
                "Model access",
                "warn",
                "skipped: huggingface_hub is not installed.",
                'pip install -e ".[embeddings]"',
            )
        ]
    from huggingface_hub import get_hf_file_metadata, hf_hub_url

    metadata = metadata or get_hf_file_metadata
    try:
        # A HEAD request for the small config file: proves access, downloads nothing.
        metadata(hf_hub_url(EMBEDDING_MODEL, "config.json"))
    except Exception as e:
        name = type(e).__name__
        code = getattr(getattr(e, "response", None), "status_code", None)
        if code == 403:
            detail = "your account has not been granted access to this gated model."
            fix = f"Open {MODEL_PAGE} while signed in and accept the terms."
        elif code == 401 or (name == "GatedRepoError" and not token_source):
            detail = "Hugging Face did not accept the request: not logged in, or the token "
            detail += "is invalid."
            fix = (
                "Run: hf auth login   (with a read token from your Hugging Face settings). "
                "If HF_TOKEN is set, check or unset it: it takes precedence over the login."
            )
        else:
            detail = f"could not check access ({name})."
            fix = "Check your internet connection and try again."
        return [Check("Network", "Model access", "fail", f"{EMBEDDING_MODEL}: {detail}", fix)]
    return [
        Check(
            "Network",
            "Model access",
            "ok",
            f"{EMBEDDING_MODEL}: your account can download it (nothing was downloaded).",
        )
    ]


# ----------------------------------------------------------------------------- report


def run_checks(network: bool = False, env: Mapping[str, str] | None = None) -> list[Check]:
    env = dict(os.environ) if env is None else env
    secrets = read_secrets_file(REPO_ROOT / ".streamlit" / "secrets.toml")
    checks = [*check_python(), *check_platform(), *check_venv(), *check_packages()]
    checks += check_prediction()
    checks += check_resources()
    try:
        checks += check_mode(env, secrets)
    except ModuleNotFoundError as e:
        checks.append(
            Check("Configuration", "Retrieval", "fail", f"{e.name} is missing.", "pip install -e .")
        )
    checks += check_credentials(env, secrets)
    if network:
        checks += check_europe_pmc()
        checks += check_model_access(hf_token_source(env, secrets))
    else:
        checks.append(
            Check(
                "Network",
                "Network checks",
                "info",
                "skipped. Run with --network to check Europe PMC and Hugging Face model "
                "access (no Gemini request, no large download).",
            )
        )
    return checks


def render(checks: list[Check]) -> str:
    lines, section = [], None
    for c in checks:
        if c.section != section:
            section = c.section
            lines.append(f"\n{section}")
        lines.append(f"  [{SYMBOL[c.status]}] {c.name}: {c.detail}")
        if c.fix and c.status in ("warn", "fail", "info"):
            lines.append(f"         Fix: {c.fix}")
    fails = sum(c.status == "fail" for c in checks)
    warns = sum(c.status == "warn" for c in checks)
    if fails:
        lines.append(f"\n{fails} problem(s) to fix, {warns} warning(s).")
    else:
        lines.append(
            f"\nReady: nothing blocks the app ({warns} warning(s)). Start it with: "
            "streamlit run app/streamlit_app.py"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a legacy Windows console cannot print
        if hasattr(stream, "reconfigure"):  # every character: replace, never crash
            stream.reconfigure(errors="replace")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "--network",
        action="store_true",
        help="also check Europe PMC and Hugging Face model access (no Gemini request, no "
        "large download)",
    )
    args = p.parse_args(argv)
    print("BioResearch Copilot setup check" + (" (with network checks)" if args.network else ""))
    checks = run_checks(network=args.network)
    print(render(checks))
    return 1 if any(c.status == "fail" for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
