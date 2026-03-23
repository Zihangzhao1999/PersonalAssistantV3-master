import pytest
from datetime import datetime, timedelta
from reasoning_layer.modules.risk_detector import RiskDetector

@pytest.fixture
def detector():
    return RiskDetector()

def test_project_delay_detection(detector, mocker):
    # Mock 事件
    mock_event = {
        "perception_id": "test_001",
        "content_preview": "The project is behind schedule and might be delayed",
        "sentiment": {
            "polarity": 0.2,
            "urgency": 0.7
        },
        "entities": [
            {"text": "PROJ-123", "type": "PROJECT_CODE"}
        ]
    }
    
    # Mock retriever
    mocker.patch.object(
        detector.retriever,
        'get_recent_events',
        return_value=[mock_event]
    )
    
    risks = detector.scan_for_risks(hours_back=24)
    
    assert len(risks) > 0
    assert risks[0].risk_type == "project_delay"
    assert risks[0].level in ["high", "medium", "low"]