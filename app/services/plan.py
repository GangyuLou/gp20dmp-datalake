"""plan 阶段：规则引擎生成方案设计 27 列 + 方案 xlsx 导出（无公式、无 SQL 残留列）。"""
from __future__ import annotations

from pathlib import Path

import xlsxwriter

from app import config
from app.builders.notice import build_notice
from app.models import EXPLORE_COLUMNS, PLAN_COLUMNS, EnrichedRow, PlanRow

PLAN_ORDER = ["建表", "建视图", "日DI", "月DI", "增量DI", "全量DI", "小时DI", "重抽", "报告"]


def _to_float(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


DI_PRIORITY = ["小时DI", "月DI", "增量DI", "全量DI"]


def _di_component(row: EnrichedRow) -> tuple[str, list[str]]:
    method = (row.method or "").lower()
    remark = row.remark or ""
    time_col = (row.time_column_name or "").strip()
    increment_condition = (row.increment_condition or "").strip()
    explicit: list[str] = []
    if "小时" in method or "小时" in remark:
        explicit.append("小时DI")
    if any(token in remark for token in ("月DI", "月调度", "按月", "月度", "每月")):
        explicit.append("月DI")
    if "增量" in method or "增量" in remark or "增量" in increment_condition:
        explicit.append("增量DI")
    if "全量" in method or "全量" in remark:
        explicit.append("全量DI")

    notes: list[str] = []
    if len(explicit) > 1:
        chosen = next(k for k in DI_PRIORITY if k in explicit)
        notes.append(
            f"同时命中 {'、'.join(explicit)}，按优先级（小时DI > 月DI > 增量DI > 全量DI）取 {chosen}"
        )
        return chosen, notes
    if len(explicit) == 1:
        return explicit[0], notes
    if time_col:
        return "增量DI", notes
    if "离线" in method:
        return "日DI", notes

    notes.append("无法判定入湖方式/时间戳条件，按 日DI 推定")
    return "日DI", notes


def decide_plan(row: EnrichedRow) -> tuple[str, list[str]]:
    """返回 (初步方案字符串, 推定依据列表)。规则不阻断，多命中按优先级、零命中取默认。"""
    notes: list[str] = []
    parts: list[str] = []
    need_create = (not row.in_lake) or (not (row.lake_table_name_estimated or "").strip())
    if need_create:
        parts.append("建表")
    if not row.has_view:
        parts.append("建视图")

    di, di_notes = _di_component(row)
    notes.extend(di_notes)
    if di:
        parts.append(di)

    remark = row.remark or ""
    if "重抽" in remark:
        parts.append("重抽")
    if config.ENABLE_REPORT and "报告" in remark:
        parts.append("报告")

    ordered = [p for p in PLAN_ORDER if p in parts]
    return "，".join(ordered), notes


def lifecycle_factor_for_capacity(row: EnrichedRow, plan: str) -> int:
    if "月DI" in plan:
        return 12
    if _to_float(row.source_table_row_num) >= 1_000_000_000:
        return 7
    return 32


def build_plan_row(row: EnrichedRow) -> PlanRow:
    plan_str, plan_notes = decide_plan(row)
    capacity = _to_float(row.average_physical_gb) * lifecycle_factor_for_capacity(row, plan_str)
    assumptions = list(row.assumptions)
    for note in plan_notes:
        if note not in assumptions:
            assumptions.append(note)
    if row.meta_matched and _to_float(row.average_physical_gb) <= 0:
        msg = "湖内平均物理容量缺失，预估容量按 0 处理"
        if msg not in assumptions:
            assumptions.append(msg)
    if not row.meta_matched:
        msg = "未匹配湖内元数据，已按命名规则推定湖内表名/视图名；本行未生成"
        if msg not in assumptions:
            assumptions.append(msg)
    return PlanRow(
        req_no=row.req_no,
        system_name=row.system_abbr_name.lower(),
        fixed_system_name=row.system_abbr_name.lower(),
        database_type=row.source_database_type,
        database_name=row.source_database_name,
        schema_name=row.source_schema_name,
        source_table_name=row.source_table_name.replace(" ", ""),
        time_column=row.time_column_name.replace(" ", ""),
        time_format="",
        business_primary_key=row.physical_primary_key,
        upstream_exists=row.upstream_exists,
        in_lake=row.in_lake,
        has_view=row.has_view,
        physical_primary_key=row.physical_primary_key,
        source_row_num=row.source_table_row_num,
        lake_row_num=row.lake_latest_row_num,
        lake_table_name_estimated=row.lake_table_name_estimated,
        lake_view_name=row.lake_view_name,
        lake_latest_partition_name=row.lake_latest_partition_name,
        lake_task_name=row.lake_task_name,
        lake_task_latest_finish_time=row.lake_task_latest_finish_time,
        source_system_name=row.meta_system_name or row.system_name,
        system_belong=row.system_belong,
        plan=plan_str,
        cront="0",
        remark=row.remark,
        estimated_capacity_gb=capacity,
        source_database_type_raw=row.source_database_type,
        lake_project_name=row.lake_project_name,
        source_column_full_list=row.source_column_full_list,
        average_physical_gb=_to_float(row.average_physical_gb),
        system_name_cn=row.system_name,
        appsystem_name=row.appsystem_name,
        method=row.method,
        time_column_raw=row.time_column_name,
        main_address_prod=row.main_address_prod,
        slave_address_prod=row.slave_address_prod,
        address_sit=row.address_sit,
        owner_user=row.owner_user,
        req_submitter=row.req_submitter,
        source_file=row.source_file,
        source_row_no=row.source_row_no,
        notice=build_notice(plan_str),
        environment=row.environment,
        source_contact=row.source_contact,
        meta_matched=row.meta_matched,
        assumptions=assumptions,
        row_errors=list(row.row_errors),
        excluded=row.excluded,
        override_key=row.override_key,
    )


def build_plan(enriched_rows: list[EnrichedRow]) -> list[PlanRow]:
    return [build_plan_row(r) for r in enriched_rows]


def export_plan_xlsx(plan_rows: list[PlanRow], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = xlsxwriter.Workbook(str(path))
    ws1 = wb.add_worksheet("需求分析结果")
    ws1.write_row(0, 0, [cn for _, cn in PLAN_COLUMNS])
    for r_idx, row in enumerate(plan_rows, start=1):
        for c_idx, (field, _) in enumerate(PLAN_COLUMNS):
            value = getattr(row, field, "")
            if isinstance(value, bool):
                value = "是" if value else "否"
            ws1.write(r_idx, c_idx, value)

    ws2 = wb.add_worksheet("探查数据")
    ws2.write_row(0, 0, [""] + [name for _, name in EXPLORE_COLUMNS])
    for r_idx, row in enumerate(plan_rows, start=1):
        for c_idx, (field, _) in enumerate(EXPLORE_COLUMNS, start=1):
            value = getattr(row, field, "")
            if isinstance(value, bool):
                value = "是" if value else "否"
            ws2.write(r_idx, c_idx, value)
    wb.close()
    return path
