from __future__ import annotations

from dataclasses import dataclass, field

from common.utils import utc_now
from input_layer.auth.providers import AuthContext
from input_layer.storage.database import InputLayerDatabase


@dataclass
class CredentialStore:
    database: InputLayerDatabase = field(default_factory=InputLayerDatabase)

    def upsert(
        self,
        integration_id: str,
        access_token: str | None = None,
        refresh_token: str | None = None,
        expires_at: str | None = None,
        credential_type: str | None = None,
        credential_ref: str | None = None,
        status: str | None = None,
        last_validated_at: str | None = None,
        last_error: str | None = None,
        updated_at: str | None = None,
    ) -> None:
        self.database.upsert_credential(
            integration_id=integration_id,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            credential_type=credential_type,
            credential_ref=credential_ref,
            status=status,
            last_validated_at=last_validated_at,
            last_error=last_error,
            updated_at=updated_at,
        )

    def get(self, integration_id: str) -> dict | None:
        return self.database.get_credential(integration_id)

    def all(self) -> list[dict]:
        return self.database.list_credentials()

    def save_auth_context(self, context: AuthContext) -> None:
        payload = context.to_record()
        self.upsert(
            integration_id=payload["integration_id"],
            access_token=payload.get("access_token"),
            refresh_token=payload.get("refresh_token"),
            expires_at=payload.get("expires_at"),
            credential_type=payload.get("credential_type"),
            credential_ref=payload.get("credential_ref"),
            status=payload.get("status"),
            last_validated_at=payload.get("last_validated_at"),
            last_error=payload.get("last_error"),
            updated_at=payload.get("updated_at"),
        )

    def record_status(
        self,
        integration_id: str,
        credential_type: str | None,
        credential_ref: str | None,
        status: str,
        last_error: str | None = None,
        access_token: str | None = None,
        refresh_token: str | None = None,
        expires_at: str | None = None,
    ) -> None:
        self.upsert(
            integration_id=integration_id,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            credential_type=credential_type,
            credential_ref=credential_ref,
            status=status,
            last_validated_at=None if status == "missing" else utc_now().isoformat(),
            last_error=last_error,
        )
