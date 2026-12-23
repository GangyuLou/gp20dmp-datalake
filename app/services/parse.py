"""需求 Excel 解析：宽松识别需求号、表头关键字映射、清洗与推定（不丢行）。

parse_files(files) -> ParseResult(rows, skipped, file_errors)
行是否参与后续流程由 validate/pipeline 依据 structural_errors / filter_reason 判定，
行本身始终保留，保证总表能看到全部需求行。
"""
from __future__ import annotations

import hashlib
import math
import re
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, Field

from app import config
from app.models import RequirementRow


class ParseError(RuntimeError):
    pass


class ParseResult(BaseModel):
    rows: list[RequirementRow] = Field(default_factory=list)
    skipped: list[dict[str, Any]] = Field(default_factory=list)
    file_errors: list[dict[str, Any]] = Field(default_factory=list)


SUPPORTED_DB_TYPES = {
    "oracle",
    "mysql",
    "db2",
    "dm",
    "oceanbase",
    "ob_mysql",
    "tdsql",
    "tdsql_ms",
    "pg",
    "gaussdb",
    "mongo",
    "clickhouse",
    "adb",
    "sqlserver",
}

REQ_NO_IN_NAME = re.compile(r"([a-z0-9]+-\d{6}-\d{3})", re.IGNORECASE)


def compute_doc_hash(files: list[Path]) -> str:
    h = hashlib.sha256()
    for f in sorted(files, key=lambda p: p.name):
        h.update(f.name.encode("utf-8"))
        h.update(f.read_bytes())
    return h.hexdigest()


