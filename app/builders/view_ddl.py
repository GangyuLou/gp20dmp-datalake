"""建视图 DDL 生成（↔ ViewCreator）。"""
from __future__ import annotations

from app import config
from app.builders import table_ddl
from app.models import TableCfgRow


def column_info_in_view_str(cfg: TableCfgRow) -> str:
    items = [f"`{name}` comment '{comment}'" for name, _, comment in cfg.columns()]
    info = ",".join(items)
    part = "ods_ds_" if "`ds`" in info else "ds"
    return info + f",{part} comment '分区键yyyyMMdd'"


def build_view_ddl(cfg: TableCfgRow) -> str:
    if "视图" not in (cfg.plan or ""):
        return ""
    base = table_ddl.lake_table_name(cfg)
    if not base:
        return ""
    lake = base + "__hf" if "小时DI" in (cfg.plan or "") else base
    system_name, fixed = table_ddl.system_names(cfg)
    cols = table_ddl._with_parens(column_info_in_view_str(cfg))
    comment = cfg.table_comment
    sql = (
        f"create or replace view ods_{fixed}.v_{lake}({cols}) comment '{comment}' "
        f"as select * from ods_{fixed}.{lake};\n"
    )
    if system_name != fixed:
        sql += (
            f"create or replace view ods_{system_name}.v_{lake}({cols}) comment '{comment}' "
            f"as select * from ods_{fixed}.{lake};\n"
        )
    return sql


def build_view_ddls(cfg: TableCfgRow) -> list[str]:
    text = build_view_ddl(cfg)
    return [text] if text else []
