"""Text embedders for literature retrieval.

``SentenceTransformerEmbedder`` wraps a sentence-transformers model, by default
EmbeddingGemma (``google/embeddinggemma-300m``). That model is gated on Hugging Face:
accept its license on the model page and run ``hf auth login`` before first use.
``HashingEmbedder`` needs no download; it is for tests and offline runs, not quality.

All embedders return float32 rows with unit L2 norm, so a dot product is cosine similarity.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from typing import Protocol

import numpy as np

DEFAULT_MODEL_ID = "google/embeddinggemma-300m"


class Embedder(Protocol):
    model_id: str
    dim: int

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def l2_normalize(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    norms = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.where(norms == 0, 1.0, norms)


class SentenceTransformerEmbedder:
    """sentence-transformers model, using its own query/document prompts when it has them."""

    def __init__(
        self,
        model_id: str = DEFAULT_MODEL_ID,
        device: str | None = None,
        batch_size: int = 32,
        token: str | None = None,
    ):
        """``token``: a Hugging Face read token for a gated model, passed to the download
        only; it is not stored on this object. ``None`` uses the local login, if any."""
        from sentence_transformers import SentenceTransformer  # optional dependency

        self.model_id = model_id
        self.batch_size = batch_size
        kwargs = {"token": token} if token else {}
        self._model = SentenceTransformer(model_id, device=device, **kwargs)
        # renamed in sentence-transformers 6
        dimension = getattr(self._model, "get_embedding_dimension", None)
        dimension = dimension or self._model.get_sentence_embedding_dimension
        self.dim = int(dimension())

    def _encode(self, texts: list[str], kind: str) -> np.ndarray:
        # sentence-transformers >= 5 applies the model's configured prompts here.
        fn = getattr(self._model, f"encode_{kind}", None) or self._model.encode
        out = fn(texts, batch_size=self.batch_size, convert_to_numpy=True)
        return l2_normalize(out)

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        return self._encode(list(texts), "document")

    def embed_query(self, text: str) -> np.ndarray:
        return self._encode([text], "query")[0]


_WORD = re.compile(r"[a-z0-9]+")


class HashingEmbedder:
    """Bag of hashed word unigrams and bigrams. Deterministic, dependency-free, low quality."""

    def __init__(self, dim: int = 512):
        self.dim = dim
        self.model_id = f"hashing-{dim}"

    def _vector(self, text: str) -> np.ndarray:
        words = _WORD.findall(text.lower())
        grams = words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        v = np.zeros(self.dim, dtype=np.float32)
        for g in grams:
            h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 63) == 0 else -1.0
        return v

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return l2_normalize(np.stack([self._vector(t) for t in texts]))

    def embed_query(self, text: str) -> np.ndarray:
        return l2_normalize(self._vector(text))


def get_embedder(
    name: str = DEFAULT_MODEL_ID, token: str | None = None, batch_size: int = 32
) -> Embedder:
    """``"hashing"`` (or ``"hashing-<dim>"``) for the offline embedder, else a model id.
    ``token`` is only used to download a gated model. ``batch_size`` trades peak memory for
    speed; it does not change the embeddings."""
    if name.startswith("hashing"):
        _, _, dim = name.partition("-")
        return HashingEmbedder(int(dim) if dim else 512)
    return SentenceTransformerEmbedder(name, token=token, batch_size=batch_size)
