from __future__ import annotations

import json
import zipfile
from datetime import datetime

from app.builders import odps_task, table_ddl, view_ddl
from app.models import EnrichedRow, TableCfgRow
from app.services import package, plan, tables_cfg
from app.tests.fakes import FakeProvider


def _make_cfg_rows(plan_override: str | None = None, **enr_overrides) -> list[TableCfgRow]:
    data = dict(
        req_no="abc123-261221-001",
        system_name="测试系统",
        system_abbr_name="testsys",
        environment=1,
        method="离线",
        source_database_type="mysql",
        source_database_name="testdb",
        source_schema_name="testschema",
        source_table_name="t_order",
        lake_project_name="ods_testsys",
        lake_table_name_estimated="testdb_ms_t_order",
        lake_latest_partition_name="20261221",
        lake_latest_row_num=1000,
        source_table_row_num=2000,
        in_lake=False,
        has_view=False,
        upstream_exists=True,
        physical_primary_key="id",
        average_physical_gb=2.0,
        system_belong="测试子公司",
        meta_system_name="测试系统",
        override_key="abc123-261221-001|testsys|t_order",
    )
    data.update(enr_overrides)
    enr = EnrichedRow(**data)
    plan_rows = plan.build_plan([enr])
    if plan_override is not None:
        plan_rows[0] = plan_rows[0].model_copy(update={"plan": plan_override})
    cfg_rows, errors = tables_cfg.build_tables_cfg(plan_rows, FakeProvider())
    assert not errors
    return cfg_rows


def test_table_and_view_ddl_basic():
    cfg = _make_cfg_rows()[0]
    ddl = table_ddl.build_table_ddl(cfg)
    assert ddl == (
        "drop table if exists ods_testsys.testdb_ms_t_order;\n"
        "create table if not exists ods_testsys.testdb_ms_t_order("
        "`id` BIGINT comment '主键id',`name` STRING comment '名称',`update_time` TIMESTAMP comment '更新时间') "
        "comment '订单表' partitioned by(ds string comment '分区字段yyyyMMdd') stored as aliorc lifecycle 32;\n"
    )
    view = view_ddl.build_view_ddl(cfg)
    assert view == (
        "create or replace view ods_testsys.v_testdb_ms_t_order("
        "`id` comment '主键id',`name` comment '名称',`update_time` comment '更新时间',ds comment '分区键yyyyMMdd') "
        "comment '订单表' as select * from ods_testsys.testdb_ms_t_order;\n"
    )


def test_table_ddl_partition_ods_ds_and_dev_no_dev_project():
    cfg = _make_cfg_rows()[0].model_copy(
        update={
            "column_names": "id!ds#raw".replace("#raw", ""),
            "column_types": "i!",
            "column_comments": "主键!分区",
            "system_info": "testsys@fixed!fixed",
        }
    )
    ddl = table_ddl.build_table_ddl(cfg)
    assert "partitioned by(ods_ds_ string comment '分区字段yyyyMMdd')" in ddl
    assert "_dev" not in ddl
    assert "ods_fixed.testdb_ms_t_order" in ddl


