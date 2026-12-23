"""流水线编排：parse → validate → enrich → provision → plan → assemble → package。

自动优先：上传后自动跑到底，不设 needs_input 门禁；
行问题以「系统推定(assumed) / 未生成(skipped)」呈现，用户修改后可一键「应用并重新生成」。
"""
from __future__ import annotations

import hashlib
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from app import config, storage
from app.metadata import cache as metadata_cache
from app.metadata import provider as provider_mod
from app.metadata.provider import BaseProvider, OdpsError, OdpsUnavailable
from app.models import EnrichedRow, PlanRow, RequirementRow, TableCfgRow, Task
from app.services import deliverables as deliverables_service
from app.services import enrich as enrich_service
from app.services import explore_sql as explore_service
from app.services import package as package_service
from app.services import parse as parse_service
from app.services import plan as plan_service
from app.services import provisioning as provisioning_service
from app.services import rowview
from app.services import tables_cfg as tables_cfg_service
from app.services import validate as validate_service
from app.services import view_merge as view_merge_service
from app.services import weekly_reextract as weekly_service


class PipelineUserError(RuntimeError):
    """面向用户的可读错误（中文，直接展示）。"""


_executor = ThreadPoolExecutor(max_workers=4)

PROGRESS_PHASES = [key for key, _, _ in config.PHASE_STEPS]


# ---------- 路径 ----------
def _plan_dir(task_id: str) -> Path:
    return storage.task_dir(task_id) / "plan"


def _apply_dir(task_id: str) -> Path:
    return storage.task_dir(task_id) / "apply"


def _cfg_dir(task_id: str) -> Path:
    return storage.task_dir(task_id) / "tables_cfg"


def _out_dir(task_id: str) -> Path:
    d = storage.task_dir(task_id) / "out"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _rel(task_id: str, path: Path | str) -> str:
    p = Path(path)
    try:
        return p.relative_to(storage.task_dir(task_id)).as_posix()
    except ValueError:
        return str(p)


def _task_datetime(task: Task) -> datetime:
    try:
        return datetime.fromisoformat(task.created_at)
    except (TypeError, ValueError):
        return datetime.now()


def _task_date(task: Task):
    return _task_datetime(task).date()


def _save_rows(path: Path, rows: list) -> None:
    storage.write_json(path, [r.model_dump() for r in rows])


def _set_phase(task_id: str, phase: str) -> None:
    storage.update_params(
        task_id,
        phase=phase,
        phase_label=config.PHASE_LABELS.get(phase, phase),
        percent=config.PHASE_PERCENT.get(phase, 0),
    )


def _add_warning(task_id: str, message: str) -> None:
    task = storage.get_task(task_id)
    if not task:
        return
    warnings = list(task.params.get("warnings") or [])
    if message not in warnings:
        warnings.append(message)
    storage.update_params(task_id, warnings=warnings)


def _fail(task_id: str, message: str) -> None:
    storage.update_params(task_id, phase_label="处理失败", percent=100, message=message)
    storage.set_status(task_id, config.STATUS_FAILED, errors=[message])


def _apply_overrides(rows: list, overrides: dict[str, Any]) -> list:
    """把用户在总表的修正套到行上（只套当前模型认识的字段），并保持稳定 row_key。"""
    rows_ov = overrides.get("rows") or {}
    out = []
    for row in rows:
        key = row.row_key
        ov = rows_ov.get(key)
        if not ov:
            out.append(row)
            continue
        data = row.model_dump()
        for field, value in (ov.get("fields") or {}).items():
            if field in type(row).model_fields:
                data[field] = value
        if ov.get("skip") or ov.get("exclude"):
            data["excluded"] = True
        try:
            new_row = type(row).model_validate(data)
        except Exception:  # noqa: BLE001
            new_row = row
        new_row.override_key = key
        out.append(new_row)
    return out


def _is_active(row: RequirementRow) -> bool:
    return (
        not row.excluded
        and not row.row_errors
        and not parse_service.filter_reason(row)
    )


def _active_from(rows: list[RequirementRow]) -> list[RequirementRow]:
    return [r for r in rows if _is_active(r)]


