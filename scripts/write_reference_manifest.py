"""Write src/pipelines/reference_manifest.json from git: for each committed reference run,
the last commit that touched it and the sha256 of its prediction files.

    python scripts/write_reference_manifest.py

Lets provenance name the source commit on hosts without git. Run it after a reference
run changes; tests/test_hosting_mode.py fails while the manifest disagrees with git.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipelines import perturbation as pt  # noqa: E402


def build() -> dict:
    out = {}
    for run_dir in sorted(p for p in pt.GPU_REFERENCE.iterdir() if (p / "run_info.json").exists()):
        rel = run_dir.relative_to(pt.REPO_ROOT).as_posix()
        commit = pt._git("log", "-1", "--format=%H", "--", rel)
        if not commit:
            raise SystemExit(f"git has no commit for {rel}")
        out[rel] = {
            "commit": commit,
            "file_sha256": {name: pt._sha256(run_dir / name) for name in pt.RUN_FILES},
        }
    return out


if __name__ == "__main__":
    pt.REFERENCE_MANIFEST.write_text(
        json.dumps(build(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {pt.REFERENCE_MANIFEST.relative_to(pt.REPO_ROOT)}")
