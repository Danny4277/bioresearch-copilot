"""Measure the hosted app's memory and latency, stage by stage (v0.1.1 Step 5).

    python scripts/measure_hosting.py   # offline: hashing embedder, fixture papers
    python scripts/measure_hosting.py --model google/embeddinggemma-300m --live-retrieval

Stages, in one process, in the order a cold hosted app meets them:

1. ``startup``       import Streamlit and the app's modules
2. ``example_page``  render the historical example page (AppTest), as a first visitor sees it
3. ``model_load``    import torch / sentence-transformers and load the embedding model
4. ``retrieval``     the hosted, bounded Europe PMC search for one report (``--live-retrieval``)
5. ``embedding``     embed the retrieved abstracts into a runtime index and rank the
                     ranking texts against it
6. ``report``        the whole pipeline for one report with the **mock** LLM provider:
                     retrieval (replayed from stage 4), embedding, prompt, validation.
                     No Gemini request is made; Gemini's own latency is not measured here.

For each stage: wall time and peak RSS (``ru_maxrss``) after it; on Linux also the
current RSS. Prints one JSON object. Makes no Gemini request and reads no API key. With
``--live-retrieval`` it sends the four Europe PMC queries of one report (a few requests).
A gated model needs a prior ``hf auth login`` (or ``HF_TOKEN``) or a local copy.
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

QUESTION = "Does MYC knockdown drive erythroid differentiation in K562 cells?"


def peak_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def current_mb() -> float | None:
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", default="hashing-256", help="embedding model id")
    ap.add_argument("--live-retrieval", action="store_true", help="query Europe PMC for real")
    ap.add_argument("--batch-size", type=int, default=8, help="embedding batch size")
    args = ap.parse_args()

    stages: list[dict] = []

    def record(name: str, started: float, **extra) -> None:
        stages.append(
            {
                "stage": name,
                "seconds": round(time.perf_counter() - started, 2),
                "peak_rss_mb": peak_mb(),
                "current_rss_mb": current_mb(),
                **extra,
            }
        )

    baseline = peak_mb()

    t = time.perf_counter()
    import streamlit  # noqa: F401

    from app import hosting_mode, resources, views  # noqa: F401

    record("startup", t)

    t = time.perf_counter()
    from streamlit.testing.v1 import AppTest

    app_path = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
    at = AppTest.from_file(app_path, default_timeout=120)
    at.query_params["mode"] = "example"
    at.run()
    if at.exception:
        raise SystemExit(f"example page failed: {at.exception}")
    heavy = [m for m in ("torch", "sentence_transformers", "google.genai") if m in sys.modules]
    record("example_page", t, heavy_modules_loaded=heavy)

    t = time.perf_counter()
    from src.models.embeddings import get_embedder

    embedder = get_embedder(args.model, batch_size=args.batch_size)
    record("model_load", t, model=args.model, dim=embedder.dim, batch_size=args.batch_size)

    from src.pipelines.evidence import build_retrieval_plan
    from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction

    predictions, provenance = load_prediction()
    plan = build_retrieval_plan(QUESTION, predictions, MYC_K562_CONTEXT, 8)

    t = time.perf_counter()
    fetched: dict[str, list] = {}
    errors: list[str] = []
    if args.live_retrieval:
        search = hosting_mode.bounded_search()
        for query in plan.europe_pmc_queries:
            try:
                fetched[query] = search(query, max_results=25)
            except Exception as e:  # recorded, as the pipeline does
                errors.append(f"{type(e).__name__}: {e}")
                fetched[query] = []
    else:
        from src.retrieval.europe_pmc import Paper

        fixture = [
            Paper(
                id=str(i),
                source="MED",
                pmid=str(i),
                title=f"MYC and K562 study {i}",
                abstract=f"MYC knockdown in K562 cells altered erythroid genes, study {i}.",
            )
            for i in range(1, 6)
        ]
        fetched = {q: fixture for q in plan.europe_pmc_queries}
    papers = {p.key: p for ps in fetched.values() for p in ps}
    record(
        "retrieval",
        t,
        live=args.live_retrieval,
        queries=len(plan.europe_pmc_queries),
        unique_papers=len(papers),
        errors=errors,
    )

    t = time.perf_counter()
    store = hosting_mode.runtime_store(embedder)
    store.add_papers(list(papers.values()), embedder)
    for rt in plan.ranking_texts:
        store.search_text(rt.text, embedder, k=8)
    record("embedding", t, indexed=len(store), ranking_texts=len(plan.ranking_texts))

    t = time.perf_counter()
    from src.models.llm import get_provider
    from src.pipelines.research_pipeline import PipelineConfig, run_research

    report = run_research(
        QUESTION,
        predictions=predictions,
        provenance=provenance,
        context=MYC_K562_CONTEXT,
        store=hosting_mode.runtime_store(embedder),
        embedder=embedder,
        provider=get_provider("mock"),
        config=PipelineConfig(k=12, fetch=True, key_source="shared"),
        search_fn=lambda q, max_results=25: fetched.get(q, []),
    )
    record("report", t, status=report.status, evidence=len(report.evidence), llm="mock")

    import numpy
    import pydantic

    versions = {"python": platform.python_version(), "numpy": numpy.__version__}
    versions["pydantic"] = pydantic.__version__
    versions["streamlit"] = streamlit.__version__
    if "torch" in sys.modules:
        versions["torch"] = sys.modules["torch"].__version__
    print(
        json.dumps(
            {
                "platform": f"{platform.system()} {platform.machine()}",
                "versions": versions,
                "baseline_peak_rss_mb": baseline,
                "stages": stages,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
