import time
import os
import shutil
import sys
import openpyxl
import zipfile

def mkdir(path):
    if not os.path.exists(path):
        os.makedirs(path)

def copyfile(src, dest):
    try:
        shutil.copyfile(src, dest)
    except:
       print("Unexpected error.")
       sys.exit(1)

def createXls(xlsPath,sheetNameList):
    workbook = openpyxl.Workbook()
    sheetList = []
    sheetList.append(workbook.active)
    for sheetName in sheetNameList:
        sheetIndex = sheetNameList.index(sheetName)
        if sheetIndex == 0:
            sheetList[0].title = sheetName
        else:
            sheet = workbook.create_sheet(sheetName)
            sheetList.append(sheet)
    workbook.save(xlsPath)
    return workbook

def makeZip(dirName,zipfileName): 
    """ 
    压缩文件夹 
    :param v_dirname: 目标文件夹路径 
    :param v_zipfilename: 压缩后的zip文件路径 
    :return: 
    """ 
    filelist = [] 
    if os.path.isfile(dirName): 
        filelist.append(dirName) 
    else: 
        for root, dirs, files in os.walk(dirName): 
            for name in files: 
                filelist.append(os.path.join(root,name)) 
    zf = zipfile.ZipFile(zipfileName,"w",zipfile.zlib.DEFLATED) 
    for tar in filelist: 
        arcname = tar[len(dirName):] 
        zf.write(tar,arcname) 
    zf.close()

def generateProject():
    projectName = time.strftime("%Y%m%d_%H_%M_%S",time.localtime())
    mainAttachFolderName = projectName[:8]+r"-入湖-[]"
    projectPath = r"./output/"+projectName+r"/"+mainAttachFolderName
    mkdir(projectPath+r"/zip")
    mkdir(projectPath+r"/需求文档")
    return projectName

def generateReport(xlsPath,sheetNameList,dataList):
    workbook = createXls(xlsPath, sheetNameList)
    titleList = ["项目空间","源库","源表名","视图名称","最新版本信息","源表数据量","湖内表数据量"]
    sheet = workbook.active
    sheet.append(titleList)
    sheet = workbook[sheetNameList[1]]
    for data in dataList:
        sheet.append(data.split("!@!"))
    workbook.save(xlsPath)

def generateZipFolder(projectName,workFlowXmlList):
    lastSystemName = ""
    lastFlowName = ""
    foldName = ""
    foldPath = ""
    for workFlowXml in workFlowXmlList:
        if workFlowXml.flowName != lastFlowName or workFlowXml.systemName != lastSystemName:
            foldName = "ods_"+workFlowXml.systemName+"__"+time.strftime("%Y%m%d%H%M%S",time.localtime())
            foldPath = "./output/"+projectName+r"/"+projectName[:8]+r"-入湖-[]"+r"/zip/"+foldName
            mkdir(foldPath+"/src")
            copyfile("./docs/project.xml",foldPath+"/project.xml")
            mkdir(foldPath+"/src/workflows/BUSINESS_"+workFlowXml.flowName)
        zipFile = open(foldPath+"/src/workflows/BUSINESS_"+workFlowXml.flowName+"/workflow.xml","w",encoding="utf-8")
        zipFile.write(workFlowXml.nodeStr)
        zipFile.close()
        lastSystemName = workFlowXml.systemName
        lastFlowName = workFlowXml.flowName

def generateZip(projectName):
    projectPath = "./output/"+projectName+r"/"+projectName[:8]+r"-入湖-[]/zip"
    for directory in os.listdir(projectPath):
        makeZip(projectPath+"/"+directory,projectPath+"/"+directory+".zip")
        shutil.rmtree(projectPath+"/"+directory)
