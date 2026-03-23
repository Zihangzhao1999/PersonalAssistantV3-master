from __future__ import annotations

import json
from urllib import request

from common.config import load_output_layer_settings
from common.utils import utc_now
from output_layer.backend.models.notification import DeliveryResult


class TeamsSender:
    def _result(self, payload: dict, *, status: str, error: str | None = None, http_status: int | None = None) -> dict:
        attempted_at = utc_now().isoformat()
        result = DeliveryResult(
            channel="teams",
            status=status,
            attempted_at=attempted_at,
            delivered_at=utc_now().isoformat() if status == "sent" else None,
            error=error,
            delivery_mode="webhook",
            recipient_summary="teams_webhook",
            payload=payload,
            metadata={"http_status": http_status} if http_status is not None else {},
        )
        return result.to_dict()

    def send(self, payload: dict, webhook_url: str | None = None) -> dict:
        settings = load_output_layer_settings()
        target_webhook = webhook_url or settings.teams_webhook_url
        if not target_webhook:
            result = self._result(payload, status="skipped")
            result["reason"] = "webhook_not_configured"
            return result
        req = request.Request(
            target_webhook,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=10) as response:
                return self._result(payload, status="sent", http_status=response.status)
        except Exception as exc:
            return self._result(payload, status="failed", error=f"{exc.__class__.__name__}: {exc}")
