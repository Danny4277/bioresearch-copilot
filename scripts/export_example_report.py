"""Turn a saved report JSON into the app's offline historical example (abstracts removed).

python scripts/export_example_report.py data/reports/report_20261205T220506Z.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipelines.examples import DEFAULT_EXAMPLE, Annotation, export_example  # noqa: E402
from src.pipelines.schemas import ResearchReport  # noqa: E402

DECODER_ANNOTATION = Annotation(
    date="2026-12-05",
    text=(
        "Added after this report was generated: it used prompt research-report-v1, which "
        "showed the model decoded LFC values next to the gene tokens. Those decoded values "
        "are now treated as experimental (a suspected, unconfirmed direction-encoding issue "
        "in the notebook decoder), and token signs are residuals relative to the dataset-wide "
        "mean-shift baseline rather than changes versus the untreated control. Later reports "
        "use research-report-v2, which leaves decoded values out."
    ),
    reference="docs/decoder-direction-caveat.md",
)
LABEL_ANNOTATION = Annotation(
    date="2026-12-05",
    text=(
        "Evidence labels are the LLM's judgment. In this report the ribosome-biogenesis item "
        "is labelled supports on the basis of a CDK8 depletion study (E4) and a colorectal "
        "cancer correlation (E10); contextual would be more accurate."
    ),
    reference="docs/step3-live-demo.md",
)

CORRECTION_ANNOTATION = Annotation(
    date="2026-12-14",
    text=(
        "Added 2026-12-14 (v0.1.3): the decoder's sign disagreement is now most likely explained "
        "by decoding a truncated 25-gene list, far shorter than the average list lengths in the "
        "decoder's stored training statistics, rather than by a direction-encoding issue; this is "
        "unconfirmed. Decoded values remain experimental. The report itself is unchanged."
    ),
    reference="docs/decoder-direction-caveat.md",
)

FULL_LENGTH_ANNOTATION = Annotation(
    date="2026-12-15",
    text=(
        "Added 2026-12-15 (v0.1.4): an experimental full-length prediction for the same cell "
        "(512 signed entries ending at EOS, generated locally) supports the truncated-list "
        "explanation for the top of the list: decoded inside it, the top 25 entries agree in "
        "sign with their tokens. The decoder is still not validated: agreement falls to zero "
        "in the bottom quarter of each list, and no decoded value has been compared with "
        "measured expression. The report itself is unchanged."
    ),
    reference="docs/decoder-direction-caveat.md",
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("report", type=Path)
    p.add_argument("--out", type=Path, default=DEFAULT_EXAMPLE)
    args = p.parse_args(argv)
    report = ResearchReport.model_validate_json(args.report.read_text(encoding="utf-8"))
    example = export_example(
        report,
        title="Historical report: MYC CRISPRi knockdown in K562 (first live Gemini run)",
        description=(
            f"Generated {report.created_at} with "
            f"{report.generation.requested_model if report.generation else 'no LLM'} and "
            f"prompt {report.generation.prompt_version if report.generation else 'n/a'}, from "
            "a precomputed CellGemma prediction. Shown as recorded; nothing is regenerated."
        ),
        annotations=[
            DECODER_ANNOTATION,
            LABEL_ANNOTATION,
            CORRECTION_ANNOTATION,
            FULL_LENGTH_ANNOTATION,
        ],
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(example.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({args.out.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
