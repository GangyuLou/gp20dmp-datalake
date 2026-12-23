"""数据模型：RequirementRow / EnrichedRow / PlanRow / TableCfgRow / Task。"""
from __future__ import annotations

import hashlib
from typing import Any

from pydantic import BaseModel, Field


class RequirementRow(BaseModel):
    req_no: str = ""
    system_name: str = ""
    system_abbr_name: str = ""
    environment: int = 0
    method: str = ""
    source_database_type: str = ""
    source_database_name: str = ""
    source_schema_name: str = ""
    source_table_name: str = ""
    logical_primary_key_column_name: str = ""
    time_column_name: str = ""
    increment_condition: str = ""
    main_address_prod: str = ""
    slave_address_prod: str = ""
    address_sit: str = ""
    sit_database: str = ""
    source_schema_name_sit: str = ""
    req_submitter: str = ""
    remark: str = ""
    owner_user: str = ""
    source_contact: str = ""
    source_file: str = ""
    source_sheet: str = ""
    source_row_no: int = 0
    # 推定依据 / 校验结果
    assumptions: list[str] = Field(default_factory=list)
    project_exists: bool | None = None
    database_canonical: str = ""
    row_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    excluded: bool = False
    override_key: str = ""

    @property
    def row_key(self) -> str:
        if self.override_key:
            return self.override_key
        return (
            f"{self.req_no}|{self.system_abbr_name}|{self.source_table_name}"
        ).lower()


class EnrichedRow(RequirementRow):
    lake_project_name: str = ""
    lake_table_name_estimated: str = ""
    lake_latest_partition_name: str = ""
    lake_latest_row_num: int | float | str = ""
    source_table_row_num: int | float | str = ""
    meta_source_database_type: str = ""
    meta_source_database_name: str = ""
    meta_source_schema_name: str = ""
    meta_source_table_name: str = ""
    physical_primary_key: str = ""
    lake_view_name: str = ""
    lake_task_name: str = ""
    lake_task_latest_finish_time: str = ""
    source_column_full_list: str = ""
    meta_system_name: str = ""
    system_belong: str = ""
    appsystem_name: str = ""
    average_physical_gb: float = 0.0
    upstream_exists: bool = False
    in_lake: bool = False
    has_view: bool = False
    queried_at: str = ""
    meta_matched: bool = True


PLAN_COLUMNS: list[tuple[str, str]] = [
    ("req_no", "需求号"),
    ("system_name", "系统名"),
    ("fixed_system_name", "修正系统名"),
    ("database_type", "数据库类型"),
    ("database_name", "数据库"),
    ("schema_name", "schema"),
    ("source_table_name", "源表名"),
    ("time_column", "时间戳"),
    ("time_format", "时间戳格式"),
    ("business_primary_key", "业务主键"),
    ("upstream_exists", "上游是否存在"),
    ("in_lake", "是否已入湖"),
    ("has_view", "是否有视图"),
    ("physical_primary_key", "物理主键"),
    ("source_row_num", "源数据量"),
    ("lake_row_num", "湖内数据量"),
    ("lake_table_name_estimated", "湖内表名预估"),
    ("lake_view_name", "湖内视图名"),
    ("lake_latest_partition_name", "当前最大分区"),
    ("lake_task_name", "任务节点"),
    ("lake_task_latest_finish_time", "上次完成时间"),
    ("source_system_name", "源系统名称"),
    ("system_belong", "源端子公司"),
    ("plan", "初步方案(建表\\建视图\\日DI\\月DI\\增量DI\\全量DI\\小时DI\\重抽\\报告)"),
    ("cront", "定时"),
    ("remark", "备注"),
    ("estimated_capacity_gb", "预估容量(GB)"),
]

EXPLORE_COLUMNS: list[tuple[str, str]] = [
    ("lake_project_name", "project_name"),
    ("lake_table_name_estimated", "table_name"),
    ("lake_latest_partition_name", "latest_partition"),
    ("lake_row_num", "row_nums"),
    ("source_row_num", "source_row_nums"),
    ("database_type", "source_database_type"),
    ("database_name", "source_database_name"),
    ("schema_name", "source_schema_name"),
    ("source_table_name", "source_table_name"),
    ("physical_primary_key", "pk_columns"),
    ("lake_view_name", "view_name"),
    ("lake_task_name", "node_name"),
    ("lake_task_latest_finish_time", "finish_time"),
    ("source_column_full_list", "col_list"),
    ("source_system_name", "system_ch_name"),
    ("system_belong", "system_belong"),
    ("average_physical_gb", "average_physical_gb"),
]


