from __future__ import annotations

import pytest

from app import config, storage


@pytest.fixture
def isolated_data(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "CACHE_DIR", data_dir / "cache")
    monkeypatch.setattr(config, "DB_PATH", data_dir / "app.db")
    monkeypatch.setattr(config, "ENABLE_FULL_DI", False)
    monkeypatch.setattr(config, "ENABLE_REPORT", False)
    monkeypatch.setattr(config, "ENABLE_DEV_TABLES", False)
    storage.init_db()
    yield data_dir
