"""ODPS 只读元数据查询（pyodps）。凭据仅从环境变量读取。

所有方法只做元数据读取，不执行任何写操作。
"""
from __future__ import annotations

from typing import Any

from app import config


class OdpsError(RuntimeError):
    pass


class OdpsUnavailable(OdpsError):
    pass


_WRITE_KEYWORDS = (
    "insert",
    "update",
    "delete",
    "create",
    "drop",
    "alter",
    "truncate",
    "merge",
    "grant",
    "revoke",
)


def assert_readonly_sql(sql: str) -> str:
    """只读 SQL 守卫：仅允许 SELECT / WITH / SET 开头，且不得包含写关键字。"""
    text = (sql or "").strip()
    if not text:
        raise OdpsError("只读 SQL 不允许为空")
    lowered = text.lower()
    first = lowered.split(None, 1)[0]
    if first not in ("select", "with", "set"):
        raise OdpsError("只读 SQL 守卫：只允许 SELECT / WITH / SET 语句")
    # 去掉字符串字面量后再检查写关键字，避免误伤
    stripped = "".join(ch for ch in lowered if ch != "'")
    # 简单按词边界检查
    import re as _re

    for kw in _WRITE_KEYWORDS:
        if _re.search(rf"\b{kw}\b", stripped):
            raise OdpsError(f"只读 SQL 守卫：禁止包含写关键字 {kw.upper()}")
    return text


def _sql_str(value: str) -> str:
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _in_list(values: list[str]) -> str:
    return ", ".join(_sql_str(v) for v in values)


class BaseProvider:
    def exist_project(self, name: str) -> bool:  # pragma: no cover - interface
        raise NotImplementedError

    def list_ods_projects(self) -> list[str]:  # pragma: no cover - interface
        return []

    def collect_database(self) -> list[tuple[str, str]]:  # pragma: no cover
        raise NotImplementedError

    def query_metadata_info(self, keys: list[str], by_table_only: bool = False) -> list[dict[str, Any]]:  # pragma: no cover
        raise NotImplementedError

    def query_metadata_dtl(self, systems: list[str], table_names: list[str]) -> list[dict[str, Any]]:  # pragma: no cover
        raise NotImplementedError

    def query_main_project(self, fixed_systems: list[str]) -> dict[str, str]:  # pragma: no cover
        raise NotImplementedError

    def query_appsystem_names(self, systems: list[str]) -> dict[str, str]:  # pragma: no cover
        raise NotImplementedError

    def get_table(self, table: str, project: str) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def query_m_table(self, source_tables: list[str], systems: list[str]) -> list[dict[str, Any]]:  # pragma: no cover
        raise NotImplementedError

    def query_task_relations(self, project: str, tables: list[str]) -> list[dict[str, Any]]:  # pragma: no cover
        raise NotImplementedError

    def query_existing_tables(self, projects: list[str]) -> set[tuple[str, str]]:  # pragma: no cover
        return set()

    def run_readonly_sql(self, sql: str) -> list[dict[str, Any]]:  # pragma: no cover
        raise NotImplementedError


class UnavailableProvider(BaseProvider):
    """未配置 ODPS 凭据时的占位实现：明确失败，不伪装成功。"""

    def _fail(self) -> None:
        raise OdpsUnavailable("未配置 ODPS 凭据（环境变量 ODPS_ACCESS_ID / ODPS_ACCESS_KEY），无法查询元数据")

    def exist_project(self, name: str) -> bool:
        self._fail()
        return False

    def list_ods_projects(self) -> list[str]:
        self._fail()
        return []

    def collect_database(self) -> list[tuple[str, str]]:
        self._fail()
        return []

    def query_metadata_info(self, keys: list[str], by_table_only: bool = False) -> list[dict[str, Any]]:
        self._fail()
        return []

    def query_metadata_dtl(self, systems: list[str], table_names: list[str]) -> list[dict[str, Any]]:
        self._fail()
        return []

    def query_main_project(self, fixed_systems: list[str]) -> dict[str, str]:
        self._fail()
        return {}

    def query_appsystem_names(self, systems: list[str]) -> dict[str, str]:
        self._fail()
        return {}

    def get_table(self, table: str, project: str) -> dict[str, Any]:
        self._fail()
        return {}

    def query_m_table(self, source_tables: list[str], systems: list[str]) -> list[dict[str, Any]]:
        self._fail()
        return []

    def query_task_relations(self, project: str, tables: list[str]) -> list[dict[str, Any]]:
        self._fail()
        return []

    def run_readonly_sql(self, sql: str) -> list[dict[str, Any]]:
        self._fail()
        return []


