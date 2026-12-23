"""总表行视图：合并需求 / 湖内元数据 / 方案信息，计算行状态与修正覆盖。"""
from __future__ import annotations

from typing import Any

from app import config, storage
from app.models import EnrichedRow, PlanRow, RequirementRow
from app.services import parse as parse_service

# 需求级可编辑字段（改后需从 validate 重算）
REQ_EDITABLE_FIELDS = {
    "req_no",
    "system_name",
    "system_abbr_name",
    "environment",
    "method",
    "source_database_type",
    "source_database_name",
    "source_schema_name",
    "source_table_name",
    "time_column_name",
    "logical_primary_key_column_name",
    "owner_user",
    "source_contact",
    "remark",
}
# 方案级可编辑字段（改后只需 plan 起重算，不查 ODPS）
PLAN_EDITABLE_FIELDS = {"plan", "cront", "estimated_capacity_gb"}
ALL_EDITABLE_FIELDS = REQ_EDITABLE_FIELDS | PLAN_EDITABLE_FIELDS

DB_TYPE_OPTIONS = [
    {"value": v, "label": v}
    for v in sorted(config.DB_TYPE_PARSE_MAP.keys())
]
ENV_OPTIONS = [
    {"value": 1, "label": "生产"},
    {"value": 3, "label": "生产测试"},
    {"value": 2, "label": "测试"},
]
METHOD_OPTIONS = [
    {"value": "离线", "label": "离线"},
    {"value": "实时", "label": "实时"},
]

COLUMN_DEFS: list[dict[str, Any]] = [
    {"key": "req_no", "label": "需求号", "editable": True, "type": "text", "width": 150, "help": "需求号（来自文件名或推定）"},
    {"key": "system_abbr_name", "label": "系统英文简称", "editable": True, "type": "text", "width": 110, "help": "CIMS英文简称（小写）"},
    {"key": "system_name", "label": "系统中文名", "editable": True, "type": "text", "width": 130},
    {"key": "environment", "label": "入湖环境", "editable": True, "type": "select", "options": ENV_OPTIONS, "width": 96},
    {"key": "method", "label": "入湖方式", "editable": True, "type": "select", "options": METHOD_OPTIONS, "width": 90},
    {"key": "source_database_type", "label": "数据库类型", "editable": True, "type": "select", "options": DB_TYPE_OPTIONS, "width": 110},
    {"key": "source_database_name", "label": "生产database", "editable": True, "type": "text", "width": 140},
    {"key": "source_schema_name", "label": "生产schema", "editable": True, "type": "text", "width": 120},
    {"key": "source_table_name", "label": "源表名", "editable": True, "type": "text", "width": 150},
    {"key": "time_column_name", "label": "时间戳字段", "editable": True, "type": "text", "width": 120},
    {"key": "lake_table_name_estimated", "label": "湖内表名(预估)", "editable": False, "type": "text", "width": 180},
    {"key": "lake_view_name", "label": "湖内视图名", "editable": False, "type": "text", "width": 170},
    {"key": "in_lake", "label": "是否已入湖", "editable": False, "type": "bool", "width": 88},
    {"key": "has_view", "label": "是否有视图", "editable": False, "type": "bool", "width": 88},
    {"key": "source_row_num", "label": "源数据量", "editable": False, "type": "text", "width": 100},
    {"key": "estimated_capacity_gb", "label": "预估容量(GB)", "editable": True, "type": "number", "width": 110},
    {"key": "plan", "label": "初步方案", "editable": True, "type": "plan", "width": 210, "help": "建表/建视图/日DI/月DI/增量DI/全量DI/小时DI/重抽"},
    {"key": "cront", "label": "定时(0-23)", "editable": True, "type": "number", "width": 90},
    {"key": "remark", "label": "备注", "editable": True, "type": "text", "width": 160},
    {"key": "state", "label": "状态", "editable": False, "type": "state", "width": 96},
    {"key": "state_reason", "label": "问题 / 依据", "editable": False, "type": "text", "width": 260},
]


def overrides_path(task_id: str):
    return storage.task_dir(task_id) / "rows" / "overrides.json"


def load_overrides(task_id: str) -> dict[str, Any]:
    data = storage.read_json(overrides_path(task_id), {}) or {}
    data.setdefault("rows", {})
    data.setdefault("provision_items", {})
    return data


def save_overrides(task_id: str, overrides: dict[str, Any]) -> None:
    storage.write_json(overrides_path(task_id), overrides)


def load_parsed(task_id: str) -> list[RequirementRow]:
    data = storage.read_json(storage.task_dir(task_id) / "plan" / "parsed.json", []) or []
    return [RequirementRow.model_validate(x) for x in data]


def load_enriched(task_id: str) -> list[EnrichedRow]:
    data = storage.read_json(storage.task_dir(task_id) / "plan" / "enriched.json", []) or []
    return [EnrichedRow.model_validate(x) for x in data]


