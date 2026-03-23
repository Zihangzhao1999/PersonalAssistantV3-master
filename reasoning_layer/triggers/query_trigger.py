from __future__ import annotations

from dataclasses import dataclass, field

from reasoning_layer.service import ReasoningService


@dataclass
class QueryTrigger:
    service: ReasoningService = field(default_factory=ReasoningService)

    def ask(self, question: str, user_id: str | None = None) -> dict:
        return self.service.qa_engine.answer(question, user_id).to_dict()

    def briefing(self, period: str = "day", focus=None) -> dict:
        return self.service.summarizer.generate_briefing(period, focus).to_dict()

    def simulate(self, scenario: str, parameters: dict) -> dict:
        return self.service.simulator.what_if(scenario, parameters)

