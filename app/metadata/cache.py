"""元数据缓存：按查询键保存快照并记录查询时间。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app import config


def cache_key(
    database_type: str,
    database_name: str,
    schema_name: str,
    table_name: str,
) -> str:
    return f"{database_type}|{database_name}|{schema_name}|{table_name}".lower()


class MetadataCache:
    def __init__(self, path: Path | None = None):
        self.path = path or (config.CACHE_DIR / "metadata_cache.json")
        self._data: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                self._data = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

    def get(self, key: str) -> dict[str, Any] | None:
        return self._data.get(key)

    def set(self, key: str, record: dict[str, Any], queried_at: str | None = None) -> None:
        self._data[key] = {
            "queried_at": queried_at or datetime.now().isoformat(timespec="seconds"),
            "record": record,
        }
        self.save()

    def clear(self) -> None:
        self._data = {}
        self.save()
