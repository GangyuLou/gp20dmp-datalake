"""合并视图服务（view_merge）：模板 xlsx 或 找表.sql 参数 -> 每项目一个 zip（对齐 demo 生成合并视图）。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from pydantic import BaseModel, Field

from app.builders import zip_builder
from app.metadata.provider import BaseProvider, OdpsError
from app.models import stable_uuid

UNION_PREFIXES = ("ob", "td", "dm", "pg", "ch", "mg", "gs")
SIT_SUFFIX = "_sit"


class ViewMergeError(RuntimeError):
    pass


class MergeRow(BaseModel):
    project_name: str
    exploded_table_name: str
    union_table_name: str


class ViewMergeResult(BaseModel):
    zips: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class _UidGen:
    def __init__(self, seed: str):
        self.seed = seed
        self.counter = 0

    def __call__(self) -> str:
        self.counter += 1
        return stable_uuid(f"{self.seed}#{self.counter}")


def union_table_name(exploded_table_name: str, source_table: str) -> str:
    name = (exploded_table_name or "").lower()
    src = (source_table or "").lower()
    prefix = name.split("_", 1)[0] if "_" in name else name
    if prefix in UNION_PREFIXES:
        return f"{prefix}_all_all_{src}"
    if prefix not in UNION_PREFIXES and re.match(rf"^(.*)_ms_{re.escape(src)}$", name):
        return f"all_ms_{src}"
    return f"all_all_{src}"


def parse_template(xlsx_path: Path) -> list[MergeRow]:
    wb = load_workbook(xlsx_path, data_only=True, read_only=True)
    try:
        ws = wb[wb.sheetnames[0]]
        raw = [
            [("" if c is None else str(c).strip()) for c in row]
            for row in ws.iter_rows(values_only=True)
        ]
    finally:
        wb.close()
    header_idx = -1
    col_map: dict[str, int] = {}
    for i, row in enumerate(raw[:10]):
        lower = [c.lower() for c in row]
        if "project_name" in lower and "exploded_table_name" in lower:
            header_idx = i
            for idx, name in enumerate(lower):
                if name in ("project_name", "exploded_table_name", "table_name"):
                    col_map[name] = idx
            break
    if header_idx < 0:
        raise ViewMergeError("合并视图模板缺少表头 project_name / exploded_table_name / table_name")
    if "table_name" not in col_map:
        raise ViewMergeError("合并视图模板缺少 table_name 列")
    rows: list[MergeRow] = []
    for r in raw[header_idx + 1 :]:

        def get(key: str) -> str:
            idx = col_map.get(key)
            return r[idx] if idx is not None and idx < len(r) else ""

        project = get("project_name")
        exploded = get("exploded_table_name")
        union = get("table_name")
        if not project or not exploded or not union:
            continue
        rows.append(
            MergeRow(
                project_name=project.lower(),
                exploded_table_name=exploded.lower(),
                union_table_name=union.lower(),
            )
        )
    if not rows:
        raise ViewMergeError("合并视图模板无有效数据行")
    return rows


def rows_from_params(
    source_tables: list[str], systems: list[str], provider: BaseProvider
) -> list[MergeRow]:
    sources = [s.strip() for s in source_tables if s and s.strip()]
    systems_l = [s.strip().lower() for s in systems if s and s.strip()]
    if not sources or not systems_l:
        raise ViewMergeError("找表参数 v_source_table_list 与 v_system_list 不能为空")
    try:
        candidates = provider.query_m_table(sources, systems_l)
    except OdpsError as exc:
        raise ViewMergeError(f"找表查询失败: {exc}") from exc
    projects = sorted(
        {str(c.get("project_name") or "").lower() for c in candidates if c.get("project_name")}
    )
    existing: set[tuple[str, str]] = set()
    if projects:
        try:
            existing = provider.query_existing_tables(projects)
        except OdpsError:
            existing = set()
    rows: list[MergeRow] = []
    seen: set[tuple[str, str, str]] = set()
    for cand in candidates:
        project = str(cand.get("project_name") or "").lower()
        exploded = str(cand.get("exploded_table_name") or "").lower()
        if not project or not exploded:
            continue
        matched = [s for s in sources if exploded.endswith(s.lower())]
        if not matched:
            continue
        src = sorted(matched, key=len, reverse=True)[0].lower()
        union = union_table_name(exploded, src)
        if (project, union) in existing:
            continue
        key = (project, exploded, union)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            MergeRow(project_name=project, exploded_table_name=exploded, union_table_name=union)
        )
    if not rows:
        raise ViewMergeError("找表查询未得到可合并的表")
    return rows


def _merge_columns(list1: list[dict[str, Any]], list2: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item1 in list1:
        for item2 in list2:
            if str(item1.get("name")) == str(item2.get("name")):
                if len(str(item1.get("comment") or "")) < len(str(item2.get("comment") or "")):
                    item1 = dict(item1)
                    item1["comment"] = item2.get("comment")
                out.append(item1)
                break
    return out


def get_nodes(
    union_columns: list[dict[str, Any]],
    table_list: list[str],
    union_table_comment: str,
    project: str,
    union: str,
    provider: BaseProvider,
) -> tuple[str, str]:
    column_str = ""
    column_with_type = ""
    column_with_comm = ""
    column_null = ""
    for column in union_columns:
        name = str(column.get("name") or "")
        comment = str(column.get("comment") or "")
        col_type = str(column.get("type") or "")
        if column_str == "":
            column_str = name
            column_with_comm = name + " comment '" + comment + "'"
            if name != "ds":
                column_with_type = name + " " + col_type + " comment '" + comment + "'"
                column_null = "null"
        else:
            column_str = column_str + "," + name
            column_with_comm = column_with_comm + "," + name + " comment '" + comment + "'"
            if name != "ds":
                column_with_type = column_with_type + "," + name + " " + col_type + " comment '" + comment + "'"
                column_null = column_null + ",null"

    merge_script = f"""create or replace view {project}.v_{union}(
    {column_with_comm})
