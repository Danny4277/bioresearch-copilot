"""Step 1.3: confirm PyTorch runs on the TPU through torch_tpu.

Runs a small bf16 matmul on tpu:0, checks it against the same math on CPU,
and writes the result to tpu_smoke.json. Run it on the TPU VM through the
TPU agent suite's `compute run`.
"""

import importlib.metadata as md
import json
import platform
import sys

import torch
import torch_tpu  # noqa: F401  (registers the "tpu" device)

result = {"python": sys.version.split()[0], "platform": platform.platform()}
for pkg in ("torch", "torch_tpu", "transformers", "libtpu"):
    try:
        result[pkg] = md.version(pkg)
    except md.PackageNotFoundError:
        result[pkg] = None
try:
    md.version("torch_xla")
    result["warning"] = "torch_xla is installed alongside torch_tpu"
except md.PackageNotFoundError:
    pass

torch.manual_seed(0)
device = torch.device("tpu:0")
x = torch.randn(4, 4, device=device, dtype=torch.bfloat16)
y = x @ x.T

y_cpu = y.cpu().float()
x_cpu = x.cpu().float()
ref = x_cpu @ x_cpu.T
max_err = (y_cpu - ref).abs().max().item()
ok = torch.allclose(y_cpu, ref, atol=5e-2, rtol=5e-2)

result.update(
    {
        "device": str(y.device),
        "dtype": str(y.dtype),
        "max_abs_err_vs_cpu": max_err,
        "passed": bool(ok),
        "y": y_cpu.tolist(),
    }
)

print("PyTorch version:", torch.__version__)
print("Device:", y.device)
print("Data type:", y.dtype)
print(y_cpu)
print("max |TPU - CPU| =", max_err, "->", "OK" if ok else "MISMATCH")

with open("tpu_smoke.json", "w") as f:
    json.dump(result, f, indent=2)
sys.exit(0 if ok else 1)
