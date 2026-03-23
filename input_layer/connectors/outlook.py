from __future__ import annotations

from typing import Callable

from .base import BaseConnector, ConnectorError


class OutlookConnector(BaseConnector):
    def __init__(self, provider: Callable[[str | None], list[dict]] | None = None, **config):
        super().__init__(name="outlook", source_category="email", config=config)
        self.provider = provider

    def fetch_records(self, cursor: str | None = None) -> list[dict]:
        if self.config.get("auth_valid", True) is False:
            raise ConnectorError("outlook credentials are invalid")
        if self.provider is None:
            return list(self.config.get("messages", []))
        return list(self.provider(cursor))