# ---------- 读已落盘的行 ----------
def _load_parsed(task_id: str) -> list[RequirementRow]:
    return rowview.load_parsed(task_id)


def _load_requirements(task_id: str) -> list[RequirementRow]:
    data = storage.read_json(_plan_dir(task_id) / "requirements.json", []) or []
    return [RequirementRow.model_validate(x) for x in data]


def _load_enriched(task_id: str) -> list[EnrichedRow]:
    return rowview.load_enriched(task_id)


def _load_plan_rows(task_id: str) -> list[PlanRow]:
    return rowview.load_plan_rows(task_id)


# ---------- 各阶段 ----------
def _parse_stage(task_id: str, provider: BaseProvider) -> list[RequirementRow]:
    _ = provider
    task = storage.get_task(task_id)
    if not task:
        raise PipelineUserError("任务不存在")
    files = parse_service.collect_input_files(storage.task_dir(task_id) / "input")
    if not files:
        raise PipelineUserError("未上传需求文档：请上传 .xlsx 需求文档（可多份）或 zip 压缩包")
    doc_hash = parse_service.compute_doc_hash(files)
    storage.update_task(task_id, doc_hash=doc_hash)
    cached = storage.load_doc_cache(doc_hash, "parse")
    if cached:
        result = parse_service.ParseResult.model_validate(cached)
    else:
        result = parse_service.parse_files(files, run_date=_task_date(task))
        storage.save_doc_cache(doc_hash, "parse", result.model_dump())
    _save_rows(_plan_dir(task_id) / "parsed.json", result.rows)
    storage.write_json(
        _plan_dir(task_id) / "parse_meta.json",
        {
            "doc_hash": doc_hash,
            "skipped": result.skipped,
            "file_errors": result.file_errors,
        },
    )
    for e in result.file_errors:
        _add_warning(task_id, f"{e.get('file', '')}: {e.get('error', '')}")
    if not result.rows:
        msgs = [f"{e.get('file', '')}: {e.get('error', '')}" for e in result.file_errors]
        raise PipelineUserError(
            "未解析到任何需求行：" + ("；".join(msgs) if msgs else "请检查需求文档表头")
        )
    return result.rows


def _validate_stage(
    task_id: str,
    provider: BaseProvider,
    parsed: list[RequirementRow],
) -> list[RequirementRow]:
    overrides = rowview.load_overrides(task_id)
    rows = _apply_overrides([r.model_copy(deep=True) for r in parsed], overrides)
    for r in rows:
        parse_service.refresh_structural_errors(r)
    active = _active_from(rows)
    if active:
        result = validate_service.validate(active, provider)
        for err in result.task_errors:
            _add_warning(task_id, err)
        by_key = {r.row_key: r for r in result.rows}
        merged: list[RequirementRow] = []
        for r in rows:
            if _is_active(r):
                merged.append(by_key.get(r.row_key, r))
            else:
                merged.append(r)
        rows = merged
    _save_rows(_plan_dir(task_id) / "requirements.json", rows)
    return rows


def _enrich_stage(
    task_id: str, provider: BaseProvider, rows: list[RequirementRow]
) -> list[EnrichedRow]:
    overrides = rowview.load_overrides(task_id)
    active = _active_from(rows)
    cache = metadata_cache.MetadataCache()
    enriched: list[EnrichedRow] = enrich_service.enrich(active, provider, cache) if active else []
    try:
        cache.save()
    except OSError:
        pass
    enriched = _apply_overrides(enriched, overrides)
    _save_rows(_plan_dir(task_id) / "enriched.json", enriched)
    storage.write_json(
        _plan_dir(task_id) / "enrich_snapshot.json",
        {r.row_key: r.queried_at for r in enriched if r.queried_at},
    )
    return enriched


def _clear_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)