def test_package_outputs_and_manifest(tmp_path):
    cfg_rows = _make_cfg_rows()
    run_time = datetime(2026, 12, 22, 10, 20, 30)
    result = package.package(cfg_rows, tmp_path, run_time, "cfgsha", plan_rows=[], warnings=["w1"])
    assert result.ver == "20261222102030"
    assert result.project_name == "20261222_10_20_30"
    folder = tmp_path / "deliver"

    sql_path = folder / "02_建表与视图" / "建表与视图_20261222102030.sql"
    sql = sql_path.read_text(encoding="utf-8")
    assert sql.startswith("drop table if exists ods_testsys.testdb_ms_t_order;\n")
    assert "\n\ncreate or replace view ods_testsys.v_testdb_ms_t_order(" in sql

    zip_path = folder / "03_DataWorks包" / "ods_testsys__20261222102030.zip"
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert all("\\" not in n for n in names)
        assert "project.xml" in names
        flow = "oneclickOdps_testdb_ms_to_odps_first"
        di_file = f"src/workflows/BUSINESS_{flow}/workflow.xml"
        assert di_file in names
        wf_text = zf.read(di_file).decode("utf-8")
        assert wf_text.startswith('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n')
        assert f'<Workflow dmObjectType="WORKFLOW" dmObjectUuid=' in wf_text
        assert f'name="{flow}" scheduled="true"' in wf_text
        assert 'name="maxcompute_di_testdb_ms_t_order"' in wf_text
        assert 'type="DI"' in wf_text
        assert 'cronExpress="00 22 00 * * ?"' in wf_text
        assert f'folder="业务流程/{flow}/数据集成"' in wf_text
        assert 'stepType": "mysql"' in wf_text
        assert 'datasource": "testdb_ms"' in wf_text
        assert 'table": "t_order"' in wf_text
        assert 'table": "testdb_ms_t_order"' in wf_text
        assert 'partition": "ds=${bizdate}"' in wf_text
        assert "<![CDATA[d_2=$[yyyymmdd-2] bizdate=$bizdate]]>" in wf_text
        assert 'data="ods_testsys_root"' in wf_text
        assert 'data="ods_testsys.maxcompute_di_testdb_ms_t_order"' in wf_text
        assert "_merge" not in "".join(names)
        for line in wf_text.splitlines():
            assert not line.endswith("\r")

    base = folder / "04_工单文案"
    work_txt = (base / "工单话术_20261222102030.txt").read_text(encoding="utf-8")
    assert work_txt == (
        "请实施数据入湖。本次涉及测试系统等 1 个系统，共计 1 张表。"
        "预计稳定运行一个月后，占用容量 64.0 GB。"
    )
    todo = (base / "待办提醒_20261222102030.txt").read_text(encoding="utf-8")
    assert todo == "ods_testsys.testdb_ms_t_order\t需要建表；需要建视图；需要配置日DI"
    assert (base / "变更说明_20261222102030.docx").exists()
    assert (folder / "00_操作指引.md").exists()
    guide = (folder / "00_操作指引.md").read_text(encoding="utf-8")
    assert "本次无需申请开通" in guide
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ver"] == "20261222102030"
    assert manifest["tables_cfg_sha256"] == "cfgsha"
    assert manifest["warnings"] == ["w1"]
    paths = [f["path"] for f in manifest["files"]]
    assert any(p.endswith("建表与视图_20261222102030.sql") for p in paths)
    assert any(p.endswith("变更说明_20261222102030.docx") for p in paths)
    assert all(f["sha256"] for f in manifest["files"])
    assert (tmp_path / "交付包_20261222102030.zip").exists()


def test_incremental_ddl_di_and_merge_node():
    cfg = _make_cfg_rows(plan_override="建表，建视图，增量DI", time_column_name="update_time")
    cfg[0] = cfg[0].model_copy(
        update={"logical_pk": "id", "time_column": "nvl(update_time, '2020-01-01')"}
    )
    ddl = table_ddl.build_table_ddl(cfg[0])
    assert "create table if not exists ods_testsys.testdb_ms_t_order_increment(" in ddl
    assert "comment '订单表（增量表）'" in ddl

    di = odps_task.get_di_str(cfg[0], datetime(2026, 12, 22).date())
    assert 'name="maxcompute_di_testdb_ms_t_order_increment"' in di
    assert 'cronExpress="00 22 00 * * ?"' in di
    assert 'table": "testdb_ms_t_order_increment"' in di
    assert "nvl(update_time, '2020-01-01') >= date_add(str_to_date('${bizdate}','%Y%m%d'),interval -1 day)" in di
    assert '"`id`","`name`","`update_time`"' in di
    assert '["`id`","`name`","`update_time`"]' in di

    merge = odps_task.get_odpssql_str(cfg[0], datetime(2026, 12, 22).date())
    assert 'name="odpssql_merge_testdb_ms_t_order"' in merge
    assert 'folder="业务流程/oneclickOdps_testdb_ms_to_odps_first_merge/MaxCompute"' in merge
    assert 'data="ods_testsys.maxcompute_di_testdb_ms_t_order_increment"' in merge
    assert "alter table ods_testsys.testdb_ms_t_order drop if exists partition(ds='${bizdate}');" in merge
    assert "coalesce(update_time, '2020-01-01')" in merge
    assert "row_number() over(partition by id order by coalesce(update_time, '2020-01-01') desc)" in merge
    assert "ods_testsys.testdb_ms_t_order_increment" in merge
    assert "${d_2}" in merge
    assert "<![CDATA[d_2=$[yyyymmdd-2] bizdate=$bizdate]]>" in merge


