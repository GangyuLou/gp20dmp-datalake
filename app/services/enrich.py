"""enrich 阶段：两轮只读 ODPS 元数据查询 + 派生列（对齐 demo generate_plan 的 VLOOKUP 口径）。"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from app import config
from app.metadata import cache as metadata_cache
from app.metadata.provider import BaseProvider, OdpsError
from app.models import EnrichedRow, RequirementRow

PROJECT_PREFIX = "ods_"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _to_num(value: Any) -> int | float | str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    try:
        num = Decimal(text)
        return int(num) if num == num.to_integral_value() else float(num)
    except Exception:  # noqa: BLE001
        return text


def _norm_text(value: Any) -> str:
    return str(value if value is not None else "").strip().lower()


def _type_group(db_type: str) -> str:
    t = config.tableinfo_db_type(config.normalize_parse_db_type(db_type) or db_type)
    if t in ("oceanbase", "ob_mysql", "ob"):
        return "ob"
    if t in ("tdsql", "td_mysql", "tdsql_ms"):
        return "tdsql"
    if t in ("pg", "postgresql"):
        return "pg"
    return t


def _project_suffix(project_name: str) -> str:
    p = _norm_text(project_name)
    return p[len(PROJECT_PREFIX):] if p.startswith(PROJECT_PREFIX) else p


def _record_composite(record: dict[str, Any]) -> str:
    return (
        _project_suffix(str(record.get("lake_project_name_estimated") or ""))
        + _type_group(str(record.get("source_database_type") or ""))
        + _norm_text(record.get("source_database_name"))
        + _norm_text(record.get("source_schema_name"))
        + _norm_text(record.get("source_table_name"))
    )


def _row_composite(row: RequirementRow) -> str:
    return (
        _norm_text(row.system_abbr_name)
        + _type_group(row.source_database_type)
        + _norm_text(row.source_database_name)
        + _norm_text(row.source_schema_name)
        + _norm_text(row.source_table_name).replace(" ", "")
    )


def _row_table_key(row: RequirementRow) -> str:
    return (
        _type_group(row.source_database_type)
        + _norm_text(row.source_database_name)
        + _norm_text(row.source_schema_name)
        + _norm_text(row.source_table_name).replace(" ", "")
    )


def _record_table_key(record: dict[str, Any]) -> str:
    return (
        _type_group(str(record.get("source_database_type") or ""))
        + _norm_text(record.get("source_database_name"))
        + _norm_text(record.get("source_schema_name"))
        + _norm_text(record.get("source_table_name"))
    )


def _pk_from_record(record: dict[str, Any]) -> str:
    pk = str(record.get("pk_columns") or "").strip()
    if pk:
        return pk
    raw = str(record.get("source_column_pk_list") or "").strip()
    if raw.startswith("[") or raw.startswith("("):
        return raw[1:]
    return raw


def _clean_flag(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    return "" if text in ("", "0", "None", "nan") else text


def _record_to_enriched(row: RequirementRow, record: dict[str, Any], queried_at: str) -> EnrichedRow:
    e = EnrichedRow(**row.model_dump())
    e.lake_project_name = str(record.get("lake_project_name_estimated") or "")
    e.lake_table_name_estimated = str(record.get("lake_table_name_estimated") or "")
    e.lake_latest_partition_name = _clean_flag(record.get("lake_latest_partition_name"))
    e.lake_latest_row_num = _to_num(record.get("lake_latest_row_num"))
    e.source_table_row_num = _to_num(record.get("source_table_row_num"))
    e.meta_source_database_type = str(record.get("source_database_type") or "")
    e.meta_source_database_name = str(record.get("source_database_name") or "")
    e.meta_source_schema_name = str(record.get("source_schema_name") or "")
    e.meta_source_table_name = str(record.get("source_table_name") or "")
    e.physical_primary_key = _pk_from_record(record)
    e.lake_view_name = _clean_flag(record.get("lake_view_name"))
    e.lake_task_name = _clean_flag(record.get("lake_task_name"))
    e.lake_task_latest_finish_time = str(record.get("lake_task_latest_finish_time") or "")
    e.source_column_full_list = str(record.get("source_column_full_list") or "")
    e.meta_system_name = str(record.get("system_name") or "")
    e.system_belong = str(record.get("system_belong") or "")
    e.appsystem_name = str(record.get("appsystem_name") or "")
    e.average_physical_gb = _to_float(record.get("average_physical_gb"))
    e.upstream_exists = True
    e.in_lake = bool(e.lake_task_name)
    e.has_view = bool(e.lake_view_name)
    e.queried_at = queried_at
    e.meta_matched = True
    return e


def tentative_lake_table(row: RequirementRow) -> str:
    """未匹配湖内元数据时按命名规则推湖内表名（仅用于展示与推定）。"""
    db_type = config.tableinfo_db_type(
        config.normalize_parse_db_type(row.source_database_type) or row.source_database_type
    )
    tpl = config.LAKE_TABLE_TEMPLATES.get(db_type)
    if not tpl:
        return ""
    return tpl.format(
        db=(row.source_database_name or "").lower(),
        schema=(row.source_schema_name or "").lower(),
        table=(row.source_table_name or "").lower(),
    )


def _unmatched_row(row: RequirementRow, message: str) -> EnrichedRow:
    e = EnrichedRow(**row.model_dump())
    e.meta_matched = False
    e.upstream_exists = False
    e.in_lake = False
    e.has_view = False
    if not e.lake_project_name and row.system_abbr_name:
        e.lake_project_name = f"ods_{row.system_abbr_name.lower()}"
    if not e.lake_table_name_estimated:
        e.lake_table_name_estimated = tentative_lake_table(row)
    if message not in e.assumptions:
        e.assumptions = list(e.assumptions) + [message]
    return e


def pick_record(
    row: RequirementRow,
    records: list[dict[str, Any]],
    allow_table_only: bool = False,
) -> dict[str, Any] | None:
    row_key = _row_composite(row)
    for rec in records:
        if _record_composite(rec) == row_key:
            return rec
    row_table = _row_table_key(row)
    candidates = [rec for rec in records if _record_table_key(rec) == row_table]
    if not candidates and allow_table_only:
        table_name = _norm_text(row.source_table_name).replace(" ", "")
        candidates = [
            rec
            for rec in records
            if _norm_text(rec.get("source_table_name")).replace(" ", "") == table_name
        ]
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        return sorted(candidates, key=lambda r: str(r.get("lake_project_name_estimated") or ""))[0]
    return None


def enrich(
    rows: list[RequirementRow],
    provider: BaseProvider,
    cache: metadata_cache.MetadataCache | None = None,
) -> list[EnrichedRow]:
    result_by_key: dict[str, EnrichedRow] = {}
    pending: list[RequirementRow] = []

    for row in rows:
        if row.excluded:
            result_by_key[row.row_key] = EnrichedRow(**row.model_dump())
            continue
        key = metadata_cache.cache_key(
            row.source_database_type,
            row.source_database_name,
            row.source_schema_name,
            row.source_table_name,
        )
        cached = cache.get(key) if cache else None
        if cached and cached.get("record"):
            result_by_key[row.row_key] = _record_to_enriched(
                row, cached["record"], cached.get("queried_at", "")
            )
        else:
            pending.append(row)

    if pending:
        keys1 = sorted(
            {
                f"{r.system_abbr_name}{r.source_table_name}".replace(" ", "").lower()
                for r in pending
                if r.system_abbr_name and r.source_table_name
            }
        )
        round1: list[dict[str, Any]] = []
        try:
            round1 = provider.query_metadata_info(keys1, by_table_only=False) if keys1 else []
        except OdpsError as exc:
            for row in pending:
                result_by_key[row.row_key] = _unmatched_row(row, f"湖内元数据查询失败（{exc}），已按命名规则推定湖内表名，本行未生成")
            pending = []

        unmatched: list[RequirementRow] = []
        for row in pending:
            rec = pick_record(row, round1)
            if rec:
                now = _now()
                result_by_key[row.row_key] = _record_to_enriched(row, rec, now)
                if cache:
                    cache.set(
                        metadata_cache.cache_key(
                            row.source_database_type,
                            row.source_database_name,
                            row.source_schema_name,
                            row.source_table_name,
                        ),
                        rec,
                        now,
                    )
            else:
                unmatched.append(row)

        if unmatched:
            keys2 = sorted(
                {r.source_table_name.replace(" ", "").lower() for r in unmatched if r.source_table_name}
            )
            round2: list[dict[str, Any]] = []
            try:
                round2 = provider.query_metadata_info(keys2, by_table_only=True) if keys2 else []
            except OdpsError as exc:
                for row in unmatched:
                    result_by_key[row.row_key] = _unmatched_row(row, f"湖内元数据查询失败（{exc}），已按命名规则推定湖内表名，本行未生成")
                unmatched = []
            all_records = list(round1) + list(round2)
            for row in unmatched:
                rec = pick_record(row, all_records, allow_table_only=True)
                if rec:
                    now = _now()
                    result_by_key[row.row_key] = _record_to_enriched(row, rec, now)
                    if cache:
                        cache.set(
                            metadata_cache.cache_key(
                                row.source_database_type,
                                row.source_database_name,
                                row.source_schema_name,
                                row.source_table_name,
                            ),
                            rec,
                            now,
                        )
                else:
                    result_by_key[row.row_key] = _unmatched_row(
                        row,
                        "未匹配到湖内元数据（两轮均未查到，禁止按“上游不存在”处理），已按命名规则推定湖内表名；本行未生成，请核对库/schema/表名或刷新元数据",
                    )

    out: list[EnrichedRow] = []
    for row in rows:
        out.append(result_by_key.get(row.row_key) or EnrichedRow(**row.model_dump()))
    return out