def _provision_stage(
    task_id: str, provider: BaseProvider, enriched: list[EnrichedRow]
) -> provisioning_service.ProvisionResult:
    _ = provider
    task = storage.get_task(task_id)
    if not task:
        raise PipelineUserError("任务不存在")
    overrides = rowview.load_overrides(task_id)
    needed = overrides.get("provision_items") or {}
    res = provisioning_service.decide_provision(enriched, needed)
    storage.update_params(
        task_id,
        provision_items=[i.model_dump() for i in res.items],
    )
    apply_dir = _apply_dir(task_id)
    _clear_dir(apply_dir)
    kinds = res.needed_kinds_map()
    if kinds:
        tickets = {
            "perm_ticket": task.perm_ticket,
            "net_ticket": task.net_ticket,
            "proj_ticket": task.proj_ticket,
        }
        provisioning_service.build_apply_docs(
            enriched,
            task_id,
            apply_dir,
            tickets=tickets,
            run_date=_task_date(task),
            expected_date=str(task.params.get("expected_date") or ""),
            kinds_by_abbr=kinds,
        )
    return res


def _assign_plan_state(pr: PlanRow, overrides: dict[str, Any]) -> None:
    ov = (overrides.get("rows") or {}).get(pr.row_key) or {}
    fields_ov = ov.get("fields") or {}
    if ov.get("skip") or ov.get("exclude") or pr.excluded:
        pr.state = config.ROW_SKIPPED
        pr.state_reason = "已手动跳过（不进入交付包）"
    elif pr.row_errors:
        pr.state = config.ROW_SKIPPED
        pr.state_reason = "；".join(pr.row_errors)
    elif pr.meta_matched is False:
        pr.state = config.ROW_SKIPPED
        reason = next(
            (a for a in pr.assumptions if "未生成" in a or "未匹配" in a),
            "未匹配湖内元数据，本行未生成",
        )
        pr.state_reason = reason
    elif fields_ov:
        pr.state = config.ROW_EDITED
        pr.state_reason = ""
    elif pr.assumptions:
        pr.state = config.ROW_ASSUMED
        pr.state_reason = "；".join(pr.assumptions)
    else:
        pr.state = config.ROW_OK
        pr.state_reason = ""


def _plan_stage(
    task_id: str, provider: BaseProvider, enriched: list[EnrichedRow]
) -> list[PlanRow]:
    _ = provider
    overrides = rowview.load_overrides(task_id)
    enriched = _apply_overrides(enriched, overrides)
    plan_rows = plan_service.build_plan(enriched)
    plan_rows = _apply_overrides(plan_rows, overrides)
    for pr in plan_rows:
        _assign_plan_state(pr, overrides)
    _save_rows(_plan_dir(task_id) / "plan_rows.json", plan_rows)
    plan_path = plan_service.export_plan_xlsx(plan_rows, _plan_dir(task_id) / "plan.xlsx")
    storage.add_artifact(task_id, "plan.xlsx", _rel(task_id, plan_path), "xlsx")
    return plan_rows


def _assemble_stage(
    task_id: str,
    provider: BaseProvider,
    plan_rows: list[PlanRow],
    allow_fetch: bool = True,
) -> list[TableCfgRow]:
    cfg_dir = _cfg_dir(task_id)
    cfg_file = cfg_dir / "tables.cfg"
    uploaded = cfg_dir / "uploaded_tables.cfg"
    source = "direct"
    errors: list[dict[str, Any]] = []
    if uploaded.exists():
        source = "upload"
        try:
            cfg_rows = tables_cfg_service.parse_tables_cfg(uploaded)
            text = uploaded.read_text(encoding="utf-8-sig")
            text = text.replace("\r\n", "\n")
        except (tables_cfg_service.TablesCfgError, OSError) as exc:
            _add_warning(task_id, f"上传的 tables.cfg 解析失败，已跳过：{exc}")
            cfg_rows = []
            text = ""
    else:
        snapshot = _plan_dir(task_id) / "cfg_meta_snapshot.json"
        cfg_rows, errors = tables_cfg_service.build_tables_cfg(
            plan_rows, provider, snapshot_path=snapshot, allow_fetch=allow_fetch
        )
        if not allow_fetch and not snapshot.exists():
            source = "direct"
        elif not allow_fetch:
            source = "cache"
        if errors:
            err_map = {e.get("row_key", ""): "；".join(e.get("messages") or []) for e in errors}
            for pr in plan_rows:
                if pr.row_key in err_map and pr.state != config.ROW_SKIPPED:
                    pr.state = config.ROW_SKIPPED
                    pr.state_reason = err_map[pr.row_key]
            _save_rows(_plan_dir(task_id) / "plan_rows.json", plan_rows)
            for msg in err_map.values():
                _add_warning(task_id, f"未生成入湖配置：{msg}")
        text = tables_cfg_service.render_tables_cfg(cfg_rows)
    cfg_file.write_text(text + ("\n" if text else ""), encoding="utf-8", newline="\n")
    sha = hashlib.sha256(cfg_file.read_bytes()).hexdigest()
    storage.update_task(task_id, tables_cfg_sha256=sha)
    storage.update_params(task_id, cfg_source=source)
    storage.add_artifact(task_id, "tables.cfg", _rel(task_id, cfg_file), "file")
    return cfg_rows


