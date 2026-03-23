from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ReasoningInputModel:
    prompt: str
    context: list[dict] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


@dataclass
class AskRequestModel:
    question: str
    user_id: str | None = None


@dataclass
class PredictRequestModel:
    entity_type: str
    entity_name: str


@dataclass
class BriefingRequestModel:
    period: str = "day"
    focus: list[str] | None = None


@dataclass
class SimulateRequestModel:
    scenario: str
    parameters: dict = field(default_factory=dict)


@dataclass
class FeedbackRequestModel:
    feedback_type: str = "general"
    prompt: str = ""
    inputs: dict = field(default_factory=dict)
    result: dict | str | None = None
    correction: str | None = None
    source: str = "output_layer"
    user_id: str | None = None
    metadata: dict = field(default_factory=dict)
