from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import load_workbook

from app import config
from app.builders import apply_docs
from app.models import EnrichedRow, RequirementRow, TableCfgRow
from app.services import plan, tables_cfg
from app.tests.fakes import FakeProvider, sample_dtl_rows


def _row(**overrides) -> RequirementRow:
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
        main_address_prod="10.0.0.1:3306",
        slave_address_prod="10.0.0.2:3306",
        address_sit="10.0.0.3:3306",
        sit_database="testdb#tenant",
        owner_user="owner1",
        source_contact="李四",
        req_submitter="张三",
        override_key="abc123-261221-001|testsys|t_order",
    )
    data.update(overrides)
    return RequirementRow(**data)


def test_apply_docs_fields_and_no_plaintext_password(tmp_path):
    row = _row()
    out = tmp_path / "apply"
    paths = apply_docs.build_apply_docs(
        [row], out, tickets={"perm_ticket": "P1", "net_ticket": "N1", "proj_ticket": "J1"},
        run_date=date(2026, 12, 22),
    )
    names = {p.name for p in paths}
    assert "创建只读账号(MySQL)--abc123-261221-001.txt" in names
    assert "权限分配_mysql.sql" in names
    assert "申请网络策略--abc123-261221-001.txt" in names
    assert "访问策略申请--abc123-261221-001.xlsx" in names
    assert "数据中台环境需求申请单--abc123-261221-001.txt" in names
    assert "数据中台环境需求申请单--abc123-261221-001.xlsx" in names
    assert "创建数据源清单--abc123-261221-001.md" in names

    account_txt = (out / "创建只读账号(MySQL)--abc123-261221-001.txt").read_text(encoding="utf-8")
    assert "因数据湖需接入「测试系统」" in account_txt
    assert "10.0.0.1:3306" in account_txt
    assert "database=testdb" in account_txt
    assert "owner=owner1" in account_txt
    assert config.PASSWORD_PLACEHOLDER in account_txt
    assert "工单号：P1" in account_txt

    sql = (out / "权限分配_mysql.sql").read_text(encoding="utf-8")
    assert "GRANT SELECT" in sql and "testdb" in sql
    assert config.PASSWORD_PLACEHOLDER in sql

    net_txt = (out / "申请网络策略--abc123-261221-001.txt").read_text(encoding="utf-8")
    assert "云门户下发网络策略" in net_txt and "N1" in net_txt
    wb = load_workbook(out / "访问策略申请--abc123-261221-001.xlsx")
    ws = wb["访问策略申请"]
    headers = [c.value for c in ws[1]]
    assert headers[0] == "应用系统名称（必填）"
    assert headers[4] == "目的端口（必填）"
    values = [(r[3].value, r[4].value) for r in ws.iter_rows(min_row=2)]
    assert ("10.0.0.1", "3306") in values and ("10.0.0.3", "3306") in values

    env_wb = load_workbook(out / "数据中台环境需求申请单--abc123-261221-001.xlsx")
    env_ws = env_wb["Dataworks&MC"]
    env_headers = [c.value for c in env_ws[3]]
    assert "dataworks project" in env_headers
    assert env_ws.cell(row=1, column=1).value == "命名规则"
    env_values = [c.value for c in env_ws[5]]
    assert "ods_testsys" in env_values
    assert "简单模式" in env_values
    assert "集团2020版数据中台" in env_values

    md = (out / "创建数据源清单--abc123-261221-001.md").read_text(encoding="utf-8")
    assert "ms_testsys_testdb" in md and "testdb_ms" in md
    assert "数据库权限申请P1，网络策略申请N1，项目空间申请J1" in md
    assert config.PASSWORD_PLACEHOLDER in md
    assert "jtsjzt2020" in md


def test_permission_sql_by_db_type():
    for db_type, expect in [
        ("oceanbase", "ROOT/SYS"),
        ("ob_mysql", "GRANT SELECT"),
        ("tdsql", "default_transaction_read_only"),
        ("tdsql_ms", "DBbridge"),
        ("pg", "GRANT CONNECT"),
        ("oracle", "LOGMINING"),
        ("dm", "CREATE USER"),
        ("db2", "GRANT CONNECT"),
        ("clickhouse", "sha256_password"),
        ("mongo", "createUser"),
        ("adb", "ADB"),
        ("sqlserver", "db_datareader"),
    ]:
        sql = apply_docs.render_permission_sql(db_type, "jtsjzt2020", "db1", "sch1", "owner1")
        assert expect in sql, (db_type, sql)


def _enriched(**overrides) -> EnrichedRow:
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
    data.update(overrides)
    return EnrichedRow(**data)


