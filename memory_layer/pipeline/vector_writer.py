from __future__ import annotations

from dataclasses import dataclass, field

from common.models import PerceivedObject
from memory_layer.storage.vector_store import VectorStore


@dataclass
class VectorWriter:
    vector_store: VectorStore = field(default_factory=VectorStore)

    def write(self, perceived_objects: list[PerceivedObject]) -> None:
        self.vector_store.add_batch(perceived_objects)

