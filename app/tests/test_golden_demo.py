"""与 demo 原程序逐字节比对（UUID 归一化后）：tables.cfg 样本 -> DDL/DI/合并节点/周重抽/合并视图。"""
from __future__ import annotations

import datetime
import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from app.builders import odps_task, table_ddl, view_ddl
from app.models import TableCfgRow
from app.services import parse, tables_cfg, view_merge, weekly_reextract

DEMO_ROOT = Path(__file__).resolve().parents[2] / "demo"
PACKAGE_ROOT = DEMO_ROOT / "3 入湖包生成" / "入湖"
BIG_P_ROOT = DEMO_ROOT / "2 需求文档处理 & 入湖方案生成" / "大P"
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

pytestmark = pytest.mark.skipif(not DEMO_ROOT.exists(), reason="demo 目录不存在")


def _norm(text: str) -> str:
    return UUID_RE.sub("<UUID>", text)


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def demo_pkg():
    pkg_dir = PACKAGE_ROOT / "my_package"
    return (
        _load(pkg_dir / "__init__.py", "demo_ingest_pkg"),
        _load(pkg_dir / "TableCreator.py", "demo_table_creator"),
        _load(pkg_dir / "ViewCreator.py", "demo_view_creator"),
        _load(pkg_dir / "TaskCreator.py", "demo_task_creator"),
    )


def _sample_lines() -> list[str]:
    return (PACKAGE_ROOT / "tables.cfg").read_text(encoding="utf-8").splitlines()


def test_golden_sample_cfg_parse_and_builders(demo_pkg):
    pkg, tc, vc, taskc = demo_pkg
    lines = _sample_lines()
    rows = tables_cfg.parse_tables_cfg(PACKAGE_ROOT / "tables.cfg")
    assert len(rows) == 2
    assert [r.to_line() for r in rows] == sorted(set(lines))

    today = datetime.date.today()
    for line in lines:
        dti = pkg.TableInfo(line)
        our = TableCfgRow.from_line(line)
        assert tc.getCreateTableDdl(dti) == table_ddl.build_table_ddl(our)
        assert vc.getCreateViewDdl(dti) == view_ddl.build_view_ddl(our)
        assert _norm(taskc.getDiStr(dti)) == _norm(odps_task.get_di_str(our, today))
        assert _norm(taskc.getOdpssqlStr(dti)) == _norm(odps_task.get_odpssql_str(our, today))
        assert taskc.getNoticeStr(dti) == odps_task.get_notice_str(our)
        assert taskc.getSupplyDataTaskName(dti) == odps_task.get_supply_data_task_name(our)


def test_golden_sample_cfg_flow_and_report(demo_pkg):
    pkg, _, _, taskc = demo_pkg
    line = _sample_lines()[0]
    dti = pkg.TableInfo(line)
    our = TableCfgRow.from_line(line)
    assert taskc.getReportQueryStr(dti) == odps_task.get_report_query_str(our)

    def norm_full(text: str) -> str:
        text = _norm(text)
        return re.sub(r"(promotion_dream)\d{10}_out", r"\1<TS>_out", text)

    assert norm_full(taskc.getAllFlowStr(dti)) == norm_full(
        odps_task.get_all_flow_str(our, datetime.date.today())
    )


def test_golden_parse_real_requirement_file():
    path = DEMO_ROOT / "1 需求工作" / "HuR" / "files" / "zzzzzz-261221-164_Fr张熙龙（寿）.xlsx"
    res = parse.parse_file(path)
    assert not res.file_errors
    assert len(res.rows) == 1
    row = res.rows[0]
    assert row.req_no == "zzzzzz-261221-164"
    assert row.system_name == "寿险2010版科技个险行销支持系统"
    assert row.system_abbr_name == "lf10tpiss"
    assert row.environment == 3
    assert row.method == "离线批量(maxcompute)"
    assert row.source_database_type == "oceanbase"
    assert row.source_database_name == "life_lf10tpiss_empdb_prod"
    assert row.source_schema_name == "emp"
    assert row.source_table_name == "MB_PLAN_PROMOTION_DREAM"
    assert row.logical_primary_key_column_name == "ID"
    assert row.remark == "t+2小时入湖"
    assert row.req_submitter == "王继来"
    assert row.source_contact == "张聪"