class PlanRow(BaseModel):
    # 需求分析结果 27 列
    req_no: str = ""
    system_name: str = ""
    fixed_system_name: str = ""
    database_type: str = ""
    database_name: str = ""
    schema_name: str = ""
    source_table_name: str = ""
    time_column: str = ""
    time_format: str = ""
    business_primary_key: str = ""
    upstream_exists: bool = False
    in_lake: bool = False
    has_view: bool = False
    physical_primary_key: str = ""
    source_row_num: int | float | str = ""
    lake_row_num: int | float | str = ""
    lake_table_name_estimated: str = ""
    lake_view_name: str = ""
    lake_latest_partition_name: str = ""
    lake_task_name: str = ""
    lake_task_latest_finish_time: str = ""
    source_system_name: str = ""
    system_belong: str = ""
    plan: str = ""
    cront: str = "0"
    remark: str = ""
    estimated_capacity_gb: float = 0.0

    # 内部字段（不导出到方案 xlsx）
    source_database_type_raw: str = ""
    lake_project_name: str = ""
    source_column_full_list: str = ""
    average_physical_gb: float = 0.0
    system_name_cn: str = ""
    appsystem_name: str = ""
    method: str = ""
    time_column_raw: str = ""
    main_address_prod: str = ""
    slave_address_prod: str = ""
    address_sit: str = ""
    owner_user: str = ""
    req_submitter: str = ""
    source_file: str = ""
    source_row_no: int = 0
    notice: str = ""
    environment: int = 0
    source_contact: str = ""
    source_database_type_raw2: str = ""
    meta_matched: bool = True
    assumptions: list[str] = Field(default_factory=list)
    state: str = "ok"
    state_reason: str = ""
    row_errors: list[str] = Field(default_factory=list)
    excluded: bool = False
    override_key: str = ""

    @property
    def row_key(self) -> str:
        if self.override_key:
            return self.override_key
        return f"{self.req_no}|{self.system_name}|{self.source_table_name}".lower()


class TableCfgRow(BaseModel):
    system_info: str = ""
    database_type: str = ""
    database_name: str = ""
    schema_name: str = ""
    table_name: str = ""
    table_comment: str = ""
    column_names: str = ""
    column_types: str = ""
    column_comments: str = ""
    source_table_num_rows: str = ""
    time_column: str = ""
    time_format: str = ""
    logical_pk: str = ""
    cront: str = ""
    plan: str = ""
    notice: str = ""
    average_physical_gb: float = 0.0
    system_chinese_name: str = ""
    # 内部字段
    system_name: str = ""
    source_database_type_raw: str = ""
    lake_table_name: str = ""
    source_file: str = ""

    def parts(self) -> list[str]:
        return [
            self.system_info,
            self.database_type,
            self.database_name,
            self.schema_name,
            self.table_name,
            self.table_comment,
            self.column_names,
            self.column_types,
            self.column_comments,
            str(self.source_table_num_rows),
            self.time_column,
            self.time_format,
            self.logical_pk,
            str(self.cront),
            self.plan,
            self.notice,
            str(self.average_physical_gb),
            self.system_chinese_name,
        ]

    def to_line(self) -> str:
        return "#".join(self.parts())

    @classmethod
    def from_line(cls, line: str) -> "TableCfgRow":
        parts = [p.rstrip("\r") for p in line.split("#")]
        if len(parts) != 18:
            raise ValueError(f"tables.cfg 行段数={len(parts)}，应为 18")
        try:
            gb = float(parts[16]) if parts[16] else 0.0
        except ValueError:
            gb = 0.0
        return cls(
            system_info=parts[0],
            database_type=parts[1],
            database_name=parts[2],
            schema_name=parts[3],
            table_name=parts[4],
            table_comment=parts[5],
            column_names=parts[6],
            column_types=parts[7],
            column_comments=parts[8],
            source_table_num_rows=parts[9],
            time_column=parts[10],
            time_format=parts[11],
            logical_pk=parts[12],
            cront=parts[13],
            plan=parts[14],
            notice=parts[15],
            average_physical_gb=gb,
            system_chinese_name=parts[17],
        )

    def columns(self) -> list[tuple[str, str, str]]:
        names = self.column_names.split("!") if self.column_names else []
        types = self.column_types.split("!") if self.column_types else []
        comments = self.column_comments.split("!") if self.column_comments else []
        out = []
        for i, name in enumerate(names):
            typ = types[i] if i < len(types) else ""
            com = comments[i] if i < len(comments) else ""
            out.append((name, typ, com))
        return out


class Task(BaseModel):
    id: str
    task_type: str = "ingest"
    status: str = "received"
    doc_hash: str = ""
    tables_cfg_sha256: str = ""
    perm_ticket: str = ""
    net_ticket: str = ""
    proj_ticket: str = ""
    datasource_ready: bool = False
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    needs_input: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""
    provision_items: list[dict[str, Any]] = Field(default_factory=list)


def stable_uuid(name: str) -> str:
    """确定性 UUID（格式同 uuid4，保证同日重复运行产物一致）。"""
    import uuid

    digest = hashlib.md5(name.encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest, version=4))
