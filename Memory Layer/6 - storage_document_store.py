import sqlite3
import json
from typing import List, Optional, Dict, Any
from datetime import datetime
from pathlib import Path
from ..models.perceived_object import PerceivedObject
from ..models.query_models import StructuredQuery, StructuredResponse

class DocumentStore:
    """文档存储 - 基于 SQLite"""
    
    def __init__(self, db_path: str = "data/memory.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        
    def _init_db(self):
        """初始化数据库表"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.cursor()
            
            # 感知对象表
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS perceived_objects (
                    perception_id TEXT PRIMARY KEY,
                    original_event_id TEXT NOT NULL,
                    language TEXT,
                    confidence REAL,
                    timestamp TEXT,
                    content_preview TEXT,
                    sentiment_json TEXT,
                    entities_json TEXT,
                    metadata_json TEXT
                )
            ''')
            
            # 实体表（用于快速查询）
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    perception_id TEXT,
                    entity_text TEXT,
                    entity_type TEXT,
                    confidence REAL,
                    FOREIGN KEY (perception_id) REFERENCES perceived_objects(perception_id)
                )
            ''')
            
            # 创建索引
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_perception_timestamp ON perceived_objects(timestamp)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_entities_text ON entities(entity_text)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_entities_type ON entities(entity_type)')
            
            conn.commit()
    
    def add(self, perceived_obj: PerceivedObject):
        """添加一个感知对象到文档库"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.cursor()
            
            # 插入主表
            cursor.execute('''
                INSERT OR REPLACE INTO perceived_objects 
                (perception_id, original_event_id, language, confidence, timestamp, 
                 content_preview, sentiment_json, entities_json, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                perceived_obj.perception_id,
                perceived_obj.original_event_id,
                perceived_obj.language,
                perceived_obj.confidence,
                perceived_obj.timestamp.isoformat(),
                perceived_obj.content_preview,
                json.dumps(perceived_obj.sentiment.dict() if perceived_obj.sentiment else {}, ensure_ascii=False),
                json.dumps([e.dict() for e in perceived_obj.entities], ensure_ascii=False),
                json.dumps({}, ensure_ascii=False)
            ))
            
            # 插入实体表
            for entity in perceived_obj.entities:
                cursor.execute('''
                    INSERT INTO entities (perception_id, entity_text, entity_type, confidence)
                    VALUES (?, ?, ?, ?)
                ''', (
                    perceived_obj.perception_id,
                    entity.text,
                    entity.type,
                    entity.confidence
                ))
            
            conn.commit()
    
    def add_batch(self, perceived_objs: List[PerceivedObject]):
        """批量添加"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.cursor()
            
            for obj in perceived_objs:
                # 插入主表
                cursor.execute('''
                    INSERT OR REPLACE INTO perceived_objects 
                    (perception_id, original_event_id, language, confidence, timestamp, 
                     content_preview, sentiment_json, entities_json, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    obj.perception_id,
                    obj.original_event_id,
                    obj.language,
                    obj.confidence,
                    obj.timestamp.isoformat(),
                    obj.content_preview,
                    json.dumps(obj.sentiment.dict() if obj.sentiment else {}),
                    json.dumps([e.dict() for e in obj.entities]),
                    json.dumps({})
                ))
                
                # 插入实体表
                for entity in obj.entities:
                    cursor.execute('''
                        INSERT INTO entities (perception_id, entity_text, entity_type, confidence)
                        VALUES (?, ?, ?, ?)
                    ''', (
                        obj.perception_id,
                        entity.text,
                        entity.type,
                        entity.confidence
                    ))
            
            conn.commit()
    
    def structured_query(self, query: StructuredQuery) -> StructuredResponse:
        """结构化查询"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.cursor()
            
            # 构建 WHERE 子句
            where_clauses = []
            params = []
            
            if query.entity_type:
                # 通过实体表关联查询
                where_clauses.append("e.entity_type = ?")
                params.append(query.entity_type)
                
            if query.date_from:
                where_clauses.append("p.timestamp >= ?")
                params.append(query.date_from.isoformat())
                
            if query.date_to:
                where_clauses.append("p.timestamp <= ?")
                params.append(query.date_to.isoformat())
            
            # 如果没有条件，查询所有
            where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"
            
            # 查询总数
            cursor.execute(f'''
                SELECT COUNT(DISTINCT p.perception_id)
                FROM perceived_objects p
                LEFT JOIN entities e ON p.perception_id = e.perception_id
                WHERE {where_sql}
            ''', params)
            total = cursor.fetchone()[0]
            
            # 查询数据
            cursor.execute(f'''
                SELECT DISTINCT p.perception_id, p.original_event_id, p.language,
                       p.confidence, p.timestamp, p.content_preview,
                       p.sentiment_json, p.entities_json
                FROM perceived_objects p
                LEFT JOIN entities e ON p.perception_id = e.perception_id
                WHERE {where_sql}
                ORDER BY p.timestamp DESC
                LIMIT ? OFFSET ?
            ''', params + [query.limit, query.offset])
            
            results = []
            for row in cursor.fetchall():
                results.append({
                    "perception_id": row[0],
                    "original_event_id": row[1],
                    "language": row[2],
                    "confidence": row[3],
                    "timestamp": row[4],
                    "content_preview": row[5],
                    "sentiment": json.loads(row[6]) if row[6] else {},
                    "entities": json.loads(row[7]) if row[7] else []
                })
            
            return StructuredResponse(
                total=total,
                results=results,
                query_time_ms=0  # 后续计算
            )
    
    def get_by_perception_id(self, perception_id: str) -> Optional[Dict]:
        """根据 perception_id 获取完整数据"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT perception_id, original_event_id, language, confidence,
                       timestamp, content_preview, sentiment_json, entities_json
                FROM perceived_objects
                WHERE perception_id = ?
            ''', (perception_id,))
            
            row = cursor.fetchone()
            if not row:
                return None
                
            return {
                "perception_id": row[0],
                "original_event_id": row[1],
                "language": row[2],
                "confidence": row[3],
                "timestamp": row[4],
                "content_preview": row[5],
                "sentiment": json.loads(row[6]) if row[6] else {},
                "entities": json.loads(row[7]) if row[7] else []
            }