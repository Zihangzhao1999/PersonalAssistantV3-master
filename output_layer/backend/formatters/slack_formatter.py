from __future__ import annotations


class SlackFormatter:
    def _details(self, output_type: str, payload: dict) -> list[str]:
        if output_type == "risks":
            return [
                f"[{risk.get('level', 'unknown')}] {risk.get('description', '')}"
                for risk in payload.get("risks", [])[:3]
            ]
        if output_type == "tasks":
            return [
                f"{task.get('title', '')} | {task.get('priority', 'normal')} | {task.get('assignee') or 'unassigned'}"
                for task in payload.get("tasks", [])[:3]
            ]
        if output_type == "briefings":
            briefing = payload.get("briefing", payload)
            sections = briefing.get("sections", [])
            return [section.get("title", "Section") for section in sections[:3]] or [briefing.get("summary", "")]
        return []

    def format(self, output_type: str, payload: dict) -> dict:
        if output_type == "risks":
            title = f"Risk radar: {payload.get('total_risks', 0)} active risks"
        elif output_type == "tasks":
            title = f"Task digest: {len(payload.get('tasks', []))} tasks"
        elif output_type == "briefings":
            briefing = payload.get("briefing", payload)
            title = briefing.get("title", "Strategic briefing")
        else:
            title = payload.get("title") or payload.get("summary") or "Agent Analysis Update"
        details = self._details(output_type, payload)
        suffix = "\n".join(f"- {item}" for item in details if item)
        return {
            "text": title if not suffix else f"{title}\n{suffix}",
            "summary": payload.get("summary") or title,
            "output_type": output_type,
            "item_count": len(details),
        }
