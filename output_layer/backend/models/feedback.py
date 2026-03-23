from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class FeedbackRecord:
    feedback_id: str
    user_id: str | None = None
    feedback_type: str = "general"
    prompt: str = ""
    correction: str | None = None
    payload: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    recorded_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