def test_hourly_di_and_merge_names():
    cfg = _make_cfg_rows(plan_override="建表，建视图，小时DI")
    ddl = table_ddl.build_table_ddl(cfg[0])
    assert "ods_testsys.testdb_ms_t_order__hf(" in ddl
    assert "ods_testsys.testdb_ms_t_order__hf_increment(" in ddl
    di = odps_task.get_di_str(cfg[0], datetime(2026, 12, 22).date())
    assert 'name="maxcompute_di_testdb_ms_t_order__hf_increment"' in di
    assert 'cronExpress="00 00 00-22/1 * * ?"' in di
    merge = odps_task.get_odpssql_str(cfg[0], datetime(2026, 12, 22).date())
    assert 'name="odpssql_merge_testdb_ms_t_order__hf"' in merge
    assert 'data="ods_testsys.maxcompute_di_testdb_ms_t_order__hf_increment"' in merge
    view = view_ddl.build_view_ddl(cfg[0])
    assert "v_testdb_ms_t_order__hf(" in view


def test_lake_table_names_and_default_off_features():
    cfg = _make_cfg_rows()[0]
    for db_type, expected in [
        ("oracle", "db_sch_tbl"),
        ("mysql", "db_ms_tbl"),
        ("dm", "dm_db_sch_tbl"),
        ("tdsql", "td_db_sch_tbl"),
        ("tdsql_ms", "td_db_ms_tbl"),
        ("oceanbase", "ob_db_sch_tbl"),
        ("ob_mysql", "ob_db_sch_tbl"),
        ("pg", "pg_db_sch_tbl"),
        ("mongo", "mg_db_sch_tbl"),
        ("gaussdb", "gs_db_sch_tbl"),
        ("clickhouse", ""),
    ]:
        tmp = cfg.model_copy(
            update={"database_type": db_type, "database_name": "db", "schema_name": "sch", "table_name": "tbl"}
        )
        assert table_ddl.lake_table_name(tmp) == expected, db_type
    full_xml = odps_task.get_all_flow_str(cfg, datetime(2026, 12, 22).date())
    assert "CONTROLLER_TRAVERSE" in full_xml and "00 00 00 * * ?" in full_xml
    full_cfg = cfg.model_copy(update={"plan": "建表，建视图，全量DI"})
    full_xml2 = odps_task.get_all_flow_str(full_cfg, datetime(2026, 12, 22).date())
    assert "00 00 00 ? * 6" in full_xml2
    report = odps_task.get_report_query_str(cfg)
    assert "v_testdb_ms_t_order" in report
    monthly = cfg.model_copy(update={"plan": "建表，月DI", "cront": "3"})
    assert odps_task.crontab_for(monthly, datetime(2026, 12, 30).date()) == "00 30 03 31 * ?"
    assert odps_task.crontab_for(cfg.model_copy(update={"plan": "建表"}), datetime(2026, 12, 22).date()) == "00 00 00 * * ?"
