"""Task extraction module for turning activity records into actionable signals.

The extractor keeps a deterministic rule-based path as a safety net and may
optionally layer LLM extraction on top. This mirrors the overall reasoning
design: local behavior must stay usable, while the LLM can enrich quality when
available.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta

from common.models import TaskSignal
from common.utils import parse_datetime, stable_event_id, utc_now
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.feedback.model_updater import ModelUpdater
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError


@dataclass
class TaskExtractor:
    """Build task signals from single events or batches of recent activity."""

    retriever: MemoryRetriever = field(default_factory=MemoryRetriever)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)
    reminder_window_hours: int = 48

    def extract_from_event(self, event: dict) -> list[TaskSignal]:
        """Extract deduplicated tasks from a single perceived event payload."""
        text = event.get("content_preview", "")
        if not text:
            return []

        tasks = self._fallback_tasks(event, text)
        if self.llm_adapter.is_enabled():
            try:
                for item in self.llm_adapter.extract_tasks(event):
                    title = str(item.get("title", "")).strip()
                    if not title:
                        continue
                    due_date = parse_datetime(item["due_date"]) if item.get("due_date") else None
                    priority = str(item.get("priority", "medium")).lower()
                    due_status, reminder_required, reminder_reason = self._build_reminder_state(due_date, priority)
                    tasks.append(
                        TaskSignal(
                            task_id=stable_event_id("task", f"{event.get('perception_id')}:{title}"),
                            task_type=str(item.get("task_type", "follow_up")),
                            title=title[:80],
                            description=str(item.get("description", title)),
                            assignee=item.get("assignee") or None,
                            due_date=due_date,
                            priority=priority if priority in {"low", "medium", "high"} else "medium",
                            source_event=event.get("perception_id", ""),
                            confidence=0.84,
                            due_status=due_status,
                            reminder_required=reminder_required,
                            reminder_reason=reminder_reason,
                        )
                    )
            except QwenClientError:
                pass

        unique = {}
        for task in tasks:
            unique[(task.title, task.assignee, task.source_event)] = task
        return list(unique.values())

    def scan_recent_events(self, hours_back: int = 24) -> list[TaskSignal]:
        """Aggregate extracted task signals from the recent event window."""
        tasks = []
        for event in self.retriever.get_recent_events(hours=hours_back):
            tasks.extend(self.extract_from_event(event))
        return tasks

    def summarize_reminders(self, tasks: list[TaskSignal]) -> dict:
        """Summarize reminder urgency buckets for UI and briefing consumers."""
        summary = {"overdue": 0, "due_soon": 0, "high_priority": 0, "none": 0}
        for task in tasks:
            summary[task.due_status] = summary.get(task.due_status, 0) + 1
        summary["requires_attention"] = sum(1 for task in tasks if task.reminder_required)
        return summary

    def _fallback_tasks(self, event: dict, text: str) -> list[TaskSignal]:
        """Use phrase hints and entity context when LLM extraction is absent."""
        tasks = []
        fragments = [fragment.strip() for fragment in re.split(r"[.!?\u3002\uff01\uff1f]", text) if fragment.strip()]
        adjustments = ModelUpdater().load_adjustments()
        task_hints = [str(item).lower() for item in adjustments.get("task_phrase_hints", [])]
        for fragment in fragments:
            fragment_lower = fragment.lower()
            if not any(
                keyword in fragment_lower
                for keyword in ("please", "follow up", "review", "due", "deadline", "need to", "reminder", "blocked")
            ) and not any(hint in fragment_lower for hint in task_hints):
                continue

            due_date = None
            date_match = re.search(r"\d{4}-\d{2}-\d{2}", fragment)
            if date_match:
                due_date = parse_datetime(date_match.group(0))

            task_type = "follow_up"
            if "review" in fragment_lower:  # Review-related task
                task_type = "review"
            elif "deadline" in fragment_lower or "due" in fragment_lower:   # Deadline-related task
                task_type = "deadline"

            priority = "high" if any(word in fragment_lower for word in ("urgent", "asap", "today", "blocked")) else "medium" if due_date else "low"
            assignee = None
            for entity in event.get("entities", []):
                entity_text = entity.get("text", "")
                if entity.get("type") == "PERSON" and entity_text.lower() in fragment_lower:
                    assignee = entity_text
                    break
            source_event = event.get("source_event", {})
            if assignee is None and source_event.get("source_category") == "project":
                assignee = source_event.get("actor") or next(iter(source_event.get("participants", [])), None)

            due_status, reminder_required, reminder_reason = self._build_reminder_state(due_date, priority)
            tasks.append(
                TaskSignal(
                    task_id=stable_event_id("task", f"{event.get('perception_id')}:{fragment}"),
                    task_type=task_type,
                    title=fragment[:80],
                    description=fragment,
                    assignee=assignee,
                    due_date=due_date,
                    priority=priority,
                    source_event=event.get("perception_id", ""),
                    confidence=0.75 if due_date or assignee else 0.62,
                    due_status=due_status,
                    reminder_required=reminder_required,
                    reminder_reason=reminder_reason,
                )
            )
        return tasks

    def _build_reminder_state(self, due_date, priority: str) -> tuple[str, bool, str]:
        """Translate due date and priority into the shared reminder status model."""
        now = utc_now()
        if due_date:
            if due_date < now:
                return "overdue", True, "Task is past its due date."
            if due_date - now <= timedelta(hours=self.reminder_window_hours):
                return "due_soon", True, "Task is due within the reminder window."
        if priority == "high":
            return "high_priority", True, "Task is marked high priority."
        return "none", False, ""
