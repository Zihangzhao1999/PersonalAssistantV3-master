"""Simple prediction and what-if simulation helpers for the reasoning layer.

The simulator exposes narrow business-facing predictions. Each method first
tries the LLM-backed structured simulation path and then falls back to
deterministic heuristics so the API remains available during outages or local
development.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError


@dataclass
class Simulator:
    """Provide lightweight predictive helpers over Memory-layer context."""

    retriever: MemoryRetriever = field(default_factory=MemoryRetriever)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)

    def predict_project_delay(self, project_name: str) -> dict:     # 预测项目延期概率
        """Estimate project delay probability from project-specific history."""
        events = self.retriever.search_structured(keywords=[project_name], limit=30)
        if self.llm_adapter.is_enabled() and events:
            try:
                payload = self.llm_adapter.simulate(
                    "project_delay",
                    f"Predict delay probability for project {project_name}. Return project, delay_probability, confidence, factors, estimated_delay_days.",
                    events,
                )
                if "delay_probability" in payload:
                    return payload
            except QwenClientError:
                pass
        risk_hits = sum(1 for event in events if any(word in event.get("content_preview", "").lower() for word in ("delay", "behind", "risk", "blocked")))
        probability = min(0.9, 0.35 + (risk_hits * 0.12))
        return {
            "project": project_name,
            "delay_probability": round(probability, 2),
            "confidence": round(min(0.9, 0.4 + len(events) * 0.02), 2),
            "factors": ["Recent delay language frequency", "Negative project signals"],
            "estimated_delay_days": int(probability * 10) if probability >= 0.55 else None,
        }

    def predict_customer_churn(self, customer_name: str) -> dict:     # 预测客户流失概率
        """Estimate churn probability from customer-related signals in Memory."""
        events = self.retriever.search_structured(keywords=[customer_name], limit=30)
        if self.llm_adapter.is_enabled() and events:
            try:
                payload = self.llm_adapter.simulate(
                    "customer_churn",
                    f"Predict churn probability for customer {customer_name}. Return customer, churn_probability, confidence, factors.",
                    events,
                )
                if "churn_probability" in payload:
                    return payload
            except QwenClientError:
                pass
        churn_hits = sum(1 for event in events if any(word in event.get("content_preview", "").lower() for word in ("cancel", "unhappy", "complaint", "not renew")))
        probability = min(0.92, 0.3 + (churn_hits * 0.15))
        return {
            "customer": customer_name,
            "churn_probability": round(probability, 2),
            "confidence": round(min(0.9, 0.4 + len(events) * 0.02), 2),
            "factors": ["Customer dissatisfaction signals", "Negative CRM activity"],
        }

    def what_if(self, scenario: str, parameters: dict) -> dict:     # What-if 场景分析
        """Return a constrained scenario analysis for common planning questions."""
        if self.llm_adapter.is_enabled():
            try:
                payload = self.llm_adapter.simulate(
                    "what_if",
                    f"Scenario: {scenario}. Parameters: {parameters}. Return scenario, feasible, impacts, recommendations.",
                    self.retriever.get_recent_events(hours=24, limit=10),
                )
                if payload.get("scenario"):
                    return payload
            except QwenClientError:
                pass
        # The fallback path intentionally covers a few common business patterns
        # so `/simulate` stays useful even without live model responses.
        scenario_lower = scenario.lower()
        if "target" in scenario_lower:
            increase = int(parameters.get("increase_percent", 20))
            return {
                "scenario": scenario,
                "feasible": True,
                "impacts": {
                    "workload_increase": f"{increase * 0.8:.0f}%",
                    "risk_increase": f"{increase * 0.5:.0f}%",
                    "estimated_success_rate": max(30, 85 - increase),
                },
                "recommendations": ["Add staffing buffer", "Increase milestone reviews"],
            }
        if "competitor" in scenario_lower:
            strength = parameters.get("strength", "medium")
            impact = {"low": 10, "medium": 25, "high": 40}.get(strength, 20)
            return {
                "scenario": scenario,
                "feasible": True,
                "impacts": {"customer_impact": f"{impact}%", "price_pressure": f"{impact // 2}%"},
                "recommendations": ["Tighten customer follow-ups", "Review differentiation messaging"],
            }
        positions = int(parameters.get("positions", 1))
        return {
            "scenario": scenario,
            "feasible": True,
            "impacts": {"productivity_boost": f"{positions * 15}%", "short_term_load": f"{positions * 20}%"},
            "recommendations": ["Prepare onboarding", "Assign mentors"],
        }
