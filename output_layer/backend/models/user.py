from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class UserPreference:
    user_id: str
    email: str | None = None
    channels: list[str] = field(default_factory=lambda: ["web"])
    receive_risks: bool = True
    receive_tasks: bool = True
    receive_briefings: bool = True
    slack_webhook_url: str | None = None
    teams_webhook_url: str | None = None
    mobile_endpoint: str | None = None
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict) -> "UserPreference":
        return cls(
            user_id=payload.get("user_id", ""),
            email=payload.get("email"),
            channels=list(payload.get("channels", ["web"])),
            receive_risks=bool(payload.get("receive_risks", True)),
            receive_tasks=bool(payload.get("receive_tasks", True)),
            receive_briefings=bool(payload.get("receive_briefings", True)),
            slack_webhook_url=payload.get("slack_webhook_url"),
            teams_webhook_url=payload.get("teams_webhook_url"),
            mobile_endpoint=payload.get("mobile_endpoint"),
            created_at=payload.get("created_at", ""),
            updated_at=payload.get("updated_at", ""),
        )
