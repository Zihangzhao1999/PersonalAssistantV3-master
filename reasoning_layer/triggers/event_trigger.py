"""Event-driven reasoning trigger that reacts to memory update notifications."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from common.bus import get_bus
from common.config import load_reasoning_layer_settings
from common.constants import CHANNEL_MEMORY_UPDATES, CHANNEL_OUTPUT_BRIEFINGS, CHANNEL_OUTPUT_EMAIL_DRAFTS, CHANNEL_OUTPUT_RISK_RADAR, CHANNEL_OUTPUT_TASKS
from reasoning_layer.modules.risk_detector import RiskDetector
from reasoning_layer.modules.summarizer import Summarizer
from reasoning_layer.modules.task_extractor import TaskExtractor
from reasoning_layer.output.email_draft import EmailDraftGenerator
from reasoning_layer.output.risk_radar import RiskRadarFormatter


@dataclass
class EventTrigger: # Event-driven reasoning trigger that reacts to memory update notifications.
    """Poll memory updates and publish risks, tasks, briefings, and drafts."""
    risk_detector: RiskDetector = field(default_factory=RiskDetector)
    task_extractor: TaskExtractor = field(default_factory=TaskExtractor)
    summarizer: Summarizer = field(default_factory=Summarizer)
    risk_formatter: RiskRadarFormatter = field(default_factory=RiskRadarFormatter)
    email_generator: EmailDraftGenerator = field(default_factory=EmailDraftGenerator)
    poll_interval_seconds: int | None = None

    def __post_init__(self):
        """Resolve the shared bus and initialize the polling cursor."""
        settings = load_reasoning_layer_settings()
        self.bus = get_bus()
        self.last_id = 0
        self.poll_interval_seconds = self.poll_interval_seconds or settings.event_poll_interval_seconds

    def process_available(self) -> dict[str, int]:
        """Process all unseen memory updates and publish the derived output payloads."""
        updates = self.bus.channel_history(CHANNEL_MEMORY_UPDATES, self.last_id)    # Get all memory updates since the last seen ID. Each update is a tuple of (id, payload).
        if updates:
            self.last_id = updates[-1][0]
        published = {"risks": 0, "tasks": 0, "briefings": 0, "drafts": 0}
        for _, _payload in updates:
            # The trigger recomputes the most recent reasoning views from Memory instead
            # of trusting the event payload to contain enough context by itself.
            risks = self.risk_detector.scan_for_risks(hours_back=24)
            tasks = self.task_extractor.scan_recent_events(hours_back=24)
            briefing = self.summarizer.generate_briefing("day")

            if risks:
                self.bus.publish(CHANNEL_OUTPUT_RISK_RADAR, self.risk_formatter.format_for_display(risks))
                published["risks"] += 1
            if tasks:
                self.bus.publish(
                    CHANNEL_OUTPUT_TASKS,
                    {
                        "tasks": [task.to_dict() for task in tasks],
                        "reminder_summary": self.task_extractor.summarize_reminders(tasks),
                    },
                )
                published["tasks"] += 1
                drafts = []
                for task in tasks:
                    if task.assignee:
                        drafts.append(self.email_generator.from_task(task, "system@agent-analysis.local", task.assignee).to_dict())
                if drafts:
                    self.bus.publish(CHANNEL_OUTPUT_EMAIL_DRAFTS, {"drafts": drafts})
                    published["drafts"] += 1

            self.bus.publish(CHANNEL_OUTPUT_BRIEFINGS, {"briefing": briefing.to_dict()})
            published["briefings"] += 1
        return published

    def run_forever(self, *, max_iterations: int | None = None) -> None:
        """Continuously poll for memory updates until the process is stopped."""
        iterations = 0
        while True:
            self.process_available()
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                return
            time.sleep(max(1, int(self.poll_interval_seconds)))
