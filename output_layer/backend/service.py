"""Background collection service that bridges reasoning outputs into the output store."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable

from output_layer.backend.consumers.briefing_consumer import BriefingConsumer
from output_layer.backend.consumers.email_consumer import EmailConsumer
from output_layer.backend.consumers.mail_reply_consumer import MailReplyConsumer
from output_layer.backend.consumers.risk_consumer import RiskConsumer
from output_layer.backend.consumers.task_consumer import TaskConsumer
from output_layer.backend.store import OutputStore


@dataclass
class OutputCollectorService:
    """Continuously consume reasoning outputs and fan them into storage plus WebSocket updates."""

    store: OutputStore = field(default_factory=OutputStore)
    broadcaster: Callable[[str, dict], None] | None = None

    def __post_init__(self):
        """Create one consumer per reasoning output type and initialize lifecycle state."""
        self.consumers = {
            "risks": RiskConsumer(),
            "tasks": TaskConsumer(),
            "briefings": BriefingConsumer(),
            "drafts": EmailConsumer(),
            "mail_replies": MailReplyConsumer(),
        }
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []
        self._started = False
        self._process_lock = threading.RLock()

    def _handle_payload(self, key: str, payload: dict) -> None:
        """Route one consumed payload to the matching persistence and broadcast handlers."""
        with self._process_lock:
            if key == "risks":
                self.store.save_risks(payload)
            elif key == "tasks":
                self.store.save_tasks(payload)
            elif key == "briefings":
                self.store.save_briefing(payload)
            elif key == "drafts":
                self.store.save_drafts(payload)
            elif key == "mail_replies":
                self.store.save_mail_replies(payload)
            if self.broadcaster is not None:
                self.broadcaster(key, self.store.web_formatter.format(key, payload))

    def process_available(self) -> dict[str, int]:
        """Drain any currently available consumer payloads in a single synchronous pass."""
        with self._process_lock:
            processed = {"risks": 0, "tasks": 0, "briefings": 0, "drafts": 0, "mail_replies": 0}
            for key, consumer in self.consumers.items():
                for payload in consumer.consume_available():
                    self._handle_payload(key, payload)
                    processed[key] += 1
            return processed

    @property
    def background_running(self) -> bool:
        """Expose whether the background consumer threads are currently active."""
        return self._started

    def refresh_for_request(self) -> dict[str, int]:
        """Synchronously refresh outputs only when no background consumers are active."""
        if self.background_running:
            return {"risks": 0, "tasks": 0, "briefings": 0, "drafts": 0, "mail_replies": 0}
        return self.process_available()

    def start_background(self) -> None:
        """Start one daemon thread per consumer for the formal Redis-subscription path."""
        if self._started:
            return
        self._started = True
        self._stop_event.clear()
        for key, consumer in self.consumers.items():
            thread = threading.Thread(
                target=consumer.listen_forever,
                args=(lambda payload, output_key=key: self._handle_payload(output_key, payload), self._stop_event),
                daemon=True,
                name=f"output-consumer-{key}",
            )
            thread.start()
            self._threads.append(thread)

    def stop_background(self) -> None:
        """Request all background consumers to stop and wait briefly for exit."""
        if not self._started:
            return
        self._stop_event.set()
        for thread in self._threads:
            thread.join(timeout=1.0)
        self._threads.clear()
        self._started = False