def _package_stage(task_id: str, cfg_rows: list[TableCfgRow], plan_rows: list[PlanRow]):
    task = storage.get_task(task_id)
    if not task:
        raise PipelineUserError("任务不存在")
    run_time = _task_datetime(task)
    warnings = list(task.params.get("warnings") or [])
    rows_view = rowview.build_rows(task_id)
    counts = rowview.count_states(rows_view)
    skips = rowview.skipped_rows(rows_view)
    storage.write_json(_plan_dir(task_id) / "rows.json", rows_view)
    apply_dir = _apply_dir(task_id)
    apply_dir_arg = apply_dir if apply_dir.exists() and any(apply_dir.rglob("*")) else None
    try:
        result = package_service.package(
            cfg_rows,
            _out_dir(task_id),
            run_time,
            task.tables_cfg_sha256,
            plan_rows=plan_rows,
            warnings=warnings,
            apply_dir=apply_dir_arg,
            skipped_rows=skips,
            cfg_source=str(task.params.get("cfg_source") or "direct"),
            counts_override=counts,
        )
    except package_service.PackageInputError as exc:
        msgs = "；".join(
            "；".join(i.get("messages") or []) for i in (exc.items or [])
        )
        raise PipelineUserError(f"打包失败：{msgs or exc}") from exc
    storage.update_params(
        task_id,
        package_ver=result.ver,
        package_zip=result.bundle_zip,
        deliver_dir=result.output_dir,
    )
    return result


def _finish_ingest(task_id: str) -> None:
    rows_view = rowview.build_rows(task_id)
    storage.write_json(_plan_dir(task_id) / "rows.json", rows_view)
    counts = rowview.count_states(rows_view)
    review = counts["review_count"]
    status = config.STATUS_REVIEW if review else config.STATUS_READY
    storage.update_params(
        task_id,
        phase="done",
        phase_label="完成",
        percent=100,
        counts=counts,
        review_count=review,
        message="",
    )
    storage.set_status(task_id, status, errors=[])


def _reset_run(task_id: str) -> None:
    task = storage.get_task(task_id)
    if not task:
        return
    params = dict(task.params)
    params.update({"phase": "parse", "phase_label": config.PHASE_LABELS["parse"], "percent": 0,
                   "warnings": [], "message": ""})
    storage.update_task(task_id, params=params)
    storage.set_status(task_id, config.STATUS_PROCESSING, errors=[])


# ---------- ingest 主流程 ----------
def run_ingest(task_id: str, provider: BaseProvider | None = None) -> None:
    provider = provider or provider_mod.get_provider()
    try:
        task = storage.get_task(task_id)
        if not task:
            return
        _reset_run(task_id)
        _set_phase(task_id, "parse")
        parsed = _parse_stage(task_id, provider)
        _set_phase(task_id, "validate")
        req_rows = _validate_stage(task_id, provider, parsed)
        _set_phase(task_id, "enrich")
        enriched = _enrich_stage(task_id, provider, req_rows)
        _set_phase(task_id, "provision")
        _provision_stage(task_id, provider, enriched)
        _set_phase(task_id, "plan")
        plan_rows = _plan_stage(task_id, provider, enriched)
        _set_phase(task_id, "assemble")
        cfg_rows = _assemble_stage(task_id, provider, plan_rows, allow_fetch=True)
        _set_phase(task_id, "package")
        _package_stage(task_id, cfg_rows, plan_rows)
        _finish_ingest(task_id)
    except PipelineUserError as exc:
        _fail(task_id, str(exc))
    except Exception as exc:  # noqa: BLE001
        _fail(task_id, f"{type(exc).__name__}: {exc}")


