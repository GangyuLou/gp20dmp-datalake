from docx import Document
from docx.shared import Pt,Inches,RGBColor,Cm
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn

def addTitle(pDoc,pLevel,pText,pFontName,pFontSize):
    chapter = pDoc.add_heading("",level=pLevel)
    if pLevel == 0:
        chapter.paragraph_format.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    run = chapter.add_run(pText)
    run.font.name = pFontName
    run.font.color.rgb = RGBColor(0,0,0)
    run._element.rPr.rFonts.set(qn("w:eastAsia"),pFontName)
    run.font.size = Pt(pFontSize)
    return chapter

def addText(pDoc,pText,pFontName,pFontSize):
    pa = pDoc.add_paragraph(pText)
    pa.style.font.size = Pt(pFontSize)
    pa.style.font.color.rgb = RGBColor(0,0,0)
    pa.style.font.name = pFontName
    pa.style._element.rPr.rFonts.set(qn("w:eastAsia"),pFontName)
    pa.paragraph_format.line_spacing = 1.5
    pa.paragraph_format.space_before = pFontSize
    pa.paragraph_format.space_after = pFontSize
    pa.paragraph_format.first_line_indent = pFontSize*2
    return pa

def addTable(pDoc,pText,pFontName,pFontSize):
    table = pDoc.add_table(rows=1,cols=1,style="Table Grid")
    rowNum = 0
    colNum = 0
    pageWidthCm = 15.64
    finalColNum = len(pText[0])
    for pRow in pText:
        rowNum = rowNum+1
        colNum = 0
        if rowNum >= 2:
            table.add_row()
        for pCell in pRow:
            colNum = colNum+1
            if rowNum == 1 and colNum >= 2:
                table.add_column(Pt(10))
            cell = table.rows[rowNum-1].cells[colNum-1]
            cell.width = Cm(pageWidthCm/finalColNum)
            pa = cell.paragraphs[0]
            pa.style.font.size = Pt(pFontSize)
            run = pa.add_run(pCell)
            run.font.name = pFontName
            run.font.color.rgb = RGBColor(0,0,0)
            run._element.rPr.rFonts.set(qn("w:eastAsia"),pFontName)
    return table

def generateDocx(pCurrentDate,pVer,pNodeNameList,pDocPath):
    doc = Document()
    doc.add_paragraph('')
    doc.add_paragraph('')
    addTitle(doc,0,rf"{pCurrentDate}-入湖变更方案[]",r"Courier New",20)
    doc.add_paragraph('')
    doc.add_paragraph('')
    text = [["版本号","版本日期","方案制定人","说明"],["v1.0",f"{pCurrentDate}","钱涌","新增"]]
    table1 = addTable(doc,text,r"Courier New",10)
    table1.style.paragraph_format.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT
    table1.autofit = True
    doc.add_page_break()
    addTitle(doc,1,r"一、需求描述",r"Courier New",16)
    addText(doc,r"请参考文件夹《需求文档》。",r"Courier New",12)
    doc.add_paragraph()
    addTitle(doc,1,r"二、各表入湖方案",r"Courier New",16)
    addText(doc,r"请参考文档《!方案设计.xlsx》。",r"Courier New",12)
    doc.add_paragraph()
    addTitle(doc,1,r"三、具体操作",r"Courier New",16)
    addTitle(doc,2,r"3.1 建表与视图",r"Courier New",14)
    addText(doc,rf"请参考脚本文件《建表与视图_{pVer}.sql》",r"Courier New",12)
    doc.add_paragraph()
    addTitle(doc,2,r"3.2 新建/调整离线同步任务节点(DI节点)",r"Courier New",14)
    addText(doc,r"请参考文件夹《zip》",r"Courier New",12)
    doc.add_paragraph()
    addTitle(doc,2,r"3.3 ZIP包导入后待办",r"Courier New",14)
    addText(doc,r"请以补数据-补下游节点方式执行以下节点：",r"Courier New",12)
    # text = [[r"项目空间",r"任务名称"]]
    text = [[r"补数项目名称",r"补数节点名称",r"补数下游节点",r"业务开始日",r"业务结束日",r"业务开始时间",r"业务结束时间",r"是否并行",r"并行数"]]
    for nodeName in pNodeNameList:
        text.append(nodeName)
    table2 = addTable(doc,text,r"Courier New",10)
    table2.rows[0].cells[0].width = Cm(3.91)
    table2.rows[0].cells[1].width = Cm(15.64-3.91)
    doc.save(pDocPath)
