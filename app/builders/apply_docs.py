"""开通准备申请单草稿：只读账号、网络策略、环境申请单、数据源清单（对齐 demo 样例文本）。"""
from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable

import xlsxwriter

from app import config
from app.metadata import datasource
from app.models import RequirementRow

ADDRESS_RE = re.compile(r"([0-9A-Za-z_.\-]+)\s*:\s*(\d+)")
SHEET_ACCESS = "访问策略申请"
SHEET_ENV = "Dataworks&MC"

NETWORK_HEADERS = [
    "应用系统名称（必填）",
    "动作（必填）",
    "源地址（必填）",
    "目的地址（必填）",
    "目的端口（必填）",
    "端口服务说明（必填）",
    "方向（必填）",
    "协议（必填）",
    "时效（必填）",
    "会话超时时间(选填)",
    "备注",
]
ENV_HEADERS = [
    "序号",
    "dataworks project",
    "数据层",
    "源系统名称",
    "环境分类",
    "管理员(授权)",
    "所属系统",
    "系统所属机构",
    "模式",
    "备注",
    "计算资源",
    "存储资源",
    "odps计算单元CU名称",
    "odps任务云账号名称",
    "odps引擎名称",
]


def _write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
    return path


def _val(value: Any, placeholder: str = "待补充") -> str:
    s = str(value or "").strip()
    return s if s else placeholder


def _ticket(value: str) -> str:
    """工单号为提单后才会拿到的申请号：未登记时返回空，不写占位。"""
    return value.strip() if value and value.strip() else ""


