from __future__ import annotations

from app.models import RequirementRow
from app.services import parse, validate
from app.tests.fakes import FakeProvider, make_req_xlsx, sample_row


def test_filename_relaxed_and_environment_defaults(tmp_path):
    bad = tmp_path / "badname.xlsx"
    make_req_xlsx(bad, [sample_row()])
    res = parse.parse_file(bad)
    # 文件不再被跳过：需求号按文件名/推定生成并带推定依据
    assert not res.file_errors
    assert len(res.rows) == 1
    assert res.rows[0].req_no.startswith("REQ-")
    assert any("推定" in a for a in res.rows[0].assumptions)

    extracted = tmp_path / "需求清单 abc123-261221-007.xlsx"
    make_req_xlsx(extracted, [sample_row()])
    res_ex = parse.parse_file(extracted)
    assert res_ex.rows[0].req_no == "abc123-261221-007"
    assert any("提取需求号" in a for a in res_ex.rows[0].assumptions)

    good = tmp_path / "abc123-261221-001_Fr需求.xlsx"
    make_req_xlsx(
        good,
        [
            sample_row(),
            sample_row(**{"入湖环境": "测试", "源表名": "t_test"}),
        ],
    )
    res2 = parse.parse_file(good)
    assert len(res2.rows) == 2  # 测试环境行保留在总表（后续标未生成，不丢行）
    row = res2.rows[0]
    assert row.req_no == "abc123-261221-001"
    assert row.system_abbr_name == "testsys"
    assert row.environment == 1
    assert row.source_database_type == "mysql"
    test_row = next(r for r in res2.rows if r.source_table_name == "t_test")
    assert "测试" in parse.filter_reason(test_row)


def test_empty_environment_and_method_assumed(tmp_path):
    path = tmp_path / "cp20itgms-261204-001_Fr测试.xlsx"
    make_req_xlsx(path, [sample_row(**{"入湖环境": "", "入湖方式": ""})])
    res = parse.parse_file(path)
    row = res.rows[0]
    assert row.environment == 1 and row.method == "离线"
    assert any("入湖环境为空" in a for a in row.assumptions)
    assert any("入湖方式为空" in a for a in row.assumptions)


def test_xls_file_skipped_with_guidance(tmp_path):
    xls = tmp_path / "abc123-261221-003_Fr老格式.xls"
    xls.write_bytes(b"not a real xls")
    res = parse.parse_file(xls)
    assert not res.rows
    assert "另存为 .xlsx" in res.file_errors[0]["error"]


def test_header_mapping_cleaning_and_example_skip(tmp_path):
    headers = [
        "CIMS源系统中文名",
        "CIMS英文简称",
        "入湖环境",
        "入湖方式",
        "数据库类型",
        "生产database",
        "生产schema",
        "源表名",
        "物理主键",
        "增量条件",
        "生产主库ip:port",
        "生产备库或副本ip:port",
        "测试database或OB集群:OB租户名",
        "测试库ip:port",
        "需求提出人",
        "备注",
    ]
    path = tmp_path / "cp20itgms-261204-001_Fr测试.xlsx"
    wb_rows = [
        sample_row(
            **{
                "CIMS源系统中文名": " 测试 系统 ",
                "CIMS英文简称": " TestSys ",
                "入湖环境": "生产测试",
                "入湖方式": " 离线 ",
                "数据库类型": "TDSQL-MySQL版",
                "生产database": " TESTDB ",
                "源表名": "t_order",
                "物理主键": " id ",
                "增量条件": " update_time ",
                "备注": "it's ok",
            }
        )
    ]
    make_req_xlsx(path, wb_rows, headers=headers)
    res = parse.parse_file(path)
    assert len(res.rows) == 1
    row = res.rows[0]
    assert row.system_name == "测试系统"
    assert row.system_abbr_name == "testsys"
    assert row.environment == 3
    assert row.method == "离线"
    assert row.source_database_type == "tdsql_ms"
    assert row.source_database_name == "TESTDB"
    assert row.logical_primary_key_column_name == "id"
    assert row.time_column_name == "update_time"
    assert row.remark == "it sok"

    example_path = tmp_path / "abc123-261221-002_Fr示例.xlsx"
    make_req_xlsx(example_path, [sample_row(**{"源表名": "示例表"}), sample_row()])
    res2 = parse.parse_file(example_path)
    assert all("示例" not in r.source_table_name for r in res2.rows)


def test_validate_whitelist_and_project_missing_are_assumptions():
    raw = RequirementRow(
        req_no="abc123-261221-001",
        system_name="测试系统",
        system_abbr_name="testsys",
        environment=1,
        method="离线",
        source_database_type="mysql",
        source_database_name="TESTDB",
        source_table_name="t_order",
    )
    provider = FakeProvider(projects={"ods_other"}, databases=[("testsys", "testdb")])
    res = validate.validate([raw], provider)
    row = res.rows[0]
    assert row.database_canonical == "testdb"
    assert row.source_database_name == "testdb"
    assert row.project_exists is False
    assert not row.row_errors  # 不阻断
    assert any("项目空间" in a for a in row.assumptions)
    assert any("候选" in w for w in row.warnings)

    provider2 = FakeProvider(databases=[("testsys", "otherdb")])
    res2 = validate.validate([raw], provider2)
    row2 = res2.rows[0]
    assert not row2.row_errors
    assert row2.source_database_name == "testdb"
    assert any("白名单" in a for a in row2.assumptions)


def test_validate_does_not_block_environment_zero():
    raw = RequirementRow(
        req_no="x-261221-001",
        system_abbr_name="testsys",
        environment=0,
        method="",
        source_database_type="mysql",
        source_database_name="testdb",
        source_table_name="t_order",
    )
    res = validate.validate([raw], FakeProvider())
    assert not res.task_errors
    assert not res.rows[0].row_errors
