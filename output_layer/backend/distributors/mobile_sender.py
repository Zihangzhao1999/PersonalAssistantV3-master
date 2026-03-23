from __future__ import annotations

import json
from urllib import request

from common.utils import utc_now
from output_layer.backend.models.notification import DeliveryResult


class MobileSender:
    def _result(self, payload: dict, *, status: str, recipient_summary: str, error: str | None = None, http_status: int | None = None) -> dict:
        attempted_at = utc_now().isoformat()
        result = DeliveryResult(
            channel="mobile",
            status=status,
            attempted_at=attempted_at,
            delivered_at=utc_now().isoformat() if status == "sent" else None,
            error=error,
            delivery_mode="push_webhook",
            recipient_summary=recipient_summary,
            payload=payload,
            metadata={"http_status": http_status} if http_status is not None else {},
        )
        return result.to_dict()

    def send(self, payload: dict, endpoint: str | None = None) -> dict:
        if not endpoint:
            result = self._result(payload, status="skipped", recipient_summary="mobile_not_configured")
            result["reason"] = "endpoint_not_configured"
            return result
        req = request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=10) as response:
                return self._result(payload, status="sent", recipient_summary=endpoint, http_status=response.status)
        except Exception as exc:
            return self._result(payload, status="failed", recipient_summary=endpoint, error=f"{exc.__class__.__name__}: {exc}")
