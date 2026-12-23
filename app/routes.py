"""FastAPI 路由：页面 + JSON API。

长任务全部在后台线程执行，路由只做校验、落盘、入队并返回。
"""
from __future__ import annotations

import io
import uuid
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

import xlsxwriter
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.templating import Jinja2Templates

from app import config, pipeline, storage
from app.services import deliverables as deliverables_service
from app.services import rowview

router = APIRouter()
templates = Jinja2Templates(directory=str(config.TEMPLATES_DIR))

TASK_TYPE_LABELS = {
    "ingest": "需求入湖",
    "view_merge": "合并视图",
    "weekly_reextract": "周重抽节点",
    "explore": "入湖探查 SQL",
}

STATUS_TEXT = {
    config.STATUS_PROCESSING: "处理中",
    config.STATUS_REVIEW: "已生成（待复核）",
    config.STATUS_READY: "已生成",
    config.STATUS_FAILED: "处理失败",
}

ROW_TEXT = {
    config.ROW_OK: "自动完成",
    config.ROW_ASSUMED: "系统推定",
    config.ROW_SKIPPED: "未生成",
    config.ROW_EDITED: "已修改",
}

TEMPLATE_HEADERS = [
    "CIMS源系统中文名",
    "CIMS英文简称",
    "入湖环境",
    "入湖方式",
    "数据库类型",
    "生产database",
    "生产schema",
    "源表名",
    "物理主键",
    "时间戳字段",
    "增量条件",
    "生产主库ip:port",
    "生产备库或副本ip:port",
    "测试database或OB集群:OB租户名",
    "测试schema（Mysql、MongoDB不填）",
    "测试库ip:port",
    "需求提出人",
    "备注",
    "生产建表user",
    "源端联系人",
]


def _wants_json(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    if "application/json" in accept or request.query_params.get("format") == "json":
        return True
    return request.headers.get("content-type", "").startswith("application/json")


def _get_task_or_404(task_id: str):
    task = storage.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


def _task_datetime(task):
    from datetime import datetime

    try:
        return datetime.fromisoformat(task.created_at)
    except (TypeError, ValueError):
        return datetime.now()


def _task_name(task) -> str:
    name = str(task.params.get("display_name") or "")
    if name:
        return name
    files = task.params.get("filenames") or []
    if files:
        return str(files[0])
    return f"{TASK_TYPE_LABELS.get(task.task_type, task.task_type)} #{task.id[:6]}"


def _counts_for(task) -> dict[str, int]:
    counts = task.params.get("counts")
    if isinstance(counts, dict):
        return {
            "ok": int(counts.get("ok", 0)),
            "assumed": int(counts.get("assumed", 0)),
            "skipped": int(counts.get("skipped", 0)),
            "edited": int(counts.get("edited", 0)),
            "review_count": int(counts.get("review_count", 0)),
        }
    rows = storage.read_json(storage.task_dir(task.id) / "plan" / "rows.json", []) or []
    if rows:
        return rowview.count_states(rows)
    return {"ok": 0, "assumed": 0, "skipped": 0, "edited": 0, "review_count": 0}


def _legacy_status(task) -> bool:
    return task.status not in (
        config.STATUS_PROCESSING,
        config.STATUS_REVIEW,
        config.STATUS_READY,
        config.STATUS_FAILED,
    )


def _display_status(task) -> str:
    if _legacy_status(task):
        return config.STATUS_FAILED if task.status == "failed" else config.STATUS_READY
    return task.status


def _status_sentence(task) -> str:
    counts = _counts_for(task)
    if _legacy_status(task):
        return f"旧版本任务（{task.status}），建议重新上传需求文档生成新版交付包"
    if task.status == config.STATUS_PROCESSING:
        label = str(task.params.get("phase_label") or "处理中")
        pct = task.params.get("percent", 0)
        return f"{label} · {pct}%"
    if task.status == config.STATUS_REVIEW:
        parts = []
        if counts["assumed"]:
            parts.append(f"{counts['assumed']} 项系统推定")
        if counts["skipped"]:
            parts.append(f"{counts['skipped']} 行未生成")
        detail = "、".join(parts) or "待复核"
        return f"已生成，{detail}"
    if task.status == config.STATUS_READY:
        return "已生成，全部就绪"
    if task.status == config.STATUS_FAILED:
        err = (task.errors or [""])[0]
        return f"处理失败：{err[:80]}" if err else "处理失败"
    return task.status


def _status_payload(task) -> dict[str, Any]:
    counts = _counts_for(task)
    return {
        "id": task.id,
        "task_type": task.task_type,
        "task_type_label": TASK_TYPE_LABELS.get(task.task_type, task.task_type),
        "status": _display_status(task),
        "status_text": STATUS_TEXT.get(_display_status(task), task.status),
        "status_sentence": _status_sentence(task),
        "legacy_status": task.status if _legacy_status(task) else "",
        "phase": str(task.params.get("phase") or ""),
        "phase_label": str(task.params.get("phase_label") or ""),
        "percent": int(task.params.get("percent") or 0),
        "counts": counts,
        "review_count": counts["review_count"],
        "message": str(task.params.get("message") or ""),
        "error": (task.errors or [""])[0] if task.errors else "",
        "dirty": bool(task.params.get("dirty")),
        "cfg_source": str(task.params.get("cfg_source") or ""),
        "warnings": list(task.params.get("warnings") or []),
        "provision_items": task.params.get("provision_items") or [],
        "tickets": {
            "perm_ticket": task.perm_ticket,
            "net_ticket": task.net_ticket,
            "proj_ticket": task.proj_ticket,
        },
        "deliverables_ready": bool(
            task.status in (config.STATUS_READY, config.STATUS_REVIEW)
            or _deliver_root_has_files(task)
        ),
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def _deliver_root_has_files(task) -> bool:
    root = deliverables_service.deliver_dir(task.id) if task.task_type == "ingest" else (
        storage.task_dir(task.id) / "out"
    )
    return root.exists() and any(p.is_file() for p in root.rglob("*"))


def _task_card(task) -> dict[str, Any]:
    counts = _counts_for(task)
    return {
        "id": task.id,
        "name": _task_name(task),
        "task_type": task.task_type,
        "task_type_label": TASK_TYPE_LABELS.get(task.task_type, task.task_type),
        "status": _display_status(task),
        "status_text": STATUS_TEXT.get(_display_status(task), task.status),
        "status_sentence": _status_sentence(task),
        "review_count": counts["review_count"],
        "created_at": task.created_at,
        "downloadable": task.status in (config.STATUS_READY, config.STATUS_REVIEW),
    }


def _not_ready(request: Request, task_id: str, message: str):
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(f"/tasks/{task_id}?notice={quote(message)}", status_code=303)
    raise HTTPException(status_code=404, detail=message)


# ---------- 页面 ----------
@router.get("/", response_class=HTMLResponse)
def index(request: Request):
    tasks = storage.list_tasks(limit=8)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "task_cards": [_task_card(t) for t in tasks],
            "task_types": config.TASK_TYPES,
            "tool_task_types": config.TOOL_TASK_TYPES,
        },
    )


