import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
import re
import os
from pathlib import Path
import sys
import shutil
import zipfile
import tempfile
import time
import gc
from datetime import datetime
from my_odps import my_odps
from collect_database import collect_database


# 文件名匹配正则表达式
FILE_PATTERN = re.compile(r'(?i)^([a-z0-9]+\-\d{6}\-\d{3})_Fr[^\-]+\.xls[x]{0,1}$')

# 黄色底色填充（用于标记验证失败的单元格）
YELLOW_FILL = PatternFill(start_color='FFFF00', end_color='FFFF00', fill_type='solid')

my_odps = my_odps()
v_database_list = collect_database()


def log(content, lvl=0):
    if lvl == 0:
        print(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}「info 」 {content}")
    else:
        print(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}「ERROR」 {content}")


def validate_system_name(value):
    """
    验证单元格值的函数。
    参数: value - 单元格的值
    返回: True（验证通过）或 False（验证失败，单元格将以黄底色显示）

    TODO: 请在此处补充验证逻辑
    """
    return (my_odps.project_exists(f"ods_{value}") or my_odps.project_exists(f"ods_{value}_secret_prod"))


def validate_database_name(value, v_system_name):
    if value is None or v_system_name is None:
        return False, ""
    if value == "" or v_system_name == "":
        return False, ""
    for v_database in v_database_list:
        if v_database[0].lower() == v_system_name.lower() and (v_database[1].lower() in value.lower()):
            return True, v_database[1].lower()
    return False, ""


def validate_enter_environment(value, current_result=0):
    if value == "只接入测试":
        return current_result | 1
    elif value == "只接入生产":
        return current_result | 2
    elif value == "生产测试都接入":
        return current_result | 3
    else:
        return current_result


def validate_enter_method(value, current_result=0):
    if "离线" in value:
        return current_result | 1
    elif "实时" in value:
        return current_result | 2
    else:
        return current_result


def get_empty_rows_with_data_only(file_path):
    """
    用 data_only=True 加载，获取真正显示为空的行号列表（解决公式问题）
    返回 None 表示加载失败
    """
    try:
        wb = openpyxl.load_workbook(file_path, data_only=True)
        if len(wb.sheetnames) == 0:
            wb.close()
            return []
        ws = wb[wb.sheetnames[0]]
        empty_rows = []
        for row_idx, row in enumerate(ws.iter_rows(), start=1):
            is_empty = True
            for cell in row:
                if cell.value is not None and str(cell.value).strip() != '':
                    is_empty = False
                    break
            if is_empty:
                empty_rows.append(row_idx)
        wb.close()
        return empty_rows
    except Exception as e:
        return None


def load_and_convert_to_values(file_path):
    """
    加载Excel文件，将所有公式转换为数值（粘贴为数值效果）。
    返回 workbook（可写）。
    """
    # 方式1: data_only加载
    try:
        wb = openpyxl.load_workbook(file_path, data_only=True)
        if len(wb.sheetnames) > 0:
            ws = wb[wb.sheetnames[0]]
            for row in ws.iter_rows():
                for cell in row:
                    if cell.value is not None:
                        val = cell.value
                        cell.value = val
        return wb
    except Exception as e:
        log(f"data_only加载失败: {e}", 1)

    # 方式2: 正常加载
    try:
        wb = openpyxl.load_workbook(file_path)
        return wb
    except Exception as e:
        log(f"正常加载失败: {e}", 1)

    # 方式3: ZIP解压修复XML后再加载
    try:
        log("尝试修复XML后加载...")
        temp_dir = tempfile.mkdtemp()
        temp_file = os.path.join(temp_dir, 'fixed.xlsx')

        with zipfile.ZipFile(file_path, 'r') as zip_read:
            with zipfile.ZipFile(temp_file, 'w', zipfile.ZIP_DEFLATED) as zip_write:
                for item in zip_read.namelist():
                    try:
                        data = zip_read.read(item)
                        if item.endswith('.xml') or item.endswith('.rels'):
                            content = data.decode('utf-8', errors='replace')
                            content = ''.join(c for c in content if ord(c) >= 32 or c in '\t\n\r')
                            data = content.encode('utf-8')
                        zip_write.writestr(item, data)
                    except Exception:
                        pass

        wb = openpyxl.load_workbook(temp_file, data_only=True)
        if len(wb.sheetnames) > 0:
            ws = wb[wb.sheetnames[0]]
            for row in ws.iter_rows():
                for cell in row:
                    if cell.value is not None:
                        val = cell.value
                        cell.value = val
        shutil.rmtree(temp_dir)
        return wb
    except Exception as e:
        log(f"XML修复失败: {e}", 1)

    # 方式4: read_only重建workbook（天然就是"粘贴为数值"）
    try:
        log("read_only可加载但不可写，重建workbook...")
        wb_read = openpyxl.load_workbook(file_path, read_only=True)

        if len(wb_read.sheetnames) == 0:
            wb_read.close()
            return openpyxl.Workbook()

        ws_read = wb_read[wb_read.sheetnames[0]]

        wb_new = openpyxl.Workbook()
        ws_new = wb_new.active
        ws_new.title = ws_read.title

        for row in ws_read.iter_rows():
            for cell in row:
                if cell.value is not None:
                    ws_new.cell(row=cell.row, column=cell.column, value=cell.value)

        wb_read.close()
        return wb_new
    except Exception as e:
        log(f"read_only重建失败: {e}", 1)

    raise Exception(f"「ERROR— {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}」 所有加载方式均失败，文件可能严重损坏或为不支持的格式。")


