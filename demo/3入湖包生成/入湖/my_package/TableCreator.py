def getCreateTableDdl(tableInfo):
    if ("建表" in tableInfo.plan and "小时DI" in tableInfo.plan):
        tableNameInLake = tableInfo.getTableNameInLake()+"__hf"
    elif ("建表" in tableInfo.plan):
        tableNameInLake = tableInfo.getTableNameInLake()
    else:
        tableNameInLake = ""
        return ""
    fixedSystemName = tableInfo.getFixedSystemName()
    partition_column_name = "ds"
    columnInfoStr = tableInfo.getColumnInfoStr().replace("$","_").replace("(","（").replace(")","）")
    if "`ds`" in columnInfoStr:
        partition_column_name = "ods_ds_"
    tableComment = tableInfo.tableComment
    tableLifeCycle = tableInfo.getTableLifeCycle()
    createTableSql = f'''drop table if exists ods_{fixedSystemName}.{tableNameInLake};
create table if not exists ods_{fixedSystemName}.{tableNameInLake}({columnInfoStr}) comment '{tableComment}' partitioned by({partition_column_name} string comment '分区字段yyyyMMdd') stored as aliorc lifecycle {tableLifeCycle};
'''
# = -------- -------- -------- -------- -------- -------- -------- --------
# = 朱林晨提出，当前入湖的运营维护工作，不再依赖_dev的表，
# = 同时，_dev的表存在，可能反而会影响科技公司的健康分，
# = 因此，建议在生成建表语句时，不要再生成_dev项目空间的表。
# = 2026.01.06 将此段注释。
# = -------- -------- -------- -------- -------- -------- -------- -------- 
#     if "@" in tableInfo.systemInfo:
#         createTableSql = createTableSql+f'''drop table if exists ods_{fixedSystemName}_dev.{tableNameInLake};
# create table if not exists ods_{fixedSystemName}_dev.{tableNameInLake}({columnInfoStr}) comment '{tableComment}' partitioned by({partition_column_name} string comment '分区字段yyyyMMdd') stored as aliorc lifecycle 3;
# '''
    if ("增量DI" in tableInfo.plan
        or "小时DI" in tableInfo.plan):
        tableNameInLake = tableNameInLake+"_increment"
        createTableSql = createTableSql+f'''drop table if exists ods_{fixedSystemName}.{tableNameInLake};
create table if not exists ods_{fixedSystemName}.{tableNameInLake}({columnInfoStr}) comment '{tableComment}（增量表）' partitioned by({partition_column_name} string comment '分区字段yyyyMMdd') stored as aliorc lifecycle {tableLifeCycle};
'''
        if "@" in tableInfo.systemInfo:
            createTableSql = createTableSql+f'''drop table if exists ods_{fixedSystemName}_dev.{tableNameInLake};
create table if not exists ods_{fixedSystemName}_dev.{tableNameInLake}({columnInfoStr}) comment '{tableComment}（增量表）' partitioned by({partition_column_name} string comment '分区字段yyyyMMdd') stored as aliorc lifecycle 3;
'''
    return createTableSql


def get_rollback_sql(tableInfo):
    """
        20260901，王永想提出，希望增加回退脚本。故新增此方法
    """
    if ("建表" in tableInfo.plan and "小时DI" in tableInfo.plan):
        tableNameInLake = tableInfo.getTableNameInLake()+"__hf"
    elif ("建表" in tableInfo.plan):
        tableNameInLake = tableInfo.getTableNameInLake()
    else:
        tableNameInLake = ""
        return ""
    fixedSystemName = tableInfo.getFixedSystemName()
    createTableSql = f'''drop table if exists ods_{fixedSystemName}.{tableNameInLake};
'''
    if ("增量DI" in tableInfo.plan
        or "小时DI" in tableInfo.plan):
        tableNameInLake = tableNameInLake+"_increment"
        createTableSql = createTableSql+f'''drop table if exists ods_{fixedSystemName}.{tableNameInLake};
'''
        if "@" in tableInfo.systemInfo:
            createTableSql = createTableSql+f'''drop table if exists ods_{fixedSystemName}_dev.{tableNameInLake};
'''
    return createTableSql