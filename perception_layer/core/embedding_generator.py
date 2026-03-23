from __future__ import annotations

import hashlib
import math
from pathlib import Path

from common.config import load_perception_layer_settings
from common.constants import EMBEDDING_DIMENSIONS
from common.models import Embedding
from common.utils import tokenize


class EmbeddingGenerator:
    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS, model_name: str | None = None):
        settings = load_perception_layer_settings()
        self.dimensions = dimensions
        self.model_name = model_name or settings.embedding_model_name
        self.cache_dir = settings.embedding_cache_dir
        self.local_model_dir = Path(self.cache_dir) / self.model_name.replace("/", "--")
        self._encoder = None
        try:
            from sentence_transformers import SentenceTransformer

            if self.local_model_dir.exists():
                self._encoder = SentenceTransformer(str(self.local_model_dir), local_files_only=True)
            else:
                self._encoder = SentenceTransformer(self.model_name, cache_folder=self.cache_dir)
        except Exception:
            self._encoder = None

    def generate(self, text: str) -> Embedding:
        if self._encoder is not None:
            try:
                vector = self._encoder.encode(text or "", normalize_embeddings=True).tolist()
                return Embedding(vector=[round(float(value), 6) for value in vector], model=self.model_name, version="1.0", dimensions=len(vector))
            except Exception:
                pass

        vector = [0.0] * self.dimensions
        for token in tokenize(text):
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
            index = int(digest[:8], 16) % self.dimensions
            vector[index] += 1.0

        norm = math.sqrt(sum(value * value for value in vector))
        if norm:
            vector = [round(value / norm, 6) for value in vector]

        return Embedding(vector=vector, model="hashed-bow-384", version="1.0", dimensions=self.dimensions)

    def backend_name(self) -> str:
        if self._encoder is not None:
            if self.local_model_dir.exists():
                return f"{self.model_name} (local)"
            return self.model_name
        return "hashed-bow-384"

    def runtime_status(self) -> dict:
        return {
            "component": "embedding_generation",
            "backend": self.backend_name(),
            "cache_dir": self.cache_dir,
            "ready": self._encoder is not None,
        }
