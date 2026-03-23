from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from common.config import load_reasoning_layer_settings
from common.utils import ensure_directory, read_json_file, stable_event_id, utc_now, write_json_file


@dataclass
class FeedbackStore:
    path: Path | None = None

    def __post_init__(self):
        if self.path is None:
            settings = load_reasoning_layer_settings()
            self.path = Path(settings.feedback_dir) / "reasoning_feedback.json"
        ensure_directory(self.path.parent)

    def save(self, payload: dict) -> dict:
        data = read_json_file(self.path, {"feedback": []})
        entry = {
            "feedback_id": payload.get("feedback_id") or stable_event_id("fb", f"{utc_now().isoformat()}:{payload.get('prompt', '')}:{payload.get('feedback_type', '')}"),
            "feedback_type": payload.get("feedback_type", "general"),
            "prompt": payload.get("prompt", ""),
            "inputs": payload.get("inputs", {}),
            "result": payload.get("result"),
            "correction": payload.get("correction"),
            "source": payload.get("source", "output_layer"),
            "user_id": payload.get("user_id"),
            "metadata": payload.get("metadata", {}),
            "recorded_at": utc_now().isoformat(),
        }
        data["feedback"].append(entry)
        write_json_file(self.path, data)
        return entry

    def all(self) -> list[dict]:
        return read_json_file(self.path, {"feedback": []}).get("feedback", [])

    def latest(self, limit: int = 50) -> list[dict]:
        return list(reversed(self.all()))[:limit]