def process_excel(input_path, output_path):
    """
    处理单个Excel文件：只处理第一个sheet
    核心改进：重建workbook，彻底避免残留空数据导致文件膨胀
    """
    wb = load_and_convert_to_values(input_path)

    if len(wb.sheetnames) == 0:
        log("{input_path} 没有工作表", 1)
        wb.save(output_path)
        wb.close()
        return

    ws = wb[wb.sheetnames[0]]

    # 1. 收集有效数据（非空行、非空列），同时清理文本
    # 先扫描所有数据，确定哪些行和列有内容
    raw_data = []
    max_col_idx = 0

    for row in ws.iter_rows():
        row_values = []
        for cell in row:
            val = cell.value

            # 去掉空格与换行
            if val is not None and isinstance(val, str):
                val = re.sub(r'\s+', '', val)

            row_values.append(val)
            if val is not None and str(val).strip() != '':
                max_col_idx = max(max_col_idx, cell.column)

        if "示例" in row_values or "集团2020版数据中台" in row_values:
            continue
        
        raw_data.append(row_values)

    # 关闭原workbook，释放文件句柄
    wb.close()
    gc.collect()

    # 2. 判断哪些行是非空行，哪些列是非空列
    # 行：至少有一个单元格有内容
    non_empty_row_indices = []
    for r_idx, row_data in enumerate(raw_data):
        has_content = any(v is not None and str(v).strip() != '' for v in row_data)
        if has_content:
            non_empty_row_indices.append(r_idx)

    # 列：至少有一个非空行在该列有内容
    non_empty_col_indices = []
    for c_idx in range(max_col_idx):
        has_content = False
        for r_idx in non_empty_row_indices:
            if c_idx < len(raw_data[r_idx]) and raw_data[r_idx][c_idx] is not None and str(raw_data[r_idx][c_idx]).strip() != '':
                has_content = True
                break
        if has_content:
            non_empty_col_indices.append(c_idx)

    # 3. 提取有效数据（只保留非空行和非空列）
    valid_data = []
    for r_idx in non_empty_row_indices:
        row_data = raw_data[r_idx]
        filtered_row = [row_data[c_idx] for c_idx in non_empty_col_indices if c_idx < len(row_data)]
        valid_data.append(filtered_row)

    # 4. 重建workbook（关键：彻底避免残留空行/空单元格占用XML空间）
    wb_new = openpyxl.Workbook()
    ws_new = wb_new.active
    ws_new.title = ws.title

    # 确定需要验证的列：第一行（标题行）中包含"CIMS英文简称"的列
    # 在 valid_data 中，第一行是标题行（索引0）
    validate_col_system_indices = set()  # 需要验证的列索引（在valid_data中的0-based索引）
    validate_col_database_indices = set()  # 需要验证的列索引（在valid_data中的0-based索引）
    validate_col_enter_environment = set()  # 需要验证的列索引（在valid_data中的0-based索引）
    validate_col_enter_method = set()  # 需要验证的列索引（在valid_data中的0-based索引）

    if valid_data and len(valid_data) > 0:
        header_row = valid_data[0]
        for c_idx, val in enumerate(header_row):
            if val is not None and 'CIMS英文简称' in str(val):
                validate_col_system_indices.add(c_idx)
            if val is not None and '生产d' in str(val):
                validate_col_database_indices.add(c_idx)
            if val is not None and '入湖环境' in str(val):
                validate_col_enter_environment.add(c_idx)
            if val is not None and '入湖方式' in str(val):
                validate_col_enter_method.add(c_idx)
    
    current_enter_environment = 0
    current_enter_method = 0
    is_system_all_right = 1
    is_database_all_right = 1
    error_message = ""
    for r_idx, row_data in enumerate(valid_data, start=1):
        for c_idx, val in enumerate(row_data, start=1):
            cell = ws_new.cell(row=r_idx, column=c_idx, value=val)
            # 统一格式：10号宋体、左对齐、去除自动换行
            cell.font = Font(name='宋体', size=10)
            cell.alignment = Alignment(horizontal='left', wrap_text=False)

            # 对需要验证的列（非标题行）进行验证，失败则标黄
            # r_idx >= 2 表示数据行（第1行是标题行）
            # c_idx - 1 是0-based列索引
            if r_idx >= 2 and (c_idx - 1) in validate_col_system_indices:
                v_system_name = val
                if not validate_system_name(val):
                    is_system_all_right = 0
                    cell.fill = YELLOW_FILL

            if r_idx >= 2 and (c_idx - 1) in validate_col_database_indices:
                v_validate_database_name_result = validate_database_name(val, v_system_name)
                if not v_validate_database_name_result[0]:
                    cell.fill = YELLOW_FILL
                    is_database_all_right = 0
                else:
                    cell.value = v_validate_database_name_result[1]

            if r_idx >= 2 and (c_idx - 1) in validate_col_enter_environment:
                current_enter_environment = validate_enter_environment(val, current_enter_environment)

            if r_idx >= 2 and (c_idx - 1) in validate_col_enter_method:
                current_enter_method = validate_enter_method(val, current_enter_method)

    # 5. 设置最合适的列宽
    for col_idx in range(1, len(non_empty_col_indices) + 1):
        max_length = 0
        col_letter = get_column_letter(col_idx)
        for row_data in valid_data:
            if col_idx <= len(row_data) and row_data[col_idx - 1] is not None:
                text = str(row_data[col_idx - 1])
                length = sum(2 if ord(c) > 127 else 1 for c in text)
                max_length = max(max_length, length)
        adjusted_width = max(8, min(max_length * 1.1 + 2, 60))
        ws_new.column_dimensions[col_letter].width = adjusted_width

    # 6. 设置最合适的行高
    for r_idx in range(1, len(valid_data) + 1):
        max_lines = 1
        row_data = valid_data[r_idx - 1]
        for val in row_data:
            if val is not None and isinstance(val, str):
                lines = str(val).count('\n') + 1
                max_lines = max(max_lines, lines)
        adjusted_height = max(15, max_lines * 15)
        ws_new.row_dimensions[r_idx].height = adjusted_height

    # 7. 统计C列独立值的个数（标题行不纳入统计，排除特定行）
    # 原始C列对应 raw_data 中的索引 2（0-based）
    c_col_original_idx = 2  # 原始C列索引（0-based）

    unique_c_values = set()
    # 从 raw_data 中统计（保留原始行列结构）
    # 第0行是标题行，不纳入统计
    # 排除 A列="示例" 或 B列="集团2020版数据中台" 的行
    for r_idx in range(1, len(raw_data)):  # 从第1行开始（跳过标题行）
        row_data = raw_data[r_idx]

        # 检查排除条件
        a_val = str(row_data[0]).strip() if len(row_data) > 0 and row_data[0] is not None else ''
        b_val = str(row_data[1]).strip() if len(row_data) > 1 and row_data[1] is not None else ''

        if a_val == '示例' or b_val == '集团2020版数据中台':
            continue

        # 统计C列值
        if len(row_data) > c_col_original_idx and row_data[c_col_original_idx] is not None:
            c_val = str(row_data[c_col_original_idx]).strip()
            if c_val != '':
                unique_c_values.add(c_val)

    c_unique_count = len(unique_c_values)

    wb_new.save(output_path)
    wb_new.close()
    gc.collect()

    log(f"行数×列数 = {len(valid_data)-1}×{len(non_empty_col_indices)-1}")
    log(f"系统数 = {c_unique_count}")

    v_mainer = ""

    if current_enter_environment == 0:
        log("无入湖环境信息！", 1)
    elif current_enter_environment == 1:
        log("仅测试环境。")
    elif current_enter_environment == 2:
        log("仅生产环境。")
        v_mainer = "钱涌"
    elif current_enter_environment == 3:
        log("生产与测试环境都有。")
        v_mainer = r"钱涌|石啟"

    if current_enter_method == 0:
        log("无入湖方式信息！", 1)
    elif current_enter_method == 1:
        log("仅离线批量方式。")
    elif current_enter_method == 2:
        log("仅实时方式。")
        v_mainer = v_mainer.replace("钱涌","贺朝辉")
    elif current_enter_method == 3:
        log("离线与实时方式都有。")
        v_mainer = v_mainer + r"|贺朝辉"
    
    log(v_mainer)
    if is_system_all_right == 0:
        error_message = "系统信息有误"

    if is_database_all_right == 0:
        if error_message == "":
            error_message = "数据库信息有误"
        else:
            error_message = "|".join([error_message, "数据库信息有误"])
    
    if error_message != "":
        log(f"!WARNING! >> {error_message}")

