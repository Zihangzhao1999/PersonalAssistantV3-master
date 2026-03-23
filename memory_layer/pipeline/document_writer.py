from __future__ import annotations

from dataclasses import dataclass, field

from common.models import PerceivedObject
from memory_layer.storage.document_store import DocumentStore


@dataclass
class DocumentWriter:
    document_store: DocumentStore = field(default_factory=DocumentStore)

    def write(self, perceived_objects: list[PerceivedObject]) -> None:
        self.document_store.add_batch(perceived_objects)