def regenerate_task(
    task_id: str,
    refresh_metadata: bool = False,
    start_phase: str | None = None,
    provider: BaseProvider | None = None,
) -> None:
    """按修改内容从最早受影响阶段重算并刷新交付物（不重传文档）。"""
    provider = provider or provider_mod.get_provider()
    try:
        task = storage.get_task(task_id)
        if not task:
            return
        if task.task_type != "ingest":
            run_tool_task(task_id, provider)
            return
        overrides = rowview.load_overrides(task_id)
        if start_phase is None:
            start_phase = task.params.get("dirty_start") or None
        if start_phase is None:
            all_fields: set[str] = set()
            for ov in (overrides.get("rows") or {}).values():
                all_fields.update((ov.get("fields") or {}).keys())
            if refresh_metadata:
                start_phase = "validate"
            elif all_fields & rowview.REQ_EDITABLE_FIELDS:
                start_phase = "validate"
            elif all_fields & rowview.PLAN_EDITABLE_FIELDS:
                start_phase = "plan"
            else:
                start_phase = "validate"
        if refresh_metadata:
            metadata_cache.MetadataCache().clear()

        task = storage.get_task(task_id)
        params = dict(task.params)
        params.update({"warnings": [], "message": "", "dirty": False, "dirty_start": ""})
        storage.update_task(task_id, params=params)
        storage.set_status(task_id, config.STATUS_PROCESSING, errors=[])

        order = ["validate", "enrich", "provision", "plan", "assemble", "package"]
        start_idx = order.index(start_phase) if start_phase in order else 0

        plan_rows: list[PlanRow] = []
        if start_idx <= order.index("validate"):
            parsed = _load_parsed(task_id)
            if not parsed:
                _set_phase(task_id, "parse")
                parsed = _parse_stage(task_id, provider)
            _set_phase(task_id, "validate")
            rows = _validate_stage(task_id, provider, parsed)
        else:
            rows = _load_requirements(task_id)

        if start_idx <= order.index("enrich"):
            _set_phase(task_id, "enrich")
            enriched = _enrich_stage(task_id, provider, rows)
        else:
            enriched = _load_enriched(task_id)

        if start_idx <= order.index("provision"):
            _set_phase(task_id, "provision")
            _provision_stage(task_id, provider, enriched)
        else:
            # 开通事项不变也重新判断，成本低（不查 ODPS）
            _set_phase(task_id, "provision")
            _provision_stage(task_id, provider, enriched)

        _set_phase(task_id, "plan")
        plan_rows = _plan_stage(task_id, provider, enriched)
        _set_phase(task_id, "assemble")
        allow_fetch = start_idx <= order.index("enrich")
        cfg_rows = _assemble_stage(task_id, provider, plan_rows, allow_fetch=allow_fetch)
        _set_phase(task_id, "package")
        _package_stage(task_id, cfg_rows, plan_rows)
        _finish_ingest(task_id)
    except PipelineUserError as exc:
        _fail(task_id, str(exc))
    except Exception as exc:  # noqa: BLE001
        _fail(task_id, f"{type(exc).__name__}: {exc}")


def retry_task(task_id: str, provider: BaseProvider | None = None) -> None:
    task = storage.get_task(task_id)
    if not task:
        return
    if task.task_type == "ingest":
        submit_task(task_id, "ingest", provider)
    else:
        submit_job(task_id, lambda: run_tool_task(task_id, provider))


def save_tickets(
    task_id: str,
    perm_ticket: str | None = None,
    net_ticket: str | None = None,
    proj_ticket: str | None = None,
) -> None:
    task = storage.get_task(task_id)
    if not task:
        return
    fields: dict[str, Any] = {}
    if perm_ticket is not None:
        fields["perm_ticket"] = perm_ticket.strip()
    if net_ticket is not None:
        fields["net_ticket"] = net_ticket.strip()
    if proj_ticket is not None:
        fields["proj_ticket"] = proj_ticket.strip()
    if fields:
        storage.update_task(task_id, **fields)
    if task.task_type == "ingest":
        refresh_provision_artifacts(task_id)


