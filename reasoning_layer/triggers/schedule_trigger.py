from __future__ import annotations

import time
from dataclasses import dataclass, field

from common.bus import get_bus
from common.constants import CHANNEL_OUTPUT_BRIEFINGS, CHANNEL_OUTPUT_EMAIL_DRAFTS, CHANNEL_OUTPUT_RISK_RADAR, CHANNEL_OUTPUT_TASKS
from common.config import load_reasoning_layer_settings
from reasoning_layer.modules.risk_detector import RiskDetector
from reasoning_layer.modules.summarizer import Summarizer
from reasoning_layer.modules.task_extractor import TaskExtractor
from reasoning_layer.output.email_draft import EmailDraftGenerator
from reasoning_layer.output.risk_radar import RiskRadarFormatter

try:
    from apscheduler.schedulers.blocking import BlockingScheduler
except Exception:  # pragma: no cover - optional runtime dependency
    BlockingScheduler = None


@dataclass
class ScheduleTrigger:
    risk_detector: RiskDetector = field(default_factory=RiskDetector)
    task_extractor: TaskExtractor = field(default_factory=TaskExtractor)
    summarizer: Summarizer = field(default_factory=Summarizer)
    risk_formatter: RiskRadarFormatter = field(default_factory=RiskRadarFormatter)
    email_generator: EmailDraftGenerator = field(default_factory=EmailDraftGenerator)
    interval_minutes: int | None = None

    def __post_init__(self):
        settings = load_reasoning_layer_settings()
        self.interval_minutes = self.interval_minutes or settings.schedule_interval_minutes
        self.bus = get_bus()
        self.timezone = settings.scheduler_timezone

    def run_once(self, period: str = "day", hours_back: int = 24) -> dict[str, int]:
        risks = self.risk_detector.scan_for_risks(hours_back=hours_back)
        tasks = self.task_extractor.scan_recent_events(hours_back=hours_back)
        briefing = self.summarizer.generate_briefing(period)

        published = {"risks": 0, "tasks": 0, "briefings": 0, "drafts": 0}
        if risks:
            self.bus.publish(CHANNEL_OUTPUT_RISK_RADAR, self.risk_formatter.format_for_display(risks))
            published["risks"] = 1
        if tasks:
            self.bus.publish(
                CHANNEL_OUTPUT_TASKS,
                {
                    "tasks": [task.to_dict() for task in tasks],
                    "reminder_summary": self.task_extractor.summarize_reminders(tasks),
                    "scheduled": True,
                },
            )
            published["tasks"] = 1
            drafts = []
            for task in tasks:
                if task.assignee:
                    drafts.append(self.email_generator.from_task(task, "system@agent-analysis.local", task.assignee).to_dict())
            if drafts:
                self.bus.publish(CHANNEL_OUTPUT_EMAIL_DRAFTS, {"drafts": drafts, "scheduled": True})
                published["drafts"] = 1

        self.bus.publish(CHANNEL_OUTPUT_BRIEFINGS, {"briefing": briefing.to_dict(), "scheduled": True})
        published["briefings"] = 1
        return published

    def build_scheduler(self, period: str = "day", hours_back: int = 24):
        if BlockingScheduler is None:
            return None
        scheduler = BlockingScheduler(timezone=self.timezone)
        scheduler.add_job(
            self.run_once,
            "interval",
            minutes=max(1, int(self.interval_minutes)),
            kwargs={"period": period, "hours_back": hours_back},
            id="reasoning-periodic-run",
            replace_existing=True,
        )
        return scheduler

    def run_forever(self, period: str = "day", hours_back: int = 24, max_runs: int | None = None) -> None:
        if BlockingScheduler is not None and max_runs is None:
            scheduler = self.build_scheduler(period=period, hours_back=hours_back)
            assert scheduler is not None
            scheduler.start()
            return

        runs = 0
        while True:
            self.run_once(period=period, hours_back=hours_back)
            runs += 1
            if max_runs is not None and runs >= max_runs:
                return
            time.sleep(max(1, self.interval_minutes) * 60)
