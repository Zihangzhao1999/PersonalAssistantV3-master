from __future__ import annotations

from pathlib import Path

from .base import BaseConnector


class LocalDirectoryConnector(BaseConnector):
    def __init__(self, directory: str, **config):
        super().__init__(name="local_docs", source_category="document", config=config)
        self.directory = Path(directory)

    def fetch_records(self, cursor: str | None = None) -> list[dict]:
        records = []
        if not self.directory.exists():
            return records
        for path in sorted(self.directory.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".txt", ".md", ".log", ".json"}:
                continue
            records.append(
                {
                    "file_id": str(path.relative_to(self.directory)),
                    "file_name": path.name,
                    "owner": self.config.get("owner", "local-user"),
                    "created_time": path.stat().st_ctime,
                    "modified_time": path.stat().st_mtime,
                    "file_type": path.suffix.lower().lstrip("."),
                    "text": path.read_text(encoding="utf-8"),
                }
            )
        return records

