import pytest
from perception_layer.core.entity_extractor import EntityExtractor

def test_extract_english_person():
    extractor = EntityExtractor()
    text = "John Smith said the project is on track."
    entities = extractor.extract(text, language="en")
    
    persons = [e for e in entities if e.type == "PERSON"]
    assert len(persons) > 0
    assert persons[0].text == "John Smith"

def test_extract_chinese_person():
    extractor = EntityExtractor()
    text = "张三说项目进展顺利。"
    entities = extractor.extract(text, language="zh")
    
    persons = [e for e in entities if e.type == "PERSON"]
    assert len(persons) > 0

def test_extract_project_code():
    extractor = EntityExtractor()
    text = "Please update PROJ-123 by EOD."
    entities = extractor.extract(text, language="en")
    
    projects = [e for e in entities if e.type == "PROJECT_CODE"]
    assert len(projects) > 0
    assert projects[0].text == "PROJ-123"