from __future__ import annotations

from dataclasses import dataclass, field

from common.models import PerceivedObject
from memory_layer.storage.graph_store import GraphStore


@dataclass
class GraphUpdater:
    graph_store: GraphStore = field(default_factory=GraphStore)

    def update(self, perceived_objects: list[PerceivedObject]) -> None:
        for perceived_object in perceived_objects:
            self.graph_store.add(perceived_object)

