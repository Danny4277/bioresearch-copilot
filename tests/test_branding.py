"""PerturbEvidence branding (v0.1.2): the new name everywhere current, legacy names intact.

The product was called BioResearch Copilot up to v0.1.1 (v0.1.0 internal, v0.1.1 the first
publicly tagged release). Current surfaces may name the
old product only as a transition notice; configuration names keep their legacy spelling so
existing installs and deployments, including their generation kill switches, keep working.
"""

from __future__ import annotations

import re
from pathlib import Path

import tomllib

from app import content, limits

ROOT = Path(__file__).resolve().parents[1]

# What a reader or user sees today (historical step reports and release records excluded).
CURRENT = [
    "README.md",
    "CITATION.cff",
    "NOTICE",
    "TERMS_OF_USE.md",
    "CONTRIBUTING.md",
    ".env.example",
    "app/content.py",
    "app/access.py",
    "app/streamlit_app.py",
    "scripts/doctor.py",
    "site/index.html",
    "docs/install.md",
    "docs/tutorial.md",
    "docs/architecture.md",
    "docs/media/banner.svg",
    "docs/media/narration.md",
    "docs/articles/01-beyond-cellgemma.md",
    "docs/release/linkedin-announcement.md",
    "docs/release/v0.1.2-release-notes.md",
]
TRANSITION = re.compile(
    r"formerly|released as|were released|was released|was called|is now|internal version|title:"
    r"|references|legacy names",
    re.I,
)


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_the_product_is_perturbevidence():
    assert content.PRODUCT_NAME == "PerturbEvidence"
    assert content.TAGLINE == "From perturbation predictions to scientific evidence."
    assert "BioResearch Copilot" in content.FORMER_NAME_NOTICE
    meta = tomllib.loads(_text("pyproject.toml"))["project"]
    assert meta["name"] == "perturbevidence" and meta["version"] == "0.1.4"


def test_the_old_name_appears_only_as_a_transition_notice():
    for rel in CURRENT:
        text = re.sub(r"\s+", " ", _text(rel))
        for m in re.finditer(r"BioResearch Copilot", text):
            around = text[max(0, m.start() - 80) : m.end() + 40]
            assert TRANSITION.search(around), f"{rel}: {around}"


def test_current_surfaces_use_the_renamed_repository_and_project_page():
    # After the repository rename (Phase B). Only the v0.1.1 citation record keeps the old
    # repository address, and the changelog says the old project page no longer works.
    old = re.compile(
        r"Danny4277/bioresearch-copilot|github\.io/bioresearch-copilot|cd bioresearch-copilot"
    )
    current = CURRENT + [
        ".github/ISSUE_TEMPLATE/config.yml",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
    ]
    for rel in current + ["src/retrieval/europe_pmc.py", "docs/reproducibility.md"]:
        lines = _text(rel).splitlines()
        if rel == "CITATION.cff":
            lines = lines[: lines.index("references:")]
        for line in lines:
            assert not old.search(line), (rel, line)
    assert content.REPO_URL == "https://github.com/Danny4277/perturbevidence"
    assert "releases/tag/v0.1.4" in _text("site/index.html")
    citation = _text("CITATION.cff")
    assert 'url: "https://github.com/Danny4277/bioresearch-copilot/releases/tag/v0.1.1"' in citation


def test_no_current_surface_claims_every_claim_is_verified():
    # The release notes quote the removed sentence to say it was corrected.
    quoting = {"docs/release/v0.1.2-release-notes.md"}
    for rel in [r for r in CURRENT if r not in quoting] + ["app/views.py"]:
        text = re.sub(r"\s+", " ", _text(rel))
        for phrase in ("Every claim points", "Every claim is cited", "Every quotation verified"):
            assert phrase not in text, (rel, phrase)
    intro = re.sub(r"\s+", " ", content.INTRO)
    assert "not independently verified" in intro


def test_legacy_configuration_names_are_unchanged():
    # Both kill switches and the metrics logger keep their names, so a deployment's
    # existing secrets and log queries go on working after the rename.
    assert limits.ENV_DISABLE_ALL == "BIOCOPILOT_DISABLE_ALL_GENERATION"
    assert limits.ENV_DISABLE_SHARED == "BIOCOPILOT_DISABLE_SHARED_GENERATION"
    assert 'getLogger("biocopilot.metrics")' in _text("app/diagnostics.py")
    assert "PERTURBEVIDENCE_" not in "".join(
        _text(p.relative_to(ROOT).as_posix()) for p in (ROOT / "app").glob("*.py")
    )
    assert "Legacy configuration names" in _text("docs/install.md")


def test_v011_stays_citable_under_its_original_name():
    cff = _text("CITATION.cff")
    assert 'title: "PerturbEvidence: Literature-Grounded Interpretation' in cff
    assert "version: 0.1.4" in cff
    top = cff.split("references:", 1)[0]
    assert "date-released: 2026-12-15" in top
    ref = cff.split("references:", 1)[1]
    assert "BioResearch Copilot" in ref and "version: 0.1.1" in ref
    assert "date-released: 2026-12-13" in ref


def test_the_v012_release_metadata_agrees():
    version = tomllib.loads(_text("pyproject.toml"))["project"]["version"]
    cff = _text("CITATION.cff").split("references:", 1)[0]
    date = re.search(r"^date-released: (\S+)$", cff, re.M).group(1)
    assert f"version: {version}" in cff
    assert f"## [{version}] — {date}" in _text("CHANGELOG.md")
    notes = _text(f"docs/release/v{version}-release-notes.md")
    assert f"Released {date}." in notes and "Draft" not in notes
    site = _text("site/index.html")
    assert f"releases/tag/v{version}" in site and f"Version {version}" in site
    assert f"v{version} · formerly" in site
