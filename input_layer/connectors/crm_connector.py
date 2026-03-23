from __future__ import annotations

from typing import Callable

from .base import BaseConnector, ConnectorError


class CRMConnector(BaseConnector):
    def __init__(self, provider: Callable[[str | None], list[dict]] | None = None, **config):
        super().__init__(name="crm", source_category="crm", config=config)
        self.provider = provider

    def fetch_records(self, cursor: str | None = None) -> list[dict]:
        if self.config.get("auth_valid", True) is False:
            raise ConnectorError("crm credentials are invalid")
        if self.provider is None:
            return list(self.config.get("records", []))
        return list(self.provider(cursor))
