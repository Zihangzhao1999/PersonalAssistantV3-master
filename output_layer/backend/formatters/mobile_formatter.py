from __future__ import annotations


class MobileFormatter:
    def format(self, output_type: str, payload: dict) -> dict:
        if output_type == "risks":
            title = "Risk radar update"
            body = f"{payload.get('total_risks', 0)} active risks require attention."
        elif output_type == "tasks":
            title = "Task center update"
            body = f"{len(payload.get('tasks', []))} tasks tracked."
        elif output_type == "briefings":
            briefing = payload.get("briefing", payload)
            title = briefing.get("title", "Strategic briefing")
            body = briefing.get("summary", "")[:180]
        else:
            title = payload.get("title", "Agent Analysis")
            body = payload.get("summary", "")
        return {
            "title": title,
            "body": body,
            "deep_link": f"/#/{'search' if output_type == 'briefings' else output_type}",
            "output_type": output_type,
            "payload": payload,
        }