def refresh_provision_artifacts(task_id: str) -> None:
    """工单号登记后：只重建文本类申请单与清单，不重跑流水线、不重打 DataWorks zip。"""
    task = storage.get_task(task_id)
    if not task:
        return
    items = task.params.get("provision_items") or []
    kinds_by_abbr: dict[str, set[str]] = {}
    for item in items:
        if item.get("status") != "needed":
            continue
        doc_kind = provisioning_service.KIND_DOC.get(item.get("kind", ""))
        abbr = (item.get("system_abbr") or "").lower()
        if doc_kind and abbr:
            kinds_by_abbr.setdefault(abbr, set()).add(doc_kind)
    if task.task_type != "ingest":
        return
    enriched = _load_enriched(task_id) or _load_requirements(task_id)
    apply_dir = _apply_dir(task_id)
    _clear_dir(apply_dir)
    if kinds_by_abbr and enriched:
        provisioning_service.build_apply_docs(
            enriched,
            task_id,
            apply_dir,
            tickets={
                "perm_ticket": task.perm_ticket,
                "net_ticket": task.net_ticket,
                "proj_ticket": task.proj_ticket,
            },
            run_date=_task_date(task),
            expected_date=str(task.params.get("expected_date") or ""),
            kinds_by_abbr=kinds_by_abbr,
        )
    deliver = deliverables_service.deliver_dir(task_id)
    target = deliver / "01_开通申请"
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    if apply_dir.exists():
        files = [p for p in apply_dir.rglob("*") if p.is_file()]
        for src in files:
            dest = target / src.relative_to(apply_dir)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    # 更新 manifest 文件校验（存在才更新）
    manifest_path = deliver / "manifest.json"
    if manifest_path.exists():
        import json

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = None
        if manifest is not None:
            files = []
            for p in sorted(deliver.rglob("*")):
                if p.is_file() and p.name != "manifest.json":
                    h = hashlib.sha256(p.read_bytes()).hexdigest()
                    files.append({"path": p.relative_to(deliver).as_posix(), "sha256": h})
            manifest["files"] = files
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )


def save_row_patches(
    task_id: str,
    updates: list[dict[str, Any]] | None = None,
    skip: list[str] | None = None,
    unskip: list[str] | None = None,
) -> dict[str, Any]:
    """保存总表修改（不自动重算；返回最早受影响阶段）。"""
    overrides = rowview.load_overrides(task_id)
    rows_ov = overrides.setdefault("rows", {})
    changed_fields: set[str] = set()
    for item in updates or []:
        key = str(item.get("key") or "")
        field = str(item.get("field") or "")
        if not key or field not in rowview.ALL_EDITABLE_FIELDS:
            raise ValueError(f"不支持修改的字段: {field}")
        value = rowview.normalize_value(field, item.get("value"))
        rows_ov.setdefault(key, {}).setdefault("fields", {})[field] = value
        changed_fields.add(field)
    for key in skip or []:
        rows_ov.setdefault(str(key), {})["skip"] = True
    for key in unskip or []:
        entry = rows_ov.get(str(key))
        if entry:
            entry.pop("skip", None)
            entry.pop("exclude", None)
    rowview.save_overrides(task_id, overrides)
    earliest = _earliest_phase(overrides)
    storage.update_params(task_id, dirty=True, dirty_start=earliest)
    return {"dirty": True, "earliest_phase": earliest}


def _earliest_phase(overrides: dict[str, Any]) -> str:
    fields: set[str] = set()
    for ov in (overrides.get("rows") or {}).values():
        fields.update((ov.get("fields") or {}).keys())
    if fields & rowview.REQ_EDITABLE_FIELDS:
        return "validate"
    if fields & rowview.PLAN_EDITABLE_FIELDS:
        return "plan"
    return "validate"


def discard_row_changes(task_id: str) -> None:
    """放弃总表上的全部人工修改（字段与跳过），保留工单号与开通项开关。"""
    overrides = rowview.load_overrides(task_id)
    overrides["rows"] = {}
    rowview.save_overrides(task_id, overrides)
    storage.update_params(task_id, dirty=False, dirty_start="")


