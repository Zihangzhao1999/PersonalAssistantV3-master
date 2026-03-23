from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from common.config import load_output_layer_settings
from output_layer.backend.persistence import OutputPersistence


@dataclass
class FeedbackStorage:
    path: Path | None = None

    def __post_init__(self):
        settings = load_output_layer_settings()
        self.path = Path(self.path or settings.feedback_store_path)
        self.persistence = OutputPersistence()

    def save(self, payload: dict) -> dict:
        return self.persistence.save_feedback(payload)

    def all(self) -> list[dict]:
        return self.persistence.list_feedback()
