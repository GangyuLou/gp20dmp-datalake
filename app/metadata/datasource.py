"""数据源命名、数据库类型标签与 JDBC URL 推导（对齐 demo TableInfo / 示例文档）。"""
from __future__ import annotations

from app import config


def split_ob_value(value: str) -> tuple[str, str]:
    text = str(value or "").strip()
    if "#" in text:
        db, cluster = text.split("#", 1)
        return db.strip(), cluster.strip()
    return text, ""


def lake_datasource_name(db_type: str, db: str, schema: str = "") -> str:
    t = config.tableinfo_db_type(db_type)
    db_part, _ = split_ob_value(db)
    db_l = db_part.lower()
    schema_l = (schema or "").lower()
    if t == "oracle":
        return f"ods_{db_l}"
    if t == "mysql":
        return f"{db_l}_ms"
    if t in ("oceanbase", "ob_mysql", "ob"):
        return f"ob_{db_l}"
    if t == "tdsql":
        return f"td_{db_l}"
    if t in ("td_mysql", "tdsql_ms"):
        return f"td_{schema_l}"
    if t == "dm":
        return f"dm_{db_l}"
    if t == "db2":
        return f"db2_{db_l}"
    if t == "clickhouse":
        return f"ch_{db_l}"
    if t in ("pg", "postgresql"):
        return f"pg_{db_l}"
    if t == "gaussdb":
        return f"gs_{db_l}"
    return f"_{db_l}"


def metadata_datasource_name(
    db_type: str, abbr: str, db: str, cluster: str = ""
) -> str:
    t = config.tableinfo_db_type(db_type)
    abbr_l = (abbr or "").lower()
    db_part, db_cluster = split_ob_value(db)
    db_l = db_part.lower()
    if t in ("oceanbase", "ob_mysql", "ob"):
        prefix = "ob"
        cluster_l = (cluster or db_cluster).lower()
        return f"{prefix}__{abbr_l}__{cluster_l}__{db_l}"
    prefixes = {
        "oracle": "ods",
        "mysql": "ms",
        "tdsql": "td",
        "td_mysql": "td",
        "tdsql_ms": "td",
        "dm": "dm",
        "db2": "db2",
        "clickhouse": "ch",
        "pg": "pg",
        "postgresql": "pg",
        "gaussdb": "gs",
    }
    prefix = prefixes.get(t, "ods")
    return f"{prefix}_{abbr_l}_{db_l}"


def datasource_account(db_type: str, db: str, account: str) -> str:
    t = config.tableinfo_db_type(db_type)
    db_part, cluster = split_ob_value(db)
    if t in ("oceanbase", "ob_mysql", "ob") and cluster:
        return f"{account}@{db_part}#{cluster}"
    return account


def _address(address: str) -> str:
    addr = (address or "").strip()
    if "#" in addr:
        addr = addr.split("#", 1)[0]
    return addr


def jdbc_url(db_type: str, address: str, db: str) -> str:
    t = config.tableinfo_db_type(db_type)
    addr = _address(address) or "{ip}:{port}"
    db_part, _ = split_ob_value(db)
    db_l = db_part or ""
    if t == "oracle":
        return f"jdbc:oracle:thin:@//{addr}/{db_l}"
    if t == "mysql":
        return f"jdbc:mysql://{addr}/{db_l}"
    if t in ("oceanbase", "ob_mysql", "ob"):
        return f"jdbc:oceanbase://{addr}/{db_l}"
    if t == "tdsql":
        return f"jdbc:postgresql://{addr}/{db_l}"
    if t in ("td_mysql", "tdsql_ms"):
        return f"jdbc:mysql://{addr}/{db_l}"
    if t in ("pg", "postgresql", "gaussdb"):
        return f"jdbc:postgresql://{addr}/{db_l}"
    if t == "dm":
        return f"jdbc:dm://{addr}/{db_l}"
    if t == "db2":
        return f"jdbc:db2://{addr}/{db_l}"
    if t == "clickhouse":
        return f"jdbc:clickhouse://{addr}/{db_l}"
    if t == "mongo":
        return f"mongodb://{addr}/{db_l}"
    if t == "adb":
        return f"jdbc:mysql://{addr}/{db_l}"
    if t == "sqlserver":
        return f"jdbc:sqlserver://{addr};databaseName={db_l}"
    return f"jdbc:mysql://{addr}/{db_l}"


def db_label(db_type: str) -> str:
    return config.db_type_label(db_type)
