"""tables_cfg 阶段：生成 tables.cfg（等价 生成table_cfg(NEW).sql）与解析上传覆盖。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app import config
from app.builders.notice import build_notice
from app.metadata.provider import BaseProvider, OdpsError
from app.models import PlanRow, TableCfgRow


class TablesCfgError(RuntimeError):
    pass


def clean_comment(value: Any) -> str:
    """对齐 SQL：去除 \\s、!、#、'、0x00-0x32；长度 >= 1000 时截断为 1000 + '...'。"""
    s = str(value if value is not None else "")
    s = re.sub(r"[\s!#']", "", s)
    s = "".join(ch for ch in s if ord(ch) > 0x32)
    if len(s) >= 1000:
        s = s[:1000] + "..."
    return s


def _type_group(db_type: str) -> str:
    t = config.tableinfo_db_type(config.normalize_parse_db_type(db_type) or db_type)
    if t in ("oceanbase", "ob_mysql"):
        return "ob"
    if t in ("tdsql", "td_mysql", "tdsql_ms"):
        return "tdsql"
    if t in ("pg", "postgresql"):
        return "pg"
    return t


def field_type_code(source_type: Any) -> str:
    t = str(source_type or "").strip().lower()
    if "int" in t:
        return "i"
    if re.search(r"date|time", t):
        return "t"
    return ""


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def render_tables_cfg(rows: list[TableCfgRow]) -> str:
    return "\n".join(r.to_line() for r in rows)


def parse_tables_cfg_text(text: str) -> list[TableCfgRow]:
    raw_lines = [ln.rstrip("\r") for ln in text.split("\n")]
    lines = [ln for ln in raw_lines if ln.strip() != ""]
    lines = sorted(set(lines))
    rows: list[TableCfgRow] = []
    for idx, line in enumerate(lines, start=1):
        try:
            rows.append(TableCfgRow.from_line(line))
        except ValueError as exc:
            raise TablesCfgError(f"tables.cfg 第 {idx} 行解析失败: {exc}") from exc
    return rows


def parse_tables_cfg(path: Path) -> list[TableCfgRow]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TablesCfgError(f"tables.cfg 非 UTF-8 编码: {exc}") from exc
    return parse_tables_cfg_text(text)


def _match_key(
    system_name: str, db_type: str, db: str, schema: str, table: str
) -> tuple[str, str, str, str, str]:
    return (
        (system_name or "").lower(),
        _type_group(db_type),
        (db or "").lower(),
        (schema or "").lower(),
        (table or "").lower(),
    )


def _system_info(plan_row: PlanRow, main_projects: dict[str, str]) -> str:
    fixed = (plan_row.fixed_system_name or "").lower()
    main_project = main_projects.get(fixed) or main_projects.get((plan_row.system_name or "").lower(), "")
    suffix = plan_row.system_name
    if main_project:
        m = re.match(r"^ods_(.*)$", main_project)
        if m:
            suffix = m.group(1)
    if (plan_row.fixed_system_name or "").lower() == (plan_row.system_name or "").lower():
        return suffix
    return f"{plan_row.system_name}!{suffix}"


def _collect_columns(rows: list[dict[str, Any]]) -> tuple[str, str, str]:
    picked: dict[tuple[int, str], dict[str, Any]] = {}
    for r in rows:
        name = str(r.get("source_field_name") or "").strip()
        if not name or any(ch in name for ch in "$.-"):
            continue
        ordid = _to_int(r.get("source_field_ordid"), -1)
        if ordid < 0:
            continue
        picked.setdefault((ordid, name), r)
    ordered = [picked[k] for k in sorted(picked, key=lambda k: (k[0], k[1]))]
    names = "!".join(str(r["source_field_name"]).strip() for r in ordered)
    types = "!".join(field_type_code(r.get("source_field_type")) for r in ordered)
    comments = "!".join(clean_comment(r.get("source_field_comment")) for r in ordered)
    comments = comments.replace('"', "/").replace("{", "/").replace("}", "/")
    return names, types, comments


def _load_snapshot(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    import json

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save_snapshot(path: Path | None, payload: dict[str, Any]) -> None:
    if path is None:
        return
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, default=str), encoding="utf-8")


