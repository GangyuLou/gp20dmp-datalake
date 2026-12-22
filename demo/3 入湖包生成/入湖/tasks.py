import my_package
import my_package.TableCreator
import my_package.ViewCreator
import my_package.TaskCreator
import my_package.FileCreator
import my_package.DocxCreator

if __name__ == '__main__':
    tablesCfgList = []
    createTableDdlList = []
    createViewDdlList = []
    rollback_table_sql = [] # 20260901新增，用于存储表回退语句
    rollback_view_sql = [] # 20260901新增，用于存储视图回退语句
    diList = []
    odpsSqlList = []
    supplyDataTaskList = []
    workFlowXmlList = []
    reportQueryList = []
    noticeList = []
    systemChineseNameList = []
    totalEstimatedStorageGb = 0.0
    with open(r"./tables.cfg","r",encoding="utf-8") as tablesCfgFile:
        line = tablesCfgFile.readline().replace("\n","").replace("\r","")
        while(line):
            if line not in tablesCfgList:
                tablesCfgList.append(line)
            line = tablesCfgFile.readline().replace("\n","").replace("\r","")
    tablesCfgFile.close()
    tablesCfgList.sort()
    i = 0
    table_num = 0
    lastFixedSystemName = my_package.DEFAULT_STR
    lastSystemChineseName = my_package.DEFAULT_STR
    lastFlowName = my_package.DEFAULT_STR
    for line in tablesCfgList:
        i = i+1
        tableInfo = my_package.TableInfo(line)
        fixedSystemName = tableInfo.getFixedSystemName()
        flowName = tableInfo.getFlowName()
        tableNameInLake = tableInfo.getTableNameInLake()
        '''
        # 处理需要建表的情况
        # 生成建表语句，存入list中，待后续使用
        '''
        if "建表" in tableInfo.plan:
            createTableDdlList.append(my_package.TableCreator.getCreateTableDdl(tableInfo))
            rollback_table_sql.append(my_package.TableCreator.get_rollback_sql(tableInfo)) # 20260901新增
        '''
        # 处理需要建视图的情况
        # 生成建视图语句，存入list中，待后续使用
        '''
        if "视图" in tableInfo.plan:
            createViewDdlList.append(my_package.ViewCreator.getCreateViewDdl(tableInfo))
            rollback_view_sql.append(my_package.ViewCreator.get_rollback_sql(tableInfo)) # 20260901新增
        '''
        # 当systemName或flowName发生变化，不再于与前一条信息相同，则意味着至少发生了库切换（数据源切换的场景）
        # 对于最终生成的zip包而言，意味着需要在同一个包中，新建出一个对应新flowName的文件夹
        # 相同flowName的DI节点代码与Odpssql代码可以合并在一个workflow.xml文件中
        # 而不同flowName的DI节点代码与Odpssql代码，必须放在不同文件夹下，各自的workflow.xml文件中
        '''
        if (fixedSystemName != lastFixedSystemName or flowName != lastFlowName) and lastFlowName != my_package.DEFAULT_STR:
            if diList:
                xmlStr = my_package.TaskCreator.getXmlStr("".join(diList),lastFlowName)
                workFlowXmlList.append(my_package.WorkFlowXml(lastFixedSystemName,lastFlowName,xmlStr))
                diList = []
            if odpsSqlList:
                xmlStr = my_package.TaskCreator.getXmlStr("".join(odpsSqlList),lastFlowName+"_merge")
                workFlowXmlList.append(my_package.WorkFlowXml(lastFixedSystemName,lastFlowName+"_merge",xmlStr))
                odpsSqlList = []
        '''
        # 正常按照不同入湖策略，生成DI和OdpsSQL的代码
        # 其中普通DI与OdpsSQL存入list，待flowName发生切换时进行合并进入workFlowXmlList
        # 全量flow生成后直接写入workFlowXmlList
        '''
        if ("日DI" in tableInfo.plan
            or "月DI" in tableInfo.plan
            or "增量DI" in tableInfo.plan
            or "小时DI" in tableInfo.plan):
            diList.append(my_package.TaskCreator.getDiStr(tableInfo))
        if ("增量DI" in tableInfo.plan
            or "小时DI" in tableInfo.plan):
            odpsSqlList.append(my_package.TaskCreator.getOdpssqlStr(tableInfo))
            supplyDataTaskList.append(my_package.TaskCreator.getSupplyDataTaskName(tableInfo))
        if ("增量DI" in tableInfo.plan
            or "小时DI" in tableInfo.plan
            or "全量DI" in tableInfo.plan):
            pass
        '''
            allFlowStr = my_package.TaskCreator.getAllFlowStr(tableInfo)
            if allFlowStr != "":
                workFlowXmlList.append(my_package.WorkFlowXml(fixedSystemName,"全量_"+tableNameInLake,allFlowStr))
        '''
        '''
        # 处理入湖后需要报告的逻辑
        '''
        if "报告" in tableInfo.plan:
            reportQuertStr = my_package.TaskCreator.getReportQueryStr(tableInfo)
            if i % 100 == 0:
                reportQuertStr = reportQuertStr.replace("${eof}",";")
            else:
                reportQuertStr = reportQuertStr.replace("${eof}"," union all ")
            reportQueryList.append(reportQuertStr)
        '''
        # 处理入湖完成时有后续待办事项的逻辑
        '''
        if tableInfo.notice != "":
            noticeList.append(my_package.TaskCreator.getNoticeStr(tableInfo))

        if "建表" in tableInfo.plan or "视图" in tableInfo.plan or "DI" in tableInfo.plan:
            table_num = table_num + 1
            totalEstimatedStorageGb = totalEstimatedStorageGb + tableInfo.getTableEstimatedStorage()
            if tableInfo.SystemChineseName not in systemChineseNameList and tableInfo.SystemChineseName != "":
                systemChineseNameList.append(tableInfo.SystemChineseName)

        '''
        # 一次循环结束时的值处理
        '''
        lastFlowName = flowName
        lastFixedSystemName = fixedSystemName
        lastSystemChineseName = tableInfo.SystemChineseName
    '''
    # 最后一个flowName不会再发生切换，因此循环结束后要补充一次合并动作
    '''
    if diList:
        xmlStr = my_package.TaskCreator.getXmlStr("\n".join(diList),lastFlowName)
        workFlowXmlList.append(my_package.WorkFlowXml(fixedSystemName,lastFlowName,xmlStr))
    if odpsSqlList:
        xmlStr = my_package.TaskCreator.getXmlStr("\n".join(odpsSqlList),lastFlowName+"_merge")
        workFlowXmlList.append(my_package.WorkFlowXml(fixedSystemName,lastFlowName+"_merge",xmlStr))
    '''
    # 建立输出的主目录
    '''
    projectName = my_package.FileCreator.generateProject()
    '''
    # 生成建表与建视图的文本文件
    '''
    createDdlFile = open(r"./output/"+projectName+r"/"+projectName[:8]+r"-入湖-[]/建表与视图_"+my_package.ver+".sql","w",encoding ="utf-8")
    createDdlFile.write("".join(createTableDdlList) + "\n" + "".join(createViewDdlList))
    createDdlFile.close()
    '''
    # 生成建表与建视图回退的文本文件。20260901新增，0902告知不需要，再去掉
    '''
    # rollback_file = open(r"./output/"+projectName+r"/"+projectName[:8]+r"-入湖-[]/建表与视图_退回_"+my_package.ver+".sql","w",encoding ="utf-8")
    # rollback_file.write("".join(rollback_table_sql) + "\n" + "".join(rollback_view_sql))
    # rollback_file.close()
    '''
    # 生成任务节点zip包
    '''
    my_package.FileCreator.generateZipFolder(projectName,workFlowXmlList)
    my_package.FileCreator.generateZip(projectName)
    '''
    # 生成查询报告的模板，记录要执行的查询sql语句，待验证入湖结果时使用
    '''
    # if reportQueryList:
    #     reportQueryList[-1] = reportQueryList[-1].replace(" union all",";")
    #     my_package.FileCreator.generateReport(r"./output/"+projectName+r"/完成报告_"+my_package.ver+".xlsx", ["完成报告","脚本"],reportQueryList)
    '''
    # 生成工单话术，提交工单时使用
    '''
    orderLanguage = ""
    if systemChineseNameList:
        systemChineseNameStr = "、".join(systemChineseNameList)
        systemNum = len(systemChineseNameList)
        orderLanguage = ""
        if totalEstimatedStorageGb >= 1:
            orderLanguage = f"请实施数据入湖。本次涉及{systemChineseNameStr}等 {systemNum} 个系统，共计 {i} 张表。预计稳定运行一个月后，占用容量 {totalEstimatedStorageGb:.1f} GB。"
        else:
            orderLanguage = f"请实施数据入湖。本次涉及{systemChineseNameStr}等 {systemNum} 个系统，共计 {i} 张表。预计稳定运行一个月后，占用容量小于 1.0 GB。"
    
    orderLanguageFile = open(r"./output/"+projectName+r"/工单话术_"+my_package.ver+".txt","w",encoding="utf-8")
    orderLanguageFile.write(orderLanguage)
    orderLanguageFile.close()
    '''
    # 生成后续待办事项提醒文本
    '''
    noticeFile = open(r"./output/"+projectName+r"/待办提醒_"+my_package.ver+".txt","w",encoding="utf-8")
    noticeFile.write("\n".join(noticeList))
    noticeFile.close()
    '''
    # 生成待提交的变更材料
    '''
    # my_package.DocxCreator.generateDocx(projectName[:8],my_package.ver,supplyDataTaskList,r"./output/"+projectName+r"/"+projectName[:8]+r"-入湖-[]/!入湖-[].docx")