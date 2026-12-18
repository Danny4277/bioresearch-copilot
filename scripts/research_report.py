"""Generate a literature-grounded research report for a CellGemma prediction.

    export GEMINI_API_KEY=...            # in your shell, never in the repo
    python scripts/research_report.py "Does MYC knockdown push K562 cells toward erythroid
        differentiation, and what does the literature say?"

Defaults: the committed MYC/K562 greedy prediction and Gemini (``BIOCOPILOT_LLM_PROVIDER``
/ ``BIOCOPILOT_LLM_MODEL`` override). Papers come from runtime retrieval — Europe PMC
searched for this report, ranked with EmbeddingGemma in memory, nothing saved — unless an
index exists in data/index or one is named with ``--index``, or ``--retrieval`` (or
``BIOCOPILOT_RETRIEVAL``) says otherwise. ``--provider mock`` replaces Gemini with an
offline stand-in. Reports go to data/reports/.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import hosting_mode  # noqa: E402  (no Streamlit import)
from src.models.embeddings import get_embedder  # noqa: E402
from src.models.llm import LLMError, get_provider  # noqa: E402
from src.pipelines.perturbation import DEMO_RUN_DIR  # noqa: E402
from src.pipelines.prediction_selection import (  # noqa: E402
    PredictionSelectionError,
    available_selections,
    select_prediction,
)
from src.pipelines.render import render_markdown  # noqa: E402
from src.pipelines.research_pipeline import PipelineConfig, run_research  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402

DEFAULT_QUESTION = (
    "What does CellGemma's prediction for MYC knockdown in K562 cells suggest about "
    "erythroid differentiation and ribosome biogenesis, and how well does published "
    "evidence support or contradict it?"
)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a legacy Windows console cannot print
        if hasattr(stream, "reconfigure"):  # every character: replace, never crash
            stream.reconfigure(errors="replace")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("question", nargs="?", default=DEFAULT_QUESTION)
    p.add_argument(
        "--run-dir",
        type=Path,
        default=DEMO_RUN_DIR,
        help=(
            "prediction folder (default: the greedy reference run); must be a run that "
            "benchmarks/gpu_reference/provenance.json allows for reports"
        ),
    )
    p.add_argument(
        "--prediction",
        help=(
            "a registered artifact's prediction_id (default: the committed MYC/K562 "
            "reference run). Requires --registry; an artifact that is missing, invalid or "
            "changed since registration is an error, never a fall back to the reference"
        ),
    )
    p.add_argument(
        "--registry",
        type=Path,
        help="folder holding registry.json and its artifacts, for --prediction",
    )
    p.add_argument(
        "--list-predictions",
        action="store_true",
        help="print the predictions available from --registry and exit",
    )
    p.add_argument(
        "--index", type=Path, help="index folder (default: $BIOCOPILOT_INDEX, else data/index)"
    )
    p.add_argument(
        "--retrieval",
        choices=hosting_mode.RETRIEVAL_CHOICES,
        help="runtime: search Europe PMC for this report and keep no index; index: use the "
        "index on disk; auto (default): the index if one exists or --index is given, else "
        "runtime",
    )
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
    if args.list_predictions:
        for entry in available_selections(args.registry):
            print(f"{entry['prediction_id']}\t{entry['origin']}\t{entry['status']}")
            print(f"  {entry['label']}")
        return 0
    try:  # before anything slow: only a prediction whose context is on record is reported
        selection = select_prediction(
            args.prediction, registry_root=args.registry, run_dir=args.run_dir
        )
    except PredictionSelectionError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    context = selection.context
    index_configured = args.index is not None or bool(os.environ.get("BIOCOPILOT_INDEX"))
    if args.index is None:
        args.index = Path(os.environ.get("BIOCOPILOT_INDEX") or "data/index")
    env = dict(os.environ)
    if args.retrieval:
        env[hosting_mode.ENV_RETRIEVAL] = args.retrieval
    retrieval = hosting_mode.retrieval_mode(
        env,
        hosted=False,  # the CLI is always a local run, whatever BIOCOPILOT_HOSTED says
        index_present=(args.index / "meta.json").exists(),
        index_configured=index_configured,
    )
    if retrieval == "runtime" and args.no_fetch:
        print(
            "error: runtime retrieval searches Europe PMC for every report; drop --no-fetch "
            "or use --retrieval index with an index built by literature_index.py",
            file=sys.stderr,
        )
        return 2

    try:
        provider = get_provider(args.provider, args.model)
    except (LLMError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if retrieval == "index" and not (args.index / "meta.json").exists():
        print(
            f"error: no index at {args.index}; build one with literature_index.py, or use "
            "--retrieval runtime",
            file=sys.stderr,
        )
        return 2

    predictions, provenance = selection.predictions, selection.provenance
    print(f"prediction: {selection.prediction_id} ({selection.label})")
    search_fn = None
    if retrieval == "runtime":
        embedder = get_embedder(
            hosting_mode.embedding_model(os.environ), batch_size=hosting_mode.EMBED_BATCH_SIZE
        )
        store = hosting_mode.runtime_store(embedder)
        search_fn = hosting_mode.bounded_search()
        print(f"retrieval: runtime (Europe PMC, {embedder.model_id}, nothing saved)")
    else:
        store = VectorStore.load(args.index)
        embedder = get_embedder(store.model_id)
        print(f"retrieval: index at {args.index} ({len(store)} papers)")
    config = PipelineConfig(
        k=args.k,
        fetch=not args.no_fetch,
        temperature=args.temperature,
        # The CLI always uses the key in this machine's environment, never the hosted one.
        key_source="local_environment" if provider.name == "gemini" else None,
        # The reference run keeps v2; an artifact gets the context-aware variant, because
        # v2's wording asserts a knockdown and a mean-shift baseline.
        prompt_variant=selection.prompt_variant,
    )
    report = run_research(
        args.question,
        predictions=predictions,
        provenance=provenance,
        context=context,
        store=store,
        embedder=embedder,
        provider=provider,
        config=config,
        vocabulary=selection.vocabulary,
        prediction_limitations=(None if selection.origin == "reference" else selection.limitations),
        synthetic=selection.synthetic,
        **({"search_fn": search_fn} if search_fn else {}),
    )
    if retrieval == "index" and report.retrieval.added_to_index and not args.no_save_index:
        store.save(args.index)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.out / f"report_{stamp}"
    base.with_suffix(".json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    base.with_suffix(".md").write_text(render_markdown(report), encoding="utf-8")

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
