"""The reviewer-facing annotation sheets must leak nothing a reviewer should not see.

The first Phase 5B sheet passed a blinding check that looked only for ranking information. It
carried a ``biological_context`` column copied from the question set, whose values included
"Expected insufficient by construction." and "Contradictory evidence for the central
down-regulated signature." -- which disclosed, per row, the evidence type the question was
written to expect. These tests check the sheets against the whole question record, so a field
added to the question set later cannot quietly reappear in a sheet.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PHASE5B = ROOT / "benchmarks" / "phase5b"
ANNOTATION = PHASE5B / "annotation"
SHEETS = ("pilot.tsv", "full_top5.tsv")
RANKERS = ("question_only", "question_context", "released_full", "bm25", "rrf_hybrid")
#: Everything in a question record except the question text itself, which is the task.
LEAKY_FIELDS = ("id", "evidence_type", "split", "rationale", "biological_context")


def questions() -> list[dict]:
    return json.loads((PHASE5B / "questions.json").read_text(encoding="utf-8"))["questions"]


def read_sheet(name: str) -> tuple[list[str], list[list[str]]]:
    with (ANNOTATION / name).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh, delimiter="\t"))
    return rows[0], rows[1:]


@pytest.mark.parametrize("sheet", SHEETS)
def test_the_sheet_carries_no_field_of_the_question_record_except_the_question(sheet):
    header, rows = read_sheet(sheet)
    cells = {cell.strip() for row in rows for cell in row} | set(header)
    asked = {q["question"] for q in questions()}
    for q in questions():
        for field in LEAKY_FIELDS:
            value = str(q[field]).strip()
            assert value not in cells, f"{sheet} leaks {field}={value!r}"
    # And the question text itself is present, or the sheet would be unusable.
    assert cells & asked


@pytest.mark.parametrize("sheet", SHEETS)
def test_the_sheet_names_no_ranker_and_no_rank(sheet):
    header, rows = read_sheet(sheet)
    blob = "\n".join(["\t".join(header)] + ["\t".join(row) for row in rows]).lower()
    for name in RANKERS:
        assert name not in blob, f"{sheet} names the ranker {name}"
    for word in ("rank_", "rank:", "ndcg", "precision@", "retrieved_by", "grader"):
        assert word not in blob, f"{sheet} carries {word!r}"


@pytest.mark.parametrize("sheet", SHEETS)
def test_the_answer_columns_are_blank_so_no_ai_label_is_suggested(sheet):
    header, rows = read_sheet(sheet)
    first_blank = header.index("topical_relevance [on_topic | partly | off_topic]")
    for row in rows:
        assert all(cell == "" for cell in row[first_blank:]), row[0]


@pytest.mark.parametrize("sheet", SHEETS)
def test_a_reviewer_can_disagree_with_the_premise(sheet):
    header, _ = read_sheet(sheet)
    assert any(c.startswith("question_premise_is_sound") for c in header)


@pytest.mark.parametrize("sheet", SHEETS)
def test_every_row_has_a_way_to_reach_the_paper(sheet):
    header, rows = read_sheet(sheet)
    link = header.index("europe_pmc_link")
    for row in rows:
        assert row[link].startswith("https://europepmc.org/article/"), row[0]


@pytest.mark.parametrize("sheet", SHEETS)
def test_row_ids_are_unique_and_the_key_covers_them(sheet):
    _, rows = read_sheet(sheet)
    ids = [row[0] for row in rows]
    assert len(ids) == len(set(ids))
    stem = sheet.removesuffix(".tsv")
    key = json.loads((ANNOTATION / f"{stem}_key.json").read_text(encoding="utf-8"))
    assert {r["row_id"] for r in key["rows"]} == set(ids)


def test_the_unblinding_key_is_not_listed_as_reviewer_facing():
    for stem in ("pilot", "full_top5"):
        index = json.loads((ANNOTATION / f"index_{stem}.json").read_text(encoding="utf-8"))
        assert f"annotation/{stem}_key.json" in index["not_reviewer_facing"]
        assert f"annotation/{stem}_key.json" not in index["reviewer_facing_files"]
        assert f"annotation/{stem}.tsv" in index["reviewer_facing_files"]


def test_the_full_sheet_covers_every_ranker_top_five_and_the_pilot_does_not():
    full = json.loads((ANNOTATION / "index_full_top5.json").read_text(encoding="utf-8"))
    pilot = json.loads((ANNOTATION / "index_pilot.json").read_text(encoding="utf-8"))
    for name in RANKERS:
        assert full["coverage_of_each_ranker_top5"][name]["fraction"] == 1.0
        # Stated, not assumed: the pilot is a sample and cannot support a comparison.
        assert pilot["coverage_of_each_ranker_top5"][name]["fraction"] < 1.0


def test_the_instructions_disclose_neither_the_grader_outcome_nor_the_insufficient_questions():
    text = (ANNOTATION / "INSTRUCTIONS.md").read_text(encoding="utf-8").lower()
    for banned in ("bm25", "puts it last", "scores the question-only", "four of the 24"):
        assert banned not in text, f"instructions disclose {banned!r}"
    counts = [q["evidence_type"] for q in questions()].count("insufficient")
    assert str(counts) + " questions" not in text
    assert "judge each paper against the question exactly as the question is worded" in text


def test_the_human_label_analysis_plan_is_frozen_and_forbids_a_default_change():
    text = (ANNOTATION / "human_label_analysis_plan.md").read_text(encoding="utf-8")
    assert "before any human label" in text
    assert "No production default change follows from this review" in text
    assert "unjudged, not irrelevant" in text
