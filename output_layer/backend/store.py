"""Persistent output store for web views, notifications, drafts, and user preferences."""

from __future__ import annotations

import threading
from pathlib import Path

from common.bus import get_bus
from common.config import load_output_layer_settings
from common.constants import CHANNEL_MEMORY_FEEDBACK, DATA_DIR
from common.desktop_setup import DesktopSetupStore
from common.utils import read_json_file, stable_event_id, utc_now, write_json_file
from output_layer.backend.api.auth import generate_password_salt, hash_password
from output_layer.backend.distributors.email_sender import EmailSender
from output_layer.backend.distributors.gmail_reply_sender import GmailReplySender
from output_layer.backend.distributors.mobile_sender import MobileSender
from output_layer.backend.distributors.slack_sender import SlackSender
from output_layer.backend.distributors.teams_sender import TeamsSender
from output_layer.backend.executive_memory import ExecutiveMemoryStore
from output_layer.backend.feedback.storage import FeedbackStorage
from output_layer.backend.formatters.email_formatter import EmailFormatter
from output_layer.backend.formatters.mobile_formatter import MobileFormatter
from output_layer.backend.formatters.slack_formatter import SlackFormatter
from output_layer.backend.formatters.web_formatter import WebFormatter
from output_layer.backend.models.notification import NotificationRecord
from output_layer.backend.models.user import UserPreference
from output_layer.backend.persistence import OutputPersistence


