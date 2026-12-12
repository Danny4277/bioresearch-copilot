"""In-memory cosine-similarity store for paper embeddings, saved as plain files.

Exact search over a NumPy matrix: fine for the thousands of abstracts the MVP needs.
On disk: ``vectors.npy``, ``papers.jsonl`` and ``meta.json`` (embedding model and size),
so an index is never searched with a different embedder than the one that built it.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from src.models.embeddings import Embedder, l2_normalize
from src.retrieval.europe_pmc import Paper


def paper_text(paper: Paper) -> str:
    """Text that represents a paper for embedding: title, then abstract."""
    return f"{paper.title}\n\n{paper.abstract}".strip()


@dataclass(frozen=True)
class Hit:
    paper: Paper
    score: float


class VectorStore:
    def __init__(self, model_id: str, dim: int):
        self.model_id = model_id
        self.dim = dim
        self.papers: list[Paper] = []
        self._vectors = np.zeros((0, dim), dtype=np.float32)
        self._keys: set[str] = set()

    def __len__(self) -> int:
        return len(self.papers)

    def add(self, papers: Sequence[Paper], vectors: np.ndarray) -> int:
        """Add papers with their embeddings; papers already stored are skipped. Returns # added."""
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape != (len(papers), self.dim):
            raise ValueError(f"expected vectors of shape ({len(papers)}, {self.dim})")
        keep = []
        for i, p in enumerate(papers):
            if p.key not in self._keys:
                self._keys.add(p.key)
                keep.append(i)
        if keep:
            self.papers.extend(papers[i] for i in keep)
            self._vectors = np.vstack([self._vectors, l2_normalize(vectors[keep])])
        return len(keep)

    def add_papers(self, papers: Sequence[Paper], embedder: Embedder) -> int:
        """Embed and add papers that are not stored yet."""
        self._check_embedder(embedder)
        new = list({p.key: p for p in papers if p.key not in self._keys}.values())
        if not new:
            return 0
        return self.add(new, embedder.embed_documents([paper_text(p) for p in new]))

    def search(self, query_vector: np.ndarray, k: int = 5) -> list[Hit]:
        """Top-k papers by cosine similarity, best first."""
        if not self.papers or k <= 0:
            return []
        q = l2_normalize(np.asarray(query_vector, dtype=np.float32).reshape(-1))
        if q.shape != (self.dim,):
            raise ValueError(f"query vector must have size {self.dim}")
        scores = self._vectors @ q
        top = np.argsort(-scores, kind="stable")[:k]
        return [Hit(self.papers[i], float(scores[i])) for i in top]

    def search_text(self, query: str, embedder: Embedder, k: int = 5) -> list[Hit]:
        self._check_embedder(embedder)
        return self.search(embedder.embed_query(query), k)

    def _check_embedder(self, embedder: Embedder) -> None:
        if embedder.model_id != self.model_id:
            raise ValueError(f"index was built with {self.model_id!r}, not {embedder.model_id!r}")

    def save(self, directory: str | Path) -> None:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        np.save(d / "vectors.npy", self._vectors)
        with open(d / "papers.jsonl", "w", encoding="utf-8") as f:
            for p in self.papers:
                f.write(json.dumps(p.to_dict(), ensure_ascii=False) + "\n")
        meta = {"model_id": self.model_id, "dim": self.dim, "count": len(self.papers)}
        (d / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, directory: str | Path) -> VectorStore:
        d = Path(directory)
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        store = cls(meta["model_id"], int(meta["dim"]))
        with open(d / "papers.jsonl", encoding="utf-8") as f:
            papers = [Paper.from_dict(json.loads(line)) for line in f if line.strip()]
        store.add(papers, np.load(d / "vectors.npy"))
        return store