@router.get("/tasks", response_class=HTMLResponse)
def tasks_page(request: Request):
    tasks = storage.list_tasks(limit=200)
    return templates.TemplateResponse(
        request=request,
        name="tasks.html",
        context={"task_cards": [_task_card(t) for t in tasks]},
    )


@router.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_page(request: Request, task_id: str):
    task = _get_task_or_404(task_id)
    if _wants_json(request):
        return JSONResponse(_status_payload(task))
    return templates.TemplateResponse(
        request=request,
        name="task.html",
        context={
            "task": task,
            "task_name": _task_name(task),
            "status_payload": _status_payload(task),
            "task_type": task.task_type,
            "task_type_label": TASK_TYPE_LABELS.get(task.task_type, task.task_type),
            "is_ingest": task.task_type == "ingest",
            "params": task.params,
            "notice": request.query_params.get("notice", ""),
            "row_labels": ROW_TEXT,
            "status_labels": STATUS_TEXT,
        },
    )


@router.get("/template.xlsx")
def download_template():
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet("需求")
    ws.write_row(0, 0, TEMPLATE_HEADERS)
    ws.set_column(0, len(TEMPLATE_HEADERS) - 1, 18)
    wb.close()
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename=\"template.xlsx\"; filename*=UTF-8''"
            + quote("需求文档模板.xlsx")
        },
    )


