"""Build the Phase 5B human annotation materials. Offline; no API; deterministic.

Two scopes over the same frozen rankings:

``--scope pilot``
    6 pairs per question, 144 in all -- the feasibility study. Small enough to be returned by
    one reviewer in an afternoon, too small to compare rankers on.

``--scope full``
    The complete deduplicated union of every ranker's top five, over all 24 questions. This is
    the scope that can actually support a comparative claim, because every pair a ranker put in
    its top five is judged rather than sampled.

The reviewer-facing sheet carries no ranker, no rank, no question id, no automated label and
no statement of what evidence a question was expected to have. ``--package-dir`` additionally
writes a local review package containing the abstracts themselves, so a reviewer need not
fetch 300 pages by hand; that package is written outside the repository and is never
committed, because the corpus text is upstream content.

    python scripts/phase5b_annotation.py --cache <dir> --scope pilot --package-dir <dir>
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5a_rankers import load_pool  # noqa: E402

PHASE5B = ROOT / "benchmarks" / "phase5b"
PHASE4 = ROOT / "benchmarks" / "phase4"
ANNOTATION = PHASE5B / "annotation"
#: Frozen before the sheet was first built; unchanged by the C22 correction.
SEED = 20261216
TOP_N = 5
PILOT_PER_QUESTION = 6
RANKERS = ("question_only", "question_context", "released_full", "bm25", "rrf_hybrid")

COLUMNS = (
    "row_id",
    "question",
    "paper_title",
    "journal",
    "publication_year",
    "europe_pmc_id",
    "europe_pmc_link",
    "topical_relevance [on_topic | partly | off_topic]",
    "experimental_directness [direct_experimental_evidence | indirect_or_review | not_evidence]",
    "answers_the_question [yes | partly | no]",
    "question_premise_is_sound [yes | no | unsure]",
    "insufficient_information_to_judge [yes | no]",
    "uncertain [yes | no]",
    "notes",
)


def load_rankings() -> dict[str, dict[str, list[str]]]:
    """Per question, each ranker's ranking, from the frozen experiment artifacts."""
    out: dict[str, dict[str, list[str]]] = {}
    for split in ("development", "reserved"):
        data = json.loads((PHASE5B / f"experiments_{split}.json").read_text(encoding="utf-8"))
        for qid, per_ranker in data["experiment_b_equal_pool"].items():
            out[qid] = {name: per_ranker[name]["ranking"] for name in RANKERS}
    return out


def top_pool(rankings: dict[str, list[str]]) -> list[str]:
    """The deduplicated union of every ranker's top ``TOP_N``, in a fixed order.

    Order is first appearance scanning rank 1..TOP_N across ``RANKERS`` -- a property of the
    ranker tuple and the rankings alone, so it does not depend on dict iteration.
    """
    seen: list[str] = []
    for rank in range(TOP_N):
        for name in RANKERS:
            ranking = rankings[name]
            if rank < len(ranking) and ranking[rank] not in seen:
                seen.append(ranking[rank])
    return seen


