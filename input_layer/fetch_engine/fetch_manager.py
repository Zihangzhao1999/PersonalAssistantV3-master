"""Retry-aware fetch orchestration for input connectors."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from input_layer.connectors.base import ConnectorError
from input_layer.fetch_engine.fetch_worker import FetchWorker
from input_layer.fetch_engine.rate_limit_manager import RateLimitManager


@dataclass
class FetchManager:
    """Apply rate limiting and retry policy around connector fetch operations."""
    worker: FetchWorker = field(default_factory=FetchWorker)
    rate_limit_manager: RateLimitManager = field(default_factory=RateLimitManager)

    def fetch(self, connector, cursor: str | None = None) -> list[dict]:
        """Fetch records from a connector with lightweight backoff and retry semantics."""
        attempts = max(1, self.rate_limit_manager.retry_max_attempts)
        last_error: Exception | None = None
        for attempt in range(attempts):
            if not self.rate_limit_manager.can_request(connector.name):
                time.sleep(0.05)
            try:
                self.rate_limit_manager.track(connector.name)
                return self.worker.fetch(connector, cursor)
            except ConnectorError as exc:
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                # The sleep is intentionally capped because the input layer runs in a
                # local development environment where excessively long backoff hurts usability.
                time.sleep(min(0.2, self.rate_limit_manager.backoff_seconds(attempt) * 0.05))
        if last_error:
            raise last_error
        return []