as"""
    table_name_in = ""
    for table_name in table_list:
        if table_name_in == "":
            table_name_in = "'" + table_name + "'"
            merge_script = merge_script + f"""
select  {column_str} from {project}.{table_name}
"""
        else:
            table_name_in = table_name_in + ",'" + table_name + "'"
            merge_script = merge_script + f"""union
select  {column_str} from {project}.{table_name}
"""
    merge_script = merge_script + f""";

drop table if exists {project}.{union};
create table if not exists {project}.{union} (
    {column_with_type})
comment '{union_table_comment}'
partitioned by (ds string comment 'yyyyMMdd')
stored as aliorc lifecycle 7;

insert  overwrite table {project}.{union} partition(ds='${{bizdate}}')
select  {column_null};
"""
    merge_seed = f"vm_merge|{project}|{union}|{table_name_in}"
    um = _UidGen(merge_seed)
    is_sit = project.endswith(SIT_SUFFIX)
    src_node = f"{project}_root" if is_sit else f"{project}.start_{union}"
    merge_node = f"""        <Node dmObjectType="NODE" dmObjectUuid="{um()}" name="odpssql_merge_{union}" type="ODPS_SQL" cronExpress="00 00 00 * * ?" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253370736000000" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/view_merge/folderMaxCompute" isRoot="false" connection="odps_first" taskRerunTime="3" taskRerunInterval="120000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{um()}">
            <root>false</root>
            <Code><![CDATA[{merge_script}]]></Code>
            <Parameter><![CDATA[bizdate=$bizdate]]></Parameter>
            <Inputs>
                <Input dmObjectType="NODE_IO" dmObjectUuid="{um()}" data="{src_node}" parseType="1" uniqueKey="{um()}"/>
            </Inputs>
            <Outputs>
                <Output dmObjectType="NODE_IO" dmObjectUuid="{um()}" data="{project}.odpssql_merge_{union}" parseType="1" uniqueKey="{um()}"/>
            </Outputs>
        </Node>
