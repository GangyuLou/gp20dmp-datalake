"""交付物清单、文本预览与交付包 zip 生成。"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app import config, storage
from app.models import Task

TEXT_EXTS = {".md", ".sql", ".txt", ".xml", ".json", ".yaml", ".yml"}
PREVIEW_LIMIT = 300_000

GROUP_BY_DIR = {
    "01_开通申请": "01 开通申请",
    "02_建表与视图": "02 建表与视图",
    "03_DataWorks包": "03 DataWorks 包",
    "04_工单文案": "04 工单文案",
}
GROUP_BY_FILE = {
    "00_操作指引.md": "00 操作指引",
    "05_待处理清单.md": "05 待处理清单",
    "manifest.json": "其他",
}


def deliver_dir(task_id: str) -> Path:
    return storage.task_dir(task_id) / "out" / "deliver"


def _root_for(task: Task) -> Path:
    base = storage.task_dir(task.id) / "out"
    if task.task_type == "ingest":
        d = base / "deliver"
        return d if d.exists() else base
    return base


def _kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in TEXT_EXTS:
        return "text"
    if ext == ".zip":
        return "zip"
    if ext == ".xlsx":
        return "xlsx"
    if ext == ".docx":
        return "docx"
    return ext.lstrip(".") or "file"


_WORKFLOW_NAME_RE = re.compile(r'<Workflow[^>]*name="([^"]+)"')
_NODE_RE = re.compile(r'<Node\b[^>]*dmObjectType="NODE"')


def _zip_summary(path: Path) -> dict[str, Any]:
    """DataWorks / 项目 zip 摘要：文件数、工作流（名称 + 节点数）。"""
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            workflows: list[dict[str, Any]] = []
            for name in names:
                if name.endswith("workflow.xml"):
                    text = zf.read(name).decode("utf-8", errors="replace")
                    m = _WORKFLOW_NAME_RE.search(text)
                    nodes = len(_NODE_RE.findall(text))
                    workflows.append(
                        {"name": m.group(1) if m else Path(name).parts[-2], "nodes": nodes}
                    )
            return {
                "files": len(names),
                "workflows": workflows,
                "nodes": sum(w["nodes"] for w in workflows),
            }
    except (OSError, zipfile.BadZipFile):
        return {}


def list_deliverables(task: Task) -> list[dict[str, Any]]:
    root = _root_for(task)
    base = storage.task_dir(task.id)
    items: list[dict[str, Any]] = []
    if not root.exists():
        return items
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        if task.task_type != "ingest" and p.name.startswith("交付包_"):
            continue
        rel_root = p.relative_to(root).as_posix()
        rel_task = p.relative_to(base).as_posix()
        parts = rel_root.split("/")
        if len(parts) > 1:
            group = GROUP_BY_DIR.get(parts[0], parts[0])
        else:
            group = GROUP_BY_FILE.get(parts[0], "交付物")
        kind = _kind(p)
        size = p.stat().st_size
        item: dict[str, Any] = {
            "group": group,
            "title": p.name,
            "path": rel_task,
            "kind": kind,
            "size": size,
            "previewable": kind == "text" and size <= PREVIEW_LIMIT,
            "url": f"/tasks/{task.id}/artifacts/{quote(rel_task)}",
            "preview_url": f"/tasks/{task.id}/preview?path={quote(rel_task)}",
            "desc": _describe(p),
        }
        if kind == "zip":
            summary = _zip_summary(p)
            if summary:
                item["zip_summary"] = summary
        items.append(item)
    return items


def _describe(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".zip":
        return "DataWorks / 项目 zip 包"
    if ext == ".docx":
        return "变更说明文档"
    if ext == ".xlsx":
        return "Excel 申请单"
    if ext == ".sql":
        return "SQL 脚本"
    if ext == ".md":
        return "Markdown 说明"
    if ext == ".txt":
        return "文本"
    return ""


def preview_text(task: Task, rel_path: str) -> str:
    base = storage.task_dir(task.id).resolve()
    path = (base / rel_path).resolve()
    if base not in path.parents or not path.is_file():
        raise FileNotFoundError("文件不存在")
    if path.suffix.lower() not in TEXT_EXTS:
        raise ValueError("该文件不支持在线预览，请下载查看")
    data = path.read_bytes()
    if len(data) > PREVIEW_LIMIT:
        data = data[:PREVIEW_LIMIT]
        return data.decode("utf-8", errors="replace") + "\n…（内容过长，仅显示前 300KB）"
    return data.decode("utf-8", errors="replace")


def build_bundle_zip(task: Task) -> Path | None:
    """按当前 deliver 目录（或工具任务 out 目录）即时重打交付包 zip。"""
    from app.builders import zip_builder

    out_dir = storage.task_dir(task.id) / "out"
    root = _root_for(task)
    if not root.exists():
        return None
    files: dict[str, bytes] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        if task.task_type != "ingest" and p.name.startswith("交付包_"):
            continue
        if task.task_type != "ingest" and p.name.startswith("explore_sql") and p.suffix == ".zip":
            continue
        files[p.relative_to(root).as_posix()] = p.read_bytes()
    if not files:
        return None
    if task.task_type != "ingest" and len(files) == 1:
        only = next(iter(files))
        return root / only
    ver = str(task.params.get("package_ver") or "")
    rows = storage.read_json(storage.task_dir(task.id) / "plan" / "rows.json", []) or []
    first_req = next((str(r.get("req_no") or "") for r in rows if r.get("req_no")), "")
    prefix = f"交付包_{first_req}_" if first_req else "交付包_"
    name = f"{prefix}{ver}.zip" if ver else f"{prefix}{task.id}.zip"
    return zip_builder.write_zip(out_dir / name, files)
