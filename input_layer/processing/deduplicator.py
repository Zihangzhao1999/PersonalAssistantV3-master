from __future__ import annotations

from pathlib import Path

from common.constants import DATA_DIR
from common.utils import read_json_file, write_json_file


class Deduplicator:
    def __init__(self, state_path: Path | None = None):
        self.state_path = state_path or (DATA_DIR / "input_dedup.json")
        self.state = set(read_json_file(self.state_path, []))

    def is_duplicate(self, dedupe_key: str) -> bool:
        return dedupe_key in self.state

    def remember(self, dedupe_key: str) -> None:
        self.state.add(dedupe_key)
        write_json_file(self.state_path, sorted(self.state))

