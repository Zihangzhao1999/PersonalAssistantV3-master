import networkx as nx
import json
from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid
from pathlib import Path
from ..models.perceived_object import PerceivedObject, Entity, Relationship
from ..models.stored_models import StoredEntity, StoredRelationship

class GraphStore:
    """图存储 - 基于 NetworkX"""
    
    def __init__(self, graph_path: str = "data/graph.json"):
        self.graph_path = Path(graph_path)
        self.graph = nx.MultiDiGraph()  # 有向多重图，支持多关系
        
        # 加载已有数据
        if self.graph_path.exists():
            self._load()
        
    def _load(self):
        """从文件加载图"""
        with open(self.graph_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # NetworkX 的 JSON 序列化比较复杂，这里简化
            # 实际可用用 node_link_data
            self.graph = nx.node_link_graph(data)
            
    def _save(self):
        """保存图到文件"""
        # 确保目录存在
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        
        data = nx.node_link_data(self.graph)
        with open(self.graph_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _get_or_create_entity(self, entity: Entity, perception_id: str, timestamp: datetime) -> str:
        """获取或创建实体节点"""
        # 生成实体ID（基于文本和类型的哈希）
        entity_id = f"{entity.type}:{entity.text}"
        
        if not self.graph.has_node(entity_id):
            # 创建新节点
            self.graph.add_node(
                entity_id,
                text=entity.text,
                type=entity.type,
                first_seen=timestamp.isoformat(),
                last_seen=timestamp.isoformat(),
                occurrence_count=1,
                confidence_sum=entity.confidence,
                source_events=[perception_id]
            )
        else:
            # 更新已有节点
            node = self.graph.nodes[entity_id]
            node['last_seen'] = timestamp.isoformat()
            node['occurrence_count'] += 1
            node['confidence_sum'] += entity.confidence
            if perception_id not in node['source_events']:
                node['source_events'].append(perception_id)
        
        return entity_id
    
    def add(self, perceived_obj: PerceivedObject):
        """添加一个感知对象到图库"""
        timestamp = perceived_obj.timestamp
        perception_id = perceived_obj.perception_id
        
        # 1. 添加所有实体
        entity_ids = {}
        for entity in perceived_obj.entities:
            entity_id = self._get_or_create_entity(entity, perception_id, timestamp)
            entity_ids[entity.text] = entity_id
        
        # 2. 添加实体之间的关系
        for rel in perceived_obj.relationships:
            from_id = entity_ids.get(rel.from_entity)
            to_id = entity_ids.get(rel.to_entity)
            
            if from_id and to_id:
                # 生成关系ID
                rel_id = f"{from_id}-{rel.relationship_type}-{to_id}-{perception_id}"
                
                self.graph.add_edge(
                    from_id,
                    to_id,
                    key=rel_id,
                    type=rel.relationship_type,
                    confidence=rel.confidence,
                    evidence=rel.evidence,
                    timestamp=timestamp.isoformat(),
                    perception_id=perception_id
                )
        
        # 3. 添加事件节点（可选）
        event_id = f"event:{perception_id}"
        if not self.graph.has_node(event_id):
            self.graph.add_node(
                event_id,
                type="EVENT",
                original_event_id=perceived_obj.original_event_id,
                timestamp=timestamp.isoformat(),
                language=perceived_obj.language,
                confidence=perceived_obj.confidence,
                content_preview=perceived_obj.content_preview
            )
            
            # 连接事件和实体
            for entity_id in entity_ids.values():
                self.graph.add_edge(
                    event_id,
                    entity_id,
                    key=f"{event_id}-contains-{entity_id}",
                    type="CONTAINS",
                    timestamp=timestamp.isoformat()
                )
        
        # 保存到磁盘
        self._save()
    
    def query_by_entity(
        self, 
        entity_text: str,
        relationship_types: Optional[List[str]] = None,
        max_depth: int = 2,
        min_confidence: float = 0.5
    ) -> Dict:
        """根据实体查询相关实体"""
        # 查找实体节点
        entity_id = None
        for node, data in self.graph.nodes(data=True):
            if data.get('text') == entity_text:
                entity_id = node
                break
                
        if not entity_id:
            return {"center": None, "related": []}
        
        # BFS 遍历
        visited = set([entity_id])
        queue = [(entity_id, 0)]
        related = []
        
        while queue:
            current, depth = queue.pop(0)
            if depth >= max_depth:
                continue
                
            for neighbor in self.graph.neighbors(current):
                if neighbor not in visited:
                    visited.add(neighbor)
                    edge_data = self.graph.get_edge_data(current, neighbor)
                    
                    # 过滤关系类型
                    if relationship_types:
                        valid = False
                        for key, data in edge_data.items():
                            if data.get('type') in relationship_types:
                                valid = True
                                break
                        if not valid:
                            continue
                    
                    # 获取节点数据
                    node_data = self.graph.nodes[neighbor]
                    related.append({
                        "entity_id": neighbor,
                        "text": node_data.get('text', ''),
                        "type": node_data.get('type', ''),
                        "relationship": list(edge_data.values())[0].get('type', '') if edge_data else '',
                        "depth": depth + 1
                    })
                    
                    queue.append((neighbor, depth + 1))
        
        center_data = self.graph.nodes[entity_id]
        return {
            "center": {
                "entity_id": entity_id,
                "text": center_data.get('text', ''),
                "type": center_data.get('type', ''),
                "occurrence_count": center_data.get('occurrence_count', 1)
            },
            "related": related
        }