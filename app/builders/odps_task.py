"""DataWorks 节点 XML 生成（↔ TaskCreator）：DI / ODPS_SQL / 全量流程 / 报告。

全量流程与报告查询默认关闭（config.ENABLE_FULL_DI / ENABLE_REPORT）。
UUID 使用确定性生成（同日重复运行产物一致），格式同 uuid4。
"""
from __future__ import annotations

import datetime
from datetime import date
from typing import Any

from app import config
from app.builders import table_ddl
from app.models import TableCfgRow, stable_uuid


class _UidGen:
    def __init__(self, seed: str):
        self.seed = seed
        self.counter = 0

    def __call__(self) -> str:
        self.counter += 1
        return stable_uuid(f"{self.seed}#{self.counter}")


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def get_datasource_name(cfg: TableCfgRow) -> str:
    t = table_ddl.db_type(cfg)
    db = (cfg.database_name or "").lower()
    schema = (cfg.schema_name or "").lower()
    mapping = {
        "oracle": f"ods_{db}",
        "mysql": f"{db}_ms",
        "oceanbase": f"ob_{db}",
        "ob_mysql": f"ob_{db}",
        "tdsql": f"td_{db}",
        "td_mysql": f"td_{schema}",
        "dm": f"dm_{db}",
        "db2": f"db2_{db}",
        "clickhouse": f"ch_{db}",
        "pg": f"pg_{db}",
        "postgresql": f"pg_{db}",
        "gaussdb": f"gs_{db}",
    }
    return mapping.get(t, f"_{db}")


def get_flow_name(cfg: TableCfgRow) -> str:
    return "oneclickOdps_" + get_datasource_name(cfg) + "_to_odps_first"


def get_step_type(cfg: TableCfgRow) -> str:
    t = table_ddl.db_type(cfg)
    if t in ("oceanbase", "ob_mysql"):
        return "apsaradb_for_oceanbase"
    if t == "dm":
        return "DM"
    if t in ("td_mysql", "tdsql_ms"):
        return "mysql"
    if t in ("tdsql", "pg", "postgresql", "gaussdb"):
        return "postgresql"
    return t


def crontab_for(cfg: TableCfgRow, run_date: date | None = None) -> str:
    d = run_date or date.today()
    minute = f"{d.day:02d}"
    hour = ("0" + str(cfg.cront or "0"))[-2:]
    day = f"{(d + datetime.timedelta(days=1)).day:02d}"
    plan = cfg.plan or ""
    if any(k in plan for k in ("日DI", "增量DI", "小时DI", "全量DI")):
        return f"00 {minute} {hour} * * ?"
    if "月DI" in plan:
        return f"00 {minute} {hour} {day} * ?"
    return "00 00 00 * * ?"


def get_column_name_str(cfg: TableCfgRow) -> str:
    names = []
    for name in (cfg.column_names or "").split("!"):
        col = name.replace("$", "_")
        if col.lower() != "id":
            col = '"' + col + '"'
        names.append(col)
    return ",".join(names)


def get_source_column_name_str(cfg: TableCfgRow) -> str:
    t = table_ddl.db_type(cfg)
    names = []
    for name in (cfg.column_names or "").split("!"):
        if t in (
            "oracle",
            "oceanbase",
            "pg",
            "postgresql",
            "tdsql",
            "dm",
            "gaussdb",
            "clickhouse",
            "db2",
        ):
            col = r'"\\\"' + name + r'\\\""'
        elif t in ("mysql", "ob_mysql", "tdsql_ms", "td_mysql"):
            col = r'"`' + name + r'`"'
        else:
            col = r'"\"' + name + r'\""'
        names.append(col)
    return ",".join(names)


