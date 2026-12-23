from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.services import explore_sql, view_merge, weekly_reextract
from app.tests.fakes import FakeProvider

UUID_RE = __import__("re").compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _norm(text: str) -> str:
    return UUID_RE.sub("<UUID>", text)


def _vm_provider() -> FakeProvider:
    tables = {
        ("ods_pt18nauto", "pt18_src_tbl"): {
            "comment": "源表1",
            "columns": [
                {"name": "id", "type": "bigint", "comment": "主键"},
                {"name": "name", "type": "string", "comment": "名称"},
                {"name": "ds", "type": "string", "comment": "分区"},
            ],
        },
        ("ods_pt18nauto", "ob_x_pt18_src_tbl"): {
            "comment": "源表2",
            "columns": [
                {"name": "id", "type": "bigint", "comment": "主键ID"},
                {"name": "name", "type": "string", "comment": "名称"},
                {"name": "ds", "type": "string", "comment": "分区"},
                {"name": "extra", "type": "string", "comment": "多列"},
            ],
        },
        ("ods_pt07aut_sit", "pt07_src_tbl"): {
            "comment": "sit源表",
            "columns": [
                {"name": "id", "type": "bigint", "comment": "主键"},
                {"name": "ds", "type": "string", "comment": "分区"},
            ],
        },
    }
    return FakeProvider(
        tables=tables,
        task_relations=[
            {"node_project_name": "ods_pt18nauto", "node_name": "node_a", "table_name": "pt18_src_tbl"}
        ],
    )


def test_view_merge_prod_and_sit(tmp_path):
    rows = [
        view_merge.MergeRow(project_name="ods_pt18nauto", exploded_table_name="pt18_src_tbl", union_table_name="all_all_src_tbl"),
        view_merge.MergeRow(project_name="ods_pt18nauto", exploded_table_name="ob_x_pt18_src_tbl", union_table_name="ob_all_all_src_tbl"),
        view_merge.MergeRow(project_name="ods_pt07aut_sit", exploded_table_name="pt07_src_tbl", union_table_name="all_all_src_tbl"),
    ]
    res = view_merge.run_view_merge(rows, _vm_provider(), tmp_path, "20261222")
    names = sorted(Path(z).name for z in res.zips)
    assert names == ["ods_pt07aut_sit_20261222.zip", "ods_pt18nauto_20261222.zip"]

    prod_zip = tmp_path / "20261222" / "ods_pt18nauto_20261222.zip"
    with zipfile.ZipFile(prod_zip) as zf:
        assert set(zf.namelist()) == {
            "project.xml",
            "src/workflows/BUSINESS_View_Merge/workflow.xml",
        }
        proj = zf.read("project.xml").decode("utf-8")
        assert proj.startswith('<Project dmObjectType="PROJECT" dmObjectUuid="')
        assert 'name="ods_pt18nauto" owner="5254033026945094004"' in proj
        xml = zf.read("src/workflows/BUSINESS_View_Merge/workflow.xml").decode("utf-8")
        assert xml.startswith('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n')
        assert 'name="view_merge" scheduled="true"' in xml
        assert 'version="V3"' in xml
        assert 'name="start_all_all_src_tbl" type="VIRTUAL" cronExpress="00 00 00 * * ?"' in xml
        assert 'name="start_ob_all_all_src_tbl" type="VIRTUAL"' in xml
        assert 'folder="业务流程/view_merge/folderGeneral"' in xml
        assert 'data="ods_pt18nauto.node_a" parseType="0"' in xml
        assert '--@extra_input=ods_pt18nauto.node_a' in xml
        assert 'name="odpssql_merge_all_all_src_tbl" type="ODPS_SQL"' in xml
        assert 'folder="业务流程/view_merge/folderMaxCompute"' in xml
        assert '<Parameter><![CDATA[bizdate=$bizdate]]></Parameter>' in xml
        assert 'data="ods_pt18nauto.start_all_all_src_tbl"' in xml
        assert xml.index('name="start_all_all_src_tbl"') < xml.index('name="odpssql_merge_all_all_src_tbl"')
        merge_script = (
            "create or replace view ods_pt18nauto.v_all_all_src_tbl(\n"
            "    id comment '主键',name comment '名称',ds comment '分区')\n"
            "as\n"
            "select  id,name,ds from ods_pt18nauto.pt18_src_tbl\n"
            ";\n"
            "\n"
            "drop table if exists ods_pt18nauto.all_all_src_tbl;\n"
            "create table if not exists ods_pt18nauto.all_all_src_tbl (\n"
            "    id bigint comment '主键',name string comment '名称')\n"
            "comment '源表1'\n"
            "partitioned by (ds string comment 'yyyyMMdd')\n"
            "stored as aliorc lifecycle 7;\n"
            "\n"
            "insert  overwrite table ods_pt18nauto.all_all_src_tbl partition(ds='${bizdate}')\n"
            "select  null,null;\n"
        )
        assert merge_script in xml

    sit_zip = tmp_path / "20261222" / "ods_pt07aut_sit_20261222.zip"
    with zipfile.ZipFile(sit_zip) as zf:
        xml = zf.read("src/workflows/BUSINESS_View_Merge/workflow.xml").decode("utf-8")
        assert "start_all_all_src_tbl" not in xml
        assert 'data="ods_pt07aut_sit_root"' in xml
        assert 'name="odpssql_merge_all_all_src_tbl"' in xml


