from __future__ import annotations

import json
from dataclasses import dataclass
from urllib import error, request

from common.config import load_output_layer_settings
from common.models import StructuredQuery


@dataclass
class MemoryClientError(Exception):
    message: str
    status_code: int | None = None

    def __str__(self) -> str:
        return self.message


class MemorySearchClient:
    """Call the Memory Layer over HTTP instead of importing its Python runtime."""

    def __init__(self, base_url: str | None = None, timeout_seconds: int | None = None):
        settings = load_output_layer_settings()
        self.base_url = (base_url or settings.memory_api_url).rstrip("/")
        self.timeout_seconds = timeout_seconds or settings.memory_api_timeout_seconds

    def structured_search(self, query: StructuredQuery) -> dict:
        payload = query.to_dict()
        req = request.Request(
            f"{self.base_url}/search/structured",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace").strip()
            suffix = f" {detail}" if detail else ""
            raise MemoryClientError(
                f"Memory search failed with status {exc.code}.{suffix}".strip(),
                status_code=exc.code,
            ) from exc
        except Exception as exc:
            raise MemoryClientError(f"Memory search is unavailable. {exc}") from exc