def select(qid: str, pool: list[str], scope: str) -> list[str]:
    if scope == "full":
        return list(pool)
    # Per-question stream, so the pilot for one question does not depend on another's pool size.
    rng = random.Random(f"{SEED}:{qid}")
    picks = list(pool)
    rng.shuffle(picks)
    return picks[:PILOT_PER_QUESTION]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--scope", default="pilot", choices=["pilot", "full"])
    parser.add_argument(
        "--package-dir",
        type=Path,
        default=None,
        help="Write a local review package with abstracts here. Never inside the repository.",
    )
    args = parser.parse_args(argv)

    questions = {
        q["id"]: q
        for q in json.loads((PHASE5B / "questions.json").read_text(encoding="utf-8"))["questions"]
    }
    rankings = load_rankings()
    papers = load_pool(args.cache, PHASE4 / "corpus_manifest.json")

    rows: list[dict] = []
    key_rows: list[dict] = []
    coverage: dict[str, dict] = {}
    for qid in sorted(questions):
        pool = top_pool(rankings[qid])
        chosen = select(qid, pool, args.scope)
        chosen_set = set(chosen)
        per_ranker = {}
        for name in RANKERS:
            top = rankings[qid][name][:TOP_N]
            covered = [k for k in top if k in chosen_set]
            per_ranker[name] = {
                "top_n": len(top),
                "covered": len(covered),
                "fraction": round(len(covered) / len(top), 4) if top else 0.0,
            }
        coverage[qid] = {
            "deduplicated_top_pool": len(pool),
            "selected": len(chosen),
            "per_ranker": per_ranker,
        }
        for key in chosen:
            rows.append({"question_id": qid, "paper_key": key})

    rng = random.Random(SEED)
    rng.shuffle(rows)
    for i, row in enumerate(rows, start=1):
        row["row_id"] = f"A{i:04d}"
        key_rows.append(
            {
                "row_id": row["row_id"],
                "question_id": row["question_id"],
                "paper_key": row["paper_key"],
            }
        )

    stem = "pilot" if args.scope == "pilot" else "full_top5"
    sheet = ANNOTATION / f"{stem}.tsv"
    with sheet.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in rows:
            rec = papers[row["paper_key"]]
            writer.writerow(
                [
                    row["row_id"],
                    questions[row["question_id"]]["question"],
                    rec["title"],
                    rec.get("journal", ""),
                    rec.get("year", "") or "",
                    row["paper_key"],
                    f"https://europepmc.org/article/{row['paper_key'].replace(':', '/')}",
                    *[""] * 7,
                ]
            )

    aggregate = {
        name: {
            "top_n_total": sum(c["per_ranker"][name]["top_n"] for c in coverage.values()),
            "covered_total": sum(c["per_ranker"][name]["covered"] for c in coverage.values()),
        }
        for name in RANKERS
    }
    for agg in aggregate.values():
        agg["fraction"] = round(agg["covered_total"] / agg["top_n_total"], 4)

    key_path = ANNOTATION / f"{stem}_key.json"
    key_path.write_text(
        json.dumps(
            {
                "what_this_is": (
                    "Maps each blinded row back to its question and paper. Kept in a separate "
                    "file so the annotation sheet carries no question id, no ranker, no rank, "
                    "no automated label and no statement of expected evidence. This file is "
                    "not part of the reviewer-facing materials."
                ),
                "scope": args.scope,
                "seed": SEED,
                "row_ids_are_scope_local": (
                    "row_id is unique within this sheet only. The pilot and full sheets both "
                    "number from A0001 and the same id means a different question-paper pair "
                    "in each. Transfer labels between sheets by matching (question_id, "
                    "paper_key) from these key files, never by row_id."
                ),
                "rows": key_rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    index = {
        "schema": "perturbevidence.phase5b-annotation/2",
        "scope": args.scope,
        "pairs": len(rows),
        "questions": len(questions),
        "top_n": TOP_N,
        "seed": SEED,
        # The reviewer package is the sheet and the instructions, and nothing else. The frozen
        # analysis plan lives outside annotation/ and is analyst-facing.
        "reviewer_facing_files": [f"annotation/{stem}.tsv", "annotation/INSTRUCTIONS.md"],
        "not_reviewer_facing": [
            f"annotation/{stem}_key.json",
            f"annotation/index_{stem}.json",
            "human_label_analysis_plan.md",
        ],
        "row_ids_are_scope_local": (
            "row_id is unique within this sheet only. The pilot and full sheets both number "
            "from A0001 and no shared id refers to the same question-paper pair. Join the two "
            "sheets on (question_id, paper_key), never on row_id."
        ),
        "coverage_of_each_ranker_top5": aggregate,
        "coverage_per_question": coverage,
        "blinding": {
            "columns_carry": "question text, paper bibliographic fields, Europe PMC link",
            "columns_do_not_carry": (
                "ranker, rank position, how many rankers retrieved the paper, any automated "
                "relevance label, the question id, the question's split, and the evidence type "
                "the question was written to expect"
            ),
            "row_order": "shuffled with the frozen seed, so sheet position carries nothing",
        },
        "unjudged": (
            "Pairs outside this scope are unjudged, not irrelevant. Metrics computed from "
            "returned labels state pooled recall over the judged pool only and never equate it "
            "with exhaustive corpus recall."
        ),
    }
    index_path = ANNOTATION / f"index_{stem}.json"
    index_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {sheet} ({len(rows)} rows) and {key_path}")
    for name, agg in aggregate.items():
        covered = f"{agg['covered_total']}/{agg['top_n_total']}"
        print(f"  {name:16s} top-5 covered {covered} = {agg['fraction']:.1%}")

    if args.package_dir:
        out = args.package_dir.resolve()
        if ROOT in out.parents or out == ROOT:
            raise SystemExit("--package-dir must be outside the repository: it holds corpus text")
        out.mkdir(parents=True, exist_ok=True)
        with (out / f"{stem}_with_abstracts.tsv").open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
            writer.writerow([*COLUMNS[:7], "abstract", *COLUMNS[7:]])
            for row in rows:
                rec = papers[row["paper_key"]]
                writer.writerow(
                    [
                        row["row_id"],
                        questions[row["question_id"]]["question"],
                        rec["title"],
                        rec.get("journal", ""),
                        rec.get("year", "") or "",
                        row["paper_key"],
                        f"https://europepmc.org/article/{row['paper_key'].replace(':', '/')}",
                        rec["abstract"],
                        *[""] * 7,
                    ]
                )
        (out / "README.md").write_text(
            "# Local review package\n\n"
            f"`{stem}_with_abstracts.tsv` is the annotation sheet with each paper's abstract "
            "inline, so a reviewer can judge without opening every record in a browser.\n\n"
            "It is written outside the repository and is never committed. The abstracts are "
            "upstream Europe PMC content held under the same terms as the local corpus cache: "
            "they may be used for this review and must not be redistributed. The committed "
            "sheet carries Europe PMC links instead, which anyone may follow.\n\n"
            "Rebuild it at any time with `scripts/phase5b_annotation.py --package-dir`.\n",
            encoding="utf-8",
        )
        print(f"  review package: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
