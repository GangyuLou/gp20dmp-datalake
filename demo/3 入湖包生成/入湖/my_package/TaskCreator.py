import uuid
import time

def getDiStr(tableInfo):
    if "全量DI" in tableInfo.plan:
        return ""
    crontabExpress = tableInfo.getCrontabExpress()
    uid = str(uuid.uuid4())
    flowName = tableInfo.getFlowName()
    tableNameInLake = tableInfo.getTableNameInLake()
    whereClause = ""
    if "小时DI" in tableInfo.plan:
        tableNameInLake = tableNameInLake+"__hf_increment"
        crontabExpress = "00 00 00-22/1 * * ?"
    elif "增量DI" in tableInfo.plan:
        tableNameInLake = tableNameInLake+"_increment"
    if (("小时DI" in tableInfo.plan or "增量DI" in tableInfo.plan) and tableInfo.timeColumnName != ""):
        databaseType = tableInfo.databaseType.lower()
        if databaseType == "oracle" or databaseType == "oceanbase":
            if tableInfo.timeColumnFormat == "":
                whereClause = tableInfo.timeColumnName + " >= trunc(to_date('${bizdate}','yyyyMMdd'))-1"
            elif tableInfo.timeColumnFormat.find("'") != -1:
                whereClause = tableInfo.timeColumnName + " >= to_char(trunc(to_date('${bizdate}','yyyyMMdd'))-1,"+tableInfo.timeColumnFormat+")"
            else:
                whereClause = tableInfo.timeColumnName + " >= to_number(to_char(trunc(to_date('${bizdate}','yyyyMMdd'))-1,'"+tableInfo.timeColumnFormat+"'))"
        elif databaseType == "mysql" or databaseType == "ob_mysql" or databaseType == "tdsql_ms":
            if tableInfo.timeColumnFormat == "":
                whereClause = tableInfo.timeColumnName + " >= date_add(str_to_date('${bizdate}','%Y%m%d'),interval -1 day)"
            elif tableInfo.timeColumnFormat.find("'") != -1:
                whereClause = tableInfo.timeColumnName + " >= date_format(date_add(str_to_date('${bizdate}','%Y%m%d'),interval -1 day),"+tableInfo.timeColumnFormat+")"
            else:
                whereClause = tableInfo.timeColumnName + " >= date_format(date_add(str_to_date('${bizdate}','%Y%m%d'),interval -1 day),'%Y%m%d')+0"
        elif databaseType == "tdsql" or databaseType == "postgresql" or databaseType == "pg" or databaseType == "gaussdb":
            if tableInfo.timeColumnFormat == "":
                whereClause = tableInfo.timeColumnName + " >= to_date('${bizdate}','yyyymmdd')-1"
            elif tableInfo.timeColumnFormat.find("'") != -1:
                whereClause = tableInfo.timeColumnName + " >= to_char(to_date('${bizdate}','yyyymmdd')-1,"+tableInfo.timeColumnFormat+")"
            else:
                whereClause = tableInfo.timeColumnName + " >= to_char(to_date('${bizdate}','yyyymmdd')-1,'yyyyMMdd')::integer"
        elif databaseType == "clickhouse":
            if tableInfo.timeColumnFormat == "":
                whereClause = tableInfo.timeColumnName + " >= subtractDays(toDate('${bizdate}'),1)"
            elif tableInfo.timeColumnFormat.find("'") != -1:
                whereClause = tableInfo.timeColumnName + " >= formatDateTime(subtractDays(toDate('${bizdate}'),1),"+tableInfo.timeColumnFormat+")"
            else:
                whereClause = tableInfo.timeColumnName + " >= toYYYYMMDD(subtractDays(toDate('${bizdate}'),1))"
        elif databaseType == "db2":
            if tableInfo.timeColumnFormat == "":
                whereClause = tableInfo.timeColumnName + " >= TO_DATE('${bizdate}','YYYYMMDD') - 1 DAY"
            elif tableInfo.timeColumnFormat.find("'") != -1:
                whereClause = tableInfo.timeColumnName + " >= TO_CHAR(TO_DATE('${bizdate}','YYYYMMDD') - 1 DAY,"+tableInfo.timeColumnFormat+")"
            else:
                whereClause = tableInfo.timeColumnName + " >= CAST(TO_CHAR(TO_DATE('${bizdate}','YYYYMMDD') - 1 DAY,'YYYYMMDD') AS INTEGER"
        elif databaseType == "dm":
            if tableInfo.timeColumnFormat == "":
                whereClause = tableInfo.timeColumnName + " >= ADD_DAYS(date'${bizdate}',-1)"
            elif tableInfo.timeColumnFormat.find("'") != -1:
                whereClause = tableInfo.timeColumnName + " >= TO_CHAR(ADD_DAYS(date'${bizdate}',-1),"+tableInfo.timeColumnFormat+")"
            else:
                whereClause = tableInfo.timeColumnName + " >= TO_NUMBER(TO_CHAR(ADD_DAYS(date'${bizdate}',-1),'YYYYMMDD'))"
    stepType = tableInfo.getStepType()
    datasourceName = tableInfo.getDatasourceName()
    columnNameStr = tableInfo.getColumnNameStr()
    partition_column_name = "ds"
    if '"ds"' in columnNameStr:
        partition_column_name = "ods_ds_"
    columnNameStr = columnNameStr.replace("(","（").replace(")","）")
    sourceColumnNameStr = tableInfo.getSourceColumnNameStr()
    tableComment = tableInfo.tableComment
    if stepType == "mysql":
        schemaName = ""
    else:
        schemaName = tableInfo.schemaName + "."
    tableName = tableInfo.tableName
    fixedSystemName = tableInfo.getFixedSystemName()
    diStr = f"""<Node cronExpress="{crontabExpress}" cycleType="0" dependentType="0" diResourceGroup="d5f2fa03a1ba435b9a534ef4c3617868" diResourceGroupName="oneclick_prod_datax_sync" dmObjectType="NODE" dmObjectUuid="{uid}" endEffectDate="253402185600000" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" folder="业务流程/{flowName}/数据集成" isAutoParse="0" isRoot="false" name="maxcompute_di_{tableNameInLake}" pauseSchedule="false" rerunMode="ALL_ALLOWED" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" startEffectDate="-28800000" startRightNow="false" taskRerunInterval="600000" taskRerunTime="10" type="DI" uniqueKey="{uid}" useType="SCHEDULED">
<root>false</root>
<Code><![CDATA[{{"extend":{{"mode":"wizard","resourceGroup":"d5f2fa03a1ba435b9a534ef4c3617868"}},"type": "job","transform":false,"steps": [{{"stepType": "{stepType}","parameter": {{"envType": 1,"datasource": "{datasourceName}","column": [{sourceColumnNameStr}],"tableComment": "{tableComment}","table": "{schemaName}{tableName}","where": "{whereClause}","splitPk": "","encoding": "UTF-8"}},"name": "Reader","category": "reader"}},{{"stepType": "odps","parameter": {{"partition": "{partition_column_name}=${{bizdate}}","truncate": true,"datasource": "odps_first","envType": 1,"column": [{columnNameStr}],"emptyAsNull": false,"tableComment": "{tableComment}","table": "{tableNameInLake}"}},"name": "Writer","category": "writer"}}],"version": "2.0","order": {{"hops": [{{"from": "Reader","to": "Writer"}}]}},"setting": {{"executeMode": null,"errorLimit": {{"record": ""}},"locale":"zh_CN","speed": {{"concurrent": 2,"throttle": false}}}}}}]]></Code>
<Parameter><![CDATA[d_2=$[yyyymmdd-2] bizdate=$bizdate]]></Parameter>
<Inputs>
<Input data="ods_{fixedSystemName}_root" dmObjectType="NODE_IO" dmObjectUuid="{uid}" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output data="ods_{fixedSystemName}.maxcompute_di_{tableNameInLake}" dmObjectType="NODE_IO" dmObjectUuid="{uid}" parseType="1" uniqueKey="{uid}"/>
</Outputs>
</Node>"""
    return diStr