def build_where(cfg: TableCfgRow) -> str:
    if not (cfg.time_column or ""):
        return ""
    t = table_ddl.db_type(cfg)
    col = cfg.time_column
    fmt = cfg.time_format or ""
    if t in ("oracle", "oceanbase"):
        if fmt == "":
            return col + " >= trunc(to_date('${bizdate}','yyyyMMdd'))-1"
        if "'" in fmt:
            return col + " >= to_char(trunc(to_date('${bizdate}','yyyyMMdd'))-1," + fmt + ")"
        return col + " >= to_number(to_char(trunc(to_date('${bizdate}','yyyyMMdd'))-1,'" + fmt + "'))"
    if t in ("mysql", "ob_mysql", "tdsql_ms", "td_mysql"):
        if fmt == "":
            return col + " >= date_add(str_to_date('${bizdate}','%Y%m%d'),interval -1 day)"
        if "'" in fmt:
            return col + " >= date_format(date_add(str_to_date('${bizdate}','%Y%m%d'),interval -1 day)," + fmt + ")"
        return col + " >= date_format(date_add(str_to_date('${bizdate}','%Y%m%d'),interval -1 day),'%Y%m%d')+0"
    if t in ("tdsql", "postgresql", "pg", "gaussdb"):
        if fmt == "":
            return col + " >= to_date('${bizdate}','yyyymmdd')-1"
        if "'" in fmt:
            return col + " >= to_char(to_date('${bizdate}','yyyymmdd')-1," + fmt + ")"
        return col + " >= to_char(to_date('${bizdate}','yyyymmdd')-1,'yyyyMMdd')::integer"
    if t == "clickhouse":
        if fmt == "":
            return col + " >= subtractDays(toDate('${bizdate}'),1)"
        if "'" in fmt:
            return col + " >= formatDateTime(subtractDays(toDate('${bizdate}'),1)," + fmt + ")"
        return col + " >= toYYYYMMDD(subtractDays(toDate('${bizdate}'),1))"
    if t == "db2":
        if fmt == "":
            return col + " >= TO_DATE('${bizdate}','YYYYMMDD') - 1 DAY"
        if "'" in fmt:
            return col + " >= TO_CHAR(TO_DATE('${bizdate}','YYYYMMDD') - 1 DAY," + fmt + ")"
        return col + " >= CAST(TO_CHAR(TO_DATE('${bizdate}','YYYYMMDD') - 1 DAY,'YYYYMMDD') AS INTEGER"
    if t == "dm":
        if fmt == "":
            return col + " >= ADD_DAYS(date'${bizdate}',-1)"
        if "'" in fmt:
            return col + " >= TO_CHAR(ADD_DAYS(date'${bizdate}',-1)," + fmt + ")"
        return col + " >= TO_NUMBER(TO_CHAR(ADD_DAYS(date'${bizdate}',-1),'YYYYMMDD'))"
    return ""


