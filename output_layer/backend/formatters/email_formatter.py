"""Email-friendly renderers for risks, tasks, and strategic briefings.

These formatters deliberately normalize heterogeneous reasoning payloads into a
single email draft shape so automatic distribution and manual review can share
the same downstream sender code.
"""

from __future__ import annotations


class EmailFormatter:
    """Convert output payloads into SMTP-ready draft dictionaries."""

    def _normalize_recipient(self, recipient: str) -> list[str]:
        """Return the recipient list format expected by the sender layer."""
        return [recipient] if recipient else []

    def format_notification(self, output_type: str, payload: dict, recipient: str) -> dict:
        """Build a channel-neutral email draft for an output payload."""
        if output_type == "briefings":
            body = self.format_briefing(payload)
            briefing = payload.get("briefing", payload)
            subject = briefing.get("title", "Strategic briefing")
        elif output_type == "tasks":
            body = self.format_tasks(payload)
            subject = f"Task digest: {len(payload.get('tasks', []))} active tasks"
        elif output_type == "risks":
            body = self.format_risks(payload)
            subject = f"Risk radar: {payload.get('total_risks', 0)} active risks"
        else:
            body = str(payload)
            subject = "Agent Analysis Update"
        return {
            "draft_id": payload.get("draft_id") or f"auto-{output_type}",
            "subject": subject,
            "body": body,
            "to": self._normalize_recipient(recipient),
            "cc": [],
            "requires_review": False,
            "status": "approved",
            "channel": "email",
        }

    def format_briefing(self, payload: dict) -> str:
        """Render a strategic briefing payload as plain email text."""
        briefing = payload.get("briefing", payload)
        sections = briefing.get("sections", [])
        section_text = "\n\n".join(
            f"{section.get('title', 'Section')}\n{section.get('content', '')}".strip()
            for section in sections[:3]
        )
        parts = [
            briefing.get("title", "Briefing"),
            briefing.get("summary", ""),
            section_text,
        ]
        return "\n\n".join(part for part in parts if part).strip()

    def format_risks(self, payload: dict) -> str:
        """Render a concise risk digest suitable for alert emails."""
        risks = payload.get("risks", [])
        if not risks:
            return "No active risks."
        lines = []
        for risk in risks[:10]:
            lines.append(
                f"- [{risk.get('level', 'unknown')}] {risk.get('description', '')} "
                f"(type={risk.get('risk_type', 'n/a')}, score={risk.get('score', 'n/a')})"
            )
        return "\n".join(lines)

    def format_tasks(self, payload: dict) -> str:
        """Render task signals as a compact delivery-friendly checklist."""
        tasks = payload.get("tasks", [])
        if not tasks:
            return "No active tasks."
        lines = []
        for task in tasks[:10]:
            assignee = task.get("assignee") or "unassigned"
            due_date = task.get("due_date") or "no due date"
            priority = task.get("priority") or "normal"
            lines.append(f"- {task.get('title', 'Untitled task')} | {assignee} | {due_date} | {priority}")
        return "\n".join(lines)
