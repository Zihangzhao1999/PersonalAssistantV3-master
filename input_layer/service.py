"""High-level orchestration for authentication, fetching, normalization, and publication."""

from __future__ import annotations

from dataclasses import dataclass, field

from common.models import OrganizationalEvent
from input_layer.auth.auth_manager import AuthManager
from input_layer.connectors.base import ConnectorError
from input_layer.fetch_engine.fetch_manager import FetchManager

from .processing.deduplicator import Deduplicator
from .processing.event_builder import EventBuilder
from .processing.normalizer import Normalizer
from .pipeline.publisher import EventPublisher
from .sync_engine.sync_manager import SyncManager


@dataclass
class InputLayerService:
    """Coordinate one input sync cycle across all configured connectors."""
    connectors: list
    auth_manager: AuthManager = field(default_factory=AuthManager)
    fetch_manager: FetchManager = field(default_factory=FetchManager)
    sync_manager: SyncManager = field(default_factory=SyncManager)
    normalizer: Normalizer = field(default_factory=Normalizer)
    deduplicator: Deduplicator = field(default_factory=Deduplicator)
    builder: EventBuilder = field(default_factory=EventBuilder)
    publisher: EventPublisher = field(default_factory=EventPublisher)
    last_errors: list[dict[str, str]] = field(default_factory=list)
    last_connector_runs: list[dict[str, object]] = field(default_factory=list)

    def sync_once(self) -> list[OrganizationalEvent]:
        """Fetch every source once and publish de-duplicated organizational events."""
        published = []
        self.last_errors = []
        self.last_connector_runs = []
        for connector in self.connectors:
            connector_run = {
                "connector": connector.name,
                "status": "pending",
                "fetched_count": 0,
                "filtered_count": 0,
                "published_count": 0,
                "error": None,
            }
            if not self._is_connector_configured(connector):
                connector_run["status"] = "not_configured"
                self.last_connector_runs.append(connector_run)
                continue
            try:
                # Prepare connector credentials before any network call so each source
                # can use the shared auth center and record validation state.
                connector = self.auth_manager.prepare_connector(connector)
                records, cursor_recovered = self._fetch_records(connector)
                connector_run["fetched_count"] = len(records)
                filtered_records = self.sync_manager.filter_records(connector.name, records)
                connector_run["filtered_count"] = len(filtered_records)
            except (ConnectorError, TimeoutError) as exc:
                self.last_errors.append({"connector": connector.name, "error": str(exc)})
                connector_run["status"] = "failed"
                connector_run["error"] = str(exc)
                self.last_connector_runs.append(connector_run)
                continue
            if cursor_recovered:
                connector_run["cursor_reset"] = True
            published_count = 0
            for record in filtered_records:
                normalized = self.normalizer.normalize(connector.name, connector.source_category, record)
                if self.deduplicator.is_duplicate(normalized.dedupe_key):
                    continue
                # Events are only built after normalization and dedupe so downstream
                # layers never see connector-specific payloads or repeated content.
                event = self.builder.build(normalized)
                self.publisher.publish(event)
                self.deduplicator.remember(normalized.dedupe_key)
                published.append(event)
                published_count += 1
            connector_run["published_count"] = published_count
            if not records:
                connector_run["status"] = "no_new_data"
            elif records and not filtered_records:
                connector_run["status"] = "filtered_by_cursor"
            elif filtered_records and published_count == 0:
                connector_run["status"] = "duplicates_only"
            else:
                connector_run["status"] = "published"
            self.sync_manager.commit(connector.name, records)
            self.last_connector_runs.append(connector_run)
        return published

    def _fetch_records(self, connector) -> tuple[list[dict], bool]:
        """Fetch with a one-time cursor reset for integrations whose upstream cursors can expire."""
        cursor = self.sync_manager.get_cursor(connector.name)
        try:
            return self.fetch_manager.fetch(connector, cursor), False
        except ConnectorError as exc:
            if not self._should_retry_without_cursor(connector.name, cursor, exc):
                raise
            self.sync_manager.reset_integrations([connector.name])
            return self.fetch_manager.fetch(connector, None), True

    def _should_retry_without_cursor(self, connector_name: str, cursor: str | None, exc: ConnectorError) -> bool:
        """Recover once when Gmail or Asana reject a previously stored pagination token."""
        if not cursor or connector_name not in {"gmail", "asana"}:
            return False
        message = str(exc).lower()
        if connector_name == "gmail":
            return "invalid pagetoken" in message or "invalid page token" in message
        if connector_name == "asana":
            return "pagination token is invalid" in message or "offset: your pagination token is invalid" in message
        return False

    def _is_connector_configured(self, connector) -> bool:
        """Detect connectors that are intentionally left empty in the formal stack."""
        if connector.name == "gmail":
            return bool(
                getattr(connector, "provider", None) is not None
                or connector.config.get("client_secret_file")
                and connector.config.get("token_file")
                or connector.config.get("messages")
            )
        if connector.name == "asana":
            return bool(
                getattr(connector, "provider", None) is not None
                or connector.config.get("access_token")
                and connector.config.get("project_gid")
                or connector.config.get("tasks")
            )
        if connector.name == "google_drive":
            return bool(
                getattr(connector, "provider", None) is not None
                or connector.config.get("client_secret_file") and connector.config.get("token_file")
            )
        if connector.name == "rss":
            return bool(
                connector.feed_provider is not None
                or connector.config.get("feed_xml")
                or connector.config.get("feed_urls")
            )
        return True