def get_di_str(cfg: TableCfgRow, run_date: date | None = None) -> str:
    plan = cfg.plan or ""
    if "全量DI" in plan:
        return ""
    if not any(k in plan for k in ("日DI", "月DI", "增量DI", "小时DI")):
        return ""
    crontab = crontab_for(cfg, run_date)
    lake = table_ddl.lake_table_name(cfg)
    if "小时DI" in plan:
        lake = lake + "__hf_increment"
        crontab = "00 00 00-22/1 * * ?"
    elif "增量DI" in plan:
        lake = lake + "_increment"
    where = ""
    if ("小时DI" in plan or "增量DI" in plan) and (cfg.time_column or "") != "":
        where = build_where(cfg)
    step_type = get_step_type(cfg)
    datasource = get_datasource_name(cfg)
    column_name_str = get_column_name_str(cfg)
    partition_column_name = "ds"
    if '"ds"' in column_name_str:
        partition_column_name = "ods_ds_"
    column_name_str = column_name_str.replace("(", "（").replace(")", "）")
    source_column_name_str = get_source_column_name_str(cfg)
    table_comment = cfg.table_comment
    if step_type == "mysql":
        schema_name = ""
    else:
        schema_name = cfg.schema_name + "."
    table_name = cfg.table_name
    fixed = table_ddl.system_names(cfg)[1]
    flow_name = get_flow_name(cfg)
    u = _UidGen(f"di|{fixed}|{flow_name}|{lake}|{cfg.table_name}|{cfg.plan}")
    return f"""<Node cronExpress="{crontab}" cycleType="0" dependentType="0" diResourceGroup="d5f2fa03a1ba435b9a534ef4c3617868" diResourceGroupName="oneclick_prod_datax_sync" dmObjectType="NODE" dmObjectUuid="{u()}" endEffectDate="253402185600000" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" folder="业务流程/{flow_name}/数据集成" isAutoParse="0" isRoot="false" name="maxcompute_di_{lake}" pauseSchedule="false" rerunMode="ALL_ALLOWED" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" startEffectDate="-28800000" startRightNow="false" taskRerunInterval="600000" taskRerunTime="10" type="DI" uniqueKey="{u()}" useType="SCHEDULED">
<root>false</root>
<Code><![CDATA[{{"extend":{{"mode":"wizard","resourceGroup":"d5f2fa03a1ba435b9a534ef4c3617868"}},"type": "job","transform":false,"steps": [{{"stepType": "{step_type}","parameter": {{"envType": 1,"datasource": "{datasource}","column": [{source_column_name_str}],"tableComment": "{table_comment}","table": "{schema_name}{table_name}","where": "{where}","splitPk": "","encoding": "UTF-8"}},"name": "Reader","category": "reader"}},{{"stepType": "odps","parameter": {{"partition": "{partition_column_name}=${{bizdate}}","truncate": true,"datasource": "odps_first","envType": 1,"column": [{column_name_str}],"emptyAsNull": false,"tableComment": "{table_comment}","table": "{lake}"}},"name": "Writer","category": "writer"}}],"version": "2.0","order": {{"hops": [{{"from": "Reader","to": "Writer"}}]}},"setting": {{"executeMode": null,"errorLimit": {{"record": ""}},"locale":"zh_CN","speed": {{"concurrent": 2,"throttle": false}}}}}}]]></Code>
<Parameter><![CDATA[d_2=$[yyyymmdd-2] bizdate=$bizdate]]></Parameter>
<Inputs>
<Input data="ods_{fixed}_root" dmObjectType="NODE_IO" dmObjectUuid="{u()}" parseType="1" uniqueKey="{u()}"/>
</Inputs>
<Outputs>
<Output data="ods_{fixed}.maxcompute_di_{lake}" dmObjectType="NODE_IO" dmObjectUuid="{u()}" parseType="1" uniqueKey="{u()}"/>
</Outputs>
</Node>"""


def get_odpssql_str(cfg: TableCfgRow, run_date: date | None = None) -> str:
    plan = cfg.plan or ""
    if "小时DI" not in plan and "增量DI" not in plan:
        return ""
    lake = table_ddl.lake_table_name(cfg)
    crontab = crontab_for(cfg, run_date)
    if "小时DI" in plan:
        lake = lake + "__hf"
        crontab = "00 00 00-22/1 * * ?"
    flow_name = get_flow_name(cfg)
    fixed = table_ddl.system_names(cfg)[1]
    column_name_str = get_column_name_str(cfg).replace('"', "`")
    column_name_str = column_name_str.replace("(", "（").replace(")", "）")
    partition_column_name = "ds"
    if "`ds`" in column_name_str:
        partition_column_name = "ods_ds_"
    primary_key_column_name = cfg.logical_pk
    if primary_key_column_name == "" or primary_key_column_name == "0":
        primary_key_column_name = column_name_str
    time_column_name = (
        (cfg.time_column or "")
        .replace("nvl(", "coalesce(")
        .replace("isnull(", "coalesce(")
        .replace("ifnull(", "coalesce(")
    )
    if time_column_name != "":
        merge_sql = f"""alter table ods_{fixed}.{lake} drop if exists partition({partition_column_name}='${{bizdate}}');
insert into ods_{fixed}.{lake} partition({partition_column_name}='${{bizdate}}')(
        {column_name_str})
select  {column_name_str}
from    (
        select  row_number() over(partition by {primary_key_column_name} order by {time_column_name} desc) as row_number,{column_name_str}
        from    (
                select  {column_name_str}
                from    ods_{fixed}.{lake}
                where   {partition_column_name} = '${{d_2}}'
                union all
                select  {column_name_str}
                from    ods_{fixed}.{lake}_increment
                where   {partition_column_name} = '${{bizdate}}'
        )
)
where row_number = 1
;"""
    else:
        merge_sql = f"""alter table ods_{fixed}.{lake} drop if exists partition({partition_column_name}='${{bizdate}}');
insert into ods_{fixed}.{lake} partition({partition_column_name}='${{bizdate}}')(
        {column_name_str})
select  {column_name_str}
from    ods_{fixed}.{lake}_increment
where   {partition_column_name} = '${{bizdate}}'
;"""
    u = _UidGen(f"merge|{fixed}|{flow_name}|{lake}|{cfg.table_name}")
    return f"""<Node dmObjectType="NODE" dmObjectUuid="{u()}" name="odpssql_merge_{lake}" type="ODPS_SQL" cronExpress="{crontab}" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253402185600000" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/{flow_name}_merge/MaxCompute" isRoot="false" connection="odps_first" taskRerunTime="10" taskRerunInterval="600000" dependentType="3" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{u()}">
<root>false</root>
<Code><![CDATA[{merge_sql}]]></Code>
<Parameter><![CDATA[d_2=$[yyyymmdd-2] bizdate=$bizdate]]></Parameter>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="ods_{fixed}.maxcompute_di_{lake}_increment" parseType="1" uniqueKey="{u()}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{u()}" data="ods_{fixed}.odpssql_merge_{lake}" parseType="1" uniqueKey="{u()}"/>
</Outputs>
</Node>"""


