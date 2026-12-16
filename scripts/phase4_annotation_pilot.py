"""Build human-annotation sheets: the full relevance set, a stratified pilot, and claims.

    python scripts/phase4_annotation_pilot.py --cache <the abstract cache directory>

Writes into ``benchmarks/phase4/annotation/``. These sheets are what a human annotator
actually fills in, so they must stand on their own:

* the question text is on every row, not just its id;
* each candidate carries title, journal and year, plus a Europe PMC link, so the annotator
  can read the paper without this repository's cache (abstract text is not committed);
* **no ranking position, no system name and no provisional label appears anywhere**, so a
  judgment cannot be anchored by what the systems did;
* the allowed labels and the uncertainty options are written into the sheet;
* rows are ordered by a fixed seeded shuffle within each question, so the order carries no
  information about any system's ranking.

The pilot is stratified rather than random: it is built to contain the cases a first human
pass most needs to settle.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASE4 = ROOT / "benchmarks" / "phase4"
OUT = PHASE4 / "annotation"
SEED = 20261216
PILOT_DISAGREEMENTS_PER_QUESTION = 6

LABELS = "direct | contextual | irrelevant"
UNCERTAIN = "yes | no"
INSUFFICIENT = "yes | no"


def europe_pmc_link(key: str) -> str:
    source, identifier = key.split(":", 1)
    return f"https://europepmc.org/article/{source}/{identifier}"


def disagreement_rows(block: dict, systems: list[str]) -> set[str]:
    """Candidates the strategies disagree about: top-5 for one, outside another's top-12."""
    out = set()
    for system in systems:
        for key in block[system][:5]:
            for other in systems:
                if other != system and key not in block[other]:
                    out.add(key)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "--cache",
        type=Path,
        help="unused; accepted so the command matches the other Phase 4 scripts",
    )
    p.parse_args(argv)

    manifest = json.loads((PHASE4 / "corpus_manifest.json").read_text(encoding="utf-8"))
    meta = {entry["key"]: entry for entry in manifest["papers"]}
    rankings = json.loads((PHASE4 / "rankings.json").read_text(encoding="utf-8"))
    questions = {
        q["id"]: q
        for q in json.loads((PHASE4 / "questions.json").read_text(encoding="utf-8"))["questions"]
    }
    audit = json.loads((PHASE4 / "report_audit.json").read_text(encoding="utf-8"))
    systems = ["europe_pmc_keyword", "bm25", "embeddinggemma_question", "perturbevidence_full"]

    import random

    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)

    header = [
        "row_id",
        "question_id",
        "question",
        "paper_key",
        "title",
        "journal",
        "year",
        "europe_pmc_link",
        f"label [{LABELS}]",
        f"insufficient_information [{INSUFFICIENT}]",
        f"uncertain [{UNCERTAIN}]",
        "reason",
    ]

    full: list[list[str]] = []
    pilot: list[list[str]] = []
    pilot_reasons: dict[str, list[str]] = {}
    row_id = 0
    for qid, block in rankings["rankings"].items():
        question = questions[qid]["question"]
        candidates = list(block["pooled_for_annotation"])
        rng.shuffle(candidates)  # order must not leak any system's ranking
        disagreements = disagreement_rows(block, systems)
        sampled = sorted(disagreements & set(candidates))
        rng.shuffle(sampled)
        sampled = set(sampled[:PILOT_DISAGREEMENTS_PER_QUESTION])
        for key in candidates:
            row_id += 1
            entry = meta[key]
            row = [
                f"R{row_id:04d}",
                qid,
                question,
                key,
                entry["title"],
                entry["journal"] or "",
                str(entry["year"] or ""),
                europe_pmc_link(key),
                "",
                "",
                "",
                "",
            ]
            full.append(row)
            reasons = []
            if qid == "Q01":
                reasons.append("Q01: the shipped report's central claim")
            if key in sampled:
                reasons.append("strategies disagree on this candidate")
            if reasons:
                pilot.append(row)
                pilot_reasons[row[0]] = reasons

    def write(path: Path, rows: list[list[str]]) -> None:
        with path.open("w", newline="\n", encoding="utf-8") as fh:
            writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
            writer.writerow(header)
            writer.writerows(rows)

    write(OUT / "relevance_full.tsv", full)
    write(OUT / "relevance_pilot.tsv", pilot)

    claim_header = [
        "claim_id",
        "report",
        "prompt_version",
        "section",
        "claim_statement",
        "related_predictions",
        "cited_evidence",
        "cited_links",
        "label [supports | contradicts | contextual | inconclusive]",
        "mechanism_support [supports | contextual | inconclusive | contradicts]",
        "prediction_specific_support [supports | contextual | inconclusive | contradicts]",
        "context_compatible [yes | no]",
        "overstated [yes | no]",
        "residual_confused_with_control [yes | no]",
        "unsupported_magnitude [yes | no]",
        f"insufficient_information [{INSUFFICIENT}]",
        "reason",
    ]

    def claim_row(claim: dict, report: str, version: str) -> list[str]:
        keys = [c.split("=")[-1].strip() for c in claim["cited"] if ":" in c]
        return [
            claim["claim_id"],
            report,
            version,
            claim["section"],
            claim["statement"],
            ", ".join(claim.get("related_predictions", [])),
            ", ".join(claim["cited"]),
            " ".join(europe_pmc_link(k) for k in keys),
            *[""] * 8,
        ]

    claim_rows = [claim_row(c, "v1 (app/examples)", "research-report-v1") for c in audit["claims"]]
    # The recovered v2 report's four evidence groups, so both prompts are reviewed on one sheet.
    recovery = json.loads((PHASE4 / "v2_report_recovery.json").read_text(encoding="utf-8"))
    for item in recovery["reconciled_evidence_label_audit"]["items"]:
        claim_rows.append(
            claim_row(
                {
                    "claim_id": f"V2-E{item['item']}",
                    "section": "published_evidence",
                    "statement": item["claim_as_written"],
                    "related_predictions": item["predictions"],
                    "cited": item["cited"],
                },
                "v2 (recovered)",
                "research-report-v2",
            )
        )
    with (OUT / "claims_pilot.tsv").open("w", newline="\n", encoding="utf-8") as fh:
        writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
        writer.writerow(claim_header)
        writer.writerows(claim_rows)

    index = {
        "schema": "perturbevidence.phase4-annotation/1",
        "seed": SEED,
        "contains_no_provisional_labels": True,
        "contains_no_ranking_positions": True,
        "row_order": "seeded shuffle within each question, so order carries no ranking signal",
        "abstract_text": (
            "not committed; each row carries a Europe PMC link so the annotator reads the "
            "paper at the source"
        ),
        "files": {
            "relevance_full.tsv": {"rows": len(full), "what": "every judged question-paper pair"},
            "relevance_pilot.tsv": {
                "rows": len(pilot),
                "what": "stratified first pass",
                "strata": {
                    "all Q01 candidates": sum(1 for r in pilot if r[1] == "Q01"),
                    "candidates the strategies disagree about": sum(
                        1 for rid, rs in pilot_reasons.items() if "strategies disagree" in rs[0]
                    )
                    or len(
                        [1 for rs in pilot_reasons.values() if len(rs) > 1 or "disagree" in rs[0]]
                    ),
                },
            },
            "claims_pilot.tsv": {
                "rows": len(claim_rows),
                "what": "the nine recorded-report claims",
            },
        },
        "pilot_row_reasons": pilot_reasons,
    }
    (OUT / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")

    print(f"relevance_full.tsv: {len(full)} rows")
    print(f"relevance_pilot.tsv: {len(pilot)} rows")
    print(f"claims_pilot.tsv: {len(claim_rows)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