"""
    if is_sit:
        return "", merge_node
    relations: list[dict[str, Any]] = []
    try:
        relations = provider.query_task_relations(project, table_list)
    except OdpsError:
        relations = []
    inputs_str = ""
    extra_str = ""
    for idx, rec in enumerate(relations, start=1):
        if not rec.get("node_name"):
            continue
        rec_uuid = stable_uuid(f"{merge_seed}|rel|{idx}")
        node_project = rec.get("node_project_name") or project
        input_str = (
            f'            <Input dmObjectType="NODE_IO" dmObjectUuid="{rec_uuid}" '
            f'data="{node_project}.{rec.get("node_name")}" parseType="0" uniqueKey="{rec_uuid}"/>'
        )
        extra_line = f"--@extra_input={node_project}.{rec.get('node_name')}"
        if inputs_str == "":
            inputs_str = input_str
            extra_str = extra_line
        else:
            inputs_str = inputs_str + "\n" + input_str
            extra_str = extra_str + "\n" + extra_line
    uv = _UidGen(f"vm_virtual|{project}|{union}")
    virtual_node = f"""        <Node dmObjectType="NODE" dmObjectUuid="'{uv()}'" name="start_{union}" type="VIRTUAL" cronExpress="00 00 00 * * ?" startEffectDate="-28800000" isAutoParse="1" endEffectDate="253370736000000" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/view_merge/folderGeneral" isRoot="false" taskRerunTime="0" taskRerunInterval="0" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uv()}">
            <root>false</root>
            <Code><![CDATA[{extra_str}]]></Code>
            <Inputs>
{inputs_str}
            </Inputs>
            <Outputs>
                <Output dmObjectType="NODE_IO" dmObjectUuid="{uv()}" data="{project}.start_{union}" parseType="1" uniqueKey="{uv()}"/>
            </Outputs>
        </Node>
"""
    return virtual_node, merge_node


def build_workflow_xml(virtual_nodes: str, merge_nodes: str, seed: str) -> str:
    u = _UidGen(seed)
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
    <Workflow dmObjectType="WORKFLOW" dmObjectUuid="{u()}" name="view_merge" scheduled="true" uniqueKey="{u()}" version="V3">
    <Nodes>
{virtual_nodes}
{merge_nodes}
    </Nodes>
</Workflow> 
'''


def build_project_xml(project: str) -> str:
    u = _UidGen(f"vm_project|{project}")
    return (
        f'<Project dmObjectType="PROJECT" dmObjectUuid="{u()}" name="{project}" '
        f'owner="5254033026945094004" uniqueKey="{u()}"/>'
    )


def run_view_merge(
    rows: list[MergeRow],
    provider: BaseProvider,
    out_dir: Path,
    ver: str,
) -> ViewMergeResult:
    if not rows:
        raise ViewMergeError("无合并视图数据")
    sorted_rows = sorted(
        rows, key=lambda r: (r.project_name, r.union_table_name, r.exploded_table_name)
    )
    groups: dict[tuple[str, str], list[str]] = {}
    for r in sorted_rows:
        groups.setdefault((r.project_name, r.union_table_name), []).append(r.exploded_table_name)

    result_list: list[tuple[str, str, str]] = []
    for (project, union), exploded_tables in groups.items():
        union_columns: list[dict[str, Any]] = []
        union_comment = ""
        for table_name in exploded_tables:
            try:
                meta = provider.get_table(table_name, project)
            except OdpsError as exc:
                raise ViewMergeError(
                    f"读取表元数据失败 {project}.{table_name}: {exc}"
                ) from exc
            comment = str(meta.get("comment") or "")
            if comment not in union_comment:
                if union_comment == "":
                    union_comment = comment
                else:
                    union_comment = union_comment + "+" + comment
            cols = list(meta.get("columns") or [])
            if not union_columns:
                union_columns = cols
            else:
                union_columns = _merge_columns(union_columns, cols)
        if not union_columns:
            raise ViewMergeError(f"{project}.{union} 合并列为空（无交集列）")
        v_nodes = get_nodes(
            union_columns, exploded_tables, union_comment, project, union, provider
        )
        result_list.append((project, v_nodes[0], v_nodes[1]))

    out_root = out_dir / ver
    out_root.mkdir(parents=True, exist_ok=True)
    zips: list[str] = []
    current_project = ""
    virtual_nodes: list[str] = []
    merge_nodes: list[str] = []

    def flush(proj: str) -> None:
        if not proj:
            return
        workflow = build_workflow_xml(
            "\n".join(n for n in virtual_nodes if n),
            "\n".join(n for n in merge_nodes if n),
            f"vm_wf|{proj}|{ver}",
        )
        files = {
            "project.xml": build_project_xml(proj),
            "src/workflows/BUSINESS_View_Merge/workflow.xml": workflow,
        }
        zips.append(str(zip_builder.write_zip(out_root / f"{proj}_{ver}.zip", files)))

    for project, v_node, m_node in result_list:
        if current_project and project != current_project:
            flush(current_project)
            virtual_nodes, merge_nodes = [], []
        current_project = project
        virtual_nodes.append(v_node)
        merge_nodes.append(m_node)
    flush(current_project)
    return ViewMergeResult(zips=zips, warnings=[])