def get_xml_str(node_str: str, flow_name: str, seed: str = "") -> str:
    u = _UidGen(f"wf|{flow_name}|{seed}")
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<Workflow dmObjectType="WORKFLOW" dmObjectUuid="{u()}" name="{flow_name}" scheduled="true" uniqueKey="{u()}" version="V3">
<Nodes>
{node_str}
</Nodes>
</Workflow>"""


def get_notice_str(cfg: TableCfgRow) -> str:
    fixed = table_ddl.system_names(cfg)[1]
    lake = table_ddl.lake_table_name(cfg)
    return f"ods_{fixed}.{lake}\t{cfg.notice}"


def get_supply_data_task_name(cfg: TableCfgRow) -> list[str]:
    fixed = table_ddl.system_names(cfg)[1]
    project = "ods_" + fixed
    lake = table_ddl.lake_table_name(cfg)
    if "小时DI" in (cfg.plan or ""):
        lake = lake + "__hf"
    return [project, "drop__" + lake]


def get_all_flow_str(cfg: TableCfgRow, run_date: date | None = None) -> str:
    _ = run_date
    uid = _UidGen(f"full|{cfg.system_info}|{cfg.database_type}|{cfg.database_name}|{cfg.schema_name}|{cfg.table_name}")( )
    loopNodeNameFlag = "l"
    tableNameInLake = table_ddl.lake_table_name(cfg)
    if "小时DI" in (cfg.plan or ""):
        tableNameInLake = tableNameInLake+"__hf"
    loopTaskName = tableNameInLake
    if len(loopTaskName) >= 28: 
        databaseName = cfg.database_name or ""
        databaseNewName = (databaseName[0]+str(len(databaseName)-2)+databaseName[-1]).lower() if len(databaseName) > 1 else databaseName
        loopTaskName = loopTaskName.replace(databaseName,databaseNewName)
    endEffectDate = "-28800000"
    crontExpress = "00 00 00 * * ?"
    if "全量DI" in (cfg.plan or ""):
        endEffectDate = "253402185600000"
        loopNodeNameFlag = "a"
        crontExpress = "00 00 00 ? * 6"
    fixedSystemName = table_ddl.system_names(cfg)[1]
    projectName = "ods_"+fixedSystemName
    stepType = get_step_type(cfg)
    datasourceName = get_datasource_name(cfg)
    columnNameStr = get_column_name_str(cfg)
    columnNameStr = columnNameStr.replace("(","（").replace(")","）")
    sourceColumnNameStr = get_source_column_name_str(cfg)
    columnNameStrInSelect = columnNameStr.replace("\"","`")
    if stepType == "mysql":
        schemaName = ""
    else:
        schemaName = cfg.schema_name + "."
    tableName = cfg.table_name
    randomList = ["1767196800", "1767196801", "1767196802"]
    primaryKeyColumnName = cfg.logical_pk
    if (primaryKeyColumnName == "" or primaryKeyColumnName == "0"):
        primaryKeyColumnName = columnNameStr.replace("\"","")
    databaseType = table_ddl.db_type(cfg)
    if (databaseType == "oracle" or databaseType == "oceanbase"
        or databaseType == "tdsql" or databaseType == "clickhouse"
        or databaseType == "pg" or databaseType == "postgresql"
        or databaseType == "gaussdb" or databaseType == "dm"):
        primaryKeyColumnName = primaryKeyColumnName.replace(",","||")
    deltaDataRows = 5000000
    if databaseType == "oracle":
        deltaDataRows = 10000000
        primaryKeyColumnName = primaryKeyColumnName.upper()
    source_rows = _to_int(cfg.source_table_num_rows, 0)
    loopTimes = source_rows // deltaDataRows
    if source_rows == 0:
        loopTimes = 63
    if loopTimes == 0:
        loopTimes = 1
    if loopTimes > 126:
        loopTimes = 126
    conditionList = []
    i = 0
    while i <= loopTimes:
        if (databaseType == "oracle" or databaseType == "oceanbase"):
            conditionList.append(r'''select 'ora_hash(\\\\\\\\\\\\\\\"'''+primaryKeyColumnName.replace(r'||',r'\\\\\\\\\\\\\\\"||\\\\\\\\\\\\\\\"')+r'\\\\\\\\\\\\\\\",'+str(loopTimes)+r') = '+str(i)+r"' as a")
        elif databaseType == "mysql" or databaseType == "ob_mysql" or databaseType == "tdsql_ms":
            conditionList.append(r"select 'crc32(concat(`"+primaryKeyColumnName.replace(r",",r"`,`")+r"`))%"+str(loopTimes)+r" = "+str(i)+r"' as a")
        elif databaseType == "tdsql" or databaseType == "pg" or databaseType == "postgresql" or databaseType == "gaussdb":
            conditionList.append(r'''select \\\"mod((&apos;x&apos;||md5(\\\\\\\\\\\\\\\"'''+primaryKeyColumnName.replace(r"||",r'\\\\\\\\\\\\\\\"||\\\\\\\\\\\\\\\"')+r"\\\\\\\\\\\\\\\"))::bit(32)::bigint,"+str(loopTimes)+r") = "+str(i)+r"\\\" as a")
        elif databaseType == "clickhouse":
            conditionList.append(r'''select 'crc32(\\\\\\\\\\\\\\\"'''+primaryKeyColumnName.replace(r"||",r'\\\\\\\\\\\\\\\"||\\\\\\\\\\\\\\\"')+r'\\\\\\\\\\\\\\\")%'+str(loopTimes)+r" = "+str(i)+r"' as a")
        elif databaseType == "db2":
            conditionList.append(r'''select 'DBMS_UTILITY.GET_HASH_VALUE(concat(\\\\\\\\\\\\\\\"'''+primaryKeyColumnName.replace(r",",r'\\\\\\\\\\\\\\\",\\\\\\\\\\\\\\\"')+r'\\\\\\\\\\\\\\\"),0,'+str(loopTimes)+r") = "+str(i)+r"' as a")
        elif databaseType == "dm":
            conditionList.append(r'''select 'mod(dm_hash(\\\\\\\\\\\\\\\"'''+primaryKeyColumnName.replace(r'||',r'\\\\\\\\\\\\\\\"||\\\\\\\\\\\\\\\"')+r'\\\\\\\\\\\\\\\"),'+str(loopTimes)+r') = '+str(i)+r"' as a")
        i = i+1
    conditions = r'\\nunion all\\n'.join(conditionList)+";"
    allFlowStr = f"""<Workflow dmObjectType="WORKFLOW" dmObjectUuid="{uid}" name="全量_{tableNameInLake}" version="V3" scheduled="true" uniqueKey="{uid}">