def save_provision_items(task_id: str, items: list[dict[str, Any]]) -> None:
    overrides = rowview.load_overrides(task_id)
    prov = overrides.setdefault("provision_items", {})
    for item in items or []:
        key = str(item.get("key") or "")
        if not key:
            continue
        needed = item.get("needed")
        if needed is None and "status" in item:
            needed = item.get("status") == "needed"
        prov[key] = bool(needed)
    rowview.save_overrides(task_id, overrides)
    storage.update_params(task_id, dirty=True, dirty_start="provision")


def save_tool_params(task_id: str, params: dict[str, Any]) -> None:
    task = storage.get_task(task_id)
    if not task:
        return
    merged = dict(task.params)
    allowed = {
        "v_source_table_list",
        "v_system_list",
        "table_list",
        "ver",
        "system_list",
        "project_express",
        "table_express",
    }
    for key, value in params.items():
        if key in allowed:
            merged[key] = value
    storage.update_task(task_id, params=merged)


# ---------- 周边任务（提交即出结果） ----------
def _finish_tool(task_id: str) -> None:
    storage.update_params(task_id, phase="done", phase_label="完成", percent=100, message="")
    storage.set_status(task_id, config.STATUS_READY, errors=[])


def _split_pipe(value: Any) -> list[str]:
    return [p.strip() for p in str(value or "").split("|") if p.strip()]


def run_view_merge(task_id: str, provider: BaseProvider | None = None) -> None:
    provider = provider or provider_mod.get_provider()
    try:
        task = storage.get_task(task_id)
        if not task:
            return
        storage.set_status(task_id, config.STATUS_PROCESSING, errors=[])
        _set_phase(task_id, "package")
        run_time = _task_datetime(task)
        ver = run_time.strftime("%Y%m%d%H%M%S")
        input_dir = storage.task_dir(task_id) / "input"
        template = next(
            (p for p in sorted(input_dir.iterdir()) if p.is_file() and p.suffix.lower() == ".xlsx"),
            None,
        )
        if template is not None:
            rows = view_merge_service.parse_template(template)
        else:
            rows = view_merge_service.rows_from_params(
                _split_pipe(task.params.get("v_source_table_list", "")),
                _split_pipe(task.params.get("v_system_list", "")),
                provider,
            )
        if not rows:
            raise PipelineUserError("没有可合并的表：请上传合并视图模板 xlsx 或填写找表参数")
        result = view_merge_service.run_view_merge(rows, provider, _out_dir(task_id), ver)
        params = dict(storage.get_task(task_id).params)
        params["zips"] = result.zips
        storage.update_task(task_id, params=params)
        _finish_tool(task_id)
    except PipelineUserError as exc:
        _fail(task_id, str(exc))
    except (view_merge_service.ViewMergeError, OdpsUnavailable, OdpsError) as exc:
        _fail(task_id, f"合并视图生成失败：{exc}")
    except Exception as exc:  # noqa: BLE001
        _fail(task_id, f"{type(exc).__name__}: {exc}")


def run_weekly_reextract(task_id: str, provider: BaseProvider | None = None) -> None:
    provider = provider or provider_mod.get_provider()
    try:
        task = storage.get_task(task_id)
        if not task:
            return
        storage.set_status(task_id, config.STATUS_PROCESSING, errors=[])
        _set_phase(task_id, "package")
        run_time = _task_datetime(task)
        ver = run_time.strftime("%Y%m%d%H%M%S")
        table_text = str(task.params.get("table_list") or "")
        if not table_text.strip():
            input_dir = storage.task_dir(task_id) / "input"
            txt = next(
                (
                    p
                    for p in sorted(input_dir.iterdir())
                    if p.is_file() and p.suffix.lower() in (".txt", ".list")
                ),
                None,
            )
            if txt is not None:
                table_text = txt.read_text(encoding="utf-8-sig", errors="replace")
        if not table_text.strip():
            raise PipelineUserError("未提供 table_list 文本或 table_list.txt 文件")
        items, errors = weekly_service.parse_table_list(table_text)
        warnings: list[str] = []
        for e in errors:
            warnings.append(f"第 {e.get('line')} 行格式不符已跳过: {e.get('text')}")
        if not items:
            raise PipelineUserError(
                "table_list 没有有效行：" + "；".join(warnings or ["请检查格式"])
            )
        result = weekly_service.run_weekly_reextract(items, provider, _out_dir(task_id), ver)
        params = dict(storage.get_task(task_id).params)
        params["zips"] = result.zips
        params["warnings"] = warnings
        storage.update_task(task_id, params=params)
        _finish_tool(task_id)
    except PipelineUserError as exc:
        _fail(task_id, str(exc))
    except (weekly_service.WeeklyReextractError, OdpsUnavailable, OdpsError) as exc:
        _fail(task_id, f"周重抽生成失败：{exc}")
    except Exception as exc:  # noqa: BLE001
        _fail(task_id, f"{type(exc).__name__}: {exc}")


