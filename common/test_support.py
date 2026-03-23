from __future__ import annotations

import sqlite3
import shutil
import time
from contextlib import closing

from common.bus import reset_bus
from common.config import load_runtime_settings
from common.constants import DATA_DIR


def reset_runtime_state() -> None:
    reset_bus(recreate=True)
    _clear_runtime_cache()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    output_dir = DATA_DIR / "output"
    if output_dir.exists():
        shutil.rmtree(output_dir, ignore_errors=True)
    chroma_dir = DATA_DIR / "chromadb"
    if chroma_dir.exists():
        shutil.rmtree(chroma_dir, ignore_errors=True)
    for json_file in DATA_DIR.glob("*.json"):
        for _ in range(3):
            try:
                json_file.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.05)
    for db_path in DATA_DIR.glob("*.db"):
        if db_path.name == "memory.db":
            with closing(sqlite3.connect(str(db_path))) as connection:
                cursor = connection.cursor()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
                for (table_name,) in cursor.fetchall():
                    if table_name.startswith("sqlite_"):
                        continue
                    cursor.execute(f"DELETE FROM {table_name}")
                connection.commit()
        else:
            for _ in range(3):
                try:
                    db_path.unlink(missing_ok=True)
                    break
                except PermissionError:
                    time.sleep(0.05)


def _clear_runtime_cache() -> None:
    """Remove Redis-backed query cache state so tests do not reuse stale hits."""
    settings = load_runtime_settings()
    if not settings.redis_url:
        return
    try:
        import redis

        client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        cursor = "0"
        while True:
            cursor, keys = client.scan(cursor=cursor, match="memory_cache:*", count=100)
            if keys:
                client.delete(*keys)
            if cursor in {0, "0"}:
                break
    except Exception:
        return
