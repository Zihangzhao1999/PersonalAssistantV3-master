from __future__ import annotations

from common.models import EmailDraft, TaskSignal
from common.utils import stable_event_id


class EmailDraftGenerator:
    def from_task(self, task: TaskSignal, sender: str, recipient: str) -> EmailDraft:
        tone = "urgent" if task.priority == "high" else "formal" if task.task_type == "review" else "casual"
        subject_prefix = {"review": "Review request", "deadline": "Deadline reminder", "follow_up": "Follow up"}.get(task.task_type, "Task update")
        due_line = f"Due date: {task.due_date.date().isoformat()}\n" if task.due_date else ""
        body = (
            f"Hello {recipient},\n\n"
            f"This is an automated draft based on task signal '{task.title}'.\n\n"
            f"Details:\n{task.description}\n\n"
            f"Priority: {task.priority}\n"
            f"{due_line}"
            f"Source event: {task.source_event}\n"
            f"Please review before sending.\n\n"
            f"Regards,\n{sender}"
        )
        return EmailDraft(
            draft_id=stable_event_id("draft", f"{task.task_id}:{recipient}"),
            to=[recipient],
            subject=f"{subject_prefix}: {task.title[:60]}",
            body=body,
            tone=tone,
            source_context=task.source_event,
            requires_review=True,
        )