def load_plan_rows(task_id: str) -> list[PlanRow]:
    data = storage.read_json(storage.task_dir(task_id) / "plan" / "plan_rows.json", []) or []
    return [PlanRow.model_validate(x) for x in data]


def normalize_value(field: str, value: Any) -> Any:
    """校验并归一可编辑字段的值；非法时抛 ValueError（中文说明）。"""
    if field == "environment":
        if isinstance(value, int) and value in (1, 2, 3):
            return value
        text = str(value).strip()
        if text in ("1", "2", "3"):
            return int(text)
        if "生产测试" in text:
            return 3
        if "生产" in text:
            return 1
        if "测试" in text:
            return 2
        raise ValueError("入湖环境只能是 生产 / 生产测试 / 测试")
    if field == "method":
        text = str(value or "").strip().lower()
        if text not in ("离线", "实时"):
            raise ValueError("入湖方式只能是 离线 或 实时")
        return text
    if field == "system_abbr_name":
        text = str(value or "").strip().lower()
        if not text:
            raise ValueError("系统英文简称不能为空")
        return text
    if field == "source_database_type":
        raw = str(value or "").strip().lower()
        mapped = config.normalize_parse_db_type(raw)
        if not mapped:
            raise ValueError(f"数据库类型无法识别: {value}")
        return mapped
    if field == "cront":
        try:
            n = int(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError("定时必须是 0–23 的整数") from exc
        if n < 0 or n > 23:
            raise ValueError("定时必须是 0–23 的整数")
        return str(n)
    if field == "estimated_capacity_gb":
        try:
            n = float(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError("预估容量必须是非负数字") from exc
        if n < 0:
            raise ValueError("预估容量必须是非负数字")
        return n
    if field == "plan":
        tokens = [t.strip() for t in str(value or "").replace("，", ",").replace(",", "，").split("，")]
        tokens = [t for t in tokens if t]
        if not tokens:
            raise ValueError("初步方案至少需要一项")
        allowed = ["建表", "建视图", "日DI", "月DI", "增量DI", "全量DI", "小时DI", "重抽", "报告"]
        bad = [t for t in tokens if t not in allowed]
        if bad:
            raise ValueError(f"初步方案包含未知项: {'、'.join(bad)}")
        ordered = [a for a in allowed if a in tokens]
        return "，".join(ordered)
    if field in ("req_no", "source_table_name"):
        text = str(value or "").strip()
        if not text:
            raise ValueError("需求号 / 源表名不能为空")
        return text
    return str(value if value is not None else "").strip()


def apply_fields_to_req(row: RequirementRow, fields: dict[str, Any]) -> RequirementRow:
    data = row.model_dump()
    for key, value in (fields or {}).items():
        if key in RequirementRow.model_fields:
            data[key] = value
    out = RequirementRow.model_validate(data)
    if row.override_key:
        out.override_key = row.override_key
    return out


def _dedupe(messages: list[str]) -> list[str]:
    out: list[str] = []
    for m in messages:
        if m and m not in out:
            out.append(m)
    return out


def _base_flat(req: RequirementRow) -> dict[str, Any]:
    return {
        "key": req.row_key,
        "req_no": req.req_no,
        "system_abbr_name": req.system_abbr_name,
        "system_name": req.system_name,
        "environment": req.environment,
        "method": req.method,
        "source_database_type": req.source_database_type,
        "source_database_name": req.source_database_name,
        "source_schema_name": req.source_schema_name,
        "source_table_name": req.source_table_name,
        "time_column_name": req.time_column_name,
        "logical_primary_key_column_name": req.logical_primary_key_column_name,
        "increment_condition": req.increment_condition,
        "owner_user": req.owner_user,
        "source_contact": req.source_contact,
        "req_submitter": req.req_submitter,
        "remark": req.remark,
        "source_file": req.source_file,
        "source_row_no": req.source_row_no,
        "main_address_prod": req.main_address_prod,
        "slave_address_prod": req.slave_address_prod,
        "address_sit": req.address_sit,
        "sit_database": req.sit_database,
        "source_schema_name_sit": req.source_schema_name_sit,
        "project_exists": req.project_exists,
        "lake_table_name_estimated": "",
        "lake_project_name": "",
        "lake_view_name": "",
        "lake_task_name": "",
        "lake_latest_partition_name": "",
        "lake_row_num": "",
        "source_row_num": "",
        "average_physical_gb": 0.0,
        "physical_primary_key": "",
        "system_belong": "",
        "upstream_exists": False,
        "in_lake": False,
        "has_view": False,
        "plan": "",
        "cront": "0",
        "estimated_capacity_gb": 0.0,
        "notice": "",
        "assumptions": [],
        "reasons": [],
        "state": config.ROW_OK,
        "state_reason": "",
    }


def build_rows(task_id: str) -> list[dict[str, Any]]:
    """合并所有来源生成总表行（包含未参与 / 未生成 / 推定 / 已修改）。"""
    parsed = load_parsed(task_id)
    overrides = load_overrides(task_id)
    rows_ov = overrides.get("rows") or {}
    enriched_map = {r.row_key: r for r in load_enriched(task_id)}
    plan_map = {r.row_key: r for r in load_plan_rows(task_id)}

    out: list[dict[str, Any]] = []
    for base in parsed:
        key = base.row_key
        ov = rows_ov.get(key) or {}
        fields_ov = ov.get("fields") or {}
        req = apply_fields_to_req(base, fields_ov)
        parse_service.refresh_structural_errors(req)
        freason = parse_service.filter_reason(req)

        flat = _base_flat(req)
        enr = enriched_map.get(req.row_key)
        pl = plan_map.get(req.row_key)
        key = req.row_key
        flat["key"] = key

        assumptions: list[str] = list(req.assumptions)
        if enr is not None:
            assumptions += list(enr.assumptions)
            flat["lake_table_name_estimated"] = enr.lake_table_name_estimated
            flat["lake_project_name"] = enr.lake_project_name
            flat["lake_view_name"] = enr.lake_view_name
            flat["lake_task_name"] = enr.lake_task_name
            flat["lake_latest_partition_name"] = enr.lake_latest_partition_name
            flat["lake_row_num"] = enr.lake_latest_row_num
            flat["source_row_num"] = enr.source_table_row_num
            flat["average_physical_gb"] = enr.average_physical_gb
            flat["physical_primary_key"] = enr.physical_primary_key
            flat["system_belong"] = enr.system_belong
            flat["upstream_exists"] = enr.upstream_exists
            flat["in_lake"] = enr.in_lake
            flat["has_view"] = enr.has_view
            flat["project_exists"] = enr.project_exists
        if pl is not None:
            assumptions += list(pl.assumptions)
            flat["lake_table_name_estimated"] = pl.lake_table_name_estimated or flat["lake_table_name_estimated"]
            flat["lake_project_name"] = pl.lake_project_name or flat["lake_project_name"]
            flat["lake_view_name"] = pl.lake_view_name or flat["lake_view_name"]
            flat["lake_task_name"] = pl.lake_task_name or flat["lake_task_name"]
            flat["lake_latest_partition_name"] = pl.lake_latest_partition_name or flat["lake_latest_partition_name"]
            flat["lake_row_num"] = pl.lake_row_num
            flat["source_row_num"] = pl.source_row_num
            flat["average_physical_gb"] = pl.average_physical_gb
            flat["physical_primary_key"] = pl.physical_primary_key or flat["physical_primary_key"]
            flat["system_belong"] = pl.system_belong or flat["system_belong"]
            flat["upstream_exists"] = pl.upstream_exists
            flat["in_lake"] = pl.in_lake
            flat["has_view"] = pl.has_view
            flat["plan"] = pl.plan
            flat["cront"] = pl.cront
            flat["estimated_capacity_gb"] = pl.estimated_capacity_gb
            flat["notice"] = pl.notice
            flat["in_lake"] = pl.in_lake
        flat["assumptions"] = _dedupe(assumptions)

        # ---- 状态 ----
        state = config.ROW_OK
        reasons: list[str] = []
        skip_flag = bool(ov.get("skip") or ov.get("exclude"))
        if skip_flag:
            state = config.ROW_SKIPPED
            reasons = ["已手动跳过（不进入交付包）"]
        elif req.row_errors:
            state = config.ROW_SKIPPED
            reasons = list(req.row_errors)
        elif freason:
            state = config.ROW_SKIPPED
            reasons = [freason]
        elif pl is not None and pl.state == config.ROW_SKIPPED:
            state = config.ROW_SKIPPED
            reasons = [pl.state_reason or "本行未生成"]
        elif pl is not None and pl.meta_matched is False and not fields_ov:
            state = config.ROW_SKIPPED
            reasons = [pl.state_reason or "未匹配湖内元数据，本行未生成"]
        elif fields_ov:
            state = config.ROW_EDITED
            reasons = []
        elif flat["assumptions"]:
            state = config.ROW_ASSUMED
            reasons = list(flat["assumptions"])
        flat["state"] = state
        flat["reasons"] = reasons
        flat["state_reason"] = "；".join(reasons)
        out.append(flat)
    return out


def count_states(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {config.ROW_OK: 0, config.ROW_ASSUMED: 0, config.ROW_SKIPPED: 0, config.ROW_EDITED: 0}
    for r in rows:
        st = r.get("state") or config.ROW_OK
        if st in counts:
            counts[st] += 1
    counts["review_count"] = counts[config.ROW_ASSUMED] + counts[config.ROW_SKIPPED]
    return counts


def skipped_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if r.get("state") != config.ROW_SKIPPED:
            continue
        out.append(
            {
                "req_no": r.get("req_no", ""),
                "system_abbr_name": r.get("system_abbr_name", ""),
                "source_table_name": r.get("source_table_name", ""),
                "reason": r.get("state_reason", ""),
                "suggest": "在任务页总表修正字段后点「应用并重新生成」",
            }
        )
    return out