def safe_replace(original_file, processed_file, max_retries=3):
    """
    安全替换原文件：先尝试直接替换，如果被占用则重试，
    仍失败则尝试重命名原文件为.bak再替换。
    """
    original_path = str(original_file)
    processed_path = str(processed_file)

    # 确保所有文件句柄已释放
    gc.collect()
    time.sleep(0.3)

    # 策略1: 尝试 os.replace()（原子替换）
    for attempt in range(max_retries):
        try:
            gc.collect()
            time.sleep(0.5)
            os.replace(processed_path, original_path)
            return True
        except PermissionError:
            if attempt < max_retries - 1:
                log(f"文件被占用，等待释放... ({attempt + 1}/{max_retries})", 1)
                time.sleep(1.5)
            else:
                break

    # 策略2: 重命名原文件为 .bak，再重命名新文件
    try:
        bak_path = original_path + '.bak'
        # 如果已存在旧的 .bak，先删除
        if os.path.exists(bak_path):
            os.remove(bak_path)

        os.rename(original_path, bak_path)
        os.rename(processed_path, original_path)

        # 尝试删除 .bak（可能仍被占用，但不影响结果）
        try:
            os.remove(bak_path)
        except Exception:
            pass

        return True
    except Exception as e:
        log(f"替换失败: {e}", 1)
        log(f"请手动关闭Excel后，将 {processed_file.name} 重命名为 {original_file.name}", 1)
        return False


