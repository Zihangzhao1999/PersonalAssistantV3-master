from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _parse_json_with_recovery(text: str):
    stripped = text.lstrip()
    if not stripped:
        raise json.JSONDecodeError("empty payload", text, 0)
    decoder = json.JSONDecoder()
    payload, end_index = decoder.raw_decode(stripped)
    trailing = stripped[end_index:].strip()
    return payload, bool(trailing)


def read_json_file(path: Path, default):
    if not path.exists():
        return default
    try:
        raw = path.read_bytes()
    except OSError:
        return default
    if not raw.strip():
        return default

    attempted_encodings = ["utf-8", "utf-8-sig", "cp1252", "latin-1", "gbk"]
    for encoding in attempted_encodings:
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        try:
            payload, had_trailing = _parse_json_with_recovery(text)
        except json.JSONDecodeError:
            continue
        if encoding != "utf-8" or had_trailing:
            try:
                write_json_file(path, payload)
            except OSError:
                pass
        return payload
    return default


def write_json_file(path: Path, payload) -> None:
    ensure_directory(path.parent)
    fd, temp_path = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        try:
            for attempt in range(3):
                try:
                    os.replace(temp_path, path)
                    break
                except PermissionError:
                    if attempt == 2:
                        raise
                    time.sleep(0.1)
        except PermissionError:
            with path.open("w", encoding="utf-8", newline="") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            os.remove(temp_path)
    except Exception:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise


def sanitize_text(text: str) -> str:
    if not isinstance(text, str):
        text = str(text)
    return text.encode("utf-8", errors="ignore").decode("utf-8", errors="ignore")


def stable_hash(text: str) -> str:
    return hashlib.sha256(sanitize_text(text).encode("utf-8")).hexdigest()


def stable_event_id(prefix: str, payload: str) -> str:
    return f"{prefix}_{stable_hash(payload)[:16]}"


def tokenize(text: str) -> list[str]:
    return re.findall(r"[\w@.-]+", sanitize_text(text).lower())


def cosine_similarity(left: Iterable[float], right: Iterable[float]) -> float:
    left_values = list(left)
    right_values = list(right)
    numerator = sum(a * b for a, b in zip(left_values, right_values))
    left_norm = math.sqrt(sum(a * a for a in left_values))
    right_norm = math.sqrt(sum(b * b for b in right_values))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return numerator / (left_norm * right_norm)


def contains_chinese(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def parse_datetime(value: str | datetime | None) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if not value:
        return utc_now()
    cleaned = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        for pattern in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
            try:
                parsed = datetime.strptime(value, pattern)
                break
            except ValueError:
                continue
        else:
            return utc_now()
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
