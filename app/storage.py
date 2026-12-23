"""SQLite 存储与任务目录管理。"""
from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from app import config
from app.models import Task


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    config.ensure_dirs()
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    config.ensure_dirs()
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                task_type TEXT NOT NULL,
                status TEXT NOT NULL,
                doc_hash TEXT DEFAULT '',
                tables_cfg_sha256 TEXT DEFAULT '',
                perm_ticket TEXT DEFAULT '',
                net_ticket TEXT DEFAULT '',
                proj_ticket TEXT DEFAULT '',
                datasource_ready INTEGER DEFAULT 0,
                artifacts TEXT DEFAULT '[]',
                errors TEXT DEFAULT '[]',
                params TEXT DEFAULT '{}',
                needs_input TEXT DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS doc_cache (
                doc_hash TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (doc_hash, kind)
            );
            """
        )


def task_dir(task_id: str) -> Path:
    d = config.DATA_DIR / task_id
    for sub in ("input", "plan", "apply", "tables_cfg", "rows", "out"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def _row_to_task(row: sqlite3.Row) -> Task:
    return Task(
        id=row["id"],
        task_type=row["task_type"],
        status=row["status"],
        doc_hash=row["doc_hash"] or "",
        tables_cfg_sha256=row["tables_cfg_sha256"] or "",
        perm_ticket=row["perm_ticket"] or "",
        net_ticket=row["net_ticket"] or "",
        proj_ticket=row["proj_ticket"] or "",
        datasource_ready=bool(row["datasource_ready"]),
        artifacts=json.loads(row["artifacts"] or "[]"),
        errors=json.loads(row["errors"] or "[]"),
        params=json.loads(row["params"] or "{}"),
        needs_input=json.loads(row["needs_input"] or "[]"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def create_task(
    task_id: str,
    task_type: str,
    params: dict[str, Any] | None = None,
    doc_hash: str = "",
) -> Task:
    ts = now_iso()
    params = params or {}
    with _connect() as conn:
        conn.execute(
            "INSERT INTO tasks (id, task_type, status, doc_hash, params, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                task_type,
                config.STATUS_PROCESSING,
                doc_hash,
                json.dumps(params, ensure_ascii=False),
                ts,
                ts,
            ),
        )
    task_dir(task_id)
    return get_task(task_id)


def get_task(task_id: str) -> Task | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return _row_to_task(row) if row else None


def list_tasks(limit: int = 100) -> list[Task]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM tasks ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [_row_to_task(r) for r in rows]


def delete_task(task_id: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    d = config.DATA_DIR / task_id
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


_JSON_FIELDS = {"artifacts", "errors", "params", "needs_input"}


def update_task(task_id: str, **fields: Any) -> None:
    if not fields:
        return
    cols, values = [], []
    for key, value in fields.items():
        if key in _JSON_FIELDS:
            value = json.dumps(value, ensure_ascii=False, default=str)
        elif key == "datasource_ready":
            value = 1 if value else 0
        cols.append(f"{key} = ?")
        values.append(value)
    cols.append("updated_at = ?")
    values.append(now_iso())
    values.append(task_id)
    with _connect() as conn:
        conn.execute(f"UPDATE tasks SET {', '.join(cols)} WHERE id = ?", values)


def set_status(task_id: str, status: str, *, errors: list[str] | None = None) -> None:
    fields: dict[str, Any] = {"status": status}
    if errors is not None:
        fields["errors"] = errors
    update_task(task_id, **fields)


def update_params(task_id: str, **extra: Any) -> None:
    task = get_task(task_id)
    if not task:
        return
    params = dict(task.params)
    params.update(extra)
    update_task(task_id, params=params)


def get_phase(task_id: str) -> str:
    task = get_task(task_id)
    return str(task.params.get("phase", "parse")) if task else "parse"


def save_doc_cache(doc_hash: str, kind: str, payload: Any) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO doc_cache (doc_hash, kind, payload, created_at) VALUES (?, ?, ?, ?)",
            (doc_hash, kind, json.dumps(payload, ensure_ascii=False, default=str), now_iso()),
        )


def load_doc_cache(doc_hash: str, kind: str) -> Any | None:
    if not doc_hash:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT payload FROM doc_cache WHERE doc_hash = ? AND kind = ?",
            (doc_hash, kind),
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def clear_doc_cache(kind: str | None = None) -> None:
    with _connect() as conn:
        if kind:
            conn.execute("DELETE FROM doc_cache WHERE kind = ?", (kind,))
        else:
            conn.execute("DELETE FROM doc_cache")


def add_artifact(task_id: str, name: str, path: str, kind: str = "file") -> None:
    task = get_task(task_id)
    if not task:
        return
    artifacts = [a for a in task.artifacts if a.get("name") != name]
    artifacts.append({"name": name, "path": path, "kind": kind})
    update_task(task_id, artifacts=artifacts)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