def test_view_merge_multi_table_intersection(tmp_path):
    rows = [
        view_merge.MergeRow(project_name="ods_pt18nauto", exploded_table_name="pt18_src_tbl", union_table_name="all_all_src_tbl"),
        view_merge.MergeRow(project_name="ods_pt18nauto", exploded_table_name="ob_x_pt18_src_tbl", union_table_name="all_all_src_tbl"),
    ]
    res = view_merge.run_view_merge(rows, _vm_provider(), tmp_path, "20261222")
    with zipfile.ZipFile(res.zips[0]) as zf:
        xml = zf.read("src/workflows/BUSINESS_View_Merge/workflow.xml").decode("utf-8")
    script = (
        "create or replace view ods_pt18nauto.v_all_all_src_tbl(\n"
        "    id comment '主键ID',name comment '名称',ds comment '分区')\n"
        "as\n"
        "select  id,name,ds from ods_pt18nauto.ob_x_pt18_src_tbl\n"
        "union\n"
        "select  id,name,ds from ods_pt18nauto.pt18_src_tbl\n"
        ";\n"
        "\n"
        "drop table if exists ods_pt18nauto.all_all_src_tbl;\n"
        "create table if not exists ods_pt18nauto.all_all_src_tbl (\n"
        "    id bigint comment '主键ID',name string comment '名称')\n"
        "comment '源表2+源表1'\n"
        "partitioned by (ds string comment 'yyyyMMdd')\n"
        "stored as aliorc lifecycle 7;\n"
        "\n"
        "insert  overwrite table ods_pt18nauto.all_all_src_tbl partition(ds='${bizdate}')\n"
        "select  null,null;\n"
    )
    assert script in xml


def test_view_merge_union_name_rules():
    assert view_merge.union_table_name("ob_x_src", "src") == "ob_all_all_src"
    assert view_merge.union_table_name("td_x_src", "src") == "td_all_all_src"
    assert view_merge.union_table_name("db_ms_src", "src") == "all_ms_src"
    assert view_merge.union_table_name("db_x_src", "src") == "all_all_src"


def test_view_merge_from_params_with_template_parse(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["project_name", "exploded_table_name", "table_name"])
    ws.append(["ods_pt18nauto", "pt18_src_tbl", "all_all_src_tbl"])
    ws.append(["ods_pt18nauto", "ob_x_pt18_src_tbl", "ob_all_all_src_tbl"])
    ws.append(["ods_pt07aut_sit", "pt07_src_tbl", "all_all_src_tbl"])
    tpl = tmp_path / "tpl.xlsx"
    wb.save(str(tpl))
    rows = view_merge.parse_template(tpl)
    assert len(rows) == 3
    assert rows[0].union_table_name == "all_all_src_tbl"

    provider = FakeProvider(
        m_table=[{"project_name": "ods_pt18nauto", "exploded_table_name": "pt18_src_tbl"}],
        existing_tables={("ods_pt18nauto", "all_all_src_tbl")},
    )
    with pytest.raises(view_merge.ViewMergeError):
        view_merge.rows_from_params(["src_tbl"], ["pt18nauto"], provider)
    with pytest.raises(view_merge.ViewMergeError):
        view_merge.rows_from_params([], [], provider)