class PyodpsProvider(BaseProvider):
    def __init__(self) -> None:
        self._client = None

    def _get_client(self):
        if self._client is not None:
            return self._client
        access_id = config.ODPS_ACCESS_ID
        access_key = config.ODPS_ACCESS_KEY
        if not access_id or not access_key:
            raise OdpsUnavailable("未配置 ODPS 凭据（环境变量 ODPS_ACCESS_ID / ODPS_ACCESS_KEY）")
        try:
            from odps import ODPS

            client = ODPS(
                access_id=access_id,
                access_key=access_key,
                project=config.ODPS_PROJECT,
                endpoint=config.ODPS_ENDPOINT,
            )
            client.options.sql.settings = dict(config.ODPS_SQL_SETTINGS)
        except Exception as exc:  # noqa: BLE001
            raise OdpsUnavailable(f"ODPS 客户端初始化失败: {exc}") from exc
        self._client = client
        return client

    def _query(self, sql: str) -> list[dict[str, Any]]:
        client = self._get_client()
        try:
            inst = client.execute_sql(sql, hints=dict(config.ODPS_SQL_SETTINGS))
            with inst.open_reader() as reader:
                return [dict(record) for record in reader]
        except OdpsError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise OdpsError(f"ODPS 只读查询失败: {exc}") from exc

    def run_readonly_sql(self, sql: str) -> list[dict[str, Any]]:
        return self._query(assert_readonly_sql(sql))

    def exist_project(self, name: str) -> bool:
        client = self._get_client()
        try:
            return bool(client.exist_project(name))
        except Exception as exc:  # noqa: BLE001
            raise OdpsError(f"exist_project 查询失败: {exc}") from exc

    def list_ods_projects(self) -> list[str]:
        client = self._get_client()
        try:
            names = []
            for project in client.list_projects():
                name = getattr(project, "name", None) or str(project)
                if name.startswith("ods_"):
                    names.append(name)
            return sorted(set(names))
        except Exception:  # noqa: BLE001
            return []

    def collect_database(self) -> list[tuple[str, str]]:
        sql = (
            "select distinct system_name, source_database_name"
            " from ods_mc_meta.dim_datalake_metadata_dtl_df"
            " where statistics_date >= to_char(date_sub(now(), 2), 'yyyyMMdd')"
        )
        rows = self._query(sql)
        return [
            (str(r.get("system_name") or ""), str(r.get("source_database_name") or ""))
            for r in rows
            if r.get("system_name") or r.get("source_database_name")
        ]

    def query_metadata_info(self, keys: list[str], by_table_only: bool = False) -> list[dict[str, Any]]:
        if not keys:
            return []
        key_expr = (
            "lower(source_table_name)" if by_table_only else "lower(system_abbr_name || source_table_name)"
        )
        cims_view = "ods_gp16cims.v_mg_cmdb_org_1023_t_instance_ci_applicationsystem"
        sql = f"""
select * from (
  select
    t.lake_project_name_estimated,
    t.lake_table_name_estimated,
    t.lake_latest_partition_name,
    t.lake_latest_row_num,
    t.source_table_row_num,
    t.source_database_type,
    t.source_database_name,
    t.source_schema_name,
    t.source_table_name,
    substring(t.source_column_pk_list, 2) as pk_columns,
    t.lake_view_name,
    t.lake_task_name,
    t.lake_task_latest_finish_time,
    t.source_column_full_list,
    t.system_name,
    t.system_abbr_name,
    t.average_physical_gb,
    c.system_belong,
    c.appsystem_name,
    row_number() over (
      partition by t.lake_project_name_estimated, t.lake_table_name_estimated order by t.dt desc
    ) as rn
  from cdm_gp_prod.dws_datalake_metadata_info t
  left join (
    select ename_short, max(system_belong) as system_belong, max(appsystem_name) as appsystem_name
    from {cims_view}
    where ds = max_pt({_sql_str(cims_view)})
    group by ename_short
  ) c on lower(c.ename_short) = lower(t.system_abbr_name)
  where t.dt >= to_char(date_sub(now(), 7), 'yyyyMMdd')
    and {key_expr} in ({_in_list([k.lower() for k in keys])})
) latest
where rn = 1
"""
        return self._query(sql)

    def query_metadata_dtl(self, systems: list[str], table_names: list[str]) -> list[dict[str, Any]]:
        if not table_names:
            return []
        conds = [f"lower(source_table_name) in ({_in_list([t.lower() for t in table_names])})"]
        if systems:
            conds.append(f"lower(system_name) in ({_in_list([s.lower() for s in systems])})")
        sql = f"""
select
  system_name,
  source_database_type,
  source_database_name,
  source_schema_name,
  source_table_name,
  source_table_comment,
  source_field_name,
  source_field_type,
  source_field_comment,
  source_field_ordid,
  source_table_num_rows,
  statistics_date
from ods_mc_meta.dim_datalake_metadata_dtl_df
where statistics_date >= to_char(date_sub(now(), 2), 'yyyyMMdd')
  and {' and '.join(conds)}
"""
        return self._query(sql)

    def query_main_project(self, fixed_systems: list[str]) -> dict[str, str]:
        if not fixed_systems:
            return {}
        sql = f"""
select system_name_fixed, main_project_name
from ods_mc_meta.dim_ods_changjiang_main_project
where lower(system_name_fixed) in ({_in_list([s.lower() for s in fixed_systems])})
"""
        rows = self._query(sql)
        result: dict[str, str] = {}
        for r in rows:
            key = str(r.get("system_name_fixed") or "").lower()
            if key and r.get("main_project_name"):
                result[key] = str(r["main_project_name"])
        return result

    def query_appsystem_names(self, systems: list[str]) -> dict[str, str]:
        if not systems:
            return {}
        cims_view = "ods_gp16cims.v_mg_cmdb_org_1023_t_instance_ci_applicationsystem"
        sql = f"""
select ename_short, max(appsystem_name) as appsystem_name
from {cims_view}
where ds = max_pt({_sql_str(cims_view)})
  and lower(ename_short) in ({_in_list([s.lower() for s in systems])})
group by ename_short
"""
        rows = self._query(sql)
        return {
            str(r.get("ename_short") or "").lower(): str(r.get("appsystem_name") or "")
            for r in rows
        }

    def get_table(self, table: str, project: str) -> dict[str, Any]:
        client = self._get_client()
        try:
            t = client.get_table(table, project=project)
            columns = []
            for col in t.table_schema.columns:
                columns.append(
                    {
                        "name": getattr(col, "name", ""),
                        "type": str(getattr(col, "type", "") or ""),
                        "comment": getattr(col, "comment", "") or "",
                    }
                )
            return {"comment": getattr(t, "comment", "") or "", "columns": columns}
        except Exception as exc:  # noqa: BLE001
            raise OdpsError(f"读取表元数据失败 {project}.{table}: {exc}") from exc

    def query_m_table(self, source_tables: list[str], systems: list[str]) -> list[dict[str, Any]]:
        if not source_tables or not systems:
            return []
        name_expr = "|".join(source_tables)
        system_expr = "|".join(systems)
        sql = f"""
select project_name, name as exploded_table_name
from ods_mc_meta.m_table
where ds = max_pt('ods_mc_meta.m_table')
  and type = 'TABLE'
  and pangu_file_num is not null
  and name rlike {_sql_str('(' + name_expr + ')$')}
  and project_name rlike {_sql_str('^ods_(' + system_expr + ')(_sit){0,1}$')}
"""
        rows = self._query(sql)
        return [
            {
                "project_name": str(r.get("project_name") or ""),
                "exploded_table_name": str(r.get("exploded_table_name") or ""),
            }
            for r in rows
        ]

    def query_task_relations(self, project: str, tables: list[str]) -> list[dict[str, Any]]:
        if not tables:
            return []
        sql = f"""
select node_project_name, node_name, table_name
from adm_gp20dmp_prod.dws_fct_datalake_table_task_relation_df
where ds = max_pt('adm_gp20dmp_prod.dws_fct_datalake_table_task_relation_df')
  and is_end_node = 1
  and node_type = 0
  and start_effect_date < now()
  and end_effect_date > now()
  and project_name = {_sql_str(project)}
  and table_name in ({_in_list(tables)})
"""
        return self._query(sql)

    def query_existing_tables(self, projects: list[str]) -> set[tuple[str, str]]:
        if not projects:
            return set()
        sql = f"""
select project_name, name
from ods_mc_meta.m_table
where ds = max_pt('ods_mc_meta.m_table')
  and type = 'TABLE'
  and project_name in ({_in_list(projects)})
"""
        rows = self._query(sql)
        return {
            (str(r.get("project_name") or "").lower(), str(r.get("name") or "").lower())
            for r in rows
        }


_provider: BaseProvider | None = None


def get_provider() -> BaseProvider:
    global _provider
    if _provider is None:
        if config.ODPS_ACCESS_ID and config.ODPS_ACCESS_KEY:
            _provider = PyodpsProvider()
        else:
            _provider = UnavailableProvider()
    return _provider


def set_provider(provider: BaseProvider | None) -> None:
    global _provider
    _provider = provider