def build_tables_cfg(
    plan_rows: list[PlanRow],
    provider: BaseProvider,
    snapshot_path: Path | None = None,
    allow_fetch: bool = True,
) -> tuple[list[TableCfgRow], list[dict[str, Any]]]:
    """入湖配置生成（多来源）：

    - 来源 1（direct）：只读查询 MaxCompute 元数据表（provider.query_metadata_*）；
    - 来源 2（cache）：复用上次查询快照（不访问 ODPS，plan 字段修改时秒级重算）；
    - 查询失败自动回退快照；两者皆无才报错。
    """
    valid = [p for p in plan_rows if not p.excluded and not p.row_errors and p.meta_matched]
    errors: list[dict[str, Any]] = []
    if not valid:
        return [], errors

    systems = sorted(
        {s for p in valid for s in (p.fixed_system_name, p.system_name, p.system_name_cn) if s}
    )
    tables = sorted({p.source_table_name for p in valid if p.source_table_name})
    fixed_systems = sorted({p.fixed_system_name or p.system_name for p in valid})
    snapshot = None if allow_fetch else _load_snapshot(snapshot_path)
    if snapshot is None:
        try:
            dtl_rows = provider.query_metadata_dtl(systems, tables)
            main_projects = provider.query_main_project(fixed_systems)
            app_names = provider.query_appsystem_names(
                sorted({p.fixed_system_name or p.system_name for p in valid})
            )
            _save_snapshot(
                snapshot_path,
                {"dtl_rows": dtl_rows, "main_projects": main_projects, "app_names": app_names},
            )
        except OdpsError as exc:
            snapshot = _load_snapshot(snapshot_path)
            if snapshot is None:
                for p in valid:
                    errors.append(
                        {"row_key": p.row_key, "messages": [f"湖内配置元数据查询失败: {exc}"]}
                    )
                return [], errors
    if snapshot is not None:
        dtl_rows = snapshot.get("dtl_rows") or []
        main_projects = snapshot.get("main_projects") or {}
        app_names = snapshot.get("app_names") or {}

    groups: dict[tuple[str, str, str, str, str], list[dict[str, Any]]] = {}
    for r in dtl_rows or []:
        key = _match_key(
            str(r.get("system_name") or ""),
            str(r.get("source_database_type") or r.get("database_type") or ""),
            str(r.get("source_database_name") or r.get("database_name") or ""),
            str(r.get("source_schema_name") or r.get("schema_name") or ""),
            str(r.get("source_table_name") or r.get("table_name") or ""),
        )
        groups.setdefault(key, []).append(r)

    out: list[TableCfgRow] = []
    for p in valid:
        rows: list[dict[str, Any]] = []
        for sys_candidate in (p.fixed_system_name, p.system_name, p.system_name_cn):
            if not sys_candidate:
                continue
            key = _match_key(
                sys_candidate, p.database_type, p.database_name, p.schema_name, p.source_table_name
            )
            if groups.get(key):
                rows = groups[key]
                break
        if not rows:
            errors.append(
                {
                    "row_key": p.row_key,
                    "messages": [
                        f"维表 dim_datalake_metadata_dtl_df 未查到 {p.fixed_system_name or p.system_name}."
                        f"{p.schema_name}.{p.source_table_name} 列信息，无法生成 tables.cfg"
                    ],
                }
            )
            continue
        latest_date = max(str(r.get("statistics_date") or "") for r in rows)
        latest_rows = [r for r in rows if str(r.get("statistics_date") or "") == latest_date]
        column_names, column_types, column_comments = _collect_columns(rows)
        if not column_names:
            errors.append(
                {
                    "row_key": p.row_key,
                    "messages": [f"维表未查到有效列（{p.source_table_name}）"],
                }
            )
            continue

        table_comment = clean_comment(latest_rows[0].get("source_table_comment"))
        num_rows = latest_rows[0].get("source_table_num_rows")
        if num_rows in (None, ""):
            num_rows = p.source_row_num
        abbr = (p.fixed_system_name or p.system_name).lower()
        sys_name_cn = app_names.get(abbr) or p.appsystem_name or ""
        sys_name_cn = str(sys_name_cn).replace("\r", "").replace("\n", "")
        plan_text = p.plan or ""
        out.append(
            TableCfgRow(
                system_info=_system_info(p, main_projects),
                database_type=p.database_type,
                database_name=p.database_name,
                schema_name=p.schema_name,
                table_name=p.source_table_name,
                table_comment=table_comment,
                column_names=column_names,
                column_types=column_types,
                column_comments=column_comments,
                source_table_num_rows=str(num_rows if num_rows is not None else ""),
                time_column=(p.time_column or "").replace(" ", ""),
                time_format=p.time_format or "",
                logical_pk=p.physical_primary_key or p.business_primary_key or "",
                cront=str(p.cront if p.cront != "" else "0"),
                plan=plan_text,
                notice=p.notice or build_notice(plan_text),
                average_physical_gb=float(p.estimated_capacity_gb or 0.0),
                system_chinese_name=sys_name_cn,
                system_name=p.system_name,
                source_database_type_raw=p.database_type,
                source_file=p.source_file,
            )
        )

    out.sort(
        key=lambda c: (
            c.system_name,
            c.database_type,
            c.database_name,
            c.schema_name,
            c.table_name,
        )
    )
    return out, errors