def getOdpssqlStr(tableInfo):
    if ("小时DI" not in tableInfo.plan
        and "增量DI" not in tableInfo.plan):
        return ""
    uid = str(uuid.uuid4())
    tableNameInLake = tableInfo.getTableNameInLake()
    crontabExpress = tableInfo.getCrontabExpress()
    if "小时DI" in tableInfo.plan:
        tableNameInLake = tableNameInLake+"__hf"
        crontabExpress = "00 00 00-22/1 * * ?"
    flowName = tableInfo.getFlowName()
    fixedSystemName = tableInfo.getFixedSystemName()
    columnNameStr = tableInfo.getColumnNameStr().replace("\"","`")
    columnNameStr = columnNameStr.replace("(","（").replace(")","）")
    partition_column_name = "ds"
    if '`ds`' in columnNameStr:
        partition_column_name = "ods_ds_"
    primaryKeyColumnName = tableInfo.primaryKeyColumnName
    if (primaryKeyColumnName == "" or primaryKeyColumnName == "0"):
        primaryKeyColumnName = columnNameStr
    timeColumnName = tableInfo.timeColumnName.replace('nvl(','coalesce(').replace('isnull(','coalesce(').replace('ifnull(','coalesce(')
    if timeColumnName != "":
        mergeSql = f"""alter table ods_{fixedSystemName}.{tableNameInLake} drop if exists partition({partition_column_name}='${{bizdate}}');
insert into ods_{fixedSystemName}.{tableNameInLake} partition({partition_column_name}='${{bizdate}}')(
        {columnNameStr})
select  {columnNameStr}
from    (
        select  row_number() over(partition by {primaryKeyColumnName} order by {timeColumnName} desc) as row_number,{columnNameStr}
        from    (
                select  {columnNameStr}
                from    ods_{fixedSystemName}.{tableNameInLake}
                where   {partition_column_name} = '${{d_2}}'
                union all
                select  {columnNameStr}
                from    ods_{fixedSystemName}.{tableNameInLake}_increment
                where   {partition_column_name} = '${{bizdate}}'
        )
)
where row_number = 1
;"""
    else:
        mergeSql = f"""alter table ods_{fixedSystemName}.{tableNameInLake} drop if exists partition({partition_column_name}='${{bizdate}}');
insert into ods_{fixedSystemName}.{tableNameInLake} partition({partition_column_name}='${{bizdate}}')(
        {columnNameStr})
select  {columnNameStr}
from    ods_{fixedSystemName}.{tableNameInLake}_increment
where   {partition_column_name} = '${{bizdate}}'
;"""
    odpssqlStr = f"""<Node dmObjectType="NODE" dmObjectUuid="{uid}" name="odpssql_merge_{tableNameInLake}" type="ODPS_SQL" cronExpress="{crontabExpress}" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253402185600000" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/{flowName}_merge/MaxCompute" isRoot="false" connection="odps_first" taskRerunTime="10" taskRerunInterval="600000" dependentType="3" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uid}">
<root>false</root>
<Code><![CDATA[{mergeSql}]]></Code>
<Parameter><![CDATA[d_2=$[yyyymmdd-2] bizdate=$bizdate]]></Parameter>
<Inputs>
<Input dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="ods_{fixedSystemName}.maxcompute_di_{tableNameInLake}_increment" parseType="1" uniqueKey="{uid}"/>
</Inputs>
<Outputs>
<Output dmObjectType="NODE_IO" dmObjectUuid="{uid}" data="ods_{fixedSystemName}.odpssql_merge_{tableNameInLake}" parseType="1" uniqueKey="{uid}"/>
</Outputs>
</Node>"""
    return odpssqlStr

