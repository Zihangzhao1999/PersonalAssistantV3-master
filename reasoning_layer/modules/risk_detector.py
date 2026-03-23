"""Risk detection module for event-driven and scheduled reasoning jobs.

This module turns recent Memory-layer events into structured ``RiskIndicator``
objects. The detector intentionally supports two paths:

- a local heuristic path that stays available when the LLM is disabled or
  unavailable
- an LLM-enhanced path that can add richer risk descriptions and evidence

The final output is always normalized into the shared risk model so downstream
channels can treat both paths uniformly.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from common.models import RiskIndicator
from common.utils import stable_event_id, utc_now
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.feedback.model_updater import ModelUpdater
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError


@dataclass
class RiskDetector:
    """Combine retrieval, fallback rules, and LLM enrichment for risk signals."""

    retriever: MemoryRetriever = field(default_factory=MemoryRetriever)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)

    def scan_for_risks(self, hours_back: int = 24) -> list[RiskIndicator]:
        """Return deduplicated risk indicators for recent Memory-layer events."""
        recent_events = self.retriever.get_recent_events(hours=hours_back)
        risks = self._fallback_risks(recent_events)

        if self.llm_adapter.is_enabled() and recent_events:
            try:
                # Let the LLM enrich the baseline heuristic scan, but keep the
                # output inside the shared ``RiskIndicator`` envelope.
                for item in self.llm_adapter.detect_risks(recent_events):
                    risk_type = str(item.get("risk_type", "")).strip() or "general_risk"
                    level = str(item.get("level", "medium")).lower()
                    score = float(item.get("score", 0.6))
                    description = str(item.get("description", "")).strip() or "LLM risk signal detected."
                    related_entities = [str(value) for value in item.get("related_entities", []) if value]
                    evidence = [str(value) for value in item.get("evidence", []) if value]
                    risks.append(
                        RiskIndicator(
                            risk_id=stable_event_id("risk", f"{risk_type}:{description}:{','.join(evidence)}"),
                            risk_type=risk_type,
                            level=level if level in {"high", "medium", "low"} else "medium",
                            score=max(0.0, min(1.0, score)),
                            description=description,
                            related_entities=related_entities[:5],
                            evidence=evidence[:5],
                            detected_at=utc_now(),
                        )
                    )
            except QwenClientError:
                pass

        unique = {}
        for risk in risks:
            unique[(risk.risk_type, tuple(risk.related_entities), tuple(risk.evidence))] = risk
        return self._apply_adjustments(list(unique.values()))

    def _fallback_risks(self, recent_events: list[dict]) -> list[RiskIndicator]:
        """Generate explainable rule-based risks from recent structured events."""
        risks = []
        for event in recent_events:
            content = event.get("content_preview", "").lower()
            sentiment = event.get("sentiment", {})
            entities = [entity["text"] for entity in event.get("entities", []) if entity.get("type") in {"PROJECT_CODE", "ORGANIZATION", "PERSON"}]

            if any(keyword in content for keyword in ("delay", "behind", "blocked")) and sentiment.get("urgency", 0) >= 0.2:
                risks.append(
                    RiskIndicator(
                        risk_id=stable_event_id("risk", f"project:{event['perception_id']}"),
                        risk_type="project_delay",  # Potential project delay
                        level="high" if sentiment.get("polarity", 0.5) < 0.3 else "medium",
                        score=round(0.6 + sentiment.get("urgency", 0) * 0.3, 3),
                        description="Potential project delay detected from recent communications.",
                        related_entities=entities[:3],
                        evidence=[event["perception_id"]],
                        detected_at=utc_now(),
                    )
                )

            if any(keyword in content for keyword in ("cancel", "unhappy", "complaint", "churn")):
                risks.append(
                    RiskIndicator(
                        risk_id=stable_event_id("risk", f"customer:{event['perception_id']}"),
                        risk_type="customer_churn", # Potential customer 流失风险
                        level="medium",
                        score=round(0.55 + sentiment.get("frustration", 0) * 0.35, 3),
                        description="Customer churn signal detected from recent CRM or communication records.",
                        related_entities=entities[:3],
                        evidence=[event["perception_id"]],
                        detected_at=utc_now(),
                    )
                )

            if any(keyword in content for keyword in ("contract", "gdpr", "compliance")):
                risks.append(
                    RiskIndicator(
                        risk_id=stable_event_id("risk", f"compliance:{event['perception_id']}"),
                        risk_type="compliance",
                        level="medium",
                        score=0.62,
                        description="Compliance-sensitive content needs review.",
                        related_entities=entities[:3],
                        evidence=[event["perception_id"]],
                        detected_at=utc_now(),
                    )
                )
        return risks

    def _apply_adjustments(self, risks: list[RiskIndicator]) -> list[RiskIndicator]:
        """Apply persisted feedback-driven score thresholds to normalized risks."""
        adjustments = ModelUpdater().load_adjustments()
        thresholds = adjustments.get("risk_level_thresholds", {"high_min": 0.75, "medium_min": 0.45})
        high_min = float(thresholds.get("high_min", 0.75))
        medium_min = float(thresholds.get("medium_min", 0.45))
        for risk in risks:
            risk.score = max(0.0, min(1.0, float(risk.score)))
            if risk.score >= high_min:
                risk.level = "high"
            elif risk.score >= medium_min:
                risk.level = "medium"
            else:
                risk.level = "low"
        return risks
