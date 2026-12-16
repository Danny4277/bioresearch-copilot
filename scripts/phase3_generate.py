"""Phase 3: run one CellGemma generation for the reference MYC/K562 context.

    python scripts/phase3_generate.py --name baseline50 --max-new-tokens 50
    python scripts/phase3_generate.py --name long8192 --max-new-tokens 8192

Runs on CUDA (Colab), Apple MPS or CPU. The model, tokenizer and prompt assets are
pinned to ``CELLGEMMA_REVISION``; the prompt is rebuilt from the model repository and
verified against the committed reference arrays before anything is loaded.

Everything the run can tell us is written to ``benchmarks/phase3/<name>/``:
the prompt and its checksum, the raw generated token ids, the decoded text, the
parsed gene list with every parsing problem, the termination reason, hardware and
software versions, dtype and offload configuration, timing and peak memory. Partial
token ids are checkpointed while generating, so an interrupted or killed run still
leaves a usable record.

Nothing here overwrites ``benchmarks/gpu_reference``. Quantization is never applied
unless ``--load-in-4bit`` is passed, and a quantized run is recorded as a different
numerical configuration.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from phase3_lib import (  # noqa: E402
    CELLGEMMA_MODEL_ID,
    CELLGEMMA_REVISION,
    CONTEXT,
    PHASE3,
    build_prompt_assets,
    parse_signed_genes,
    sha256_file,
    wrap_prompt,
)

CHECKPOINT_EVERY = 64  # generated tokens between partial saves


def pick_device(requested: str) -> str:
    import torch

    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def memory_report(device: str) -> dict:
    """What we can actually measure about memory on this machine."""
    import torch

    out: dict = {"device": device, "units": "GiB (1024**3 bytes), despite the _gb suffix"}
    try:
        import resource

        out["process_peak_rss_gb"] = round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            / (1024**3 if sys.platform == "darwin" else 1024**2),
            2,
        )
    except Exception:  # pragma: no cover - platform dependent
        pass
    if device == "cuda" and torch.cuda.is_available():
        free, total = torch.cuda.mem_get_info()
        out.update(
            gpu_name=torch.cuda.get_device_name(0),
            gpu_total_gb=round(total / 1024**3, 2),
            gpu_free_gb=round(free / 1024**3, 2),
            gpu_peak_allocated_gb=round(torch.cuda.max_memory_allocated() / 1024**3, 2),
            gpu_peak_reserved_gb=round(torch.cuda.max_memory_reserved() / 1024**3, 2),
        )
    elif device == "mps":
        # MPS exposes current allocation only: these are snapshots, not peaks.
        out["peak_recorded"] = False
        out["mps_current_allocated_gb"] = round(torch.mps.current_allocated_memory() / 1024**3, 2)
        try:
            out["mps_driver_allocated_gb"] = round(torch.mps.driver_allocated_memory() / 1024**3, 2)
        except Exception:  # pragma: no cover
            pass
    return out


def environment(device: str) -> dict:
    import torch
    import transformers

    env = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "device": device,
    }
    for name in ("accelerate", "huggingface_hub", "safetensors", "bitsandbytes"):
        try:
            env[name] = __import__(name).__version__
        except Exception:
            env[name] = None
    try:
        import os

        env["cpu_count"] = os.cpu_count()
        if sys.platform == "darwin":
            import subprocess

            env["total_ram_gb"] = round(
                int(subprocess.check_output(["sysctl", "-n", "hw.memsize"])) / 1024**3, 1
            )
            env["cpu_brand"] = (
                subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"])
                .decode()
                .strip()
            )
    except Exception:  # pragma: no cover
        pass
    if device == "cuda":
        import torch as t

        env["cuda"] = t.version.cuda
        env["gpu_name"] = t.cuda.get_device_name(0)
    return env


def load_model(device: str, load_in_4bit: bool):
    """Load the pinned checkpoint. bf16 unless 4-bit is explicitly requested."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(CELLGEMMA_MODEL_ID, revision=CELLGEMMA_REVISION)
    kwargs: dict = {"revision": CELLGEMMA_REVISION, "dtype": torch.bfloat16}
    config = {"dtype": "bfloat16", "quantization": None, "device_map": None}
    if load_in_4bit:
        from transformers import BitsAndBytesConfig

        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16
        )
        config["quantization"] = "bitsandbytes 4-bit (nf4 default), bf16 compute"
    if device == "cuda":
        kwargs["device_map"] = "auto"
        config["device_map"] = "auto"
    model = AutoModelForCausalLM.from_pretrained(CELLGEMMA_MODEL_ID, **kwargs)
    if device != "cuda":
        model = model.to(device)
    model = model.eval()
    offload = {}
    try:  # accelerate records where each module ended up
        devices = {str(v) for v in (getattr(model, "hf_device_map", None) or {}).values()}
        offload = {
            "hf_device_map_targets": sorted(devices),
            "offloaded_to_cpu_or_disk": bool(devices & {"cpu", "disk"}),
        }
    except Exception:  # pragma: no cover
        pass
    config.update(offload)
    config["model_device"] = str(getattr(model, "device", device))
    return tokenizer, model, config


