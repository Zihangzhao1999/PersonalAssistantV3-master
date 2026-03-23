import spacy
import re
import json
from pathlib import Path
from typing import List, Dict
from ..models.perceived_object import Entity

class EntityExtractor:
    """实体提取器 - spaCy + 规则 + 词典"""
    
    def __init__(self, custom_dict_path: str = "data/custom_entities.txt"):
        # 加载 spaCy 模型
        self.nlp_en = spacy.load("en_core_web_sm")
        self.nlp_zh = spacy.load("zh_core_web_sm")
        
        # 正则规则
        self.patterns = {
            "PROJECT_CODE": [
                r'[A-Z]{2,5}-\d{3,5}',  # PROJ-123
                r'OKR-\d{4}-Q[1-4]',     # OKR-2024-Q2
                r'[A-Z]+_\d+',            # TASK_123
            ],
            "MONEY": [
                r'\$\d+(?:,\d{3})*(?:\.\d{2})?',  # $1,234.56
                r'¥\d+(?:,\d{3})*(?:\.\d{2})?',   # ¥1,234.56
                r'\d+\.?\d*\s*(?:万元|元|美元|USD|CNY)',
            ],
            "EMAIL": [
                r'[\w\.-]+@[\w\.-]+\.\w+',
            ],
            "PHONE": [
                r'\+?\d{1,3}[-.\s]?\d{3,5}[-.\s]?\d{4,5}',
                r'1[3-9]\d{9}',  # 中国大陆手机
            ],
            "DATE": [
                r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',
                r'\d{1,2}[-/]\d{1,2}[-/]\d{4}',
                r'下周[一二三四五六日天]',
                r'下个月',
                r'明年',
            ]
        }
        
        # 编译正则
        self.compiled_patterns = {}
        for entity_type, patterns in self.patterns.items():
            self.compiled_patterns[entity_type] = [
                re.compile(p, re.IGNORECASE) for p in patterns
            ]
        
        # 加载自定义词典
        self.custom_entities = self._load_custom_dict(custom_dict_path)
        
    def _load_custom_dict(self, path: str) -> Dict[str, str]:
        """加载自定义词典，格式：实体文本\t类型"""
        entities = {}
        path = Path(path)
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and '\t' in line:
                        text, entity_type = line.split('\t', 1)
                        entities[text] = entity_type
        return entities
    
    def extract(self, text: str, language: str = "en") -> List[Entity]:
        """从文本中提取实体"""
        entities = []
        
        if not text or not text.strip():
            return entities
            
        # 1. 用 spaCy 提取
        nlp = self.nlp_en if language == "en" else self.nlp_zh
        doc = nlp(text[:10000])  # 限制长度
        
        # spaCy 实体映射
        spacy_to_unified = {
            "PERSON": "PERSON",
            "ORG": "ORGANIZATION",
            "GPE": "LOCATION",
            "DATE": "DATE",
            "MONEY": "MONEY",
        }
        
        for ent in doc.ents:
            if ent.label_ in spacy_to_unified:
                entities.append(Entity(
                    text=ent.text,
                    type=spacy_to_unified[ent.label_],
                    start=ent.start_char,
                    end=ent.end_char,
                    confidence=0.85,  # spaCy 默认置信度
                    source="spacy"
                ))
        
        # 2. 用正则提取
        for entity_type, patterns in self.compiled_patterns.items():
            for pattern in patterns:
                for match in pattern.finditer(text):
                    # 去重检查
                    is_duplicate = False
                    for e in entities:
                        if e.text == match.group() and e.type == entity_type:
                            is_duplicate = True
                            break
                    
                    if not is_duplicate:
                        entities.append(Entity(
                            text=match.group(),
                            type=entity_type,
                            start=match.start(),
                            end=match.end(),
                            confidence=1.0,  # 正则匹配确定性高
                            source="regex"
                        ))
        
        # 3. 词典匹配
        for entity_text, entity_type in self.custom_entities.items():
            if entity_text in text:
                start = text.find(entity_text)
                entities.append(Entity(
                    text=entity_text,
                    type=entity_type,
                    start=start,
                    end=start + len(entity_text),
                    confidence=0.95,
                    source="dictionary"
                ))
        
        # 按出现位置排序
        entities.sort(key=lambda x: x.start if x.start is not None else 0)
        
        return entities