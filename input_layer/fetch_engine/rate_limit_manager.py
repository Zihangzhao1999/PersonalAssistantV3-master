from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class RateLimitManager:
    max_requests_per_minute: int = 100
    retry_max_attempts: int = 3
    retry_backoff_factor: int = 2
    _request_log: dict[str, list[float]] = field(default_factory=dict)

    def track(self, integration_id: str) -> None:
        now = time.time()
        entries = [item for item in self._request_log.get(integration_id, []) if now - item < 60]
        entries.append(now)
        self._request_log[integration_id] = entries[-self.max_requests_per_minute :]

    def can_request(self, integration_id: str) -> bool:
        now = time.time()
        entries = [item for item in self._request_log.get(integration_id, []) if now - item < 60]
        self._request_log[integration_id] = entries
        return len(entries) < self.max_requests_per_minute

    def backoff_seconds(self, attempt_index: int) -> int:
        return max(1, self.retry_backoff_factor ** max(0, attempt_index))