def generate(tokenizer, model, prompt: str, max_new_tokens: int, out_dir: Path, device: str):
    """Greedy generation, with partial token ids checkpointed as it goes."""
    import torch
    from transformers import StoppingCriteria, StoppingCriteriaList

    inputs = tokenizer(wrap_prompt(prompt), return_tensors="pt", add_special_tokens=False)
    inputs = {k: v.to(model.device) for k, v in inputs.items()}
    prompt_len = int(inputs["input_ids"].shape[1])
    eot_id = tokenizer.convert_tokens_to_ids("<turn|>")
    eos_ids = [tokenizer.eos_token_id, eot_id]
    partial = out_dir / "partial_token_ids.json"

    class Checkpoint(StoppingCriteria):
        def __init__(self):
            self.started = time.time()
            self.steps = 0

        def __call__(self, input_ids, scores, **kwargs):
            self.steps += 1
            if self.steps % CHECKPOINT_EVERY == 0:
                ids = input_ids[0, prompt_len:].tolist()
                partial.write_text(
                    json.dumps(
                        {
                            "generated_so_far": len(ids),
                            "seconds": round(time.time() - self.started, 1),
                            "token_ids": ids,
                        }
                    ),
                    encoding="utf-8",
                )
            return False

    started = time.time()
    with torch.no_grad():
        out = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=eos_ids,
            stopping_criteria=StoppingCriteriaList([Checkpoint()]),
        )
    seconds = time.time() - started
    ids = out[0, prompt_len:].tolist()

    last = ids[-1] if ids else None
    if last in eos_ids:
        reason = "end_of_turn" if last == eot_id else "eos"
    elif len(ids) >= max_new_tokens:
        reason = "token_budget"
    else:
        reason = "stopped_early_without_eos"
    return {
        "prompt_tokens": prompt_len,
        "token_ids": ids,
        "generated_tokens": len(ids),
        "termination": {
            "reason": reason,
            "last_token_id": last,
            "last_token": tokenizer.decode([last]) if last is not None else None,
            "eos_token_id": tokenizer.eos_token_id,
            "end_of_turn_token_id": eot_id,
            "max_new_tokens": max_new_tokens,
            "hit_budget": len(ids) >= max_new_tokens,
        },
        "text": tokenizer.decode(ids, skip_special_tokens=True).strip(),
        "seconds": round(seconds, 2),
        "tokens_per_second": round(len(ids) / seconds, 2) if seconds else None,
        "device": device,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--name", required=True, help="run name; writes benchmarks/phase3/<name>/")
    p.add_argument("--max-new-tokens", type=int, default=50)
    p.add_argument("--device", default="auto", choices=["auto", "cuda", "mps", "cpu"])
    p.add_argument(
        "--load-in-4bit",
        action="store_true",
        help="quantized run: a DIFFERENT numerical configuration, recorded as such",
    )
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args(argv)

    out_dir = args.out or PHASE3 / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    device = pick_device(args.device)

    assets = build_prompt_assets()
    (out_dir / "prompt.txt").write_text(assets.prompt, encoding="utf-8")
    before = memory_report(device)
    print(f"device={device} memory before load: {before}")

    record: dict = {
        "schema": "perturbevidence.phase3-run/1",
        "name": args.name,
        "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model_id": CELLGEMMA_MODEL_ID,
        "revision": CELLGEMMA_REVISION,
        "context": CONTEXT,
        "prompt": {
            "sha256": assets.prompt_sha256,
            "characters": len(assets.prompt),
            "file": "prompt.txt",
            "input_checks_vs_committed_reference": assets.checks,
        },
        "requested": {
            "max_new_tokens": args.max_new_tokens,
            "decoding": "greedy (do_sample=False)",
        },
        "memory_before_load": before,
    }

    load_started = time.time()
    try:
        tokenizer, model, config = load_model(device, args.load_in_4bit)
    except Exception as e:
        record["failure"] = {"stage": "model_load", "error": f"{type(e).__name__}: {e}"}
        (out_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"model load failed: {type(e).__name__}: {e}")
        return 1
    record["environment"] = environment(device)
    record["configuration"] = config
    record["load_seconds"] = round(time.time() - load_started, 1)
    record["memory_after_load"] = memory_report(device)
    print(f"loaded in {record['load_seconds']}s: {record['memory_after_load']}")

    try:
        result = generate(tokenizer, model, assets.prompt, args.max_new_tokens, out_dir, device)
    except Exception as e:
        record["failure"] = {"stage": "generation", "error": f"{type(e).__name__}: {e}"}
        record["memory_at_failure"] = memory_report(device)
        (out_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"generation failed: {type(e).__name__}: {e}")
        return 1

    parsed = parse_signed_genes(result["text"], assets.gene_index)
    record["generation"] = {k: v for k, v in result.items() if k != "token_ids"}
    record["parsed"] = parsed.summary()
    record["memory_after_generation"] = memory_report(device)

    (out_dir / "token_ids.json").write_text(
        json.dumps({"token_ids": result["token_ids"]}), encoding="utf-8"
    )
    (out_dir / "generated_text.txt").write_text(result["text"], encoding="utf-8")
    record["files_sha256"] = {
        name: sha256_file(out_dir / name)
        for name in ("prompt.txt", "token_ids.json", "generated_text.txt")
    }
    (out_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (out_dir / "partial_token_ids.json").unlink(missing_ok=True)

    print(
        f"{args.name}: {result['generated_tokens']} tokens, "
        f"{parsed.summary()['valid_signed_genes']} signed genes "
        f"({len(parsed.up)}+/{len(parsed.down)}-), "
        f"termination={result['termination']['reason']}, "
        f"{result['seconds']}s ({result['tokens_per_second']} tok/s)"
    )
    print(f"wrote {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