def test_tables_cfg_build_and_roundtrip():
    plan_rows = plan.build_plan([_enriched()])
    provider = FakeProvider()
    cfg_rows, errors = tables_cfg.build_tables_cfg(plan_rows, provider)
    assert not errors and len(cfg_rows) == 1
    cfg = cfg_rows[0]
    assert cfg.system_info == "testsys"
    assert cfg.database_type == "mysql"
    assert cfg.column_names == "id!name!update_time"
    assert cfg.column_types == "i!!t"
    assert cfg.table_comment == "订单表"
    assert cfg.plan == "建表，建视图，日DI"
    assert cfg.cront == "0"
    assert cfg.system_chinese_name == "测试系统"
    assert cfg.average_physical_gb == 64.0
    line = cfg.to_line()
    assert len(line.split("#")) == 18
    back = TableCfgRow.from_line(line)
    assert back.to_line() == line

    text = tables_cfg.render_tables_cfg([cfg, cfg])
    parsed = tables_cfg.parse_tables_cfg_text(text)
    assert len(parsed) == 1
    assert parsed[0].column_names == "id!name!update_time"


def test_tables_cfg_parse_invalid_and_sort():
    row1 = TableCfgRow(
        system_info="a", database_type="mysql", database_name="d", schema_name="s",
        table_name="t1", table_comment="c", column_names="id", column_types="i",
        column_comments="x", source_table_num_rows="1", time_column="", time_format="",
        logical_pk="id", cront="0", plan="日DI", notice="n", average_physical_gb=1.5,
        system_chinese_name="A",
    )
    row2 = row1.model_copy(update={"table_name": "t0"})
    text = "\n".join([row1.to_line(), row2.to_line(), row1.to_line()])
    parsed = tables_cfg.parse_tables_cfg_text(text)
    assert [p.table_name for p in parsed] == ["t0", "t1"]

    try:
        tables_cfg.parse_tables_cfg_text("bad#line")
        raise AssertionError("应抛出 TablesCfgError")
    except tables_cfg.TablesCfgError:
        pass


def test_tables_cfg_comment_cleaning():
    cleaned = tables_cfg.clean_comment("  a#b'c\x01d\x00e ")
    assert "#" not in cleaned and "'" not in cleaned and " " not in cleaned
    long_text = "x" * 1200
    cleaned_long = tables_cfg.clean_comment(long_text)
    assert len(cleaned_long) == 1003 and cleaned_long.endswith("...")


def test_apply_docs_conditional_and_ticket_post_hoc(tmp_path):
    row = _row()
    out = tmp_path / "apply_cond"
    assert apply_docs.build_apply_docs([row], out, kinds_by_abbr={}) == []
    assert not out.exists() or not any(out.iterdir())

    paths = apply_docs.build_apply_docs([row], out, kinds_by_abbr={"testsys": {"account"}})
    names = {p.name for p in paths}
    assert names == {"创建只读账号(MySQL)--abc123-261221-001.txt", "权限分配_mysql.sql"}
    txt = (out / "创建只读账号(MySQL)--abc123-261221-001.txt").read_text(encoding="utf-8")
    assert "待回填" not in txt and "工单号" not in txt

    apply_docs.build_apply_docs(
        [row], out, tickets={"perm_ticket": "P9"}, kinds_by_abbr={"testsys": {"account"}}
    )
    txt2 = (out / "创建只读账号(MySQL)--abc123-261221-001.txt").read_text(encoding="utf-8")
    assert "工单号：P9" in txt2


def test_decide_provision_ready_when_covered_and_needed_when_missing():
    from app.services import provisioning

    covered = _enriched(meta_matched=True, project_exists=True)
    res = provisioning.decide_provision([covered], {})
    statuses = {i.key: i.status for i in res.items}
    assert statuses["testsys||project"] == "ready"
    assert statuses["testsys|testdb|datasource"] == "ready"
    assert statuses["testsys|testdb|account"] == "ready"
    assert res.kinds_by_abbr == {}

    missing = _enriched(meta_matched=False, project_exists=False)
    res2 = provisioning.decide_provision([missing], {})
    st2 = {i.key: i.status for i in res2.items}
    assert st2["testsys||project"] == "needed"
    assert st2["testsys|testdb|datasource"] == "pending"
    assert res2.kinds_by_abbr == {"testsys": ["project"]}

    res3 = provisioning.decide_provision(
        [missing], {"testsys|testdb|account": True, "testsys||project": False}
    )
    st3 = {i.key: i.status for i in res3.items}
    assert st3["testsys||project"] == "ready"
    assert st3["testsys|testdb|account"] == "needed"
    assert set(res3.kinds_by_abbr["testsys"]) == {"account"}