# ---------- 任务创建 ----------
@router.post("/tasks")
async def create_task(
    request: Request,
    task_type: str = Form("ingest"),
    files: list[UploadFile] | None = File(default=None),
    v_source_table_list: str = Form(""),
    v_system_list: str = Form(""),
    table_list: str = Form(""),
    ver: str = Form(""),
    explore_tables: str = Form(""),
    system_list: str = Form(""),
    project_express: str = Form(""),
    table_express: str = Form(""),
):
    if task_type not in config.TASK_TYPES:
        raise HTTPException(
            status_code=400,
            detail="未知任务类型：请上传需求文档（ingest），或使用工具箱（合并视图 / 周重抽 / 探查 SQL）",
        )
    params: dict[str, Any] = {
        "v_source_table_list": v_source_table_list,
        "v_system_list": v_system_list,
        "table_list": table_list or explore_tables,
        "ver": ver,
        "system_list": system_list,
        "project_express": project_express,
        "table_express": table_express,
        "warnings": [],
    }
    task_id = uuid.uuid4().hex[:12]
    storage.create_task(task_id, task_type, params)
    input_dir = storage.task_dir(task_id) / "input"
    filenames: list[str] = []
    for up in files or []:
        if not up or not up.filename:
            continue
        safe_name = Path(up.filename).name
        if not safe_name or safe_name.startswith(".") or safe_name.startswith("~$"):
            continue
        data = await up.read()
        _save_input_file(input_dir, safe_name, data)
        filenames.append(safe_name)
    if filenames:
        storage.update_params(task_id, filenames=filenames, display_name=_pick_display_name(filenames))
    if task_type != "ingest" and not any(
        [
            filenames,
            v_source_table_list,
            v_system_list,
            table_list,
            explore_tables,
            ver,
            system_list,
            project_express,
            table_express,
        ]
    ):
        storage.update_params(task_id, display_name=TASK_TYPE_LABELS.get(task_type, task_type))
    pipeline.submit_task(task_id, task_type)
    if _wants_json(request):
        return JSONResponse({"task_id": task_id, "task_type": task_type, "status": config.STATUS_PROCESSING})
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


def _pick_display_name(filenames: list[str]) -> str:
    if not filenames:
        return ""
    first = filenames[0]
    if len(filenames) == 1:
        return first
    return f"{first} 等 {len(filenames)} 个文件"


def _save_input_file(input_dir: Path, safe_name: str, data: bytes) -> Path:
    target = input_dir / safe_name
    if target.exists():
        if target.read_bytes() == data:
            return target
        stem, suffix = Path(safe_name).stem, Path(safe_name).suffix
        idx = 2
        while (input_dir / f"{stem}_{idx}{suffix}").exists():
            idx += 1
        target = input_dir / f"{stem}_{idx}{suffix}"
    target.write_bytes(data)
    return target


# ---------- JSON API ----------
@router.get("/tasks/{task_id}/status")
def task_status(task_id: str):
    task = _get_task_or_404(task_id)
    return JSONResponse(_status_payload(task))


@router.get("/tasks/{task_id}/rows")
def task_rows(task_id: str):
    _get_task_or_404(task_id)
    rows = rowview.build_rows(task_id)
    return JSONResponse(
        {
            "columns": rowview.COLUMN_DEFS,
            "rows": rows,
            "counts": rowview.count_states(rows),
            "row_labels": ROW_TEXT,
        }
    )


