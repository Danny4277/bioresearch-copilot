"""Phase 3: why a re-run diverges from the committed reference, step by step.

    python scripts/phase3_divergence.py --run baseline50_mps

Greedy decoding is deterministic for a fixed numerical configuration, so a re-run on
different hardware can still diverge if the top two candidates at some step are nearly
tied: a difference far below biological significance then flips the order.

This script teacher-forces the committed reference sequence through the pinned model
and records, at every step, the chosen token, the reference token, their logits and
the margin to the runner-up. Small margins at the divergence points support a
numerical explanation; large ones would mean the two runs disagree substantively and
point at a different model revision, prompt or configuration instead.

It also re-runs the same generation twice in the same configuration to show whether
this machine is self-consistent.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from phase3_generate import environment, load_model, pick_device  # noqa: E402
from phase3_lib import (  # noqa: E402
    CELLGEMMA_MODEL_ID,
    CELLGEMMA_REVISION,
    GPU_REFERENCE,
    PHASE3,
    build_prompt_assets,
    r4,
    wrap_prompt,
)


def main(argv: list[str] | None = None) -> int:
    import torch
    from transformers import AutoTokenizer

    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--run", default="baseline50_mps", help="run to compare with the reference")
    p.add_argument("--device", default="auto", choices=["auto", "cuda", "mps", "cpu"])
    p.add_argument(
        "--repeat-check", action="store_true", help="regenerate once to test determinism"
    )
    args = p.parse_args(argv)

    device = pick_device(args.device)
    assets = build_prompt_assets()
    tokenizer = AutoTokenizer.from_pretrained(CELLGEMMA_MODEL_ID, revision=CELLGEMMA_REVISION)
    reference_text = (GPU_REFERENCE / "greedy" / "generated_text.txt").read_text(encoding="utf-8")
    run_dir = PHASE3 / args.run
    new_text = (run_dir / "generated_text.txt").read_text(encoding="utf-8").strip()

    reference_ids = tokenizer(reference_text.strip(), add_special_tokens=False)["input_ids"]
    prompt_ids = tokenizer(wrap_prompt(assets.prompt), add_special_tokens=False)["input_ids"]

    _, model, config = load_model(device, load_in_4bit=False)
    ids = torch.tensor([prompt_ids + reference_ids], device=model.device)
    with torch.no_grad():
        logits = model(ids).logits[0].float()

    steps = []
    start = len(prompt_ids) - 1  # logits at position i predict token i+1
    for n, forced in enumerate(reference_ids):
        row = logits[start + n]
        top = torch.topk(row, 3)
        chosen = int(top.indices[0])
        steps.append(
            {
                "step": n,
                "reference_token": tokenizer.decode([forced]),
                "greedy_token_here": tokenizer.decode([chosen]),
                "matches_reference": chosen == forced,
                "reference_logit": r4(row[forced].item()),
                "top1_logit": r4(top.values[0].item()),
                "top2_logit": r4(top.values[1].item()),
                "margin_top1_minus_top2": r4((top.values[0] - top.values[1]).item()),
                "margin_top1_minus_reference": r4((top.values[0] - row[forced]).item()),
                "top3": [tokenizer.decode([int(i)]) for i in top.indices],
            }
        )

    mismatches = [s for s in steps if not s["matches_reference"]]
    margins = [s["margin_top1_minus_reference"] for s in mismatches]
    out = {
        "schema": "perturbevidence.phase3-divergence/1",
        "model_id": CELLGEMMA_MODEL_ID,
        "revision": CELLGEMMA_REVISION,
        "environment": environment(device),
        "configuration": config,
        "compared": {
            "reference": "benchmarks/gpu_reference/greedy",
            "rerun": args.run,
            "reference_text_tokens": len(reference_ids),
            "texts_identical": new_text == reference_text.strip(),
        },
        "teacher_forced_reference": {
            "note": (
                "The committed reference sequence is forced through this machine's "
                "model; at each step the greedy choice here is compared with the "
                "reference token. A small logit margin means the two candidates were "
                "nearly tied, so a numerical difference can flip the order."
            ),
            "steps_matching_reference": sum(s["matches_reference"] for s in steps),
            "steps": len(steps),
            "mismatched_steps": len(mismatches),
            "max_margin_at_mismatch": max(margins) if margins else None,
            "median_margin_at_mismatch": r4(sorted(margins)[len(margins) // 2])
            if margins
            else None,
            "margin_distribution_all_steps": {
                "min": r4(min(s["margin_top1_minus_top2"] for s in steps)),
                "median": r4(sorted(s["margin_top1_minus_top2"] for s in steps)[len(steps) // 2]),
                "max": r4(max(s["margin_top1_minus_top2"] for s in steps)),
            },
            "per_step": steps,
        },
    }

    if args.repeat_check:
        from phase3_generate import generate

        repeat = generate(tokenizer, model, assets.prompt, 50, run_dir, device)
        out["determinism_check"] = {
            "note": "Same machine, same configuration, generated again.",
            "identical_to_first_run": repeat["text"] == new_text,
            "text": repeat["text"],
        }

    path = PHASE3 / f"divergence_{args.run}.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    t = out["teacher_forced_reference"]
    print(
        f"teacher-forced reference: {t['steps_matching_reference']}/{t['steps']} steps "
        f"match; mismatched margins max={t['max_margin_at_mismatch']}, "
        f"all-step top1-top2 margin median={t['margin_distribution_all_steps']['median']}"
    )
    if "determinism_check" in out:
        print(
            f"same-machine repeat identical: {out['determinism_check']['identical_to_first_run']}"
        )
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