def getAllFlowStr(tableInfo):
    uid = str(uuid.uuid4())
    loopNodeNameFlag = "l"
    tableNameInLake = tableInfo.getTableNameInLake()
    if "小时DI" in tableInfo.plan:
        tableNameInLake = tableNameInLake+"__hf"
    loopTaskName = tableNameInLake
    if len(loopTaskName) >= 28: 
        databaseName = tableInfo.databaseName
        databaseNewName = (databaseName[0]+str(len(databaseName)-2)+databaseName[-1]).lower()
        loopTaskName = loopTaskName.replace(databaseName,databaseNewName)
    endEffectDate = "-28800000"
    crontExpress = "00 00 00 * * ?"
    if "全量DI" in tableInfo.plan:
        endEffectDate = "253402185600000"
        loopNodeNameFlag = "a"
        crontExpress = "00 00 00 ? * 6"
    fixedSystemName = tableInfo.getFixedSystemName()
    projectName = "ods_"+fixedSystemName
    stepType = tableInfo.getStepType()
    datasourceName = tableInfo.getDatasourceName()
    columnNameStr = tableInfo.getColumnNameStr()
    columnNameStr = columnNameStr.replace("(","（").replace(")","）")
    sourceColumnNameStr = tableInfo.getSourceColumnNameStr()
    columnNameStrInSelect = columnNameStr.replace("\"","`")
    if stepType == "mysql":
        schemaName = ""
    else:
        schemaName = tableInfo.schemaName + "."
    tableName = tableInfo.tableName
    randomList = [str(int(time.time())),str(int(time.time())+1),str(int(time.time())+2)]
    primaryKeyColumnName = tableInfo.primaryKeyColumnName
    if (primaryKeyColumnName == "" or primaryKeyColumnName == "0"):
        primaryKeyColumnName = columnNameStr.replace("\"","")
    databaseType = tableInfo.databaseType.lower()
    if (databaseType == "oracle" or databaseType == "oceanbase"
        or databaseType == "tdsql" or databaseType == "clickhouse"
        or databaseType == "pg" or databaseType == "postgresql"
        or databaseType == "gaussdb" or databaseType == "dm"):
        primaryKeyColumnName = primaryKeyColumnName.replace(",","||")
    deltaDataRows = 5000000
    if databaseType == "oracle":
        deltaDataRows = 10000000
        primaryKeyColumnName = primaryKeyColumnName.upper()
    loopTimes = tableInfo.sourceTableRowNum//deltaDataRows
    if tableInfo.sourceTableRowNum == 0:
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
    if "全量DI" in tableInfo.plan:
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

