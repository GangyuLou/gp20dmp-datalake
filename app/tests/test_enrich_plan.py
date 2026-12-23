from __future__ import annotations

from app.models import EnrichedRow, RequirementRow
from app.metadata.cache import MetadataCache, cache_key
from app.services import enrich, plan
from app.tests.fakes import FakeProvider, sample_meta


def _req(**overrides) -> RequirementRow:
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
        physical_primary_key="",
        time_column_name="",
        remark="",
        row_errors=[],
    )
    data.update(overrides)
    return RequirementRow(**data)


def test_enrich_round1_hit_and_cache(isolated_data):
    provider = FakeProvider(metadata=[sample_meta()])
    cache = MetadataCache()
    rows = enrich.enrich([_req()], provider, cache)
    assert rows[0].upstream_exists is True
    assert rows[0].lake_table_name_estimated == "testdb_ms_t_order"
    assert rows[0].in_lake is False
    assert rows[0].has_view is False
    assert rows[0].physical_primary_key == "id"
    key = cache_key("mysql", "testdb", "testschema", "t_order")
    assert cache.get(key)["record"]["source_table_name"] == "t_order"

    # 缓存命中：即使 provider 失败也能复用快照
    failing = FakeProvider(fail="boom")
    rows2 = enrich.enrich([_req()], failing, cache)
    assert rows2[0].lake_table_name_estimated == "testdb_ms_t_order"


def test_enrich_round2_fallback(isolated_data):
    meta = sample_meta(system_abbr_name="other", source_table_name="t_order")
    provider = FakeProvider(metadata=[meta])
    rows = enrich.enrich([_req()], provider, MetadataCache())
    assert rows[0].upstream_exists is True
    assert rows[0].row_errors == []


def test_enrich_missing_marks_unmatched_not_blocking(isolated_data):
    provider = FakeProvider(metadata=[sample_meta(source_table_name="other_table")])
    rows = enrich.enrich([_req()], provider, MetadataCache())
    row = rows[0]
    assert row.meta_matched is False
    assert not row.row_errors  # 不阻断，转为行状态 skipped
    assert any("未匹配到湖内元数据" in a for a in row.assumptions)
    assert row.upstream_exists is False
    assert row.lake_table_name_estimated == "testdb_ms_t_order"  # 按命名规则推定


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
        in_lake=False,
        has_view=False,
        upstream_exists=True,
        physical_primary_key="id",
        average_physical_gb=2.0,
        source_table_row_num=2000,
    )
    data.update(overrides)
    return EnrichedRow(**data)


def test_plan_rules_and_capacity():
    row = plan.build_plan_row(_enriched())
    assert row.plan == "建表，建视图，日DI"
    assert row.estimated_capacity_gb == 64.0

    inc = plan.build_plan_row(_enriched(time_column_name="update_time"))
    assert inc.plan == "建表，建视图，增量DI"
    hourly = plan.build_plan_row(_enriched(remark="小时DI"))
    assert hourly.plan == "建表，建视图，小时DI"
    in_lake = plan.build_plan_row(_enriched(in_lake=True, lake_task_name="node1", has_view=False))
    assert in_lake.plan == "建视图，日DI"
    has_view = plan.build_plan_row(_enriched(in_lake=True, lake_task_name="node1", has_view=True, lake_view_name="v1"))
    assert has_view.plan == "日DI"


def test_plan_zero_and_multi_hit_use_defaults_with_assumptions():
    zero = plan.build_plan_row(_enriched(method="实时"))
    assert "日DI" in zero.plan
    assert not zero.row_errors
    assert any("推定" in a for a in zero.assumptions)
    multi = plan.build_plan_row(_enriched(method="离线增量全量"))
    assert not multi.row_errors
    assert "增量DI" in multi.plan and "全量DI" not in multi.plan
    assert any("优先级" in a for a in multi.assumptions)


def test_plan_export_xlsx_no_formula(tmp_path):
    row = plan.build_plan_row(_enriched())
    path = plan.export_plan_xlsx([row], tmp_path / "plan.xlsx")
    from openpyxl import load_workbook

    wb = load_workbook(path)
    assert wb.sheetnames == ["需求分析结果", "探查数据"]
    ws = wb["需求分析结果"]
    headers = [c.value for c in ws[1]]
    assert headers[0] == "需求号" and headers[-1] == "预估容量(GB)"
    assert len(headers) == 27
    assert headers[23] == "初步方案(建表\\建视图\\日DI\\月DI\\增量DI\\全量DI\\小时DI\\重抽\\报告)"
    for r in ws.iter_rows(min_row=2):
        for c in r:
            assert not (isinstance(c.value, str) and c.value.startswith("="))
    ws2 = wb["探查数据"]
    assert ws2.cell(row=1, column=1).value in (None, "")
    assert ws2.cell(row=1, column=2).value == "project_name"
