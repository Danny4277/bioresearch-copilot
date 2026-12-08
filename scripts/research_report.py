"""Generate a literature-grounded research report for a CellGemma prediction.

    export GEMINI_API_KEY=...            # in your shell, never in the repo
    python scripts/research_report.py "Does MYC knockdown push K562 cells toward erythroid
        differentiation, and what does the literature say?"

Defaults: the committed MYC/K562 greedy prediction, the index in data/index, and
Gemini (``BIOCOPILOT_LLM_PROVIDER`` / ``BIOCOPILOT_LLM_MODEL`` override). ``--provider
mock`` runs the whole pipeline offline without an LLM. Reports go to data/reports/.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.models.embeddings import get_embedder  # noqa: E402
from src.models.llm import LLMError, get_provider  # noqa: E402
from src.pipelines.perturbation import DEMO_RUN_DIR, MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.pipelines.render import render_markdown  # noqa: E402
from src.pipelines.research_pipeline import PipelineConfig, run_research  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402

DEFAULT_QUESTION = (
    "What does CellGemma's prediction for MYC knockdown in K562 cells suggest about "
    "erythroid differentiation and ribosome biogenesis, and how well does published "
    "evidence support or contradict it?"
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("question", nargs="?", default=DEFAULT_QUESTION)
    p.add_argument("--run-dir", type=Path, default=DEMO_RUN_DIR, help="prediction folder")
    p.add_argument("--index", type=Path, default=Path("data/index"))
    p.add_argument("--provider", help="gemini (default) or mock")
    p.add_argument("--model", help="LLM model ID (default gemini-3.8-flash)")
    p.add_argument("--temperature", type=float)
    p.add_argument("-k", type=int, default=12, help="abstracts given to the LLM")
    p.add_argument("--no-fetch", action="store_true", help="use the existing index only")
    p.add_argument("--no-save-index", action="store_true", help="don't add fetched papers")
    p.add_argument("--out", type=Path, default=Path("data/reports"))
    p.add_argument(
        "--show-error-detail",
        action="store_true",
        help="on a Gemini API error, also print the upstream message (credential shapes "
        "masked) to stderr. Local diagnostics only: it is never written to the report.",
    )
    args = p.parse_args(argv)

    try:
        provider = get_provider(args.provider, args.model)
    except (LLMError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not (args.index / "meta.json").exists():
        print(
            f"error: no index at {args.index}; build one with literature_index.py", file=sys.stderr
        )
        return 2

    predictions, provenance = load_prediction(args.run_dir)
    store = VectorStore.load(args.index)
    embedder = get_embedder(store.model_id)
    config = PipelineConfig(
        k=args.k,
        fetch=not args.no_fetch,
        temperature=args.temperature,
        # The CLI always uses the key in this machine's environment, never the hosted one.
        key_source="local_environment" if provider.name == "gemini" else None,
    )
    report = run_research(
        args.question,
        predictions=predictions,
        provenance=provenance,
        context=MYC_K562_CONTEXT,
        store=store,
        embedder=embedder,
        provider=provider,
        config=config,
    )
    if report.retrieval.added_to_index and not args.no_save_index:
        store.save(args.index)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.out / f"report_{stamp}"
    base.with_suffix(".json").write_text(report.model_dump_json(indent=2))
    base.with_suffix(".md").write_text(render_markdown(report))

    v, g = report.validation, report.generation
    print(f"status: {report.status} (evidence {report.evidence_sufficiency})")
    print(f"evidence: {len(report.evidence)} abstracts; index {report.retrieval.index_size} papers")
    print(f"excerpts verified {v.excerpts_verified}/{v.excerpts_checked}; issues {len(v.issues)}")
    if g:
        print(f"model: {g.requested_model} -> {g.returned_model_version}; usage {g.usage}")
        if g.error:
            print(f"error: {g.error}")
            failure = getattr(provider, "last_failure", None)
            if args.show_error_detail and failure is not None and failure.detail:
                print(f"upstream detail (local only): {failure.detail}", file=sys.stderr)
    for err in report.retrieval.errors:
        print(f"warning: {err}")
    print(f"wrote {base}.md and {base}.json")
    return 0 if report.status in ("complete", "insufficient_evidence") else 1


if __name__ == "__main__":
    sys.exit(main())