def run_explore(task_id: str, provider: BaseProvider | None = None) -> None:
    _ = provider
    try:
        task = storage.get_task(task_id)
        if not task:
            return
        storage.set_status(task_id, config.STATUS_PROCESSING, errors=[])
        _set_phase(task_id, "package")
        params = task.params
        ver = str(params.get("ver") or "") or _task_datetime(task).strftime("%Y%m%d")
        try:
            result = explore_service.write_explore_sql(
                str(params.get("table_list") or ""),
                ver,
                _out_dir(task_id),
                system_list=str(params.get("system_list") or ""),
                project_express=str(params.get("project_express") or ""),
                table_express=str(params.get("table_express") or ""),
            )
        except explore_service.ExploreError as exc:
            raise PipelineUserError(str(exc)) from exc
        for f in result.files:
            storage.add_artifact(task_id, Path(f).name, _rel(task_id, Path(f)), "sql")
        _finish_tool(task_id)
    except PipelineUserError as exc:
        _fail(task_id, str(exc))
    except Exception as exc:  # noqa: BLE001
        _fail(task_id, f"{type(exc).__name__}: {exc}")


def run_tool_task(task_id: str, provider: BaseProvider | None = None) -> None:
    task = storage.get_task(task_id)
    if not task:
        return
    if task.task_type == "view_merge":
        run_view_merge(task_id, provider)
    elif task.task_type == "weekly_reextract":
        run_weekly_reextract(task_id, provider)
    elif task.task_type == "explore":
        run_explore(task_id, provider)


# ---------- 提交 / 后台执行 ----------
_RUNNERS = {
    "ingest": run_ingest,
    "view_merge": run_view_merge,
    "weekly_reextract": run_weekly_reextract,
    "explore": run_explore,
}


def submit_task(
    task_id: str, task_type: str | None = None, provider: BaseProvider | None = None
) -> None:
    task = storage.get_task(task_id)
    if not task:
        return
    tt = task_type or task.task_type
    fn = _RUNNERS.get(tt, run_ingest)
    storage.set_status(task_id, config.STATUS_PROCESSING, errors=[])
    storage.update_params(task_id, message="", phase="parse", phase_label="准备中", percent=0)

    def _job() -> None:
        try:
            fn(task_id, provider)
        except Exception as exc:  # noqa: BLE001
            _fail(task_id, f"{type(exc).__name__}: {exc}")

    _executor.submit(_job)


def submit_job(task_id: str, fn) -> None:
    def _job() -> None:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            _fail(task_id, f"{type(exc).__name__}: {exc}")

    _executor.submit(_job)


def submit_regenerate(
    task_id: str,
    refresh_metadata: bool = False,
    start_phase: str | None = None,
    provider: BaseProvider | None = None,
) -> None:
    storage.set_status(task_id, config.STATUS_PROCESSING, errors=[])
    storage.update_params(task_id, message="", phase_label="准备中", percent=0)
    submit_job(
        task_id,
        lambda: regenerate_task(
            task_id,
            refresh_metadata=refresh_metadata,
            start_phase=start_phase,
            provider=provider,
        ),
    )


def submit_tables_cfg_upload(task_id: str, upload_path: Path) -> None:
    def _job() -> None:
        regenerate_task(task_id, start_phase="assemble")

    submit_job(task_id, _job)
