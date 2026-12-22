import time
import datetime

DEFAULT_STR = "永远相信美好的事情一定会发生"
ver = time.strftime("%Y%m%d%H%M%S",time.localtime())
currentDate = ver[:8]

class TableInfo:
    def __init__(self,tableCfg):
        self.systemInfo             = tableCfg.split("#")[0]
        self.databaseType           = tableCfg.split("#")[1]
        self.databaseName           = tableCfg.split("#")[2]
        self.schemaName             = tableCfg.split("#")[3]
        self.tableName              = tableCfg.split("#")[4]
        self.tableComment           = tableCfg.split("#")[5]
        self.columnNameStr          = tableCfg.split("#")[6]
        self.columnTypeStr          = tableCfg.split("#")[7]
        self.columnCommentStr       = tableCfg.split("#")[8]
        self.sourceTableRowNum      = int(tableCfg.split("#")[9])
        self.timeColumnName         = tableCfg.split("#")[10]
        self.timeColumnFormat       = tableCfg.split("#")[11]
        self.primaryKeyColumnName   = tableCfg.split("#")[12]
        self.crontExpress           = tableCfg.split("#")[13]
        self.plan                   = tableCfg.split("#")[14]
        self.notice                 = tableCfg.split("#")[15]
        self.averagePhysicalGb      = float(tableCfg.split("#")[16])
        self.SystemChineseName      = tableCfg.split("#")[17].replace("\n","")
        if self.databaseType.lower() == 'ob-oracle':
            self.databaseType = 'oceanbase'
        elif self.databaseType.lower() == 'ob-mysql':
            self.databaseType = 'ob_mysql'
        elif self.databaseType.lower() == 'oceanbase-mysql':
            self.databaseType = 'ob_mysql'
        elif self.databaseType.lower() == 'tdsql-pg版':
            self.databaseType = 'tdsql'
        elif self.databaseType.lower() == 'tdsql-mysql版':
            self.databaseType = 'td_mysql'
        elif self.databaseType.lower() == 'tdsql_ms':
            self.databaseType = 'td_mysql'

    def getSystemName(self):
        if "!" in self.systemInfo:
            systemName = self.systemInfo.split("!")[0]
        else:
            systemName = self.systemInfo.replace("@","")
        return systemName
    
    def getFixedSystemName(self):
        if "!" in self.systemInfo:
            fixedSystemName = self.systemInfo.split("!")[1].replace("@","")
        else:
            fixedSystemName = self.systemInfo.replace("@","")
        return fixedSystemName

    def getTableNameInLake(self):
        databaseType = self.databaseType.lower()
        databaseName = self.databaseName.lower()
        schemaName = self.schemaName.lower()
        tableName = self.tableName.lower()
        if databaseType == "oracle":
            tableNameInLake = databaseName + "_" + schemaName + "_" + tableName
        elif databaseType == "mysql":
            tableNameInLake = databaseName + "_ms_" + tableName
        elif databaseType == "db2":
            tableNameInLake = databaseName + "_" + schemaName + "_" + tableName
        elif databaseType == "dm":
            tableNameInLake = "dm_" + databaseName + "_" + schemaName + "_" + tableName
        elif databaseType == "tdsql":
            tableNameInLake = "td_" + databaseName + "_" + schemaName + "_" + tableName
        elif databaseType == "td_mysql":
            tableNameInLake = "td_" + databaseName + "_ms_" + tableName
        elif databaseType == "oceanbase" or databaseType == "ob_mysql" or databaseType == "ob":
            tableNameInLake = "ob_" + databaseName + "_" + schemaName + "_" + tableName
        elif databaseType == "postgresql" or databaseType == "pg":
            tableNameInLake = "pg_" + databaseName + "_" + schemaName + "_" + tableName
        elif databaseType == "mongo":
            tableNameInLake = "mg_" + databaseName + "_" + schemaName + "_" + tableName
        elif databaseType == "gaussdb":
            tableNameInLake = "gs_" + databaseName + "_" + schemaName + "_" + tableName
        else:
            tableNameInLake = ""
        return tableNameInLake

    def getColumnInfoStr(self):
        columnNameList = self.columnNameStr.split("!")
        columnTypeList = self.columnTypeStr.split("!")
        columnCommentList = self.columnCommentStr.split("!")
        columnInfoStr = ""
        for columnName in columnNameList:
            columnType = columnTypeList[columnNameList.index(columnName)]
            if columnType == "t":
                columnType = "TIMESTAMP"
            elif columnType == "i":
                columnType = "BIGINT"
            else:
                columnType = "STRING"
            columnComment = columnCommentList[columnNameList.index(columnName)]
            if columnInfoStr == "":
                columnInfoStr = "`" + columnName + "` " + columnType + " comment '" + columnComment + "'"
            else:
                columnInfoStr = columnInfoStr + "," + "`" + columnName + "` " + columnType + " comment '" + columnComment + "'"
        return columnInfoStr

    def getColumnInfoInViewStr(self):
        columnNameList = self.columnNameStr.split("!")
        columnCommentList = self.columnCommentStr.split("!")
        columnInfo = ""
        partition_column_name = "ds"
        for columnName in columnNameList:
            columnComment = columnCommentList[columnNameList.index(columnName)]
            if columnInfo == "":
                columnInfo = "`"+columnName+"` comment '"+columnComment+"'"
            else:
                columnInfo = columnInfo+",`"+ columnName+"` comment '"+columnComment+"'"
        if "`ds`" in columnInfo:
            partition_column_name = "ods_ds_"
        return columnInfo+f",{partition_column_name} comment '分区键yyyyMMdd'"

    def getTableLifeCycle(self):
        if "月DI" in self.plan:
            lifeCycle = 400
        elif self.sourceTableRowNum >= 1000000000:
            lifeCycle = 7
        else:
            lifeCycle = 32
        return lifeCycle

    def getTableEstimatedStorage(self):
        estimatedStorage = 0
        if "建表" in self.plan:
            if "月DI" in self.plan:
                estimatedStorage = self.averagePhysicalGb*12
            elif self.sourceTableRowNum >= 1000000000:
                estimatedStorage = self.averagePhysicalGb*7
            else:
                estimatedStorage = self.averagePhysicalGb*32
        return estimatedStorage

    def getCrontabExpress(self):
        minute = ("0"+time.strftime("%d",time.localtime()))[-2:]
        hour = ("0"+self.crontExpress)[-2:]
        day = ("0"+(datetime.date.today()+datetime.timedelta(days=1)).strftime("%d"))[-2:]
        crontabExpress = "00 00 00 * * ?"
        if ("日DI" in self.plan
            or "增量DI" in self.plan
            or "小时DI" in self.plan
            or "全量DI" in self.plan):
            crontabExpress = "00 "+minute+" "+hour+" * * ?"
        elif "月DI" in self.plan:
            crontabExpress = "00 "+minute+" "+hour+" "+day+" * ?"
        return crontabExpress

    def getDatasourceName(self):
        databaseType = self.databaseType.lower()
        if databaseType == "oracle":
            dataSourceName = "ods_" + self.databaseName.lower()
        elif databaseType == "mysql":
            dataSourceName = self.databaseName.lower() + "_ms"
        elif databaseType == "oceanbase" or databaseType == "ob_mysql":
            dataSourceName = "ob_" + self.databaseName.lower()
        elif databaseType == "tdsql":
            dataSourceName = "td_" + self.databaseName.lower()
        elif databaseType == "td_mysql":
            dataSourceName = "td_" + self.schemaName.lower()
        elif databaseType == "dm":
            dataSourceName = "dm_" + self.databaseName.lower()
        elif databaseType == "db2":
            dataSourceName = "db2_" + self.databaseName.lower()
        elif databaseType == "clickhouse":
            dataSourceName = "ch_" + self.databaseName.lower()
        elif databaseType == "pg" or databaseType == "postgresql":
            dataSourceName = "pg_" + self.databaseName.lower()
        elif databaseType == "gaussdb":
            dataSourceName = "gs_" + self.databaseName.lower()
        else:
            dataSourceName = "_" + self.databaseName.lower()
        return dataSourceName

    def getFlowName(self):
        return "oneclickOdps_"+self.getDatasourceName()+"_to_odps_first"

    def getDatabaseType(self):
        if self.databaseType == "oceanbase":
            databaseType = "ob"
        elif self.databaseType == "ob_mysql":
            databaseType = "ob"
        elif self.databaseType == "td_mysql":
            databaseType = "mysql"
        else:
            databaseType = self.databaseType
        return databaseType

    def getStepType(self):
        if self.databaseType.lower() == "oceanbase":
            stepType = "apsaradb_for_oceanbase"
        elif self.databaseType.lower() == "ob_mysql":
            stepType = "apsaradb_for_oceanbase"
        elif self.databaseType.lower() == "dm":
            stepType = "DM"
        elif self.databaseType.lower() == "td_mysql":
            stepType = "mysql"
        elif self.databaseType.lower() == "tdsql":
            stepType = "postgresql"
        elif self.databaseType.lower() == "pg" or self.databaseType.lower() == "postgresql":
            stepType = "postgresql"
        elif self.databaseType.lower() == "gaussdb":
            stepType = "postgresql"
        else:
            stepType = self.databaseType.lower()
        return stepType

    def getColumnNameStr(self):
        columnNameList = self.columnNameStr.split("!")
        columnNameStr = ""
        for columnName in columnNameList:
            columnName = columnName.replace("$","_")
            if columnName.lower() != "id":
                columnName = "\""+columnName+"\""
            if columnNameStr == "":
                columnNameStr = columnName
            else:
                columnNameStr = columnNameStr+","+columnName
        return columnNameStr

    def getSourceColumnNameStr(self):
        columnNameList = self.columnNameStr.split("!")
        columnNameStr = ""
        for columnName in columnNameList:
            if (self.databaseType.lower() == "oracle"
                or self.databaseType.lower() == "oceanbase"
                or self.databaseType.lower() == "pg"
                or self.databaseType.lower() == "postgresql"
                or self.databaseType.lower() == "tdsql"
                or self.databaseType.lower() == "dm"
                or self.databaseType.lower() == "gaussdb"
                or self.databaseType.lower() == "clickhouse"
                or self.databaseType.lower() == "db2"):
                columnName = r'"\\\"'+columnName+r'\\\""'
            elif (self.databaseType.lower() == "mysql"
                or self.databaseType.lower() == "ob_mysql"
                or self.databaseType.lower() == "tdsql_ms"
                or self.databaseType.lower() == "td_mysql"):
                columnName = r'"`'+columnName+r'`"'
            else:
                columnName = r'"\"'+columnName+r'\""'
            if columnNameStr == "":
                columnNameStr = columnName
            else:
                columnNameStr = columnNameStr+","+columnName
        return columnNameStr


class WorkFlowXml:
    def __init__(self,systemName,flowName,nodeStr):
        self.systemName = systemName
        self.flowName = flowName
        self.nodeStr = nodeStr
