"""Formatting helpers that normalize output payloads for web cards and live updates."""

from __future__ import annotations


class WebFormatter:
    """Convert output-layer payloads into a stable card-oriented web shape."""
    def _headline(self, output_type: str, payload: dict) -> str:
        """Generate a concise headline for the given output payload."""
        if output_type == "risks":
            return f"{payload.get('total_risks', 0)} active risks require attention"
        if output_type == "tasks":
            return f"{len(payload.get('tasks', []))} tasks are currently tracked"
        if output_type == "briefings":
            briefing = payload.get("briefing", payload)
            return briefing.get("title", "Strategic briefing")
        if output_type == "drafts":
            return f"{len(payload.get('drafts', []))} email drafts ready for review"
        if output_type == "mail_replies":
            return f"{len(payload.get('drafts', []))} Gmail reply drafts ready for review"
        return output_type.replace("_", " ").title()

    def _items(self, output_type: str, payload: dict) -> list[dict]:
        """Extract a small preview list used by dashboards and websocket updates."""
        if output_type == "risks":
            return [
                {
                    "title": risk.get("description", "Risk"),
                    "type": risk.get("risk_type"),
                    "level": risk.get("level"),
                    "score": risk.get("score"),
                }
                for risk in payload.get("risks", [])[:5]
            ]
        if output_type == "tasks":
            return [
                {
                    "title": task.get("title", "Task"),
                    "priority": task.get("priority"),
                    "assignee": task.get("assignee"),
                    "due_date": task.get("due_date"),
                }
                for task in payload.get("tasks", [])[:5]
            ]
        if output_type == "briefings":
            briefing = payload.get("briefing", payload)
            return [
                {
                    "title": section.get("title", "Section"),
                    "content": section.get("content", ""),
                    "importance": section.get("importance"),
                }
                for section in briefing.get("sections", [])[:5]
            ]
        if output_type == "drafts":
            return [
                {
                    "title": draft.get("subject", "Draft"),
                    "recipient": ", ".join(draft.get("to", [])[:2]) or "unassigned",
                    "status": draft.get("status"),
                }
                for draft in payload.get("drafts", [])[:5]
            ]
        if output_type == "mail_replies":
            return [
                {
                    "title": draft.get("subject", "Mail reply"),
                    "recipient": draft.get("sender_name") or draft.get("sender_email") or "unknown sender",
                    "status": draft.get("status"),
                }
                for draft in payload.get("drafts", [])[:5]
            ]
        return []

    def format(self, output_type: str, payload: dict) -> dict:
        """Return a consistent web payload regardless of the original output type."""
        summary = ""
        if output_type == "risks":
            summary = f"{payload.get('total_risks', 0)} active risks"
        elif output_type == "tasks":
            summary = f"{len(payload.get('tasks', []))} tracked tasks"
        elif output_type == "briefings":
            briefing = payload.get("briefing", payload)
            summary = briefing.get("summary", "")[:240]
        elif output_type == "drafts":
            summary = f"{len(payload.get('drafts', []))} email drafts ready"
        elif output_type == "mail_replies":
            summary = f"{len(payload.get('drafts', []))} Gmail reply drafts ready"
        return {
            "output_type": output_type,
            "title": output_type.replace("_", " ").title(),
            "headline": self._headline(output_type, payload),
            "summary": summary,
            "items": self._items(output_type, payload),
            "payload": payload,
        }
