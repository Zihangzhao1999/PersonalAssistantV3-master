"""SMTP delivery adapter for reviewed drafts and auto-dispatched notifications.

The sender returns a normalized ``DeliveryResult`` regardless of whether the
message was really sent, simulated, or failed. That keeps notification history
and retry flows consistent across manual and automatic distribution paths.
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from common.config import load_email_settings
from common.utils import utc_now
from output_layer.backend.models.notification import DeliveryResult


class EmailSender:
    """Send email drafts through SMTP or simulated delivery mode."""

    def __init__(self):
        """Load channel configuration once for repeated deliveries."""
        self.settings = load_email_settings()

    def _recipient_summary(self, draft: dict) -> str:
        """Produce a short audit string for notification history records."""
        to_recipients = [item for item in draft.get("to", []) if item]
        cc_recipients = [item for item in draft.get("cc", []) if item]
        segments: list[str] = []
        if to_recipients:
            segments.append(f"to={', '.join(to_recipients[:3])}")
            if len(to_recipients) > 3:
                segments[-1] += f" (+{len(to_recipients) - 3} more)"
        if cc_recipients:
            segments.append(f"cc={', '.join(cc_recipients[:2])}")
            if len(cc_recipients) > 2:
                segments[-1] += f" (+{len(cc_recipients) - 2} more)"
        return " | ".join(segments) if segments else "no_recipients"

    def _build_result(
        self,
        draft: dict,
        *,
        status: str,
        delivery_mode: str,
        error: str | None = None,
        attempted_at: str | None = None,
    ) -> DeliveryResult:
        """Create the shared delivery result object used by the Output store."""
        attempted = attempted_at or utc_now().isoformat()
        delivered_at = utc_now().isoformat() if status == "sent" else None
        return DeliveryResult(
            channel="email",
            status=status,
            attempted_at=attempted,
            delivered_at=delivered_at,
            error=error,
            delivery_mode=delivery_mode,
            recipient_summary=self._recipient_summary(draft),
            payload={
                "draft_id": draft.get("draft_id"),
                "subject": draft.get("subject", ""),
                "to": list(draft.get("to", [])),
                "cc": list(draft.get("cc", [])),
            },
            metadata={"requires_review": bool(draft.get("requires_review", True))},
        )

    def _apply_result(self, draft: dict, result: DeliveryResult) -> dict:
        """Attach normalized delivery metadata back onto the draft payload."""
        updated = dict(draft)
        result_dict = result.to_dict()
        updated["channel"] = result.channel
        updated["status"] = result.status
        updated["attempted_at"] = result.attempted_at
        updated["delivered_at"] = result.delivered_at
        updated["delivery_mode"] = result.delivery_mode
        updated["recipient_summary"] = result.recipient_summary
        updated["last_error"] = result.error
        updated["last_delivery"] = result_dict
        return updated

    def _normalized_error(self, exc: Exception) -> str:
        """Collapse SMTP exceptions into stable audit-friendly strings."""
        message = str(exc).strip() or exc.__class__.__name__
        return f"{exc.__class__.__name__}: {message}"

    def deliver(self, draft: dict) -> dict:
        """Deliver a draft and always return the updated stored payload."""
        if not draft.get("to"):
            return self._apply_result(
                draft,
                self._build_result(
                    draft,
                    status="send_failed",
                    delivery_mode=self.settings.delivery_mode if self.settings.delivery_mode != "smtp" else "smtp",
                    error="ValueError: No recipients configured",
                ),
            )
        if self.settings.delivery_mode != "smtp":
            return self._apply_result(draft, self._build_result(draft, status="sent", delivery_mode="simulated_send"))

        message = EmailMessage()
        message["Subject"] = draft.get("subject", "")
        message["From"] = self.settings.default_from_address
        message["To"] = ", ".join(draft.get("to", []))
        if draft.get("cc"):
            message["Cc"] = ", ".join(draft.get("cc", []))
        message.set_content(draft.get("body", ""))
        attempted_at = utc_now().isoformat()

        try:
            with smtplib.SMTP(
                self.settings.smtp_host,
                self.settings.smtp_port,
                timeout=self.settings.smtp_timeout_seconds,
            ) as smtp:
                if self.settings.smtp_use_tls:
                    smtp.starttls()
                if self.settings.smtp_username:
                    # Login stays conditional so local relay or test SMTP
                    # services can be used without fake credentials.
                    smtp.login(self.settings.smtp_username, self.settings.smtp_password or "")
                smtp.send_message(message)
        except Exception as exc:
            return self._apply_result(
                draft,
                self._build_result(
                    draft,
                    status="send_failed",
                    delivery_mode="smtp",
                    error=self._normalized_error(exc),
                    attempted_at=attempted_at,
                ),
            )

        return self._apply_result(
            draft,
            self._build_result(
                draft,
                status="sent",
                delivery_mode="smtp",
                attempted_at=attempted_at,
            ),
        )
