"""Phase 5A ranking strategies over the frozen Phase 4 corpus.

Every strategy ranks the **same** 424-paper pool, so a difference between them is
attributable to ranking and not to what was retrieved. The pool is not the literature: see
`benchmarks/phase5a/protocol.md`.

The released strategy is reconstructed here from its own components rather than reimplemented
by eye, and `released_full` is checked against production's `retrieve_evidence` output so
that the baseline really is the baseline.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.pipelines.schemas import RankingText  # noqa: E402

#: Standard RRF constant. Fixed in the protocol; not tuned.
RRF_K = 60
#: Production's ``retrieve_evidence(per_text=8)``: how many papers each ranking text
#: contributes to the candidate set. Reproduced exactly; see ``embedding_rank``.
PER_TEXT = 8
TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


class BM25:
    """BM25 over title + abstract, with the usual parameters. Self-contained on purpose."""

    def __init__(self, documents: dict[str, str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.keys = sorted(documents)
        self.tokens = {key: tokenize(documents[key]) for key in self.keys}
        self.lengths = {key: len(self.tokens[key]) for key in self.keys}
        self.avg_length = (sum(self.lengths.values()) / len(self.keys)) if self.keys else 0.0
        self.df: Counter[str] = Counter()
        for key in self.keys:
            self.df.update(set(self.tokens[key]))
        self.n = len(self.keys)
        self.tf = {key: Counter(self.tokens[key]) for key in self.keys}

    def idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def score(self, query: str, key: str) -> float:
        total = 0.0
        length = self.lengths[key] or 1
        for term in tokenize(query):
            tf = self.tf[key].get(term, 0)
            if not tf:
                continue
            denominator = tf + self.k1 * (1 - self.b + self.b * length / self.avg_length)
            total += self.idf(term) * tf * (self.k1 + 1) / denominator
        return total

    def rank(self, query: str) -> list[tuple[str, float]]:
        scored = [(key, self.score(query, key)) for key in self.keys]
        # Deterministic: score descending, then key ascending.
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored


def released_ranking_texts(question: str, target: str, cell: str, up, down) -> list[RankingText]:
    """The six ranking texts the released strategy builds, reproduced exactly."""
    texts: list[RankingText] = []
    if question.strip():
        texts.append(RankingText(label="question", purpose="question", text=question.strip()))
    texts.append(
        RankingText(
            label="context",
            purpose="context",
            text=f"Transcriptional effects of {target} knockdown in {cell} cells",
        )
    )
    for label, genes, contrary in (("up", up, "decreases"), ("down", down, "increases")):
        if not genes:
            continue
        joined = _join(genes)
        texts.append(
            RankingText(
                label=f"neutral:{label}",
                purpose="neutral",
                text=f"Regulation of {joined} by {target} in {cell} cells",
            )
        )
        texts.append(
            RankingText(
                label=f"contrary:{label}",
                purpose="contrary_probe",
                text=f"Loss of {target} {contrary} expression of {joined}",
            )
        )
    return texts


def _join(items) -> str:
    """Production's gene-list join, reproduced: a plain comma-separated list."""
    return ", ".join(items)


def select_with_diversity(
    ranked: dict[str, list[str]], scores: dict[str, dict[str, float]], k: int, *, diversity: int
) -> list[str]:
    """Production's selection: ``diversity`` texts each claim their first unclaimed paper,
    then fill by best score, then sort by best score.

    ``diversity=0`` disables the rule entirely; ``diversity=1`` lets only the first text
    claim a slot. Ties break by key ascending, so a run is reproducible.
    """

    def best(key: str) -> float:
        return max(scores[key].values())

    chosen: list[str] = []
    if diversity:
        for keys in list(ranked.values())[:diversity]:
            for key in keys:
                if key not in chosen:
                    chosen.append(key)
                    break
            if len(chosen) >= k:
                break
    # Production sorts on best score alone. Python's sort is stable, so equal scores keep
    # the insertion order of ``scores`` -- which is the order keys were first seen, text by
    # text, each in similarity order. Imposing a key tie-break here would quietly reorder
    # tied papers and stop this being the released baseline, so it is deliberately absent.
    for key in sorted(scores, key=best, reverse=True):
        if len(chosen) >= k:
            break
        if key not in chosen:
            chosen.append(key)
    chosen.sort(key=best, reverse=True)
    return chosen[:k]


def embedding_rank(
    texts: list[RankingText],
    pool_vectors: dict[str, list[float]],
    embedder,
    k: int,
    *,
    diversity: int,
    per_text: int = PER_TEXT,
) -> list[str]:
    """Rank the pool against each ranking text, then select as production does.

    ``per_text`` reproduces a detail of production that is easy to miss and matters a great
    deal: ``retrieve_evidence`` asks the index for only each ranking text's **top 8**, so the
    candidate set that reaches scoring and selection is the union of those top-8 lists -- at
    most ``per_text * len(texts)`` papers, not the whole pool. A paper outside every text's
    top 8 cannot be selected however good its best score would have been.
    """
    import numpy as np

    keys = sorted(pool_vectors)
    matrix = np.array([pool_vectors[key] for key in keys], dtype="float32")
    scores: dict[str, dict[str, float]] = {}
    ranked: dict[str, list[str]] = {}
    for text in texts:
        query = np.array(embedder.embed_query(text.text), dtype="float32")
        sims = matrix @ query  # both sides are L2-normalized by the embedder
        # Production's index returns hits by score descending over its own paper order, so
        # ties follow insertion order there too; ``keys`` is that order.
        order = sorted(range(len(keys)), key=lambda i: -float(sims[i]))
        hits = order[:per_text] if per_text else order
        ranked[text.label] = [keys[i] for i in hits]
        for i in hits:
            # Rounded to 4 dp before the max, as production does.
            scores.setdefault(keys[i], {})[text.label] = round(float(sims[i]), 4)
    return select_with_diversity(ranked, scores, k, diversity=diversity)


def rrf_fuse(*rankings: list[str], k: int) -> list[str]:
    """Reciprocal rank fusion with equal weights and the standard constant."""
    totals: dict[str, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            totals[key] = totals.get(key, 0.0) + 1.0 / (RRF_K + rank)
    return [key for key, _ in sorted(totals.items(), key=lambda item: (-item[1], item[0]))][:k]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Timer:
    """Wall-clock runtime per strategy, so the cost of a candidate is on the record."""

    def __init__(self):
        self.totals: dict[str, float] = {}

    def record(self, name: str, seconds: float) -> None:
        self.totals[name] = self.totals.get(name, 0.0) + seconds

    def measure(self, name: str, fn, *args, **kwargs):
        started = time.perf_counter()
        result = fn(*args, **kwargs)
        self.record(name, time.perf_counter() - started)
        return result

    def summary(self) -> dict[str, float]:
        return {name: round(seconds, 4) for name, seconds in sorted(self.totals.items())}


def load_pool(cache: Path, manifest_path: Path) -> dict[str, dict]:
    """The frozen pool, each abstract checked against the Phase 4 manifest checksum."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = {}
    with (cache / "abstracts.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            record = json.loads(line)
            records[record["key"]] = record
    pool = {}
    for entry in manifest["papers"]:
        record = records.get(entry["key"])
        if record is None:
            raise SystemExit(f"{entry['key']} missing from the cache")
        if sha256_text(record["abstract"]) != entry["abstract_sha256"]:
            raise SystemExit(f"{entry['key']} abstract checksum differs from the manifest")
        pool[entry["key"]] = record
    return pool
