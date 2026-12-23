"""周重抽节点服务（weekly_reextract）：table_list.txt -> 每项目一个 zip（对齐 demo 周重抽节点生成）。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.builders import zip_builder
from app.metadata.provider import BaseProvider, OdpsError
from app.models import stable_uuid

LINE_RE = re.compile(r"^[^\.]+\.[^\.]+ [^\.]+\.[^\.]+ [^\.]+$")


class WeeklyReextractError(RuntimeError):
    def __init__(self, message: str, items: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.items = items or []


class TableListItem(BaseModel):
    project: str
    lake_table: str
    src_schema: str
    src_table: str
    datasource: str


class WeeklyResult(BaseModel):
    zips: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class _UidGen:
    def __init__(self, seed: str):
        self.seed = seed
        self.counter = 0

    def __call__(self) -> str:
        self.counter += 1
        return stable_uuid(f"{self.seed}#{self.counter}")


def parse_table_list(text: str) -> tuple[list[TableListItem], list[dict[str, Any]]]:
    items: list[TableListItem] = []
    errors: list[dict[str, Any]] = []
    for idx, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip().rstrip("\r")
        if not line or line.startswith("#"):
            continue
        if not LINE_RE.match(line):
            errors.append(
                {
                    "row_key": f"line-{idx}",
                    "line": idx,
                    "text": line,
                    "messages": [
                        "table_list.txt 行格式不匹配：需为 {project}.{lake_table} {src_schema}.{src_table} {datasource}"
                    ],
                }
            )
            continue
        project_table, src, datasource = line.split(" ")
        project, lake_table = project_table.split(".", 1)
        src_schema, src_table = src.split(".", 1)
        items.append(
            TableListItem(
                project=project.strip(),
                lake_table=lake_table.strip(),
                src_schema=src_schema.strip(),
                src_table=src_table.strip(),
                datasource=datasource.strip(),
            )
        )
    items.sort(key=lambda i: (i.project, i.lake_table))
    return items, errors


def step_type_from_datasource(datasource: str) -> str:
    d = datasource or ""
    if d.endswith("_ms"):
        return "mysql"
    if d.startswith("ods_"):
        return "oracle"
    if d.startswith("ob_"):
        return "apsaradb_for_oceanbase"
    if d.startswith("dm_"):
        return "DM"
    if d.startswith("td_"):
        return "postgresql"
    if d.startswith("pg_"):
        return "postgresql"
    if d.startswith("gs_"):
        return "postgresql"
    return ""


def _get_columns(provider: BaseProvider, item: TableListItem) -> str:
    try:
        meta = provider.get_table(item.lake_table, item.project)
    except OdpsError as exc:
        raise WeeklyReextractError(
            f"读取表 schema 失败 {item.project}.{item.lake_table}: {exc}",
            [{"row_key": f"{item.project}.{item.lake_table}", "messages": [str(exc)]}],
        ) from exc
    column_str = ""
    for col in meta.get("columns") or []:
        name = str(col.get("name") or "")
        if not name or name == "ds":
            continue
        escaped = r'\"' + name + r'\"'
        column_str = escaped if column_str == "" else column_str + "," + escaped
    if not column_str:
        raise WeeklyReextractError(
            f"{item.project}.{item.lake_table} 无可用列",
            [{"row_key": f"{item.project}.{item.lake_table}", "messages": ["无可用列"]}],
        )
    return column_str


def get_workflow_content(item: TableListItem, column_str: str) -> str:
    project = item.project
    table = item.lake_table
    step = step_type_from_datasource(item.datasource)
    u = _UidGen(f"week|{project}|{table}|{item.src_schema}|{item.src_table}|{item.datasource}")
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<Workflow dmObjectType="WORKFLOW" dmObjectUuid="{u()}" name="周重抽_{table}" scheduled="true" uniqueKey="{u()}" version="V3">
  <Nodes>
    <Node dmObjectType="NODE" dmObjectUuid="{u()}" name="mc_di_{table}__week" type="DI" cronExpress="00 00 17 ? * 6" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253402185600000" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" diResourceGroup="d5f2fa03a1ba435b9a534ef4c3617868" diResourceGroupName="oneclick_prod_datax_sync" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/周重抽_{table}/folderDi" isRoot="false" taskRerunTime="10" taskRerunInterval="600000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{u()}">
      <root>false</root>
      <Code><![CDATA[{{\&quot;extend\&quot;:{{\&quot;mode\&quot;:\&quot;wizard\&quot;,\&quot;resourceGroup\&quot;:\&quot;d5f2fa03a1ba435b9a534ef4c3617868\&quot;}},\&quot;transform\&quot;:false,\&quot;type\&quot;:\&quot;job\&quot;,\&quot;version\&quot;:\&quot;2.0\&quot;,\&quot;steps\&quot;:[{{\&quot;stepType\&quot;:\&quot;{step}\&quot;,\&quot;copies\&quot;:1,\&quot;parameter\&quot;:{{\&quot;envType\&quot;:0,\&quot;datasource\&quot;:\&quot;{item.datasource}\&quot;,\&quot;column\&quot;:[{column_str.upper()}],\&quot;where\&quot;:\&quot;\&quot;,\&quot;splitPk\&quot;:\&quot;\&quot;,\&quot;table\&quot;:\&quot;{item.src_schema}.{item.src_table}\&quot;}},\&quot;name\&quot;:\&quot;Reader\&quot;,\&quot;gui\&quot;:{{\&quot;x\&quot;:100,\&quot;y\&quot;:100}},\&quot;category\&quot;:\&quot;reader\&quot;}},{{\&quot;stepType\&quot;:\&quot;odps\&quot;,\&quot;copies\&quot;:1,\&quot;parameter\&quot;:{{\&quot;partition\&quot;:\&quot;ds=${{d2}}\&quot;,\&quot;truncate\&quot;:true,\&quot;envType\&quot;:0,\&quot;datasource\&quot;:\&quot;odps_first\&quot;,\&quot;column\&quot;:[{column_str}],\&quot;emptyAsNull\&quot;:false,\&quot;table\&quot;:\&quot;{table}\&quot;}},\&quot;name\&quot;:\&quot;Writer\&quot;,\&quot;gui\&quot;:{{\&quot;x\&quot;:100,\&quot;y\&quot;:200}},\&quot;category\&quot;:\&quot;writer\&quot;}},{{\&quot;copies\&quot;:1,\&quot;parameter\&quot;:{{\&quot;nodes\&quot;:[],\&quot;edges\&quot;:[],\&quot;groups\&quot;:[],\&quot;version\&quot;:\&quot;2.0\&quot;}},\&quot;name\&quot;:\&quot;Processor\&quot;,\&quot;gui\&quot;:{{\&quot;x\&quot;:100,\&quot;y\&quot;:300}},\&quot;category\&quot;:\&quot;processor\&quot;}}],\&quot;order\&quot;:{{\&quot;hops\&quot;:[{{\&quot;from\&quot;:\&quot;Reader\&quot;,\&quot;gui\&quot;:{{\&quot;sourceAnchor\&quot;:1,\&quot;targetAnchor\&quot;:0}},\&quot;to\&quot;:\&quot;Writer\&quot;}}]}},\&quot;setting\&quot;:{{\&quot;errorLimit\&quot;:{{\&quot;record\&quot;:\&quot;\&quot;}},\&quot;locale\&quot;:\&quot;zh_CN\&quot;,\&quot;speed\&quot;:{{\&quot;throttle\&quot;:false,\&quot;concurrent\&quot;:2}}}}}}]]></Code>
      <Parameter><![CDATA[bizdate=$bizdate d2=${{yyyymmdd-1}}]]></Parameter>
      <Inputs>
        <Input dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="{project}_root" parseType="1" uniqueKey="{u()}"/>
      </Inputs>
      <Outputs>
        <Output dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="{project}.mc_di_{table}__week" parseType="1" uniqueKey="{u()}"/>
      </Outputs>
    </Node>
    <Node dmObjectType="NODE" dmObjectUuid="{u()}" name="pymerge_{table}__week" type="PYODPS3" cronExpress="00 00 17 ? * 6" startEffectDate="-28800000" isAutoParse="1" endEffectDate="253402185600000" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/周重抽_{table}/folderMaxCompute" isRoot="false" connection="odps_first" taskRerunTime="10" taskRerunInterval="600000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{u()}">
      <root>false</root>
      <Code><![CDATA[##@resource_reference{{"pymerge_common__week.py"}}
import sys
import os

sys.path.append(os.path.dirname(os.path.abspath('pymerge_common__week.py')))

from pymerge_common__week import pymerge


if __name__ == '__main__':
    pymerge(args['project_name'],args['table_name'])]]></Code>
      <Parameter><![CDATA[project_name={project} table_name={table}]]></Parameter>
      <Inputs>
        <Input dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="{project}.mc_di_{table}__week" parseType="1" uniqueKey="{u()}"/>
      </Inputs>
      <Outputs>
        <Output dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="{project}.pymerge_{table}__week" parseType="1" uniqueKey="{u()}"/>
      </Outputs>
    </Node>
    <Node dmObjectType="NODE" dmObjectUuid="{u()}" name="周重抽ok_{table}" type="VIRTUAL" cronExpress="00 00 17 * * ?" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253402185600000" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/周重抽_{table}/folderGeneral" isRoot="false" taskRerunTime="10" taskRerunInterval="600000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{u()}">
      <root>false</root>
      <Inputs>
        <Input dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="{project}.pymerge_{table}__week" parseType="1" uniqueKey="{u()}"/>
      </Inputs>
      <Outputs>
        <Output dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="{project}.周重抽ok_{table}" parseType="1" uniqueKey="{u()}"/>
      </Outputs>
    </Node>
  </Nodes>
</Workflow>'''


def build_project_xml(project: str) -> str:
    u = _UidGen(f"week_project|{project}")
    return (
        f'<Project dmObjectType="PROJECT" dmObjectUuid="{u()}" name="{project}" '
        f'owner="5254033026945094004" uniqueKey="{u()}"/>'
    )


def run_weekly_reextract(
    items: list[TableListItem],
    provider: BaseProvider,
    out_dir: Path,
    ver: str,
) -> WeeklyResult:
    if not items:
        raise WeeklyReextractError("table_list 无有效行")
    project_files: dict[str, dict[str, str]] = {}
    for item in items:
        column_str = _get_columns(provider, item)
        content = get_workflow_content(item, column_str)
        wf_name = f"周重抽_{item.lake_table}"
        project_files.setdefault(item.project, {})[
            f"src/workflows/BUSINESS_{wf_name}/workflow.xml"
        ] = content

    out_root = out_dir / ver
    out_root.mkdir(parents=True, exist_ok=True)
    zips: list[str] = []
    for project, files in sorted(project_files.items()):
        all_files = {"project.xml": build_project_xml(project)}
        all_files.update(files)
        zp = zip_builder.write_zip(out_root / f"{project}_{ver}.zip", all_files)
        zips.append(str(zp))
    return WeeklyResult(zips=zips, warnings=[])