def process_all_excel_in_dir(input_dir='.', output_dir=None, suffix='_processed'):
    """
    遍历指定目录，批量处理匹配正则表达式的Excel文件（只处理第一个sheet）。
    处理成功后：删除原文件，将_processed文件重命名为原文件名。
    """
    input_path = Path(input_dir)

    if output_dir is None:
        output_path = input_path
    else:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

    # 获取所有文件，先用正则过滤
    all_files = [f for f in input_path.iterdir() if f.is_file()]

    # 正则匹配文件名
    matched_files = [f for f in all_files if FILE_PATTERN.match(f.name)]

    if not matched_files:
        log(f"在 {input_path.absolute()} 目录下未找到匹配正则表达式的Excel文件")
        log(f"正则: (?i)^([a-z0-9]+\-\d{{6}}\-\d{{3}})_Fr[^\-]+\.xls[x]{{0,1}}$")
        return

    log(f"** 发现 {len(matched_files)} 个匹配文件，开始处理...")

    success_count = 0
    fail_count = 0

    for excel_file in matched_files:
        log("======== ======== ======== ======== ======== ======== ======== ======== ")
        # 跳过已处理的文件（避免循环处理）
        if suffix in excel_file.stem:
            log(f"跳过已处理文件: {excel_file.name}")
            continue

        output_file = output_path / f"{excel_file.stem}{suffix}{excel_file.suffix}"

        log(f"正在处理: {excel_file.name}")
        try:
            process_excel(str(excel_file), str(output_file))
            success_count += 1

            # 处理成功：安全替换原文件
            if safe_replace(excel_file, output_file):
                pass
                # log(f"已替换原文件: {excel_file.name}")

        except Exception as e:
            log(f"处理失败: {e}", 1)
            fail_count += 1
            # 清理可能生成的半成品文件
            if output_file.exists():
                try:
                    os.remove(str(output_file))
                    log(f"已清理半成品: {output_file.name}")
                except Exception:
                    pass

    log(f"** 处理完成: 成功 {success_count} 个, 失败 {fail_count} 个")