def getXmlStr(nodeStr,flowName):
    uid = str(uuid.uuid4())
    xmlStr = f"""<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<Workflow dmObjectType="WORKFLOW" dmObjectUuid="{uid}" name="{flowName}" scheduled="true" uniqueKey="{uid}" version="V3">
<Nodes>
{nodeStr}
</Nodes>
</Workflow>"""
    return xmlStr

def getReportQueryStr(tableInfo):
    fixedSystemName = tableInfo.getFixedSystemName()
    databaseName = tableInfo.databaseName.lower()
    tableName = tableInfo.tableName
    tableNameInLake = tableInfo.getTableNameInLake()
    if "小时DI" in tableInfo.plan:
        tableNameInLake = tableNameInLake+"__hf"
    sourceTableRowNum = tableInfo.sourceTableRowNum
    reportQueryStr = f"""select a.project_name,a.source_database_name,a.source_table_name,a.view_name,'ds='||a.partition_spec as partition_spec,a.source_row_num,coalesce(b.data_rows,0) as lake_row_num from (select project_name,source_database_name,source_table_name,view_name,source_row_num,partition_spec from values('ods_{fixedSystemName}','{databaseName}','{tableName}','ods_{fixedSystemName}.v_{tableNameInLake}',{sourceTableRowNum},to_char(date_sub(now(),1),'yyyyMMdd')) as tmp_v_{tableNameInLake}(project_name,source_database_name,source_table_name,view_name,source_row_num,partition_spec)) a left join (select ds,count(1) as data_rows,row_number() over(order by ds desc) as rn from ods_{fixedSystemName}.v_{tableNameInLake} group by ds) b on a.partition_spec = b.ds and b.rn = 1${{eof}}"""
    return reportQueryStr

def getNoticeStr(tableInfo):
    projectName = "ods_"+tableInfo.getFixedSystemName()
    tableNameInLake = tableInfo.getTableNameInLake()
    noticeStr = projectName+"."+tableNameInLake+"\t"+tableInfo.notice
    return noticeStr

def getSupplyDataTaskName(tableInfo):
    projectName = "ods_"+tableInfo.getFixedSystemName()
    tableNameInLake = tableInfo.getTableNameInLake()
    if "小时DI" in tableInfo.plan:
        tableNameInLake = tableNameInLake+"__hf"
    taskName = "drop__"+tableNameInLake
    return [projectName,taskName]

