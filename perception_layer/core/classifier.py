from __future__ import annotations

from common.models import OrganizationalEvent


class ContentClassifier:
    def classify(self, event: OrganizationalEvent) -> list[str]:
        tags = [event.source_category]
        text = event.text_for_analysis().lower()

        if event.source_category == "email":
            tags.append("communication")
        if event.source_category == "project" or any(keyword in text for keyword in ("project", "task", "milestone")):
            tags.append("project_management")
        if event.source_category == "document" or any(keyword in text for keyword in ("document", "report", "file")):
            tags.append("knowledge_asset")
        if event.source_category == "network" or any(keyword in text for keyword in ("news", "trend", "research")):
            tags.append("market_signal")
        if event.source_category == "crm" or any(keyword in text for keyword in ("customer", "deal", "client", "contact")):
            tags.append("customer_signal")
        if any(keyword in text for keyword in ("risk", "delay", "urgent", "escalate", "投诉")):
            tags.append("risk_signal")
        return sorted(set(tags))

