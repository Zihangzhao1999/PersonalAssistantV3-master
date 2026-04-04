"""NetworkX-backed current graph projection derived from versioned document snapshots."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

import networkx as nx
from networkx.readwrite import json_graph

from common.config import load_memory_layer_settings
from common.constants import DATA_DIR
from common.models import GraphNode, GraphQuery, GraphResponse, PerceivedObject
from common.utils import parse_datetime, read_json_file, utc_now, write_json_file


class GraphStore:
    """Maintain the current entity graph plus enough projection metadata to rebuild it."""
    def __init__(self, path: Path | None = None, projection_index_path: Path | None = None):
        settings = load_memory_layer_settings()
        configured_path = Path(settings.graph_store_path)
        self.path = path or configured_path
        default_index = self.path.parent / "graph_projection_index.json" if self.path.parent else DATA_DIR / "graph_projection_index.json"
        self.projection_index_path = projection_index_path or default_index
        self.graph = self._load_graph()
        self.projection_index = read_json_file(
            self.projection_index_path,
            {"by_perception": {}, "current_by_original": {}},
        )

    def _load_graph(self) -> nx.MultiDiGraph:
        """Load the persisted graph JSON and upgrade older shapes to a MultiDiGraph."""
        payload = read_json_file(self.path, None)
        if not payload:
            return nx.MultiDiGraph()
        try:
            graph = json_graph.node_link_graph(payload, directed=True, multigraph=True)
            if not isinstance(graph, nx.MultiDiGraph):
                upgraded = nx.MultiDiGraph()
                upgraded.add_nodes_from(graph.nodes(data=True))
                if hasattr(graph, "edges"):
                    upgraded.add_edges_from(graph.edges(data=True))
                graph = upgraded
            return graph
        except Exception:
            return nx.MultiDiGraph()

    def _persist(self) -> None:
        """Persist both the graph and the projection index as JSON files."""
        write_json_file(self.path, json_graph.node_link_data(self.graph))
        write_json_file(self.projection_index_path, self.projection_index)

    def _entity_id(self, entity_type: str, text: str) -> str:
        return f"{entity_type}:{text.lower()}"

    def _build_projection(self, perceived_object: PerceivedObject) -> dict[str, Any]:
        """Convert a perceived object into the minimal contribution needed for the graph view."""
        entity_map: dict[str, str] = {}
        node_counts: dict[str, int] = {}
        for entity in perceived_object.entities:
            entity_id = self._entity_id(entity.type, entity.text)
            entity_map[entity.text] = entity_id
            node_counts[entity_id] = node_counts.get(entity_id, 0) + 1

        edges = []
        for index, relationship in enumerate(perceived_object.relationships):
            from_id = entity_map.get(relationship.from_entity, self._entity_id("UNKNOWN", relationship.from_entity))
            to_id = entity_map.get(relationship.to_entity, self._entity_id("UNKNOWN", relationship.to_entity))
            edges.append(
                {
                    "key": f"{perceived_object.perception_id}:{index}",
                    "from": from_id,
                    "to": to_id,
                    "type": relationship.relationship_type,
                    "confidence": relationship.confidence,
                    "evidence": relationship.evidence,
                    "perception_id": perceived_object.perception_id,
                }
            )

        return {
            "perception_id": perceived_object.perception_id,
            "original_event_id": perceived_object.original_event_id,
            "version_number": 1,
            "is_current": True,
            "expires_at": None,
            "is_expired": False,
            "entities": [entity.to_dict() for entity in perceived_object.entities],
            "node_counts": node_counts,
            "edges": edges,
        }

    def _normalize_record(self, record: dict[str, Any]) -> dict[str, Any]:
        if "node_counts" in record and "edges" in record:
            normalized = dict(record)
            normalized["edges"] = [
                edge if "key" in edge else {**edge, "key": f"{record['perception_id']}:{index}"}
                for index, edge in enumerate(record.get("edges", []))
            ]
            return normalized

        entities = record.get("entities", [])
        relationships = record.get("relationships", [])
        entity_map: dict[str, str] = {}
        node_counts: dict[str, int] = {}
        for entity in entities:
            entity_id = self._entity_id(entity["type"], entity["text"])
            entity_map[entity["text"]] = entity_id
            node_counts[entity_id] = node_counts.get(entity_id, 0) + 1

        edges = []
        for index, relationship in enumerate(relationships):
            from_id = entity_map.get(relationship["from_entity"], self._entity_id("UNKNOWN", relationship["from_entity"]))
            to_id = entity_map.get(relationship["to_entity"], self._entity_id("UNKNOWN", relationship["to_entity"]))
            edges.append(
                {
                    "key": f"{record['perception_id']}:{index}",
                    "from": from_id,
                    "to": to_id,
                    "type": relationship["relationship_type"],
                    "confidence": relationship["confidence"],
                    "evidence": relationship.get("evidence", ""),
                    "perception_id": record["perception_id"],
                }
            )
        normalized = dict(record)
        normalized["node_counts"] = node_counts
        normalized["edges"] = edges
        return normalized

    def _remove_contribution(self, perception_id: str) -> None:
        """Remove the current graph impact of a single stored perception snapshot."""
        contribution = self.projection_index["by_perception"].get(perception_id)
        if not contribution:
            return
        for entity in contribution.get("entities", []):
            entity_id = self._entity_id(entity["type"], entity["text"])
            if not self.graph.has_node(entity_id):
                continue
            occurrence_count = max(
                0,
                int(self.graph.nodes[entity_id].get("occurrence_count", 0))
                - int(contribution.get("node_counts", {}).get(entity_id, 1)),
            )
            if occurrence_count <= 0:
                self.graph.remove_node(entity_id)
            else:
                self.graph.nodes[entity_id]["occurrence_count"] = occurrence_count
        for edge in contribution.get("edges", []):
            key = edge.get("key")
            if self.graph.has_edge(edge["from"], edge["to"], key=key):
                self.graph.remove_edge(edge["from"], edge["to"], key=key)
        original_event_id = contribution.get("original_event_id")
        if original_event_id and self.projection_index["current_by_original"].get(original_event_id) == perception_id:
            self.projection_index["current_by_original"].pop(original_event_id, None)
        self.projection_index["by_perception"].pop(perception_id, None)

    def remove_projections(self, perception_ids: list[str]) -> int:
        """Remove a batch of graph contributions keyed by perception id."""
        count = 0
        for perception_id in {item for item in perception_ids if item}:
            if perception_id not in self.projection_index["by_perception"]:
                continue
            self._remove_contribution(perception_id)
            count += 1
        if count:
            self._persist()
        return count

    def _add_contribution(self, record: dict[str, Any]) -> None:
        """Apply one normalized projection record to the current graph view."""
        for entity in record.get("entities", []):
            entity_id = self._entity_id(entity["type"], entity["text"])
            if not self.graph.has_node(entity_id):
                self.graph.add_node(
                    entity_id,
                    entity_id=entity_id,
                    entity_text=entity["text"],
                    entity_type=entity["type"],
                    occurrence_count=0,
                )
            self.graph.nodes[entity_id]["occurrence_count"] = int(self.graph.nodes[entity_id].get("occurrence_count", 0)) + int(
                record.get("node_counts", {}).get(entity_id, 1)
            )

        stored_edges: list[dict[str, Any]] = []
        for edge in record.get("edges", []):
            edge_key = edge["key"]
            self.graph.add_edge(
                edge["from"],
                edge["to"],
                key=edge_key,
                type=edge["type"],
                confidence=edge["confidence"],
                evidence=edge.get("evidence", ""),
                perception_id=edge["perception_id"],
            )
            stored_edges.append(edge)

        stored_record = dict(record)
        stored_record["edges"] = stored_edges
        self.projection_index["by_perception"][record["perception_id"]] = stored_record
        self.projection_index["current_by_original"][record["original_event_id"]] = record["perception_id"]

    def _expire_stale_projections(self, as_of: Any = None) -> None:
        """Lazily evict expired contributions before current-graph queries run."""
        reference = parse_datetime(as_of) if as_of else utc_now()
        expired_ids = []
        for perception_id, contribution in list(self.projection_index["by_perception"].items()):
            expires_at = contribution.get("expires_at")
            if expires_at and parse_datetime(expires_at) <= reference and not contribution.get("is_expired"):
                contribution["is_expired"] = True
            if contribution.get("is_expired"):
                expired_ids.append(perception_id)
        for perception_id in expired_ids:
            self._remove_contribution(perception_id)

    def apply_projection(self, record: dict[str, Any]) -> None:
        """Replace the current lineage projection with the latest active snapshot."""
        record = self._normalize_record(record)
        self._expire_stale_projections()
        original_event_id = record.get("original_event_id")
        if not original_event_id:
            return
        existing = self.projection_index["current_by_original"].get(original_event_id)
        if existing:
            self._remove_contribution(existing)
        if record.get("is_expired") or not record.get("is_current", True):
            self._persist()
            return
        self._add_contribution(record)
        self._persist()

    def add(self, perceived_object: PerceivedObject) -> None:
        self.apply_projection(self._build_projection(perceived_object))

    def query_by_entity(self, query: GraphQuery) -> GraphResponse:  #实体关系查询
        """Return a bounded neighborhood around one entity in the current graph projection."""
        if not query.include_expired:
            self._expire_stale_projections(query.as_of)
            self._persist()
        center_id = None
        for node_id, node in self.graph.nodes(data=True):
            if str(node.get("entity_text", "")).lower() == query.entity_text.lower():
                center_id = node_id
                break
        if not center_id:
            return GraphResponse(center_entity=None, related_entities=[], query_time_ms=0)

        center = self.graph.nodes[center_id]
        queue = deque([(center_id, 0)])
        visited = {center_id}
        related: list[GraphNode] = []

        while queue:
            current_id, depth = queue.popleft()
            if depth >= query.max_depth:
                continue
            for _, next_id, edge_key, edge_data in self.graph.out_edges(current_id, keys=True, data=True):
                if float(edge_data.get("confidence", 0.0)) < query.min_confidence:
                    continue
                if query.relationship_types and edge_data.get("type") not in query.relationship_types:
                    continue
                if next_id in visited:
                    continue
                visited.add(next_id)
                queue.append((next_id, depth + 1))
                node = self.graph.nodes[next_id]
                related.append(
                    GraphNode(
                        entity_id=str(node.get("entity_id", next_id)),
                        entity_text=str(node.get("entity_text", next_id)),
                        entity_type=str(node.get("entity_type", "UNKNOWN")),
                        relationships=[
                            {
                                "from": current_id,
                                "to": next_id,
                                "key": edge_key,
                                **edge_data,
                            }
                        ],
                    )
                )

        center_node = GraphNode(
            entity_id=str(center.get("entity_id", center_id)),
            entity_text=str(center.get("entity_text", center_id)),
            entity_type=str(center.get("entity_type", "UNKNOWN")),
            relationships=[],
        )
        return GraphResponse(center_entity=center_node, related_entities=related, query_time_ms=0)
