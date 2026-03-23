from __future__ import annotations

from dataclasses import dataclass

from input_layer.connectors.base import ConnectorError


@dataclass
class FetchWorker:
    def fetch(self, connector, cursor: str | None = None) -> list[dict]:
        try:
            return connector.fetch_records(cursor)
        except ConnectorError:
            raise

