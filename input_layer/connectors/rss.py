from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib import error, parse, request
from typing import Callable

from .base import BaseConnector, ConnectorError


class RSSConnector(BaseConnector):
    def __init__(self, feed_provider: Callable[[], str] | None = None, **config):
        super().__init__(name="rss", source_category="network", config=config)
        self.feed_provider = feed_provider

    def fetch_records(self, cursor: str | None = None) -> list[dict]:
        if self.config.get("auth_valid", True) is False:
            raise ConnectorError("rss feed is unavailable")
        if self.feed_provider is not None:
            return self._fetch_from_provider(self.feed_provider, cursor)
        xml_payload = self.config.get("feed_xml", "")
        if not xml_payload:
            return []
        return _parse_feed_xml(xml_payload, self.config.get("feed_name", "rss"))

    def _fetch_from_provider(self, provider, cursor: str | None) -> list[dict]:
        if callable(provider):
            payload = provider()
            if isinstance(payload, list):
                return list(payload)
            if isinstance(payload, str):
                if not payload:
                    return []
                return _parse_feed_xml(payload, self.config.get("feed_name", "rss"))
            return []
        if hasattr(provider, "fetch_records"):
            return list(provider.fetch_records(cursor=cursor))
        raise ConnectorError("rss provider does not support the expected interface")


class RSSURLProvider:
    """Fetch one or more RSS/Atom feeds over HTTP and normalize them for the connector."""

    def __init__(self, feed_urls: list[str], timeout_seconds: int = 15, max_items_per_feed: int = 10):
        self.feed_urls = [url.strip() for url in feed_urls if url and url.strip()]
        self.timeout_seconds = timeout_seconds
        self.max_items_per_feed = max_items_per_feed

    def fetch_records(self, cursor: str | None = None) -> list[dict]:
        del cursor
        records: list[dict] = []
        errors: list[str] = []
        for feed_url in self.feed_urls:
            try:
                xml_payload = self._fetch_feed_xml(feed_url)
                feed_records = _parse_feed_xml(xml_payload, _feed_name_from_url(feed_url))
                # Keep each feed bounded so one noisy source cannot dominate the network input.
                records.extend(feed_records[: self.max_items_per_feed])
            except ConnectorError as exc:
                errors.append(str(exc))
        if records:
            return records
        if errors:
            raise ConnectorError("; ".join(errors))
        return []

    def _fetch_feed_xml(self, feed_url: str) -> str:
        req = request.Request(feed_url, headers={"User-Agent": "agent-analysis/1.0"}, method="GET")
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as response:
                payload = response.read()
        except error.HTTPError as exc:
            raise ConnectorError(f"rss feed request failed for {feed_url}: {exc.code} {exc.reason}") from exc
        except error.URLError as exc:
            raise ConnectorError(f"failed to reach rss feed {feed_url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ConnectorError(f"rss feed request timed out for {feed_url}") from exc
        return payload.decode("utf-8", errors="ignore")


def _parse_feed_xml(xml_payload: str, feed_name: str) -> list[dict]:
    try:
        root = ET.fromstring(xml_payload)
    except ET.ParseError as exc:
        raise ConnectorError(f"rss feed returned invalid xml for {feed_name}: {exc}") from exc

    channel_title = root.findtext(".//channel/title", default="").strip()
    source_name = channel_title or feed_name or "rss"
    records = []
    for item in root.findall(".//item"):
        records.append(
            {
                "title": item.findtext("title", default=""),
                "summary": item.findtext("description", default=""),
                "link": item.findtext("link", default=""),
                "published_time": item.findtext("pubDate", default=""),
                "source": source_name,
            }
        )
    return records


def _feed_name_from_url(feed_url: str) -> str:
    parsed = parse.urlparse(feed_url)
    if parsed.netloc:
        return parsed.netloc
    return "rss"
