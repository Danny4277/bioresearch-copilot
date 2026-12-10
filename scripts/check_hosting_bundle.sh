#!/usr/bin/env bash
# Test the hosted bundle in a clean Linux container approximating Streamlit Community Cloud
# (v0.1.1 Step 5; docs/hosting.md). Needs Docker. Sends no Gemini request and needs no key.
#
#   scripts/check_hosting_bundle.sh                 # install, offline checks, boot the app
#   MODEL_DIR=~/.cache/huggingface/hub/models--google--embeddinggemma-300m \
#   LIVE_RETRIEVAL=1 scripts/check_hosting_bundle.sh   # + EmbeddingGemma and Europe PMC
#
# What it approximates: Debian 11 (bullseye), Python 3.12, linux/amd64, the dependency file
# Cloud would pick (app/requirements.txt, installed with uv as Cloud tries first), only the
# files git would push (no data/index, no secrets), and Cloud's published ceiling of 2 CPUs
# and 2.7 GB of memory. What it cannot: Cloud's own build image, its network, its sleep and
# wake cycle, or its real CPU share, which can be as low as 0.078 cores. On an arm64 machine
# the amd64 image runs under emulation, so its timings are slower than native.
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=biocopilot-hosting-check
PLATFORM=${PLATFORM:-linux/amd64}  # linux/arm64 runs natively on Apple silicon
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# Exactly what Cloud deploys: a clone of the committed branch (uncommitted changes are not
# in it), with its .git, so the provenance commit resolves as it does there.
git clone -q --no-hardlinks "$(pwd)" "$WORK/repo"
COPYFILE_DISABLE=1 tar -C "$WORK/repo" -cf "$WORK/bundle.tar" .
cat > "$WORK/Dockerfile" <<'EOF'
FROM python:3.12-slim-bullseye
# git, so provenance can read the commit (Cloud runs from a clone). Tolerated if a Debian
# mirror is out of step: provenance then shows the commit as unknown, as the app handles.
RUN (apt-get update -qq && apt-get install -y -qq --no-install-recommends git >/dev/null) \
    || echo "git could not be installed; provenance will show no commit"; \
    rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --root-user-action=ignore uv
WORKDIR /app
COPY bundle.tar /tmp/bundle.tar
RUN tar -xf /tmp/bundle.tar && rm /tmp/bundle.tar
RUN uv pip install --system --no-cache -r app/requirements.txt
RUN useradd -m appuser && chown -R appuser /app
USER appuser
RUN (command -v git >/dev/null && git config --global --add safe.directory /app) || true
EOF
echo "== build (install app/requirements.txt with uv)"
start=$(date +%s)
docker build --platform "$PLATFORM" -q -t "$IMAGE" "$WORK" >/dev/null
echo "build seconds: $(( $(date +%s) - start ))"

RUN=(docker run --rm --platform "$PLATFORM" --cpus 2 --memory 2700m --memory-swap 2700m)

echo "== environment"
"${RUN[@]}" "$IMAGE" bash -c '
  cat /etc/debian_version; python -V; uname -m
  python -c "import torch; print(\"torch\", torch.__version__, \"cuda:\", torch.version.cuda)"
  pip list 2>/dev/null | grep -ci nvidia || true
  du -sh /usr/local/lib/python3.12/site-packages
  test ! -e data/index/meta.json && echo "no literature index in the bundle"
  test ! -e .streamlit/secrets.toml && echo "no secrets file in the bundle"'

echo "== boot the hosted app with no secrets; the server must answer and the page load"
"${RUN[@]}" -i -e BIOCOPILOT_HOSTED=1 "$IMAGE" python - <<'PY'
import subprocess, time, urllib.request
from pathlib import Path

t0 = time.time()
log = open("/tmp/st.log", "w")
proc = subprocess.Popen(
    ["streamlit", "run", "app/streamlit_app.py", "--server.headless", "true"],
    stdout=log, stderr=subprocess.STDOUT,
)
for _ in range(240):
    try:
        body = urllib.request.urlopen("http://localhost:8501/_stcore/health").read().decode()
        break
    except OSError:
        time.sleep(0.25)
else:
    raise SystemExit("the server did not answer within 60 s")
print("health:", body, "after", round(time.time() - t0, 1), "s")
page = urllib.request.urlopen("http://localhost:8501/").read()
print("index page bytes:", len(page))
rss = next(l for l in Path(f"/proc/{proc.pid}/status").read_text().splitlines() if l.startswith("VmRSS"))
print("idle server", rss.replace("VmRSS:", "RSS:").strip())
proc.terminate(); proc.wait(10); log.close()
text = Path("/tmp/st.log").read_text()
print("errors in the server log:", [l for l in text.splitlines() if "Error" in l or "Traceback" in l] or "none")
PY

echo "== measure (offline: hashing embedder, fixture papers)"
"${RUN[@]}" "$IMAGE" python scripts/measure_hosting.py

if [[ -n "${MODEL_DIR:-}" ]]; then
  echo "== measure (EmbeddingGemma from a read-only local copy${LIVE_RETRIEVAL:+, live Europe PMC})"
  name=$(basename "$MODEL_DIR")
  # A cache's files are symlinks, some into a shared blob store: copy with links resolved.
  cp -RL "$MODEL_DIR" "$WORK/$name"
  "${RUN[@]}" -e HF_HOME=/hf -e HF_HUB_OFFLINE=1 \
    -v "$WORK/$name:/hf/hub/$name:ro" "$IMAGE" \
    python scripts/measure_hosting.py --model google/embeddinggemma-300m \
    --batch-size "${BATCH_SIZE:-8}" \
    ${LIVE_RETRIEVAL:+--live-retrieval}
fi

echo "== the test suite on the hosted pins (pytest added for this check only)"
"${RUN[@]}" -u root "$IMAGE" bash -c '
  uv pip install --system -q pytest && BIOCOPILOT_REQUIRE_LLM_TESTS=1 python -m pytest -q -p no:cacheprovider 2>&1 | tail -3'
