"""全局配置：路径、常量、ODPS 连接（凭据仅从环境变量读取）。"""
from __future__ import annotations

import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"
TEMPLATES_DIR = APP_DIR / "templates"
PERMISSION_TEMPLATES_DIR = TEMPLATES_DIR / "permissions"
EXPLORE_TEMPLATES_DIR = TEMPLATES_DIR / "explore"
PROJECT_XML_TEMPLATE = TEMPLATES_DIR / "project.xml"
DATA_DIR = Path(os.environ.get("DATALAKE_DATA_DIR", str(BASE_DIR / "data")))
CACHE_DIR = DATA_DIR / "cache"
DB_PATH = DATA_DIR / "app.db"

# ODPS 只读连接（内网）
ODPS_ENDPOINT = os.environ.get("ODPS_ENDPOINT", "http://30.38.7.139/odps/api")
ODPS_TUNNEL_ENDPOINT = os.environ.get("ODPS_TUNNEL_ENDPOINT", "http://30.38.7.139/tunnel")
ODPS_PROJECT = os.environ.get("ODPS_PROJECT", "cdm_gp20dmp_pub")
ODPS_ACCESS_ID = os.environ.get("ODPS_ACCESS_ID", "")
ODPS_ACCESS_KEY = os.environ.get("ODPS_ACCESS_KEY", "")
ODPS_SQL_SETTINGS = {
    "odps.sql.hive.compatible": "true",
    "odps.sql.submit.mode": "script",
}

# 固定业务常量
OWNER_ID = "5254033026945094004"
DEFAULT_READONLY_ACCOUNT = "jtsjzt2020"
PASSWORD_PLACEHOLDER = "<口令由台账/管理员填写且固定不变>"
TICKET_PLACEHOLDER = "待回填"
APP_SYSTEM_NAME = "集团2020版数据中台"
NET_SOURCE_ADDRESS = "21.118.0.0/16"
DBBRIDGE_IP = "29.23.113.107"
METADATA_PROJECT = "ods_db_metadata"

# 默认关闭的能力（红线：不擅自打开）
ENABLE_FULL_DI = False
ENABLE_REPORT = False
ENABLE_DEV_TABLES = False

FILENAME_RE = re.compile(
    r"(?i)^([a-z0-9]+\-\d{6}\-\d{3})_Fr[^\-]+\.xls[x]{0,1}$"
)

# 需求文档表头关键字 -> 字段
HEADER_KEYWORDS: list[tuple[str, str]] = [
    ("cims源系统中文名", "system_name"),
    ("cims英文简称", "system_abbr_name"),
    ("入湖环境", "environment"),
    ("入湖方式", "method"),
    ("数据库类型", "source_database_type"),
    ("生产database", "source_database_name"),
    ("生产schema", "source_schema_name"),
    ("源表名", "source_table_name"),
    ("物理主键", "logical_primary_key_column_name"),
    ("时间戳字段", "time_column_name"),
    ("增量条件", "increment_condition"),
    ("生产主库ip:port", "main_address_prod"),
    ("生产备库或副本ip:port", "slave_address_prod"),
    ("测试database或ob集群", "sit_database"),
    ("测试schema", "source_schema_name_sit"),
    ("测试库ip:port", "address_sit"),
    ("需求提出人", "req_submitter"),
    ("备注", "remark"),
    ("生产建表user", "owner_user"),
    ("建表user", "owner_user"),
    ("源端联系人", "source_contact"),
]

# 数据库类型归一（parse）
DB_TYPE_PARSE_MAP = {
    "ob-oracle": "oceanbase",
    "ob": "oceanbase",
    "oceanbase": "oceanbase",
    "ob-mysql": "ob_mysql",
    "oceanbase-mysql": "ob_mysql",
    "ob_mysql": "ob_mysql",
    "tdsql-pg版": "tdsql",
    "tdsql-pg": "tdsql",
    "tdsql": "tdsql",
    "tdsql-mysql版": "tdsql_ms",
    "tdsql-mysql": "tdsql_ms",
    "tdsql_ms": "tdsql_ms",
    "postgresql": "pg",
    "pg": "pg",
    "mysql": "mysql",
    "oracle": "oracle",
    "db2": "db2",
    "dm": "dm",
    "clickhouse": "clickhouse",
    "gaussdb": "gaussdb",
    "mongo": "mongo",
    "mongodb": "mongo",
    "adb": "adb",
    "sqlserver": "sqlserver",
}

# TableInfo 口径的别名映射（5.6）
DB_TYPE_TABLEINFO_ALIAS = {
    "ob-oracle": "oceanbase",
    "ob": "oceanbase",
    "ob-mysql": "ob_mysql",
    "tdsql-pg版": "tdsql",
    "tdsql-mysql版": "td_mysql",
    "tdsql_ms": "td_mysql",
}

