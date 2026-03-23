"""Coordinator for the unified credential center used by input connectors."""

from __future__ import annotations

from dataclasses import dataclass, field

from input_layer.auth.credential_store import CredentialStore
from input_layer.auth.providers import AuthContext, default_provider_registry
from input_layer.connectors.base import ConnectorError


@dataclass
class AuthManager:
    """Validate, refresh, and record connector credentials through provider adapters."""
    credential_store: CredentialStore = field(default_factory=CredentialStore)
    providers: dict = field(default_factory=default_provider_registry)

    def prepare_connector(self, connector):
        """Attach a fresh auth context to a connector before fetching any records."""
        if connector.config.get("auth_valid", True) is False:
            raise ConnectorError(f"{connector.name} credentials are invalid")

        provider = self.providers.get(connector.name)
        if provider is None or not provider.is_configured(connector):
            return connector

        existing_record = self.credential_store.get(connector.name)
        try:
            context = provider.prepare(connector, existing_record)
        except ConnectorError as exc:
            self._record_failure(connector.name, provider, connector, str(exc))
            raise

        self._apply_context(connector, context)
        self.credential_store.save_auth_context(context)
        return connector

    def validate_connector(self, connector) -> bool:
        """Run the normal preparation flow and surface a boolean-style result."""
        self.prepare_connector(connector)
        return True

    def refresh_if_needed(self, connector) -> None:
        """Refresh connector credentials when the selected provider requires it."""
        self.prepare_connector(connector)

    def _apply_context(self, connector, context: AuthContext) -> None:
        """Copy normalized auth state into connector config for downstream consumers."""
        connector.config["auth_context"] = context.to_record()
        connector.config["credential_type"] = context.credential_type
        connector.config["credential_ref"] = context.credential_ref
        connector.config["auth_status"] = context.status
        connector.config["last_validated_at"] = context.last_validated_at
        connector.config["last_auth_error"] = context.last_error
        if context.access_token is not None:
            connector.config["access_token"] = context.access_token
        if context.refresh_token is not None:
            connector.config["refresh_token"] = context.refresh_token
        if context.expires_at is not None:
            connector.config["expires_at"] = context.expires_at

    def _record_failure(self, integration_id: str, provider, connector, error_message: str) -> None:
        """Persist a failed validation attempt without treating the database as a secret store."""
        credential_ref = (
            connector.config.get("token_file")
            or connector.config.get("service_account_file")
            or ("env:ASANA_ACCESS_TOKEN" if connector.config.get("access_token") else None)
        )
        self.credential_store.record_status(
            integration_id=integration_id,
            credential_type=getattr(provider, "credential_type", "unknown"),
            credential_ref=str(credential_ref) if credential_ref else None,
            status="invalid",
            last_error=error_message,
        )