def _extract_safe(zip_path: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if not (info.flag_bits & 0x800):
                try:
                    name = name.encode("cp437").decode("gbk")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            base = Path(name).name
            if not base or base.startswith(".") or base.startswith("~$"):
                continue
            if "__MACOSX" in name:
                continue
            target = (dest / base).resolve()
            if root not in target.parents:
                continue
            target.write_bytes(zf.read(info))


def collect_input_files(input_dir: Path) -> list[Path]:
    extracted = input_dir / "extracted"
    extracted.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for p in sorted(input_dir.iterdir()):
        if not p.is_file() or p.name.startswith(".") or p.name.startswith("~$"):
            continue
        suffix = p.suffix.lower()
        if suffix in (".xlsx", ".xls"):
            files.append(p)
        elif suffix == ".zip":
            try:
                _extract_safe(p, extracted)
            except zipfile.BadZipFile:
                continue
    for p in sorted(extracted.rglob("*")):
        if p.is_file() and not p.name.startswith(".") and not p.name.startswith("~$"):
            if p.suffix.lower() in (".xlsx", ".xls"):
                files.append(p)
    return files


def _clean_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer():
            return str(int(value))
        return str(value)
    if isinstance(value, int):
        return str(value)
    s = re.sub(r"\s+", "", str(value))
    if s.lower() == "nan":
        return ""
    return s


def _repair_xlsx(path: Path) -> Path:
    out_dir = Path(tempfile.mkdtemp(prefix="xlsx_fix_"))
    out = out_dir / path.name
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.endswith(".xml"):
                text = data.decode("utf-8", errors="ignore")
                text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
                data = text.encode("utf-8")
            zout.writestr(item, data)
    return out


def _read_first_sheet(path: Path) -> list[list[str]]:
    errors: list[Exception] = []
    if path.suffix.lower() == ".xls":
        raise ParseError(
            f"{path.name} 为 .xls 旧格式，无法读取；请另存为 .xlsx 后重新上传（其他文件不受影响）"
        )
    for kwargs in ({"data_only": True, "read_only": True}, {"data_only": True}):
        try:
            wb = load_workbook(path, **kwargs)
            try:
                ws = wb[wb.sheetnames[0]]
                rows = [list(r) for r in ws.iter_rows(values_only=True)]
            finally:
                wb.close()
            return [[_clean_cell(c) for c in row] for row in rows]
        except InvalidFileException as exc:
            raise ParseError(f"无法读取 {path.name}: {exc}") from exc
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    try:
        repaired = _repair_xlsx(path)
        wb = load_workbook(repaired, data_only=True)
        try:
            ws = wb[wb.sheetnames[0]]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
        return [[_clean_cell(c) for c in row] for row in rows]
    except Exception as exc:  # noqa: BLE001
        errors.append(exc)
    raise ParseError(f"无法读取 {path.name}: {errors[-1]}")


def _find_header_row(rows: list[list[str]]) -> int:
    keywords = ("cims英文简称", "源表名", "入湖环境", "入湖方式", "数据库类型", "cims源系统中文名")
    best_idx, best_hits = -1, 0
    for i, row in enumerate(rows[:20]):
        text = "".join(str(c).lower() for c in row)
        hits = sum(1 for kw in keywords if kw in text)
        if hits > best_hits:
            best_idx, best_hits = i, hits
    if best_hits < 2:
        raise ParseError("未找到需求表头行（需包含 CIMS英文简称/源表名/入湖环境/入湖方式 等列）")
    return best_idx


def _map_headers(header: list[str]) -> list[tuple[int, str]]:
    mapping: list[tuple[int, str]] = []
    used_fields: set[str] = set()
    for idx, cell in enumerate(header):
        text = str(cell).lower()
        if not text:
            continue
        for kw, field in config.HEADER_KEYWORDS:
            if kw in text:
                if field in used_fields and field not in ("time_column_name",):
                    break
                mapping.append((idx, field))
                used_fields.add(field)
                break
    return mapping


def parse_environment(value: str) -> int:
    v = str(value or "")
    if "生产测试" in v:
        return 3
    if "生产" in v:
        return 1
    if "测试" in v:
        return 2
    return 0


def filter_reason(row: RequirementRow) -> str:
    if not row.source_table_name:
        return "源表名为空，未参与本次入湖"
    if "离线" not in (row.method or "").lower():
        return f"入湖方式为「{row.method or '空'}」而非离线，未参与本次入湖（可在总表改为离线后重新生成）"
    if row.environment not in (1, 3):
        env_text = {2: "测试", 0: "空"}.get(row.environment, str(row.environment))
        return f"入湖环境为「{env_text}」，未参与本次入湖（可在总表改为生产/生产测试后重新生成）"
    return ""


def structural_errors(row: RequirementRow) -> list[str]:
    """结构性缺口（导致无法确定去哪个湖内项目/表）。"""
    errs: list[str] = []
    if not row.system_abbr_name:
        errs.append("CIMS英文简称缺失，无法确定湖内项目")
    if not row.source_database_type:
        errs.append("数据库类型缺失")
    elif row.source_database_type not in SUPPORTED_DB_TYPES:
        errs.append(f"数据库类型无法识别: {row.source_database_type}（可在总表重新选择）")
    if not row.source_table_name:
        errs.append("源表名缺失")
    return errs


def refresh_structural_errors(row: RequirementRow) -> RequirementRow:
    """重算结构性错误（保留非结构性历史错误）。"""
    row.row_errors = structural_errors(row)
    return row


def _dedupe(messages: list[str]) -> list[str]:
    out: list[str] = []
    for m in messages:
        if m and m not in out:
            out.append(m)
    return out


def _build_row(
    req_no: str,
    file_name: str,
    header_map: list[tuple[int, str]],
    cells: list[str],
    file_assumptions: list[str],
    row_no: int,
    sheet: str = "",
) -> RequirementRow:
    row = RequirementRow(
        req_no=req_no,
        source_file=file_name,
        source_sheet=sheet,
        source_row_no=row_no,
        assumptions=list(file_assumptions),
    )
    env_raw = ""
    method_raw = ""
    for idx, field in header_map:
        raw = cells[idx] if idx < len(cells) else ""
        if field == "environment":
            env_raw = raw
        elif field == "method":
            method_raw = raw
        if raw == "":
            continue
        if field == "system_abbr_name":
            row.system_abbr_name = raw.lower()
        elif field == "system_name":
            row.system_name = raw
        elif field == "environment":
            pass  # handled below
        elif field == "method":
            pass  # handled below
        elif field == "source_database_type":
            mapped = config.normalize_parse_db_type(raw)
            row.source_database_type = mapped or raw.lower()
        elif field == "remark":
            row.remark = raw.replace("'", " ")
        elif field == "time_column_name":
            if not row.time_column_name:
                row.time_column_name = raw
        elif field == "increment_condition":
            row.increment_condition = raw
            if not row.time_column_name:
                row.time_column_name = raw
        else:
            setattr(row, field, raw)

    # 入湖环境：空/无法识别 → 推定生产
    env = parse_environment(env_raw)
    if env == 0:
        row.environment = config.DEFAULT_ENVIRONMENT
        row.assumptions.append(
            "入湖环境为空或无法识别，按「生产」推定" if env_raw else "入湖环境为空，按「生产」推定"
        )
    else:
        row.environment = env

    # 入湖方式：空 → 推定离线
    if not method_raw:
        row.method = config.DEFAULT_METHOD
        row.assumptions.append("入湖方式为空，按「离线」推定")
    else:
        row.method = method_raw.lower()

    row.assumptions = _dedupe(row.assumptions)
    row.override_key = f"{row.req_no}|{row.system_abbr_name}|{row.source_table_name}".lower()
    return row


def _row_has_content(row: RequirementRow) -> bool:
    fields = (
        row.system_name,
        row.system_abbr_name,
        row.source_database_type,
        row.source_database_name,
        row.source_schema_name,
        row.source_table_name,
        row.method,
    )
    return any(str(v).strip() for v in fields)


def _resolve_req_no(path: Path, fallback_seq: int, run_date: date) -> tuple[str, list[str]]:
    m = config.FILENAME_RE.match(path.name)
    if m:
        return m.group(1), []
    m2 = REQ_NO_IN_NAME.search(path.stem)
    if m2:
        return m2.group(1).lower(), ["文件名不符合命名规则，已从文件名提取需求号"]
    placeholder = f"REQ-{run_date.strftime('%Y%m%d')}-{fallback_seq:02d}"
    return placeholder, [f"文件名未包含需求号，已按 {placeholder} 推定"]


def parse_file(path: Path, run_date: date | None = None, fallback_seq: int = 1) -> ParseResult:
    result = ParseResult()
    run_date = run_date or date.today()
    req_no, file_assumptions = _resolve_req_no(path, fallback_seq, run_date)
    try:
        raw_rows = _read_first_sheet(path)
    except ParseError as exc:
        result.file_errors.append({"file": path.name, "error": str(exc)})
        result.skipped.append({"file": path.name, "reason": str(exc)})
        return result
    if not raw_rows:
        result.file_errors.append({"file": path.name, "error": "空文件"})
        result.skipped.append({"file": path.name, "reason": "空文件"})
        return result

    # 跳过示例行，同时保留 Excel 行号
    cleaned: list[tuple[int, list[str]]] = []
    for idx, r in enumerate(raw_rows):
        text = "".join(r)
        if "示例" in text or "集团2020版数据中台" in text:
            continue
        cleaned.append((idx, r))
    if not cleaned:
        return result

    header_pos, header_idx = 0, 0
    best_hits = 0
    keywords = ("cims英文简称", "源表名", "入湖环境", "入湖方式", "数据库类型", "cims源系统中文名")
    for pos, (_, row) in enumerate(cleaned[:20]):
        text = "".join(str(c).lower() for c in row)
        hits = sum(1 for kw in keywords if kw in text)
        if hits > best_hits:
            best_hits = hits
            header_pos = pos
            header_idx = pos
    if best_hits < 2:
        result.file_errors.append({"file": path.name, "error": "未找到需求表头行（需包含 CIMS英文简称/源表名/入湖环境/入湖方式 等列）"})
        result.skipped.append({"file": path.name, "reason": "未找到需求表头行"})
        return result

    header = cleaned[header_idx][1]
    data_rows = cleaned[header_idx + 1 :]
    header_map = _map_headers(header)
    if not header_map:
        result.file_errors.append({"file": path.name, "error": "表头未匹配到任何需求字段"})
        result.skipped.append({"file": path.name, "reason": "表头未匹配到任何需求字段"})
        return result

    for orig_idx, cells in data_rows:
        row = _build_row(
            req_no,
            path.name,
            header_map,
            cells,
            file_assumptions,
            orig_idx + 1,
        )
        if not _row_has_content(row):
            continue
        refresh_structural_errors(row)
        result.rows.append(row)
    return result


def parse_files(files: list[Path], run_date: date | None = None) -> ParseResult:
    merged = ParseResult()
    run_date = run_date or date.today()
    for seq, path in enumerate(files, start=1):
        res = parse_file(path, run_date=run_date, fallback_seq=seq)
        merged.rows.extend(res.rows)
        merged.skipped.extend(res.skipped)
        merged.file_errors.extend(res.file_errors)
    merged.rows.sort(key=lambda r: (r.req_no, r.system_abbr_name, r.source_table_name))
    return merged