DB_TYPE_LABELS = {
    "ob-oracle": "OB-Oracle",
    "ob": "OB-Oracle",
    "oceanbase": "OB-Oracle",
    "ob-mysql": "OB-MySQL",
    "ob_mysql": "OB-MySQL",
    "tdsql": "TDSQL-PG",
    "tdsql-pg版": "TDSQL-PG",
    "tdsql-pg": "TDSQL-PG",
    "tdsql-mysql版": "TDSQL-MySQL",
    "tdsql_ms": "TDSQL-MySQL",
    "td_mysql": "TDSQL-MySQL",
    "mysql": "MySQL",
    "pg": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "oracle": "Oracle",
    "db2": "DB2",
    "dm": "DM",
    "clickhouse": "ClickHouse",
    "gaussdb": "GaussDB",
    "mongo": "MongoDB",
    "mongodb": "MongoDB",
    "adb": "ADB",
    "sqlserver": "SQLServer",
}

# 湖内表名模板（5.6）
LAKE_TABLE_TEMPLATES = {
    "oracle": "{db}_{schema}_{table}",
    "db2": "{db}_{schema}_{table}",
    "mysql": "{db}_ms_{table}",
    "dm": "dm_{db}_{schema}_{table}",
    "tdsql": "td_{db}_{schema}_{table}",
    "td_mysql": "td_{db}_ms_{table}",
    "oceanbase": "ob_{db}_{schema}_{table}",
    "ob_mysql": "ob_{db}_{schema}_{table}",
    "ob": "ob_{db}_{schema}_{table}",
    "pg": "pg_{db}_{schema}_{table}",
    "postgresql": "pg_{db}_{schema}_{table}",
    "mongo": "mg_{db}_{schema}_{table}",
    "gaussdb": "gs_{db}_{schema}_{table}",
}

# DI 数据源名模板
DI_DATASOURCE_TEMPLATES = {
    "oracle": "ods_{db}",
    "mysql": "{db}_ms",
    "oceanbase": "ob_{db}",
    "ob_mysql": "ob_{db}",
    "tdsql": "td_{db}",
    "td_mysql": "td_{schema}",
    "dm": "dm_{db}",
    "db2": "db2_{db}",
    "clickhouse": "ch_{db}",
    "pg": "pg_{db}",
    "postgresql": "pg_{db}",
    "gaussdb": "gs_{db}",
}

METADATA_DATASOURCE_PREFIXES = {
    "oracle": "ods",
    "mysql": "ms",
    "oceanbase": "ob",
    "ob_mysql": "ob",
    "tdsql": "td",
    "td_mysql": "td",
    "dm": "dm",
    "db2": "db2",
    "clickhouse": "ch",
    "pg": "pg",
    "gaussdb": "gs",
}

STEP_TYPE_MAP = {
    "oceanbase": "apsaradb_for_oceanbase",
    "ob_mysql": "apsaradb_for_oceanbase",
    "ob": "apsaradb_for_oceanbase",
    "dm": "DM",
    "td_mysql": "mysql",
    "tdsql_ms": "mysql",
    "tdsql": "postgresql",
    "pg": "postgresql",
    "postgresql": "postgresql",
    "gaussdb": "postgresql",
}

MYSQL_LIKE_DB_TYPES = {"mysql", "ob_mysql", "td_mysql", "adb"}

PERMISSION_TEMPLATE_FILES = {
    "mysql": "mysql.sql",
    "ob_mysql": "ob_mysql.txt",
    "tdsql": "tdsql_pg.sql",
    "tdsql_ms": "tdsql_mysql.sql",
    "td_mysql": "tdsql_mysql.sql",
    "pg": "postgresql.sql",
    "oracle": "oracle.sql",
    "oceanbase": "ob_oracle.sql",
    "clickhouse": "clickhouse.sql",
    "db2": "db2.sql",
    "dm": "dm.sql",
    "mongo": "mongodb.sql",
    "adb": "adb.txt",
    "sqlserver": "sqlserver.txt",
}

# 任务状态（对外只暴露 4 个）
STATUS_PROCESSING = "processing"
STATUS_REVIEW = "review"
STATUS_READY = "ready"
STATUS_FAILED = "failed"

TASK_TYPES = ("ingest", "view_merge", "weekly_reextract", "explore")
TOOL_TASK_TYPES = ("view_merge", "weekly_reextract", "explore")

# 流水线阶段（顺序即执行顺序）
PHASE_STEPS = [
    ("parse", "读取需求文档", 10),
    ("validate", "校验需求信息", 25),
    ("enrich", "匹配湖内元数据", 45),
    ("provision", "判断开通事项", 60),
    ("plan", "生成入湖方案", 75),
    ("assemble", "生成入湖配置", 88),
    ("package", "打包交付物", 100),
]
PHASE_LABELS = {key: label for key, label, _ in PHASE_STEPS}
PHASE_PERCENT = {key: pct for key, _, pct in PHASE_STEPS}

# 默认推定值
DEFAULT_ENVIRONMENT = 1  # 生产
DEFAULT_METHOD = "离线"

# 行状态
ROW_OK = "ok"
ROW_ASSUMED = "assumed"
ROW_SKIPPED = "skipped"
ROW_EDITED = "edited"


def tableinfo_db_type(value: str) -> str:
    t = (value or "").strip().lower()
    return DB_TYPE_TABLEINFO_ALIAS.get(t, t)


def normalize_parse_db_type(value: str) -> str:
    t = (value or "").strip().lower()
    return DB_TYPE_PARSE_MAP.get(t, "")


def db_type_label(value: str) -> str:
    t = (value or "").strip().lower()
    return DB_TYPE_LABELS.get(t, value or "")


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