def split_addresses(value: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if not value:
        return out
    for part in re.split(r"[,;，；、\s]+", str(value)):
        part = part.strip()
        if not part:
            continue
        m = ADDRESS_RE.search(part)
        if m:
            out.append((m.group(1), m.group(2)))
        elif ":" in part:
            ip, _, port = part.rpartition(":")
            if ip and port.isdigit():
                out.append((ip.strip(), port.strip()))
    return out


def host_lines(row: RequirementRow) -> list[str]:
    lines = []
    for field in ("main_address_prod", "slave_address_prod", "address_sit"):
        raw = str(getattr(row, field, "") or "").strip()
        if raw:
            lines.append(raw)
    return lines


def render_permission_sql(
    db_type: str, account: str, db: str, schema: str, owner: str
) -> str:
    t = config.tableinfo_db_type(db_type)
    fname = config.PERMISSION_TEMPLATE_FILES.get(t)
    if not fname:
        return (
            f"-- 未知数据库类型 {db_type}，请人工确认权限语句\n"
            f"-- 账号: {account} db: {db} schema: {schema} owner: {owner}\n"
        )
    path = config.PERMISSION_TEMPLATES_DIR / fname
    if not path.exists():
        return f"-- 缺少权限模板 {fname}\n"
    template = path.read_text(encoding="utf-8")
    return template.format(
        account=account,
        db=_val(db, "待补充"),
        schema=_val(schema, "待补充"),
        owner=_val(owner, "待补充"),
    )


def _expected_date(run_date: date | None, expected_date: str = "") -> str:
    if expected_date:
        return expected_date
    base = run_date or date.today()
    return (base + timedelta(days=3)).strftime("%Y-%m-%d")


def _group_by_req(rows: Iterable[RequirementRow]) -> dict[str, list[RequirementRow]]:
    groups: dict[str, list[RequirementRow]] = {}
    for row in rows:
        if row.excluded:
            continue
        groups.setdefault(row.req_no or "UNKNOWN", []).append(row)
    return groups


def _system_display(rows: list[RequirementRow]) -> str:
    names = sorted({_val(r.system_name) for r in rows})
    return "、".join(names)


def _abbr_display(rows: list[RequirementRow]) -> str:
    abbrs = sorted({(r.system_abbr_name or "").upper() for r in rows if r.system_abbr_name})
    return "、".join(abbrs)


def _write_readonly_account(
    req_no: str,
    rows: list[RequirementRow],
    out_dir: Path,
    tickets: dict[str, str],
    run_date: date | None,
    expected_date: str,
    account: str,
) -> list[Path]:
    paths: list[Path] = []
    by_type: dict[str, list[RequirementRow]] = {}
    for row in rows:
        by_type.setdefault(row.source_database_type, []).append(row)
    for db_type, items in sorted(by_type.items()):
        label = datasource.db_label(db_type)
        hosts: list[str] = []
        for item in items:
            for h in host_lines(item):
                if h not in hosts:
                    hosts.append(h)
        db_names = sorted({_val(i.source_database_name) for i in items})
        schemas = sorted({_val(i.source_schema_name) for i in items})
        owners = sorted({_val(i.owner_user) for i in items})
        text = (
            f"老师好！因数据湖需接入「{_system_display(items)}」（{_abbr_display(items)}），"
            f"请您协助提交变更，申请数据库权限，期望{_expected_date(run_date, expected_date)}前完成。\n"
            "\n"
            "一、数据库变更\n"
            f"申请在以下{label}数据库上创建只读账号{account}，口令：{config.PASSWORD_PLACEHOLDER}。\n"
            "\n"
            + "\n".join(hosts or ["待补充"])
            + "\n"
            f"database={','.join(db_names)}\n"
            f"schema={','.join(schemas)}\n"
            f"owner={','.join(owners)}\n"
            "\n"
            "分配权限脚本请参考附件\n"
            "\n"
            "以上，感谢！\n"
        )
        perm_ticket = _ticket(tickets.get("perm_ticket", ""))
        if perm_ticket:
            text += f"\n工单号：{perm_ticket}\n"
        paths.append(_write_text(out_dir / f"创建只读账号({label})--{req_no}.txt", text))

        sql_sections = []
        for item in items:
            sql_sections.append(
                f"-- 需求号: {item.req_no} 系统: {item.system_name} 表: {item.source_table_name}\n"
                + render_permission_sql(
                    db_type,
                    account,
                    item.source_database_name,
                    item.source_schema_name,
                    item.owner_user,
                )
            )
        sql_path = out_dir / f"权限分配_{config.tableinfo_db_type(db_type)}.sql"
        existing = sql_path.read_text(encoding="utf-8") if sql_path.exists() else ""
        content = "\n\n".join(sql_sections)
        if existing and content not in existing:
            content = existing.rstrip() + "\n\n" + content
        paths.append(_write_text(sql_path, content + "\n"))
    return paths


def _write_network_policy(
    req_no: str,
    rows: list[RequirementRow],
    out_dir: Path,
    tickets: dict[str, str],
) -> list[Path]:
    paths: list[Path] = []
    labels = sorted({datasource.db_label(r.source_database_type) for r in rows})
    net_ticket = _ticket(tickets.get("net_ticket", ""))
    text = (
        f"老师好！因数据湖需接入「{_system_display(rows)}」（{_abbr_display(rows)}）的"
        f"{'/'.join(labels)}数据库，请您协助在云门户下发网络策略，变更内容详见附件。\n"
        "\n"
        "以上，感谢！\n"
    )
    if net_ticket:
        text += f"\n工单号：{net_ticket}\n"
    paths.append(_write_text(out_dir / f"申请网络策略--{req_no}.txt", text))

    xlsx_path = out_dir / f"访问策略申请--{req_no}.xlsx"
    wb = xlsxwriter.Workbook(str(xlsx_path))
    ws = wb.add_worksheet(SHEET_ACCESS)
    ws.write_row(0, 0, NETWORK_HEADERS)
    r = 1
    seen = set()
    for row in rows:
        for field in ("main_address_prod", "slave_address_prod", "address_sit"):
            for ip, port in split_addresses(str(getattr(row, field, "") or "")):
                key = (ip, port)
                if key in seen:
                    continue
                seen.add(key)
                ws.write_row(
                    r,
                    0,
                    [
                        config.APP_SYSTEM_NAME,
                        "新增",
                        config.NET_SOURCE_ADDRESS,
                        ip,
                        port,
                        "数据入湖",
                        "单向",
                        "TCP",
                        "永久",
                        "",
                        net_ticket,
                    ],
                )
                r += 1
    wb.close()
    paths.append(xlsx_path)
    return paths


def _write_env_apply(
    req_no: str,
    rows: list[RequirementRow],
    out_dir: Path,
    tickets: dict[str, str],
    run_date: date | None,
    expected_date: str,
) -> list[Path]:
    paths: list[Path] = []
    abbrs = sorted({(r.system_abbr_name or "").lower() for r in rows if r.system_abbr_name})
    proj_ticket = _ticket(tickets.get("proj_ticket", ""))
    projects = [f"ods_{a}" for a in abbrs] or ["待补充"]
    text = (
        f"老师好！因数据湖需接入「{_system_display(rows)}」（{_abbr_display(rows)}），"
        "申请创建1个MaxCompute和1个Dataworks空间（复用入湖原先的quota组，不额外占用计算资源），"
        f"期望项目空间在{_expected_date(run_date, expected_date)}前建出，绑定资源组可择期进行。感谢！\n"
        "\n"
        f"项目名：{','.join(projects)}\n"
    )
    if proj_ticket:
        text += f"工单号：{proj_ticket}\n"
    paths.append(_write_text(out_dir / f"数据中台环境需求申请单--{req_no}.txt", text))

    xlsx_path = out_dir / f"数据中台环境需求申请单--{req_no}.xlsx"
    wb = xlsxwriter.Workbook(str(xlsx_path))
    ws = wb.add_worksheet(SHEET_ENV)
    ws.write_row(0, 0, ["命名规则", "数据层[_子公司简称]_CIMS源系统英文简称_环境分类[_Internal]"])
    ws.write_row(
        1,
        0,
        [
            "申请空间绑定以下资源组：\n"
            "一级资源组：\nnoprimary_daily_schedule\noneclick_prod_datax_schedule\n"
            "unimportant_merge_schedule\nunimportant_noprimary_schedule\n"
            "二级资源组：\noneclick_prod_datax_sync\nnoprimary_daily_datax_sync"
        ],
    )
    ws.write_row(2, 0, ENV_HEADERS)
    seen: set[str] = set()
    r = 4
    for row in rows:
        abbr = (row.system_abbr_name or "").lower()
        if not abbr or abbr in seen:
            continue
        seen.add(abbr)
        ws.write_row(
            r,
            0,
            [
                1,
                f"ods_{abbr}",
                "ods",
                _val(row.system_name),
                "生产环境",
                "gp20dmp_prod",
                config.APP_SYSTEM_NAME,
                "集团",
                "简单模式",
                "数据入湖，请允许周期调度",
                "绑定datalake_ods_normal",
                "1T",
                "datalake_ods_normal",
                f"ods_{abbr}",
                f"ods_{abbr}",
            ],
        )
        r += 1
    wb.close()
    paths.append(xlsx_path)
    return paths


def _type_note(db_type: str) -> str:
    t = config.tableinfo_db_type(db_type)
    if t == "ob_mysql":
        return "请申请特权。如无法连通，请协助联系数据库组。"
    if t in ("oceanbase", "ob"):
        return "请尝试默认口令。如无法连通，请协助联系数据库组。"
    if t in ("tdsql", "td_mysql", "tdsql_ms"):
        return (
            f"DBbridge IP {config.DBBRIDGE_IP} 需加入白名单"
            "（分布式加 CN+DN，集中式加 DN）。"
        )
    return ""


def _write_datasource_list(
    req_no: str,
    rows: list[RequirementRow],
    out_dir: Path,
    tickets: dict[str, str],
    account: str,
) -> list[Path]:
    perm = _ticket(tickets.get("perm_ticket", ""))
    net = _ticket(tickets.get("net_ticket", ""))
    proj = _ticket(tickets.get("proj_ticket", ""))
    remark_parts = []
    if perm:
        remark_parts.append(f"数据库权限申请{perm}")
    if net:
        remark_parts.append(f"网络策略申请{net}")
    if proj:
        remark_parts.append(f"项目空间申请{proj}")
    remark = "，".join(remark_parts)
    lines = [f"# 新增数据源清单 -- {req_no}", ""]
    seen: set[str] = set()
    for row in rows:
        abbr = (row.system_abbr_name or "").lower()
        db_type = row.source_database_type
        db_part, cluster = datasource.split_ob_value(row.source_database_name)
        meta_name = datasource.metadata_datasource_name(
            db_type, abbr, row.source_database_name, cluster
        )
        lake_name = datasource.lake_datasource_name(
            db_type, row.source_database_name, row.source_schema_name
        )
        if meta_name in seen:
            continue
        seen.add(meta_name)
        addr = row.main_address_prod or row.slave_address_prod
        url = datasource.jdbc_url(db_type, addr, row.source_database_name)
        ob_account = datasource.datasource_account(db_type, row.source_database_name, account)
        note = _type_note(db_type)
        lines += [
            f"## {_val(row.system_name)}（ods_{abbr}）",
            "",
            f"### 一 ods_db_metadata 创建数据源",
            f"数据源名：{meta_name}",
            f"JDBC URL：{url}",
            f"账号：{ob_account}",
            f"口令：{config.PASSWORD_PLACEHOLDER}",
        ]
        if remark:
            lines.append(f"备注：{remark}")
        if note:
            lines.append(f"提示：{note}")
        third_title = f"### 三 ods_{abbr} 创建数据源" + (
            f"（项目空间申请{proj}）" if proj else ""
        )
        lines += [
            "",
            "### 二 部署元数据接入任务",
            "",
            third_title,
            f"数据源名：{lake_name}",
            f"JDBC URL：{url}",
            f"账号：{ob_account}",
            f"口令：{config.PASSWORD_PLACEHOLDER}",
        ]
        if remark:
            lines.append(f"备注：{remark}")
        if note:
            lines.append(f"提示：{note}")
        lines.append("")
    return [_write_text(out_dir / f"创建数据源清单--{req_no}.md", "\n".join(lines))]


ALL_DOC_KINDS = {"account", "network", "project", "datasource"}


def build_apply_docs(
    rows: list[RequirementRow],
    out_dir: Path,
    tickets: dict[str, str] | None = None,
    run_date: date | None = None,
    expected_date: str = "",
    account: str = config.DEFAULT_READONLY_ACCOUNT,
    kinds_by_abbr: dict[str, set[str]] | None = None,
) -> list[Path]:
    """按需生成开通申请单：kinds_by_abbr 为空时不生成任何文件（多数数据源已具备）。

    kinds_by_abbr: {系统英文简称小写: {"account","network","project","datasource"}}
    传 None 表示兼容旧行为（全部生成）。
    """
    if kinds_by_abbr is not None and not kinds_by_abbr:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    tickets = {
        "perm_ticket": (tickets or {}).get("perm_ticket", ""),
        "net_ticket": (tickets or {}).get("net_ticket", ""),
        "proj_ticket": (tickets or {}).get("proj_ticket", ""),
    }
    paths: list[Path] = []
    for req_no, items in sorted(_group_by_req(rows).items()):
        if kinds_by_abbr is not None:
            abbr = (items[0].system_abbr_name or "").lower()
            kinds = set(kinds_by_abbr.get(abbr) or set())
        else:
            kinds = set(ALL_DOC_KINDS)
        if not kinds:
            continue
        if "account" in kinds:
            paths += _write_readonly_account(
                req_no, items, out_dir, tickets, run_date, expected_date, account
            )
        if "network" in kinds:
            paths += _write_network_policy(req_no, items, out_dir, tickets)
        if "project" in kinds:
            paths += _write_env_apply(req_no, items, out_dir, tickets, run_date, expected_date)
        if "datasource" in kinds:
            paths += _write_datasource_list(req_no, items, out_dir, tickets, account)
    return paths
