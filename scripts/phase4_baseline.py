"""Phase 4: record exactly what is being evaluated, before any evaluation runs.

    python scripts/phase4_baseline.py

Writes ``benchmarks/phase4/baseline.json``: the released commit, the prediction files
and their checksums, the prompt version and template hash, the retrieval, ranking and
validation configuration, and the Phase 3 artifacts the evaluation reads. Nothing here
changes the application; it only reads and hashes it.

The point is that every later Phase 4 number can be tied to one frozen configuration.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PHASE4 = ROOT / "benchmarks" / "phase4"

from src.pipelines import evidence, research_pipeline, validation  # noqa: E402
from src.pipelines.perturbation import (  # noqa: E402
    CELLGEMMA_MODEL_ID,
    CELLGEMMA_REVISION,
    GPU_REFERENCE,
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def source_sha(obj) -> str:
    import inspect

    return hashlib.sha256(inspect.getsource(obj).encode()).hexdigest()


def baseline() -> dict:
    cfg = research_pipeline.PipelineConfig()
    reference = GPU_REFERENCE / "greedy"
    files = {
        rel: sha256_file(ROOT / rel)
        for rel in sorted(
            [
                "benchmarks/gpu_reference/provenance.json",
                "benchmarks/gpu_reference/genes.npy",
                "benchmarks/gpu_reference/k562_baseline.npy",
                *[
                    f"benchmarks/gpu_reference/greedy/{p.name}"
                    for p in sorted(reference.iterdir())
                    if p.is_file()
                ],
                "benchmarks/phase3/long8192_mps/run.json",
                "benchmarks/phase3/long8192_mps/token_ids.json",
                "benchmarks/phase3/long8192_mps/generated_text.txt",
                "benchmarks/phase3/long8192_mps/decoder_analysis.json",
                "benchmarks/phase3/long8192_mps/decoder_occurrences.csv",
                "benchmarks/decoder_investigation/k562_myc_cell0.json",
            ]
        )
        if (ROOT / rel).is_file()
    }
    return {
        "schema": "perturbevidence.phase4-baseline/1",
        "purpose": (
            "The frozen configuration every Phase 4 measurement refers to. Phase 4 "
            "evaluates this system as released; it does not change it."
        ),
        "released": {
            "commit": git("rev-parse", "fdddd70617f4e68d48b3cb037efe771ceaca0c11"),
            "release": "v0.1.4",
            "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "head": git("rev-parse", "HEAD"),
        },
        "prediction": {
            "model_id": CELLGEMMA_MODEL_ID,
            "revision": CELLGEMMA_REVISION,
            "production_reference": "benchmarks/gpu_reference/greedy",
            "production_entries": 25,
            "phase3_full_length": "benchmarks/phase3/long8192_mps",
            "phase3_entries": 512,
            "phase3_distinct_genes": 507,
            "note": (
                "The application interprets the 25-entry reference only. The Phase 3 "
                "prediction is a research record and is evaluated separately."
            ),
        },
        "prompt": {
            "version": research_pipeline.PROMPT_VERSION,
            "template_sha256": research_pipeline.prompt_template_sha256(),
            "system_prompt_sha256": hashlib.sha256(
                research_pipeline.SYSTEM_PROMPT.encode()
            ).hexdigest(),
            "decoded_values_in_prompt": False,
        },
        "retrieval": {
            "k": cfg.k,
            "max_results_per_query": cfg.max_results_per_query,
            "genes_per_group": cfg.genes_per_group,
            "min_evidence": cfg.min_evidence,
            "max_abstract_chars": cfg.max_abstract_chars,
            "per_text_default": 8,
            "build_retrieval_plan_sha256": source_sha(evidence.build_retrieval_plan),
            "retrieve_evidence_sha256": source_sha(evidence.retrieve_evidence),
        },
        "embedding": {
            "model_id": "google/embeddinggemma-300m",
            "offline_substitute": "HashingEmbedder (tests and offline fixtures only)",
        },
        "validation": {
            "min_excerpt_chars": validation.MIN_EXCERPT_CHARS,
            "validate_report_sha256": source_sha(validation.validate_report),
        },
        "generation": {
            "temperature": cfg.temperature,
            "max_output_tokens": cfg.max_output_tokens,
            "max_attempts": cfg.max_attempts,
        },
        "files_sha256": files,
        "historical_reports": {
            rel: sha256_file(ROOT / rel)
            for rel in ("app/examples/myc_k562_step3_report.json",)
            if (ROOT / rel).is_file()
        },
    }


def main() -> int:
    PHASE4.mkdir(parents=True, exist_ok=True)
    out = baseline()
    path = PHASE4 / "baseline.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"prompt {out['prompt']['version']} {out['prompt']['template_sha256'][:16]}")
    print(f"files hashed: {len(out['files_sha256'])}")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
