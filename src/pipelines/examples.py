"""Historical example reports for offline demos.

An example wraps a real ``ResearchReport`` with its annotations. Abstracts are removed
on export, so only bibliographic metadata, links, retrieval scores and the short
verified excerpts the report quotes are kept.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from src.pipelines.schemas import ResearchReport

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EXAMPLE = REPO_ROOT / "app" / "examples" / "myc_k562_step3_report.json"

CONTENT_POLICY = (
    "Abstracts removed. Kept: titles, authors, journals, identifiers, links, retrieval "
    "scores and the short verified excerpts quoted in the report. No credentials."
)


class Annotation(BaseModel):
    date: str
    text: str
    reference: str = ""


class HistoricalExample(BaseModel):
    kind: str = "historical_example"
    title: str
    description: str
    content_policy: str = CONTENT_POLICY
    annotations: list[Annotation] = []
    report: ResearchReport


def strip_abstracts(report: ResearchReport) -> ResearchReport:
    return report.model_copy(
        update={"evidence": [e.model_copy(update={"abstract": ""}) for e in report.evidence]},
        deep=True,
    )


def export_example(
    report: ResearchReport,
    title: str,
    description: str,
    annotations: list[Annotation] | None = None,
) -> HistoricalExample:
    return HistoricalExample(
        title=title,
        description=description,
        annotations=annotations or [],
        report=strip_abstracts(report),
    )


def load_example(path: str | Path = DEFAULT_EXAMPLE) -> HistoricalExample:
    return HistoricalExample.model_validate_json(Path(path).read_text(encoding="utf-8"))