def test_golden_weekly_workflow_matches_demo():
    sys.path.insert(0, str((BIG_P_ROOT / "common_utils").resolve()))
    mod = _load(BIG_P_ROOT / "周重抽节点生成" / "周重抽节点生成.py", "demo_weekly_script")
    cols = [NS(name="ID"), NS(name="NAME"), NS(name="ds")]

    class FakeO:
        def exist_table(self, name, project=None):
            return True

        def get_table(self, name, project=None):
            return NS(schema=NS(columns=cols))

    mod_v_odps = NS(o=FakeO())
    item_tuple = ("ods_pt18nauto", "tbl_a", "sch_a", "src_a", "td_a")
    demo_xml = mod.get_workflow_content(mod_v_odps, item_tuple)

    from app.tests.fakes import FakeProvider

    item = weekly_reextract.TableListItem(
        project="ods_pt18nauto",
        lake_table="tbl_a",
        src_schema="sch_a",
        src_table="src_a",
        datasource="td_a",
    )
    prov = FakeProvider(
        tables={
            ("ods_pt18nauto", "tbl_a"): {
                "comment": "",
                "columns": [
                    {"name": "ID", "type": "string"},
                    {"name": "NAME", "type": "string"},
                    {"name": "ds", "type": "string"},
                ],
            }
        }
    )
    column_str = weekly_reextract._get_columns(prov, item)
    our_xml = weekly_reextract.get_workflow_content(item, column_str)
    assert _norm(demo_xml) == _norm(our_xml)


def test_golden_weekly_table_list_sample():
    text = (BIG_P_ROOT / "周重抽节点生成" / "input" / "table_list.txt").read_text(encoding="utf-8")
    items, errors = weekly_reextract.parse_table_list(text)
    assert not errors
    assert len(items) == 11
    assert items[0].project == "ods_gp15gp3"
    assert items[0].lake_table == "whdb_owb_dwh_his_trade"
    assert all(i.datasource == "ods_whdb" for i in items)


def test_golden_view_merge_nodes_match_demo():
    sys.path.insert(0, str((BIG_P_ROOT / "common_utils").resolve()))
    mod = _load(BIG_P_ROOT / "生成合并视图" / "测试环境生成合并视图.py", "demo_view_merge_script")

    class Reader:
        def __init__(self, rows):
            self.rows = rows

        def __enter__(self):
            return iter(self.rows)

        def __exit__(self, *args):
            return False

    class FakeO:
        def execute_sql(self, sql):
            return NS(open_reader=lambda **kw: Reader(relations))

    relations = [
        NS(
            node_project_name="ods_pt18nauto",
            node_name="node_a",
            _uuid="11111111-1111-1111-1111-111111111111",
        )
    ]
    mod.v_odps = NS(o=FakeO())

    demo_cols = [
        NS(name="id", comment="主键", type="bigint"),
        NS(name="ds", comment="分区", type="string"),
    ]
    from app.tests.fakes import FakeProvider

    prov = FakeProvider(
        task_relations=[
            {"node_project_name": "ods_pt18nauto", "node_name": "node_a", "table_name": "pt18_src_tbl"}
        ]
    )
    our_cols = [
        {"name": "id", "comment": "主键", "type": "bigint"},
        {"name": "ds", "comment": "分区", "type": "string"},
    ]
    for project, tables in [
        ("ods_pt18nauto", ["pt18_src_tbl", "ob_x_pt18_src_tbl"]),
        ("ods_pt07aut_sit", ["pt07_src_tbl"]),
    ]:
        d_v, d_m = mod.get_nodes(demo_cols, tables, "源表1+源表2", project, "all_all_src")
        o_v, o_m = view_merge.get_nodes(
            our_cols, tables, "源表1+源表2", project, "all_all_src", prov
        )
        assert _norm(d_v) == _norm(o_v)
        assert _norm(d_m) == _norm(o_m)


def test_golden_view_merge_template_sample(tmp_path):
    tpl = BIG_P_ROOT / "生成合并视图" / "input" / "合并视图模板.xlsx"
    rows = view_merge.parse_template(tpl)
    assert len(rows) == 46
    # 仅校验解析与 union 名规则一致；模板数据不实际查询元数据
    assert rows[0].project_name == "ods_pt18nauto"
    assert view_merge.union_table_name("ob_napoldb1_napol1_pa_base_info_extension", "pa_base_info_extension") == "ob_all_all_pa_base_info_extension"