class OutputStore:
    """Persist output artifacts and drive automatic multi-channel distribution."""
    def __init__(self, base_dir: Path | None = None):
        settings = load_output_layer_settings()
        self.settings = settings
        self.base_dir = base_dir or (DATA_DIR / "output")
        self.base_dir.mkdir(parents=True, exist_ok=True)
        database_path = self.base_dir.parent / "output_layer.db" if base_dir is not None else Path(settings.database_path)
        self.persistence = OutputPersistence(database_path)
        self.executive_memory = ExecutiveMemoryStore(database_path)
        self.desktop_setup = DesktopSetupStore()
        self.email_sender = EmailSender()
        self.gmail_reply_sender = GmailReplySender()
        self.mobile_sender = MobileSender()
        self.slack_sender = SlackSender()
        self.teams_sender = TeamsSender()
        self.feedback_storage = FeedbackStorage(path=self.base_dir.parent / "output_feedback.json")
        self.notification_path = Path(settings.notification_store_path)
        self.web_formatter = WebFormatter()
        self.email_formatter = EmailFormatter()
        self.slack_formatter = SlackFormatter()
        self.mobile_formatter = MobileFormatter()
        self.bus = get_bus()
        self._io_lock = threading.RLock()
        self.paths = {
            "risks": self.base_dir / "risks.json",
            "tasks": self.base_dir / "tasks.json",
            "briefings": self.base_dir / "briefings.json",
            "drafts": self.base_dir / "drafts.json",
            "mail_replies": self.base_dir / "mail_replies.json",
        }
        # In-memory doc drafts store (not persisted)
        self._doc_drafts_store: dict[str, dict] = {}
        self._ensure_default_delivery_profile()

    def _load(self, key: str, default):
        return read_json_file(self.paths[key], default)

    def _save(self, key: str, payload) -> None:
        write_json_file(self.paths[key], payload)

    def _record_notification(self, channel: str, status: str, payload: dict, metadata: dict | None = None) -> dict:
        """Persist one normalized delivery or review event into the notification log."""
        entry = NotificationRecord(
            notification_id=stable_event_id("ntf", f"{channel}:{status}:{payload.get('draft_id') or payload.get('user_id') or utc_now().isoformat()}"),
            channel=channel,
            status=status,
            payload=payload,
            metadata=metadata or {},
            recorded_at=utc_now().isoformat(),
        )
        self.persistence.save_notification(entry)
        return entry.to_dict()

    def _draft_notification_payload(self, draft: dict) -> dict:
        return {
            "draft_id": draft.get("draft_id"),
            "subject": draft.get("subject", ""),
            "to": list(draft.get("to", [])),
            "cc": list(draft.get("cc", [])),
        }

    def _delivery_notification_metadata(self, draft: dict, *, action: str, retry: bool = False) -> dict:
        return {
            "action": action,
            "retry": retry,
            "retry_count": draft.get("retry_count", 0),
            "delivery_mode": draft.get("delivery_mode"),
            "attempted_at": draft.get("attempted_at"),
            "delivered_at": draft.get("delivered_at"),
            "error": draft.get("last_error"),
            "recipient_summary": draft.get("recipient_summary"),
            "channel": draft.get("channel", "email"),
        }

    def _deliver_draft(self, draft: dict, *, action: str, retry: bool = False) -> dict:
        """Send a reviewed draft through email delivery and record the delivery result."""
        delivered = self.email_sender.deliver(draft)
        if delivered.get("status") == "send_failed" or delivered.get("last_error"):
            delivered["status"] = "send_failed"
            self._record_notification(
                "email",
                "failed",
                self._draft_notification_payload(delivered),
                self._delivery_notification_metadata(delivered, action=action, retry=retry),
            )
        else:
            delivered["status"] = "sent"
            delivered["sent_at"] = delivered.get("delivered_at") or utc_now().isoformat()
            self._record_notification(
                "email",
                "sent",
                self._draft_notification_payload(delivered),
                self._delivery_notification_metadata(delivered, action=action, retry=retry),
            )
        delivered["delivery_mode"] = delivered.get("delivery_mode", "simulated_send")
        return delivered

    def _eligible_users(self, output_type: str) -> list[UserPreference]:
        """Return users whose saved preferences subscribe them to a given output type."""
        users = self.persistence.list_user_preferences()
        if output_type == "risks":
            return [user for user in users if user.receive_risks]
        if output_type == "tasks":
            return [user for user in users if user.receive_tasks]
        if output_type == "briefings":
            return [user for user in users if user.receive_briefings]
        return users

    def _default_delivery_channels(self) -> list[str]:
        """Resolve the system profile channels for headless or Docker deployments."""
        configured = [channel for channel in self.settings.default_delivery_channels if channel]
        if not configured:
            if self.settings.default_notification_email:
                configured.append("email")
            if self.settings.slack_webhook_url:
                configured.append("slack")
            if self.settings.teams_webhook_url:
                configured.append("teams")
        channels = list(dict.fromkeys(["web", *configured]))
        return [channel for channel in channels if channel in {"web", "email", "slack", "teams", "mobile"}] or ["web"]

    def _ensure_default_delivery_profile(self) -> None:
        """Seed a system delivery profile when deployment-level channels are configured."""
        channels = self._default_delivery_channels()
        has_delivery_target = bool(
            self.settings.default_notification_email
            or self.settings.slack_webhook_url
            or self.settings.teams_webhook_url
            or any(channel != "web" for channel in channels)
        )
        if not has_delivery_target:
            return
        preference = UserPreference(
            user_id="system",
            email=self.settings.default_notification_email,
            channels=channels,
            receive_risks=True,
            receive_tasks=True,
            receive_briefings=True,
            slack_webhook_url=self.settings.slack_webhook_url,
            teams_webhook_url=self.settings.teams_webhook_url,
        )
        existing = self.persistence.get_user_record("system")
        password_salt = existing.get("password_salt") if existing else generate_password_salt("system")
        password_hash = existing.get("password_hash") if existing else hash_password("system-profile", password_salt)
        self.persistence.upsert_user(
            preference,
            password_hash=password_hash,
            password_salt=password_salt,
        )

    def _record_delivery_result(self, user: UserPreference, output_type: str, result: dict, payload: dict) -> None:
        """Persist the outcome of one automatic channel delivery attempt."""
        self._record_notification(
            result.get("channel", output_type),
            result.get("status", "unknown"),
            payload,
            {
                **result.get("metadata", {}),
                "user_id": user.user_id,
                "output_type": output_type,
                "recipient_summary": result.get("recipient_summary"),
                "delivery_mode": result.get("delivery_mode"),
                "error": result.get("error"),
                "attempted_at": result.get("attempted_at"),
                "delivered_at": result.get("delivered_at"),
                "auto_dispatched": True,
            },
        )

    def _auto_distribute(self, output_type: str, payload: dict) -> None:
        """Fan out one reasoning output through the user-configured delivery channels."""
        formatted_web = self.web_formatter.format(output_type, payload)
        for user in self._eligible_users(output_type):
            channels = list(dict.fromkeys(user.channels or ["web"]))
            for channel in channels:
                # Web is treated as the baseline channel so users still see outputs in
                # the UI even when no external notification destination is configured.
                if channel == "web":
                    self._record_notification("web", "available", formatted_web, {"user_id": user.user_id, "output_type": output_type})
                    continue
                if channel == "email":
                    draft = self.email_formatter.format_notification(output_type, payload, user.email or "")
                    result = self.email_sender.deliver(draft)
                    self._record_delivery_result(user, output_type, result, draft)
                    continue
                if channel == "slack":
                    formatted = self.slack_formatter.format(output_type, payload)
                    result = self.slack_sender.send(formatted, webhook_url=user.slack_webhook_url)
                    self._record_delivery_result(user, output_type, result, formatted)
                    continue
                if channel == "teams":
                    formatted = self.slack_formatter.format(output_type, payload)
                    result = self.teams_sender.send(formatted, webhook_url=user.teams_webhook_url)
                    self._record_delivery_result(user, output_type, result, formatted)
                    continue
                if channel == "mobile":
                    formatted = self.mobile_formatter.format(output_type, payload)
                    result = self.mobile_sender.send(formatted, endpoint=user.mobile_endpoint)
                    self._record_delivery_result(user, output_type, result, formatted)

    def save_risks(self, payload: dict) -> None:
        """Persist the latest risk radar payload and trigger automatic distribution."""
        with self._io_lock:
            self._save("risks", payload)
        self._auto_distribute("risks", payload)

    def save_tasks(self, payload: dict) -> None:
        """Persist task signals with a stable reminder summary and trigger distribution."""
        default = {"tasks": [], "reminder_summary": {"overdue": 0, "due_soon": 0, "high_priority": 0, "none": 0, "requires_attention": 0}}
        merged = default | payload
        with self._io_lock:
            self._save("tasks", merged)
        self._auto_distribute("tasks", merged)

    def save_briefing(self, payload: dict) -> None:
        """Append a new strategic briefing and distribute it through subscribed channels."""
        with self._io_lock:
            existing = self._load("briefings", {"briefings": []})
            briefing_payload = payload.get("briefing", payload)
            existing["briefings"] = [briefing_payload] + existing.get("briefings", [])
            self._save("briefings", existing)
        self._auto_distribute("briefings", {"briefing": briefing_payload})

    def save_drafts(self, payload: dict) -> None:
        """Merge newly generated drafts without discarding existing review state."""
        with self._io_lock:
            existing = self._load("drafts", {"drafts": []})
            merged = {draft["draft_id"]: draft for draft in existing.get("drafts", []) if draft.get("draft_id")}
            for incoming in payload.get("drafts", []):
                draft_id = incoming.get("draft_id")
                if not draft_id:
                    continue
                preserved = merged.get(draft_id, {})
                # Fresh reasoning output should not reset an operator's approval or send state.
                if preserved.get("status") in {"approved", "sent", "send_failed"} and incoming.get("status", "pending_review") == "pending_review":
                    incoming = incoming | {
                        "status": preserved.get("status"),
                        "approved_at": preserved.get("approved_at"),
                        "sent_at": preserved.get("sent_at"),
                        "delivery_mode": preserved.get("delivery_mode", incoming.get("delivery_mode", "manual_review")),
                        "last_error": preserved.get("last_error"),
                        "attempted_at": preserved.get("attempted_at"),
                        "delivered_at": preserved.get("delivered_at"),
                        "recipient_summary": preserved.get("recipient_summary"),
                        "retry_count": preserved.get("retry_count", 0),
                        "last_delivery": preserved.get("last_delivery"),
                    }
                merged[draft_id] = incoming
            existing["drafts"] = list(merged.values())
            self._save("drafts", existing)

    def save_mail_replies(self, payload: dict) -> None:
        """Synchronize Gmail reply drafts while preserving user edits and sent history."""
        with self._io_lock:
            existing = self._load("mail_replies", {"drafts": []})
            existing_by_id = {
                draft["draft_id"]: draft
                for draft in existing.get("drafts", [])
                if draft.get("draft_id")
            }
            next_drafts: list[dict] = []
            incoming_ids: set[str] = set()
            for incoming in payload.get("drafts", []):
                draft_id = incoming.get("draft_id")
                if not draft_id:
                    continue
                incoming_ids.add(draft_id)
                preserved = existing_by_id.get(draft_id, {})
                merged = dict(incoming)
                if preserved.get("status") in {"sent", "deleted"}:
                    merged = preserved
                elif preserved.get("edited_by_user"):
                    merged = merged | {
                        "subject": preserved.get("subject", merged.get("subject", "")),
                        "body": preserved.get("body", merged.get("body", "")),
                        "status": preserved.get("status", "edited"),
                        "edited_by_user": True,
                        "updated_at": preserved.get("updated_at", merged.get("updated_at")),
                        "last_error": preserved.get("last_error"),
                        "sent_at": preserved.get("sent_at"),
                    }
                elif preserved.get("status") == "send_failed":
                    merged = merged | {
                        "subject": preserved.get("subject", merged.get("subject", "")),
                        "body": preserved.get("body", merged.get("body", "")),
                        "status": "send_failed",
                        "edited_by_user": bool(preserved.get("edited_by_user")),
                        "updated_at": preserved.get("updated_at", merged.get("updated_at")),
                        "last_error": preserved.get("last_error"),
                    }
                next_drafts.append(merged)
            sent_history = [
                draft
                for draft in existing.get("drafts", [])
                if draft.get("status") in {"sent", "deleted"} and draft.get("draft_id") not in incoming_ids
            ]
            existing["drafts"] = sorted(
                [*next_drafts, *sent_history],
                key=lambda draft: draft.get("updated_at") or draft.get("generated_at") or "",
                reverse=True,
            )
            self._save("mail_replies", existing)

    def save_mail_reply_edit(self, draft_id: str, subject: str, body: str) -> dict:
        """Persist an operator-edited Gmail reply draft."""
        with self._io_lock:
            payload = self._load("mail_replies", {"drafts": []})
            drafts = payload.get("drafts", [])
            for index, draft in enumerate(drafts):
                if draft.get("draft_id") != draft_id:
                    continue
                if draft.get("status") == "sent":
                    raise ValueError("Sent mail replies cannot be edited.")
                draft["subject"] = subject
                draft["body"] = body
                draft["status"] = "edited"
                draft["edited_by_user"] = True
                draft["updated_at"] = utc_now().isoformat()
                draft["last_error"] = None
                drafts[index] = draft
                self._save("mail_replies", payload)
                return draft
        raise KeyError(f"Mail reply draft not found: {draft_id}")

    def save_mail_reply_sender_to_memory(self, user_id: str, draft_id: str) -> dict:
        """Persist a draft sender as an Executive Memory contact."""
        draft = self._get_mail_reply_draft(draft_id)
        executive = self.executive_memory.save_manual_contact_from_mail_reply(user_id, draft)
        return {
            "executive": executive,
            "draft": self._annotate_mail_reply_draft(draft, user_id),
        }

    def delete_mail_reply(self, draft_id: str) -> dict:
        """Move the source Gmail message to Trash and hide the local reply draft."""
        with self._io_lock:
            payload = self._load("mail_replies", {"drafts": []})
            drafts = payload.get("drafts", [])
            for index, draft in enumerate(drafts):
                if draft.get("draft_id") != draft_id:
                    continue
                if draft.get("status") == "sent":
                    raise ValueError("Sent mail replies cannot be deleted from review.")
                now = utc_now().isoformat()
                updated = dict(draft)
                try:
                    response = self.gmail_reply_sender.delete_source_message(updated)
                except Exception as exc:
                    updated["status"] = "delete_failed"
                    updated["last_error"] = f"{exc.__class__.__name__}: {exc}"
                    updated["updated_at"] = now
                else:
                    updated["status"] = "deleted"
                    updated["deleted_at"] = now
                    updated["updated_at"] = now
                    updated["last_error"] = None
                    updated["gmail_deleted_message_id"] = str(response.get("id", updated.get("gmail_message_id", ""))).strip()
                    updated["delivery_mode"] = "gmail_trash_api"
                drafts[index] = updated
                self._save("mail_replies", payload)
                return updated
        raise KeyError(f"Mail reply draft not found: {draft_id}")

    def send_mail_reply(self, draft_id: str) -> dict:
        """Send one reviewed Gmail reply draft through Gmail API."""
        with self._io_lock:
            payload = self._load("mail_replies", {"drafts": []})
            drafts = payload.get("drafts", [])
            for index, draft in enumerate(drafts):
                if draft.get("draft_id") != draft_id:
                    continue
                if draft.get("status") == "sent":
                    raise ValueError("Mail reply draft has already been sent.")
                updated = self.gmail_reply_sender.send(draft)
                drafts[index] = updated
                self._save("mail_replies", payload)
                notification_status = "sent" if updated.get("status") == "sent" else "failed"
                self._record_notification(
                    "gmail_reply",
                    notification_status,
                    {
                        "draft_id": updated.get("draft_id"),
                        "gmail_message_id": updated.get("gmail_message_id"),
                        "subject": updated.get("subject", ""),
                        "to": [updated.get("sender_email", "")] if updated.get("sender_email") else [],
                    },
                    {
                        "last_error": updated.get("last_error"),
                        "gmail_thread_id": updated.get("gmail_thread_id"),
                    },
                )
                return updated
        raise KeyError(f"Mail reply draft not found: {draft_id}")

    def update_draft_status(self, draft_id: str, action: str) -> dict:
        """Apply one review or delivery action to a stored email draft."""
        with self._io_lock:
            payload = self._load("drafts", {"drafts": []})
            drafts = payload.get("drafts", [])
            for index, draft in enumerate(drafts):
                if draft.get("draft_id") != draft_id:
                    continue
                if action == "approve":
                    draft["status"] = "approved"
                    draft["approved_at"] = utc_now().isoformat()
                    draft["last_error"] = None
                    self._record_notification("email_review", "approved", {"draft_id": draft_id})
                elif action == "send":
                    if draft.get("requires_review", True) and draft.get("status") not in {"approved", "sent"}:
                        raise ValueError("Draft must be approved before sending.")
                    draft = self._deliver_draft(draft, action="send")
                elif action == "retry":
                    if draft.get("status") != "send_failed":
                        raise ValueError("Only failed drafts can be retried.")
                    draft["retry_count"] = draft.get("retry_count", 0) + 1
                    draft = self._deliver_draft(draft, action="retry", retry=True)
                else:
                    raise ValueError(f"Unsupported draft action: {action}")
                drafts[index] = draft
                self._save("drafts", payload)
                return draft
        raise KeyError(f"Draft not found: {draft_id}")

    def get_risks(self) -> dict:
        with self._io_lock:
            return self._load("risks", {"total_risks": 0, "risks": [], "heatmap_rows": []})

    def get_tasks(self) -> dict:
        with self._io_lock:
            return self._load("tasks", {"tasks": [], "reminder_summary": {"overdue": 0, "due_soon": 0, "high_priority": 0, "none": 0, "requires_attention": 0}})

    def get_briefings(self) -> dict:
        with self._io_lock:
            return self._load("briefings", {"briefings": []})

    def get_drafts(self) -> dict:
        with self._io_lock:
            return self._load("drafts", {"drafts": []})

    def get_mail_replies(self, user_id: str = "local", include_sent: bool = False) -> dict:
        with self._io_lock:
            payload = self._load("mail_replies", {"drafts": []})
            drafts = payload.get("drafts", [])
            if not include_sent:
                drafts = [draft for draft in drafts if draft.get("status") not in {"sent", "deleted"}]
            return {"drafts": [self._annotate_mail_reply_draft(draft, user_id) for draft in drafts]}

    def _get_mail_reply_draft(self, draft_id: str) -> dict:
        with self._io_lock:
            payload = self._load("mail_replies", {"drafts": []})
            for draft in payload.get("drafts", []):
                if draft.get("draft_id") == draft_id:
                    return dict(draft)
        raise KeyError(f"Mail reply draft not found: {draft_id}")

    def _annotate_mail_reply_draft(self, draft: dict, user_id: str) -> dict:
        annotated = dict(draft)
        annotated.setdefault("source_details", annotated.get("source_excerpt", ""))
        executive = self.executive_memory.find_executive_by_email(user_id, str(annotated.get("sender_email", "")))
        annotated["sender_in_memory"] = executive is not None
        annotated["memory_contact_id"] = executive.get("id") if executive else None
        return annotated

    def save_feedback(self, payload: dict) -> dict:
        """Persist feedback locally and publish it for downstream learning consumers."""
        entry = self.feedback_storage.save(payload)
        self.bus.publish(CHANNEL_MEMORY_FEEDBACK, {"feedback": entry})
        return entry

    def get_feedback(self) -> dict:
        return {"feedback": self.feedback_storage.all()}

    def get_notifications(self) -> dict:
        """Return notifications in stable chronological order for API consumers."""
        return {"notifications": self.persistence.list_notifications()}

    def send_webhook_notification(self, channel: str, payload: dict, *, webhook_url: str | None = None) -> dict:
        if channel == "slack":
            result = self.slack_sender.send(payload, webhook_url=webhook_url)
        elif channel == "teams":
            result = self.teams_sender.send(payload, webhook_url=webhook_url)
        elif channel == "mobile":
            result = self.mobile_sender.send(payload, endpoint=webhook_url)
        else:
            raise ValueError(f"Unsupported channel: {channel}")
        self._record_notification(channel, result.get("status", "unknown"), payload, result)
        return result

    def login_user(self, user_id: str, password: str, email: str | None = None) -> UserPreference:
        """Authenticate or bootstrap a lightweight local user account."""
        existing = self.persistence.get_user_record(user_id)
        if existing is None:
            salt = generate_password_salt(user_id)
            password_hash = hash_password(password, salt)
            preference = UserPreference(user_id=user_id, email=email, channels=["web"], receive_risks=True, receive_tasks=True, receive_briefings=True)
            return self.persistence.upsert_user(preference, password_hash=password_hash, password_salt=salt)
        expected_hash = hash_password(password, existing["password_salt"])
        if expected_hash != existing["password_hash"]:
            raise ValueError("Invalid credentials.")
        if email and email != existing.get("email"):
            return self.persistence.update_user_preference(user_id, {"email": email})
        preference = self.persistence.get_user_preference(user_id)
        if preference is None:
            raise ValueError("User profile is unavailable.")
        return preference

    def get_desktop_setup_status(self) -> dict:
        """Return masked first-run desktop setup state."""
        return self.desktop_setup.status()

    def get_desktop_setup_schema(self) -> dict:
        """Return editable first-run desktop setup schema."""
        return self.desktop_setup.schema()

    def save_desktop_setup_config(self, payload: dict, *, refresh: bool = False) -> dict:
        """Persist desktop setup env fields to the user secrets directory."""
        return self.desktop_setup.save_config(payload, refresh=refresh)

    def save_desktop_google_credentials(self, credentials_json: str) -> dict:
        """Persist a Google OAuth credentials.json payload."""
        return self.desktop_setup.save_google_credentials(credentials_json)

    def start_desktop_google_oauth(self, redirect_uri: str) -> dict:
        """Build a Google OAuth authorization URL for the desktop setup flow."""
        return self.desktop_setup.build_google_oauth_url(redirect_uri)

    def complete_desktop_google_oauth(self, *, state: str, code: str, redirect_uri: str) -> Path:
        """Exchange a Google OAuth code and save the shared token."""
        return self.desktop_setup.complete_google_oauth(state=state, code=code, redirect_uri=redirect_uri)

    def get_user_preference(self, user_id: str) -> dict:
        """Return one persisted user preference payload in API-friendly form."""
        preference = self.persistence.get_user_preference(user_id)
        if preference is None:
            raise KeyError(f"user not found: {user_id}")
        return preference.to_dict()

    def update_user_preference(self, user_id: str, payload: dict) -> dict:
        """Persist a user's delivery preferences in SQLite-backed storage."""
        normalized = {
            "email": payload.get("email"),
            "channels": payload.get("channels", ["web"]),
            "receive_risks": bool(payload.get("receive_risks", True)),
            "receive_tasks": bool(payload.get("receive_tasks", True)),
            "receive_briefings": bool(payload.get("receive_briefings", True)),
            "slack_webhook_url": payload.get("slack_webhook_url"),
            "teams_webhook_url": payload.get("teams_webhook_url"),
            "mobile_endpoint": payload.get("mobile_endpoint"),
        }
        normalized["channels"] = [channel for channel in normalized["channels"] if channel] or ["web"]
        if "web" not in normalized["channels"]:
            # Web remains the guaranteed baseline delivery channel for the UI.
            normalized["channels"].insert(0, "web")
        preference = self.persistence.update_user_preference(user_id, normalized)
        return preference.to_dict()

    def sync_executives_from_gmail(self, user_id: str, payload: dict | None = None) -> dict:
        """Fetch recent Gmail records and merge executive candidates into memory."""
        payload = payload or {}
        max_results = payload.get("max_results")
        query = payload.get("query")
        return self.executive_memory.sync_from_gmail(
            user_id,
            max_results=int(max_results) if max_results else None,
            query=str(query).strip() if query else None,
        )

    def list_executives(self, user_id: str, *, search: str = "", group_id: str | None = None) -> dict:
        return self.executive_memory.list_executives(user_id, search=search, group_id=group_id)

    def list_executive_summaries(self, user_id: str) -> dict:
        summary_generator = None
        try:
            from reasoning_layer.llm.adapter import LLMAdapter

            llm_adapter = LLMAdapter()
            if llm_adapter.is_enabled():
                summary_generator = llm_adapter.generate_executive_memory_summary
        except Exception:
            summary_generator = None
        return self.executive_memory.list_weekly_summaries(user_id, summary_generator=summary_generator)

    def delete_executive_summary(self, user_id: str, summary_id: str) -> None:
        self.executive_memory.delete_weekly_summary(user_id, summary_id)

    def get_executive(self, user_id: str, executive_id: str) -> dict:
        return self.executive_memory.get_executive(user_id, executive_id)

    def update_executive(self, user_id: str, executive_id: str, payload: dict) -> dict:
        return self.executive_memory.update_executive(user_id, executive_id, payload)

    def hide_executive(self, user_id: str, executive_id: str) -> None:
        self.executive_memory.hide_executive(user_id, executive_id)

    def list_executive_groups(self, user_id: str) -> dict:
        return self.executive_memory.list_groups(user_id)

    def create_executive_group(self, user_id: str, payload: dict) -> dict:
        return self.executive_memory.create_group(user_id, payload)

    def update_executive_group(self, user_id: str, group_id: str, payload: dict) -> dict:
        return self.executive_memory.update_group(user_id, group_id, payload)

    def delete_executive_group(self, user_id: str, group_id: str) -> None:
        self.executive_memory.delete_group(user_id, group_id)

    def add_executive_group_member(self, user_id: str, group_id: str, executive_id: str) -> dict:
        return self.executive_memory.add_member(user_id, group_id, executive_id, added_by="manual")

    def remove_executive_group_member(self, user_id: str, group_id: str, executive_id: str) -> None:
        self.executive_memory.remove_member(user_id, group_id, executive_id, removed_by="manual")

    def get_doc_drafts(self) -> dict:
        """Return all pending document drafts for the UI."""
        with self._io_lock:
            drafts = [
                {
                    "id": draft_id,
                    "email_ref": draft.get("email_ref", {}),
                    "matched_docs": draft.get("matched_docs", []),
                    "generated_content": draft.get("generated_content", ""),
                    "created_at": draft.get("created_at", ""),
                    "status": draft.get("status", "pending"),
                }
                for draft_id, draft in self._doc_drafts_store.items()
                if draft.get("status") == "pending"
            ]
            drafts.sort(key=lambda d: d.get("created_at", ""), reverse=True)
            return {"drafts": drafts}

    def get_doc_draft(self, draft_id: str) -> dict:
        """Return a single draft by ID."""
        with self._io_lock:
            draft = self._doc_drafts_store.get(draft_id)
            if not draft:
                raise KeyError(f"Document draft not found: {draft_id}")
            return draft

    def add_doc_draft(self, draft: dict) -> dict:
        """Add a new document draft to the in-memory store."""
        with self._io_lock:
            draft_id = draft.get("id")
            if draft_id:
                self._doc_drafts_store[draft_id] = draft
            return draft

    def confirm_doc_draft(self, draft_id: str, drive_result: dict) -> dict:
        """Mark a draft as confirmed and store the Drive result."""
        with self._io_lock:
            draft = self._doc_drafts_store.get(draft_id)
            if not draft:
                raise KeyError(f"Document draft not found: {draft_id}")
            draft["status"] = "confirmed"
            draft["drive_result"] = drive_result
            return draft

    def reject_doc_draft(self, draft_id: str) -> dict:
        """Mark a draft as rejected."""
        with self._io_lock:
            draft = self._doc_drafts_store.get(draft_id)
            if not draft:
                raise KeyError(f"Document draft not found: {draft_id}")
            draft["status"] = "rejected"
            return draft