@router.patch("/tasks/{task_id}/rows")
async def patch_rows(request: Request, task_id: str):
    _get_task_or_404(task_id)
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"请求体不是合法 JSON: {exc}") from exc
    try:
        result = pipeline.save_row_patches(
            task_id,
            updates=body.get("updates") or [],
            skip=body.get("skip") or [],
            unskip=body.get("unskip") or [],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(result)


@router.post("/tasks/{task_id}/regenerate")
async def regenerate(request: Request, task_id: str):
    _get_task_or_404(task_id)
    refresh_metadata = False
    start_phase: str | None = None
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("application/json"):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        refresh_metadata = bool(body.get("refresh_metadata"))
        start_phase = body.get("start_phase") or None
    else:
        form = await request.form()
        refresh_metadata = str(form.get("refresh_metadata") or "").lower() in ("1", "true", "on")
        start_phase = str(form.get("start_phase") or "") or None
    pipeline.submit_regenerate(task_id, refresh_metadata=refresh_metadata, start_phase=start_phase)
    if _wants_json(request):
        return JSONResponse({"task_id": task_id, "status": "submitted"})
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/discard")
def discard_changes(request: Request, task_id: str):
    _get_task_or_404(task_id)
    pipeline.discard_row_changes(task_id)
    pipeline.submit_regenerate(task_id, start_phase="validate")
    if _wants_json(request):
        return JSONResponse({"ok": True, "status": "submitted"})
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/tickets")
async def save_tickets(request: Request, task_id: str):
    task = _get_task_or_404(task_id)
    content_type = request.headers.get("content-type", "")
    perm = net = proj = None
    if content_type.startswith("application/json"):
        body = await request.json()
        if "perm_ticket" in body:
            perm = str(body.get("perm_ticket") or "")
        if "net_ticket" in body:
            net = str(body.get("net_ticket") or "")
        if "proj_ticket" in body:
            proj = str(body.get("proj_ticket") or "")
    else:
        form = await request.form()
        if "perm_ticket" in form:
            perm = str(form.get("perm_ticket") or "")
        if "net_ticket" in form:
            net = str(form.get("net_ticket") or "")
        if "proj_ticket" in form:
            proj = str(form.get("proj_ticket") or "")
    pipeline.save_tickets(task_id, perm_ticket=perm, net_ticket=net, proj_ticket=proj)
    if _wants_json(request):
        refreshed = storage.get_task(task_id)
        return JSONResponse(
            {
                "ok": True,
                "tickets": {
                    "perm_ticket": refreshed.perm_ticket if refreshed else "",
                    "net_ticket": refreshed.net_ticket if refreshed else "",
                    "proj_ticket": refreshed.proj_ticket if refreshed else "",
                },
            }
        )
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.patch("/tasks/{task_id}/provision-items")
async def patch_provision_items(request: Request, task_id: str):
    task = _get_task_or_404(task_id)
    if task.task_type != "ingest":
        raise HTTPException(status_code=400, detail="仅入湖任务支持开通事项")
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"请求体不是合法 JSON: {exc}") from exc
    pipeline.save_provision_items(task_id, body.get("items") or [])
    pipeline.submit_regenerate(task_id, start_phase="provision")
    return JSONResponse({"ok": True, "status": "submitted"})


@router.get("/tasks/{task_id}/deliverables")
def task_deliverables(task_id: str):
    task = _get_task_or_404(task_id)
    items = deliverables_service.list_deliverables(task)
    order = [
        "00 操作指引",
        "01 开通申请",
        "02 建表与视图",
        "03 DataWorks 包",
        "04 工单文案",
        "05 待处理清单",
        "其他",
        "交付物",
    ]
    groups: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}
    for item in items:
        g = item["group"]
        if g not in seen:
            entry = {"group": g, "items": []}
            seen[g] = entry
            groups.append(entry)
        seen[g]["items"].append(item)
    groups.sort(key=lambda g: order.index(g["group"]) if g["group"] in order else 99)
    return JSONResponse({"groups": groups, "deliverables": items})


