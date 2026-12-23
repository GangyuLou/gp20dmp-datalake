"""测试用 FakeProvider 与样本数据构造。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook

from app.metadata.provider import BaseProvider, OdpsError

STANDARD_HEADERS = [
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


class FakeProvider(BaseProvider):
    def __init__(
        self,
        projects: set[str] | None = None,
        databases: list[tuple[str, str]] | None = None,
        metadata: list[dict[str, Any]] | None = None,
        dtl: list[dict[str, Any]] | None = None,
        main_projects: dict[str, str] | None = None,
        appsystem: dict[str, str] | None = None,
        tables: dict[Any, dict[str, Any]] | None = None,
        m_table: list[dict[str, Any]] | None = None,
        task_relations: list[dict[str, Any]] | None = None,
        existing_tables: set[tuple[str, str]] | None = None,
        fail: str | None = None,
    ):
        self.projects = projects or {"ods_testsys"}
        self.databases = databases if databases is not None else [("testsys", "testdb")]
        self.metadata = metadata if metadata is not None else [sample_meta()]
        self.dtl = dtl if dtl is not None else sample_dtl_rows()
        self.main_projects = main_projects or {}
        self.appsystem = appsystem or {"testsys": "测试系统"}
        self.tables = tables or {}
        self.m_table = m_table or []
        self.task_relations = task_relations or []
        self.existing_tables = existing_tables or set()
        self.fail = fail

    def _maybe_fail(self):
        if self.fail:
            raise OdpsError(self.fail)

    def exist_project(self, name: str) -> bool:
        self._maybe_fail()
        return name in self.projects

    def list_ods_projects(self) -> list[str]:
        self._maybe_fail()
        return sorted(self.projects)

    def collect_database(self) -> list[tuple[str, str]]:
        self._maybe_fail()
        return list(self.databases)

    def query_metadata_info(self, keys: list[str], by_table_only: bool = False) -> list[dict[str, Any]]:
        self._maybe_fail()
        key_set = {k.lower() for k in keys}
        out = []
        for rec in self.metadata:
            if by_table_only:
                k = str(rec.get("source_table_name") or "").lower()
            else:
                k = f"{rec.get('system_abbr_name') or ''}{rec.get('source_table_name') or ''}".lower()
            if k in key_set:
                out.append(rec)
        return out

    def query_metadata_dtl(self, systems: list[str], table_names: list[str]) -> list[dict[str, Any]]:
        self._maybe_fail()
        sys_l = {s.lower() for s in systems}
        tbl_l = {t.lower() for t in table_names}
        return [
            r
            for r in self.dtl
            if str(r.get("source_table_name") or "").lower() in tbl_l
            and str(r.get("system_name") or "").lower() in sys_l
        ]

    def query_main_project(self, fixed_systems: list[str]) -> dict[str, str]:
        self._maybe_fail()
        wanted = {s.lower() for s in fixed_systems}
        return {k.lower(): v for k, v in self.main_projects.items() if k.lower() in wanted}

    def query_appsystem_names(self, systems: list[str]) -> dict[str, str]:
        self._maybe_fail()
        wanted = {s.lower() for s in systems}
        return {k.lower(): v for k, v in self.appsystem.items() if k.lower() in wanted}

    def get_table(self, table: str, project: str) -> dict[str, Any]:
        self._maybe_fail()
        if (project, table) in self.tables:
            return self.tables[(project, table)]
        if table in self.tables:
            return self.tables[table]
        raise OdpsError(f"表不存在 {project}.{table}")

    def query_m_table(self, source_tables: list[str], systems: list[str]) -> list[dict[str, Any]]:
        self._maybe_fail()
        return list(self.m_table)

    def query_task_relations(self, project: str, tables: list[str]) -> list[dict[str, Any]]:
        self._maybe_fail()
        tbl_l = {t.lower() for t in tables}
        return [
            r
            for r in self.task_relations
            if r.get("project_name", project) == project
            and str(r.get("table_name") or "").lower() in tbl_l
        ]

    def query_existing_tables(self, projects: list[str]) -> set[tuple[str, str]]:
        self._maybe_fail()
        return set(self.existing_tables)


def sample_row(**overrides: Any) -> dict[str, Any]:
    row = {
        "CIMS源系统中文名": "测试系统",
        "CIMS英文简称": "TESTSYS",
        "入湖环境": "生产",
        "入湖方式": "离线",
        "数据库类型": "MySQL",
        "生产database": "TESTDB",
        "生产schema": "testschema",
        "源表名": "t_order",
        "物理主键": "id",
        "时间戳字段": "",
        "生产主库ip:port": "10.0.0.1:3306",
        "生产备库或副本ip:port": "10.0.0.2:3306",
        "测试database或OB集群:OB租户名": "testdb#tenant",
        "测试schema（Mysql、MongoDB不填）": "",
        "测试库ip:port": "10.0.0.3:3306",
        "需求提出人": "张三",
        "备注": "",
        "生产建表user": "owner1",
        "源端联系人": "李四",
    }
    row.update(overrides)
    return row


def make_req_xlsx(path: Path, rows: list[dict[str, Any]], headers: list[str] | None = None) -> Path:
    headers = headers or STANDARD_HEADERS
    wb = Workbook()
    ws = wb.active
    ws.title = "需求"
    ws.append(["数据入湖需求模板"])  # 标题行
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))
    return path


def sample_meta(**overrides: Any) -> dict[str, Any]:
    rec = {
        "lake_project_name_estimated": "ods_testsys",
        "lake_table_name_estimated": "testdb_ms_t_order",
        "lake_latest_partition_name": "20261221",
        "lake_latest_row_num": 1000,
        "source_table_row_num": 2000,
        "source_database_type": "mysql",
        "source_database_name": "testdb",
        "source_schema_name": "testschema",
        "source_table_name": "t_order",
        "pk_columns": "id",
        "lake_view_name": "",
        "lake_task_name": "",
        "lake_task_latest_finish_time": "",
        "source_column_full_list": "id,name,update_time",
        "system_name": "测试系统",
        "system_abbr_name": "testsys",
        "average_physical_gb": 2.0,
        "system_belong": "测试子公司",
        "appsystem_name": "测试系统",
    }
    rec.update(overrides)
    return rec


def sample_dtl_rows(
    table: str = "t_order",
    system: str = "testsys",
    db_type: str = "mysql",
    db: str = "testdb",
    schema: str = "testschema",
    date: str = "20261221",
) -> list[dict[str, Any]]:
    base = dict(
        system_name=system,
        source_database_type=db_type,
        source_database_name=db,
        source_schema_name=schema,
        source_table_name=table,
        source_table_comment="订单表",
        source_table_num_rows=2000,
        statistics_date=date,
    )
    return [
        dict(base, source_field_name="id", source_field_type="BIGINT", source_field_comment="主键id", source_field_ordid=0),
        dict(base, source_field_name="name", source_field_type="STRING", source_field_comment="名称", source_field_ordid=1),
        dict(base, source_field_name="update_time", source_field_type="TIMESTAMP", source_field_comment="更新时间", source_field_ordid=2),
    ]
