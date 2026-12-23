"""变更材料 docx（↔ DocxCreator）。"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.shared import Cm

from app.builders import odps_task
from app.models import PlanRow, TableCfgRow


def _add_table(doc, text: list[list[str]]):
    table = doc.add_table(rows=1, cols=1, style="Table Grid")
    row_num = 0
    final_col_num = len(text[0])
    for row in text:
        row_num += 1
        if row_num >= 2:
            table.add_row()
        for col_num in range(1, final_col_num + 1):
            if row_num == 1 and col_num >= 2:
                table.add_column(Cm(1))
        for col_index, cell_text in enumerate(row):
            cell = table.rows[row_num - 1].cells[col_index]
            cell.text = str(cell_text)
    return table


def build_docx(
    plan_rows: list[PlanRow],
    cfg_rows: list[TableCfgRow],
    path: Path,
    ver: str,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    current_date = ver[:8]
    doc = Document()
    doc.add_paragraph("")
    doc.add_paragraph("")
    doc.add_heading(f"{current_date}-入湖变更方案[]", level=0)
    doc.add_paragraph("")
    doc.add_paragraph("")
    _add_table(
        doc,
        [["版本号", "版本日期", "方案制定人", "说明"], ["v1.0", current_date, "钱涌", "新增"]],
    )
    doc.add_page_break()
    doc.add_heading("一、需求描述", level=1)
    doc.add_paragraph("请参考文件夹《需求文档》。")
    doc.add_heading("二、各表入湖方案", level=1)
    doc.add_paragraph("请参考文档《!方案设计.xlsx》。")
    doc.add_heading("三、具体操作", level=1)
    doc.add_heading("3.1 建表与视图", level=2)
    doc.add_paragraph(f"请参考脚本文件《建表与视图_{ver}.sql》")
    doc.add_heading("3.2 新建/调整离线同步任务节点(DI节点)", level=2)
    doc.add_paragraph("请参考文件夹《zip》")
    doc.add_heading("3.3 ZIP包导入后待办", level=2)
    doc.add_paragraph("请以补数据-补下游节点方式执行以下节点：")
    rows: list[list[str]] = [
        [
            "补数项目名称",
            "补数节点名称",
            "补数下游节点",
            "业务开始日",
            "业务结束日",
            "业务开始时间",
            "业务结束时间",
            "是否并行",
            "并行数",
        ]
    ]
    for cfg in cfg_rows:
        plan = cfg.plan or ""
        if "增量DI" in plan or "小时DI" in plan:
            rows.append(odps_task.get_supply_data_task_name(cfg))
    _add_table(doc, rows)
    doc.save(str(path))
    return path