@router.get("/tasks/{task_id}/preview")
def preview(task_id: str, path: str = ""):
    task = _get_task_or_404(task_id)
    try:
        text = deliverables_service.preview_text(task, path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="文件不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PlainTextResponse(text, media_type="text/plain; charset=utf-8")


@router.get("/tasks/{task_id}/download")
def download_result(request: Request, task_id: str):
    task = _get_task_or_404(task_id)
    path = deliverables_service.build_bundle_zip(task)
    if path is None or not path.is_file():
        return _not_ready(request, task_id, "暂无可下载交付物：任务尚未生成产物")
    return FileResponse(str(path), filename=path.name)


@router.get("/tasks/{task_id}/plan.xlsx")
def download_plan(request: Request, task_id: str):
    task = _get_task_or_404(task_id)
    path = storage.task_dir(task_id) / "plan" / "plan.xlsx"
    if not path.exists():
        return _not_ready(request, task_id, "方案设计尚未生成：请等待处理完成")
    ver = task.params.get("package_ver") or _task_datetime(task).strftime("%Y%m%d%H%M%S")
    return FileResponse(
        str(path),
        filename=f"!方案设计_{ver}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@router.get("/tasks/{task_id}/tables.cfg")
def download_tables_cfg(request: Request, task_id: str):
    _get_task_or_404(task_id)
    path = storage.task_dir(task_id) / "tables_cfg" / "tables.cfg"
    if not path.exists():
        return _not_ready(request, task_id, "入湖配置尚未生成：请等待处理完成")
    return FileResponse(str(path), filename="tables.cfg", media_type="text/plain; charset=utf-8")


@router.get("/tasks/{task_id}/apply/{name}")
def download_apply_doc(task_id: str, name: str):
    _get_task_or_404(task_id)
    safe = Path(name).name
    if safe != name:
        raise HTTPException(status_code=400, detail="非法文件名")
    path = storage.task_dir(task_id) / "apply" / safe
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="申请单不存在（本次可能无需申请开通）")
    return FileResponse(str(path), filename=safe)


@router.post("/tasks/{task_id}/tables_cfg")
async def upload_tables_cfg(
    request: Request,
    task_id: str,
    file: UploadFile | None = File(default=None),
):
    _get_task_or_404(task_id)
    if file is None or not file.filename:
        raise HTTPException(status_code=400, detail="请选择要上传的 tables.cfg 文件")
    data = await file.read()
    cfg_dir = storage.task_dir(task_id) / "tables_cfg"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "uploaded_tables.cfg").write_bytes(data)
    pipeline.submit_regenerate(task_id, start_phase="assemble")
    if _wants_json(request):
        return JSONResponse({"task_id": task_id, "status": "submitted"})
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/retry")
def retry(request: Request, task_id: str):
    task = _get_task_or_404(task_id)
    if task.task_type == "ingest":
        pipeline.submit_task(task_id, "ingest")
    else:
        pipeline.submit_task(task_id, task.task_type)
    if _wants_json(request):
        return JSONResponse({"task_id": task_id, "status": "submitted"})
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/params")
async def update_tool_params(request: Request, task_id: str):
    task = _get_task_or_404(task_id)
    if task.task_type == "ingest":
        raise HTTPException(status_code=400, detail="入湖任务请使用总表修改与「应用并重新生成」")
    content_type = request.headers.get("content-type", "")
    data: dict[str, Any] = {}
    if content_type.startswith("application/json"):
        data = await request.json()
    else:
        form = await request.form()
        for key in (
            "v_source_table_list",
            "v_system_list",
            "table_list",
            "ver",
            "system_list",
            "project_express",
            "table_express",
        ):
            if key in form:
                data[key] = str(form.get(key) or "")
    pipeline.save_tool_params(task_id, data)
    pipeline.submit_task(task_id, task.task_type)
    if _wants_json(request):
        return JSONResponse({"task_id": task_id, "status": "submitted"})
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.delete("/tasks/{task_id}")
def delete_task(request: Request, task_id: str):
    _get_task_or_404(task_id)
    storage.delete_task(task_id)
    if _wants_json(request):
        return JSONResponse({"ok": True})
    return RedirectResponse("/tasks", status_code=303)


@router.get("/tasks/{task_id}/artifacts/{rel_path:path}")
def download_artifact(task_id: str, rel_path: str):
    _get_task_or_404(task_id)
    root = storage.task_dir(task_id).resolve()
    path = (root / rel_path).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="产物不存在")
    return FileResponse(str(path), filename=path.name)


@router.get("/tasks/{task_id}/row-preview")
def row_preview(task_id: str, key: str = ""):
    _get_task_or_404(task_id)
    rows = rowview.build_rows(task_id)
    row = next((r for r in rows if r.get("key") == key), None)
    if row is None:
        raise HTTPException(status_code=404, detail="行不存在")
    preview = {"create_sql": "", "view_sql": "", "node_name": "", "cron": "", "lake_table": ""}
    cfg_path = storage.task_dir(task_id) / "tables_cfg" / "tables.cfg"
    if cfg_path.exists():
        from app.builders import table_ddl, view_ddl
        from app.services import tables_cfg as tables_cfg_service

        try:
            cfgs = tables_cfg_service.parse_tables_cfg(cfg_path)
        except Exception:  # noqa: BLE001
            cfgs = []
        table_lower = (row.get("source_table_name") or "").lower()
        abbr_lower = (row.get("system_abbr_name") or "").lower()
        match = next(
            (
                c
                for c in cfgs
                if c.table_name.lower() == table_lower
                and (not c.system_name or c.system_name.lower() == abbr_lower)
            ),
            None,
        ) or next((c for c in cfgs if c.table_name.lower() == table_lower), None)
        if match is not None:
            plan = match.plan or ""
            try:
                if "建表" in plan:
                    preview["create_sql"] = table_ddl.build_table_ddl(match)
                if "视图" in plan:
                    preview["view_sql"] = view_ddl.build_view_ddl(match)
                lake = table_ddl.lake_table_name(match)
                preview["lake_table"] = lake
                if any(k in plan for k in ("日DI", "月DI", "增量DI", "小时DI")):
                    preview["node_name"] = "maxcompute_di_" + lake + (
                        "_increment" if ("小时DI" in plan or "增量DI" in plan) else ""
                    )
            except Exception:  # noqa: BLE001
                pass
            preview["cron"] = match.cront
    return JSONResponse({"key": key, "preview": preview, "row": row})
