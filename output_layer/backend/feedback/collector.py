from __future__ import annotations

from dataclasses import dataclass, field

from common.bus import get_bus
from common.constants import CHANNEL_MEMORY_FEEDBACK
from output_layer.backend.feedback.storage import FeedbackStorage
from output_layer.backend.reasoning_client import ReasoningClient


@dataclass
class FeedbackCollector:
    storage: FeedbackStorage = field(default_factory=FeedbackStorage)
    reasoning_client: ReasoningClient | None = field(default_factory=ReasoningClient)

    def collect(self, payload: dict) -> dict:
        saved = self.storage.save(payload)
        get_bus().publish(CHANNEL_MEMORY_FEEDBACK, {"feedback": saved})
        reasoning_payload = {
            "feedback_type": payload.get("feedback_type", "general"),
            "prompt": payload.get("prompt", payload.get("question", "")),
            "inputs": payload.get("inputs", payload),
            "result": payload.get("result"),
            "correction": payload.get("correction"),
            "user_id": payload.get("user_id"),
            "metadata": payload.get("metadata", {}),
            "source": "output_feedback_api",
        }
        if self.reasoning_client is not None:
            self.reasoning_client.send_feedback(reasoning_payload)
        return saved
