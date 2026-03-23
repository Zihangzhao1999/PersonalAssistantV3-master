from __future__ import annotations

import json
from dataclasses import dataclass
from urllib import error, request

from common.config import load_output_layer_settings


@dataclass
class ReasoningClientError(Exception):
    message: str
    status_code: int | None = None

    def __str__(self) -> str:
        return self.message


class ReasoningClient:
    """Thin HTTP client for Reasoning APIs used by the Output Layer."""

    def __init__(self, base_url: str | None = None, timeout_seconds: int | None = None):
        settings = load_output_layer_settings()
        self.base_url = (base_url or settings.reasoning_api_url).rstrip("/")
        self.timeout_seconds = timeout_seconds or settings.reasoning_api_timeout_seconds

    def ask(self, question: str, user_id: str | None = None) -> dict:
        payload = {"question": question, "user_id": user_id}
        return self._post_json("/ask", payload)

    def send_feedback(self, payload: dict) -> dict | None:
        """Best-effort feedback forwarding should never block local persistence."""
        try:
            return self._post_json("/feedback", payload)
        except ReasoningClientError:
            return None

    def _post_json(self, path: str, payload: dict) -> dict:
        req = request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace").strip()
            suffix = f" {detail}" if detail else ""
            raise ReasoningClientError(
                f"Reasoning service failed with status {exc.code}.{suffix}".strip(),
                status_code=exc.code,
            ) from exc
        except Exception as exc:
            raise ReasoningClientError(f"Reasoning service is unavailable. {exc}") from exc