def test_weekly_reextract_zip_structure(tmp_path):
    items, errors = weekly_reextract.parse_table_list(
        "# 注释\nods_pt18nauto.tbl_a sch_a.src_a td_a\nods_pt18nauto.tbl_b sch_b.src_b db_ms\n"
    )
    assert not errors and len(items) == 2
    prov = FakeProvider(
        tables={
            ("ods_pt18nauto", "tbl_a"): {
                "comment": "",
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "ds", "type": "string"},
                ],
            },
            ("ods_pt18nauto", "tbl_b"): {
                "comment": "",
                "columns": [{"name": "id", "type": "bigint"}],
            },
        }
    )
    res = weekly_reextract.run_weekly_reextract(items, prov, tmp_path, "20261222")
    assert len(res.zips) == 1
    zpath = tmp_path / "20261222" / "ods_pt18nauto_20261222.zip"
    with zipfile.ZipFile(zpath) as zf:
        names = zf.namelist()
        assert names == [
            "project.xml",
            "src/workflows/BUSINESS_周重抽_tbl_a/workflow.xml",
            "src/workflows/BUSINESS_周重抽_tbl_b/workflow.xml",
        ]
        xml_a = zf.read("src/workflows/BUSINESS_周重抽_tbl_a/workflow.xml").decode("utf-8")
        assert xml_a.startswith('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n')
        assert 'name="周重抽_tbl_a" scheduled="true"' in xml_a
        assert 'name="mc_di_tbl_a__week" type="DI" cronExpress="00 00 17 ? * 6"' in xml_a
        assert 'name="pymerge_tbl_a__week" type="PYODPS3" cronExpress="00 00 17 ? * 6"' in xml_a
        assert 'name="周重抽ok_tbl_a" type="VIRTUAL" cronExpress="00 00 17 * * ?"' in xml_a
        assert "<![CDATA[bizdate=$bizdate d2=${yyyymmdd-1}]]>" in xml_a
        assert 'stepType\\&quot;:\\&quot;postgresql' in xml_a
        assert 'ds=${d2}' in xml_a
        assert r'\"ID\"' in xml_a and r'\"ds\"' not in xml_a
        assert "##@resource_reference{\"pymerge_common__week.py\"}" in xml_a
        assert "pymerge(args['project_name'],args['table_name'])" in xml_a
        assert '<![CDATA[project_name=ods_pt18nauto table_name=tbl_a]]>' in xml_a
        xml_b = zf.read("src/workflows/BUSINESS_周重抽_tbl_b/workflow.xml").decode("utf-8")
        assert 'stepType\\&quot;:\\&quot;mysql' in xml_b


def test_weekly_reextract_invalid_lines():
    items, errors = weekly_reextract.parse_table_list("bad line here\nods_a.t sch.t ds\n")
    assert len(items) == 1 and errors and errors[0]["line"] == 1
    assert weekly_reextract.step_type_from_datasource("ob_x") == "apsaradb_for_oceanbase"
    assert weekly_reextract.step_type_from_datasource("dm_x") == "DM"
    assert weekly_reextract.step_type_from_datasource("ods_x") == "oracle"
    with pytest.raises(weekly_reextract.WeeklyReextractError):
        weekly_reextract.run_weekly_reextract([], FakeProvider(), Path("/tmp"), "20261222")


def test_explore_sql_only_text(tmp_path):
    res = explore_sql.write_explore_sql("sys1#tbl1,sys2#tbl2", "20261222", tmp_path)
    assert len(res.files) == 3
    main_sql = (tmp_path / "入湖探查_20261222.sql").read_text(encoding="utf-8")
    assert "drop table if exists ods_mc_meta.lake_cfg_tables_to_in;" in main_sql
    assert "create table if not exists ods_mc_meta.lake_cfg_explorer_result(" in main_sql
    assert "insert overwrite table ods_mc_meta.lake_cfg_tables_to_in partition(dt='20261222')" in main_sql
    assert "('sys1','tbl1'),('sys2','tbl2')" in main_sql
    assert "lower(system_name)||lower(source_table_name) in ('sys1tbl1','sys2tbl2')" in main_sql
    assert "lower(source_table_name) in ('sys1tbl1','sys2tbl2')" in main_sql
    assert "group by a.rn div 250" in main_sql
    assert "select record_time, result_text" in main_sql
    meta_sql = (tmp_path / "元数据探查.sql").read_text(encoding="utf-8")
    assert "${v_system_list}" in meta_sql and "${v_table_list}" in meta_sql
    big_sql = (tmp_path / "大数据表探查.sql").read_text(encoding="utf-8")
    assert "${v_project_express}" in big_sql and "${v_table_express}" in big_sql
    with pytest.raises(explore_sql.ExploreError):
        explore_sql.write_explore_sql("", "20261222", tmp_path)
    with pytest.raises(explore_sql.ExploreError):
        explore_sql.write_explore_sql("sys1#tbl1", "", tmp_path)