<Nodes>
<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="{loopNodeNameFlag}__{loopTaskName}" type="CONTROLLER_TRAVERSE" cronExpress="{crontExpress}" startEffectDate="-28800000" isAutoParse="0" endEffectDate="{endEffectDate}" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/全量_{tableNameInLake}/folderGeneral" isRoot="false" taskRerunTime="0" taskRerunInterval="0" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uid}">
<root>false</root>
<Parameter><![CDATA[bizdate=${{yyyymmdd}} biz_yesterday=${{yyyymmdd-1}} biz_2yesterday=${{yyyymmdd-2}}]]></Parameter>
<InputContexts>
<InputContext type="0" paramName="loopDataArray" paramValue="{projectName}.i__{tableNameInLake}:outputs" paramType="0" parseType="3" editable="true"/>
</InputContexts>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.i__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.run__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Outputs>
<InnerNodes>
<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="start" type="CONTROLLER_TRAVERSE_START" startEffectDate="-28800000" isAutoParse="1" endEffectDate="{endEffectDate}" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" isRoot="false" taskRerunTime="0" taskRerunInterval="120000" dependentType="0" uniqueKey="{uid}">
<root>false</root>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.{tableNameInLake}{randomList[0]}_out" parseType="2" uniqueKey="{uid}"/>
</Outputs>
</Node>
<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="run__{tableNameInLake}" type="DI" cronExpress="{crontExpress}" startEffectDate="-28800000" isAutoParse="0" endEffectDate="{endEffectDate}" resourceGroup="sys_default" resourceGroupName="Default Group" diResourceGroup="group_433338117351681" diResourceGroupName="公共数据集成资源组" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" isRoot="false" taskRerunTime="10" taskRerunInterval="600000" dependentType="0" uniqueKey="{uid}">
<root>false</root>
<Code><![CDATA[{{"extend":{{"mode":"wizard","resourceGroup":"group_433338117351681"}},"transform":false,"type":"job","version":"2.0","steps":[{{"stepType":"{stepType}","copies":1,"parameter":{{"envType":1,"datasource":"{datasourceName}","column":[{sourceColumnNameStr}],"where":"${{dag.foreach.current}}","splitPk":"","table":"{schemaName}{tableName}"}},"name":"Reader","gui":{{"x":100,"y":100}},"category":"reader"}},{{"stepType":"odps","copies":1,"parameter":{{"partition":"ds=${{bizdate}}","truncate":false,"envType":1,"datasource":"odps_first","column":[{columnNameStr}],"emptyAsNull":true,"tableComment":"NULL","table":"{tableNameInLake}"}},"name":"Writer","gui":{{"x":100,"y":200}},"category":"writer"}},{{"copies":1,"parameter":{{"nodes":[],"edges":[],"groups":[],"version":"2.0"}},"name":"Processor","gui":{{"x":100,"y":300}},"category":"processor"}}],"order":{{"hops":[{{"from":"Reader","gui":{{"sourceAnchor":1,"targetAnchor":0}},"to":"Writer"}}]}},"setting":{{"errorLimit":{{"record":""}},"locale":"zh_CN","speed":{{"throttle":false,"concurrent":2}}}}}}]]></Code>
<Parameter><![CDATA[bizdate=${{yyyymmdd}} biz_yesterday=${{yyyymmdd-1}} biz_2yesterday=${{yyyymmdd-2}}]]></Parameter>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.{tableNameInLake}{randomList[0]}_out" refTableName="{projectName}.{tableNameInLake}{randomList[0]}_out" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.{tableNameInLake}{randomList[1]}_out" parseType="2" uniqueKey="{uid}"/>
</Outputs>
</Node>
<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="end" type="CONTROLLER_TRAVERSE_END" startEffectDate="-28800000" isAutoParse="1" endEffectDate="{endEffectDate}" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" isRoot="false" taskRerunTime="0" taskRerunInterval="120000" dependentType="0" uniqueKey="{uid}">
<root>false</root>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.{tableNameInLake}{randomList[1]}_out" refTableName="{projectName}.{tableNameInLake}{randomList[1]}_out" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.{tableNameInLake}{randomList[2]}_out" parseType="2" uniqueKey="{uid}"/>
</Outputs>
</Node>
</InnerNodes>
</Node>
<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="i__{tableNameInLake}" type="CONTROLLER_ASSIGNMENT" cronExpress="{crontExpress}" startEffectDate="-28800000" isAutoParse="1" endEffectDate="{endEffectDate}" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/全量_{tableNameInLake}/folderGeneral" isRoot="false" taskRerunTime="0" taskRerunInterval="0" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uid}">
<root>false</root>
<Code><![CDATA[{{\&quot;language\&quot;:\&quot;odps\&quot;,\&quot;content\&quot;:\&quot;{conditions}\&quot;}}]]></Code>
<OutputContexts>
<OutputContext type="1" paramName="outputs" paramValue="${{outputs}}" paramType="2" parseType="2" description="" editable="false"/>
</OutputContexts>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.drop__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.i__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Outputs>
<Description></Description>
</Node>
<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="merge__{tableNameInLake}" type="ODPS_SQL" cronExpress="{crontExpress}" startEffectDate="-28800000" isAutoParse="0" endEffectDate="{endEffectDate}" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/全量_{tableNameInLake}/MaxCompute" isRoot="false" connection="odps_first" taskRerunTime="3" taskRerunInterval="120000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uid}">
<root>false</root>
<Code><![CDATA[INSERT OVERWRITE table {projectName}.{tableNameInLake} PARTITION(ds='${{bizdate}}') SELECT distinct {columnNameStrInSelect} FROM {projectName}.{tableNameInLake} WHERE ds = '${{bizdate}}';]]></Code>
<Parameter><![CDATA[bizdate=${{yyyymmdd}} biz_yesterday=${{yyyymmdd-1}} biz_2yesterday=${{yyyymmdd-2}}]]></Parameter>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.run__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.merge__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Outputs>
</Node>
<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="drop__{tableNameInLake}" type="ODPS_SQL" cronExpress="{crontExpress}" startEffectDate="-28800000" isAutoParse="1" endEffectDate="{endEffectDate}" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/全量_{tableNameInLake}/MaxCompute" isRoot="false" connection="odps_first" taskRerunTime="0" taskRerunInterval="0" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uid}">
<root>false</root>
<Code><![CDATA[alter table {projectName}.{tableNameInLake} drop if exists partition(ds='${{bizdate}}');]]></Code>
<Parameter><![CDATA[bizdate=${{yyyymmdd}} biz_yesterday=${{yyyymmdd-1}} biz_2yesterday=${{yyyymmdd-2}}]]></Parameter>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}_root" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.drop__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Outputs>
<Description></Description>
</Node>
"""
    if "全量DI" in (cfg.plan or ""):
        allFlowStr = allFlowStr + f"""<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="odpssql_merge_{tableNameInLake}" type="VIRTUAL" cronExpress="{crontExpress}" startEffectDate="-28800000" isAutoParse="1" endEffectDate="{endEffectDate}" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/全量_{tableNameInLake}/folderGeneral" isRoot="false" taskRerunTime="0" taskRerunInterval="0" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uid}">
