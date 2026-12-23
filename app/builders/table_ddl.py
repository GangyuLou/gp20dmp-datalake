"""建表 DDL 生成（↔ TableCreator）。"""
from __future__ import annotations

from app import config
from app.models import TableCfgRow


def system_names(cfg: TableCfgRow) -> tuple[str, str]:
    info = cfg.system_info or ""
    if "!" in info:
        system_name = info.split("!")[0]
        fixed = info.split("!")[1].replace("@", "")
    else:
        system_name = info.replace("@", "")
        fixed = info.replace("@", "")
    return system_name, fixed


def db_type(cfg: TableCfgRow) -> str:
    return config.tableinfo_db_type(cfg.database_type)


def lake_table_name(cfg: TableCfgRow) -> str:
    t = db_type(cfg)
    db = (cfg.database_name or "").lower()
    sch = (cfg.schema_name or "").lower()
    tbl = (cfg.table_name or "").lower()
    if t == "oracle":
        return f"{db}_{sch}_{tbl}"
    if t == "mysql":
        return f"{db}_ms_{tbl}"
    if t == "db2":
        return f"{db}_{sch}_{tbl}"
    if t == "dm":
        return f"dm_{db}_{sch}_{tbl}"
    if t == "tdsql":
        return f"td_{db}_{sch}_{tbl}"
    if t == "td_mysql":
        return f"td_{db}_ms_{tbl}"
    if t in ("oceanbase", "ob_mysql", "ob"):
        return f"ob_{db}_{sch}_{tbl}"
    if t in ("postgresql", "pg"):
        return f"pg_{db}_{sch}_{tbl}"
    if t == "mongo":
        return f"mg_{db}_{sch}_{tbl}"
    if t == "gaussdb":
        return f"gs_{db}_{sch}_{tbl}"
    return ""


def effective_lake_table(cfg: TableCfgRow) -> str:
    lake = lake_table_name(cfg)
    if lake and "小时DI" in (cfg.plan or ""):
        lake += "__hf"
    return lake


def _column_type(sql_code: str) -> str:
    code = (sql_code or "").strip()
    if code == "t":
        return "TIMESTAMP"
    if code == "i":
        return "BIGINT"
    return "STRING"


def column_info_str(cfg: TableCfgRow) -> str:
    items = []
    for name, code, comment in cfg.columns():
        items.append(f"`{name}` {_column_type(code)} comment '{comment}'")
    return ",".join(items)


def _with_parens(text: str) -> str:
    return text.replace("$", "_").replace("(", "（").replace(")", "）")


def _to_int(value) -> int:
    try:
        return int(float(str(value or "0").replace(",", "")))
    except (TypeError, ValueError):
        return 0


def lifecycle_days(cfg: TableCfgRow) -> int:
    if "月DI" in (cfg.plan or ""):
        return 400
    if _to_int(cfg.source_table_num_rows) >= 1_000_000_000:
        return 7
    return 32


def _create_block(fixed: str, lake: str, cols: str, comment: str, part: str, life: int) -> str:
    return (
        f"drop table if exists ods_{fixed}.{lake};\n"
        f"create table if not exists ods_{fixed}.{lake}({cols}) comment '{comment}' "
        f"partitioned by({part} string comment '分区字段yyyyMMdd') stored as aliorc lifecycle {life};\n"
    )


def build_table_ddl(cfg: TableCfgRow) -> str:
    plan = cfg.plan or ""
    base = lake_table_name(cfg)
    if not base:
        return ""
    if "建表" in plan:
        lake = base + "__hf" if "小时DI" in plan else base
    else:
        return ""
    _, fixed = system_names(cfg)
    cols = _with_parens(column_info_str(cfg))
    part = "ods_ds_" if "`ds`" in cols else "ds"
    comment = cfg.table_comment
    life = lifecycle_days(cfg)
    ddl = _create_block(fixed, lake, cols, comment, part, life)
    if "增量DI" in plan or "小时DI" in plan:
        ddl += _create_block(
            fixed, lake + "_increment", cols, comment + "（增量表）", part, life
        )
    return ddl


def build_table_ddls(cfg: TableCfgRow) -> list[str]:
    text = build_table_ddl(cfg)
    return [text] if text else []
