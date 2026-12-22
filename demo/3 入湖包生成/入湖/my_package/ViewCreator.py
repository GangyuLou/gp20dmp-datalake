def getCreateViewDdl(tableInfo):
    tableNameInLake = tableInfo.getTableNameInLake()
    if ("小时DI" in tableInfo.plan):
        tableNameInLake = tableInfo.getTableNameInLake()+"__hf"
    fixedSystemName = tableInfo.getFixedSystemName()
    columnInfoInViewStr = tableInfo.getColumnInfoInViewStr().replace("$","_").replace("(","（").replace(")","）")
    tableComment = tableInfo.tableComment
    createViewSql = f'''create or replace view ods_{fixedSystemName}.v_{tableNameInLake}({columnInfoInViewStr}) comment '{tableComment}' as select * from ods_{fixedSystemName}.{tableNameInLake};
'''
    systemName = tableInfo.getSystemName()
    if (systemName != fixedSystemName):
        createViewSql = createViewSql+f'''create or replace view ods_{systemName}.v_{tableNameInLake}({columnInfoInViewStr}) comment '{tableComment}' as select * from ods_{fixedSystemName}.{tableNameInLake};
'''
    return createViewSql


def get_rollback_sql(tableInfo):
    """
        20260901，王永想提出，希望增加回退脚本。故新增此方法
    """
    tableNameInLake = tableInfo.getTableNameInLake()
    if ("小时DI" in tableInfo.plan):
        tableNameInLake = tableInfo.getTableNameInLake()+"__hf"
    fixedSystemName = tableInfo.getFixedSystemName()
    createViewSql = f'''drop view if exists ods_{fixedSystemName}.v_{tableNameInLake};
'''
    systemName = tableInfo.getSystemName()
    if (systemName != fixedSystemName):
        createViewSql = createViewSql+f'''drop view if exists ods_{systemName}.v_{tableNameInLake};
'''
    return createViewSql