<root>false</root>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.merge__{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="{projectName}.odpssql_merge_{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Outputs>
</Node>"""
    allFlowStr = allFlowStr + """</Nodes>
</Workflow>"""
    return allFlowStr


def get_report_query_str(cfg: TableCfgRow) -> str:
    """报告查询（getReportQueryStr），默认关闭。"""
    fixed = table_ddl.system_names(cfg)[1]
    db_name = (cfg.database_name or "").lower()
    table_name = cfg.table_name
    lake = table_ddl.lake_table_name(cfg)
    if "小时DI" in (cfg.plan or ""):
        lake = lake + "__hf"
    rows = _to_int(cfg.source_table_num_rows, 0)
    return (
        "select a.project_name,a.source_database_name,a.source_table_name,a.view_name,"
        "'ds='||a.partition_spec as partition_spec,a.source_row_num,coalesce(b.data_rows,0) as lake_row_num "
        "from (select project_name,source_database_name,source_table_name,view_name,source_row_num,partition_spec "
        f"from values('ods_{fixed}','{db_name}','{table_name}','ods_{fixed}.v_{lake}',{rows},"
        "to_char(date_sub(now(),1),'yyyyMMdd')) as tmp_"
        f"v_{lake}(project_name,source_database_name,source_table_name,view_name,source_row_num,partition_spec)) a "
        "left join (select ds,count(1) as data_rows,row_number() over(order by ds desc) as rn "
        f"from ods_{fixed}.v_{lake} group by ds) b on a.partition_spec = b.ds and b.rn = 1${{eof}}"
    )
