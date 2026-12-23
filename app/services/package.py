"""package 阶段：交付包目录（00 操作指引 / 01 开通申请 / 02 建表与视图 / 03 DataWorks包 / 04 工单文案 / 05 待处理清单）。

内部产物格式（DDL / DI 节点 / zip 内 XML / 工单话术 / docx）继续对齐 demo 契约。
"""
from __future__ import annotations

import hashlib
import json
import shutil
from collections import OrderedDict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app import config
from app.builders import docx_builder, odps_task, table_ddl, view_ddl, zip_builder
from app.models import PlanRow, TableCfgRow

DI_TOKENS = ("日DI", "月DI", "增量DI", "小时DI", "全量DI")


class PackageInputError(RuntimeError):
    def __init__(self, items: list[dict[str, Any]]):
        super().__init__("package 输入存在无效配置行")
        self.items = items


class PackageResult(BaseModel):
    project_name: str
    ver: str
    output_dir: str
    bundle_zip: str
    files: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    guide_path: str = ""
    skipped_path: str = ""


def validate_cfg_rows(cfg_rows: list[TableCfgRow]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for cfg in cfg_rows:
        plan = cfg.plan or ""
        has_work = "建表" in plan or "视图" in plan or "DI" in plan
        if has_work and not table_ddl.lake_table_name(cfg):
            items.append(
                {
                    "row_key": f"{cfg.system_info}|{cfg.table_name}".lower(),
                    "messages": [f"数据库类型 {cfg.database_type} 无湖内表名规则"],
                }
            )
    return items


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_table_work(cfg: TableCfgRow) -> bool:
    plan = cfg.plan or ""
    return "建表" in plan or "视图" in plan or "DI" in plan


def _estimated_storage_gb(cfg: TableCfgRow) -> float:
    if "建表" not in (cfg.plan or ""):
        return 0.0
    return float(cfg.average_physical_gb or 0.0)


def normalize_cfg_rows(cfg_rows: list[TableCfgRow]) -> list[TableCfgRow]:
    lines = sorted({r.to_line() for r in cfg_rows})
    return [TableCfgRow.from_line(line) for line in lines]


def _project_xml_text() -> str:
    path = config.PROJECT_XML_TEMPLATE
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return (
        '<Project dmObjectType="PROJECT" dmObjectUuid="6d0e81a6-a754-4ec3-aa57-8e4618fea3f2" '
        'name="ods_gp19edamp_sit" owner="5254033026945094004" '
        'uniqueKey="6d0e81a6-a754-4ec3-aa57-8e4618fea3f2"/>'
    )


def _copy_apply_dir(apply_dir: Path | None, target: Path) -> list[str]:
    names: list[str] = []
    if not apply_dir or not apply_dir.exists():
        return names
    for src in sorted(apply_dir.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(apply_dir).as_posix()
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        names.append(rel)
    return names


def _build_guide(
    ver: str,
    system_cn_list: list[str],
    table_count: int,
    create_count: int,
    view_count: int,
    di_count: int,
    total_capacity: float,
    apply_files: list[str],
    counts: dict[str, int],
    skipped_rows: list[dict[str, Any]],
    warnings: list[str],
) -> str:
    lines: list[str] = [f"# 入湖交付操作指引（{ver}）", ""]
    lines += [
        "## 本次范围",
        f"- 系统：{'、'.join(system_cn_list) if system_cn_list else '（无）'}（{len(system_cn_list)} 个）",
        f"- 表：{table_count} 张（建表 {create_count}，视图 {view_count}，DI {di_count}）",
        f"- 预估容量：{total_capacity:.1f} GB",
        f"- 系统推定：{counts.get('assumed', 0)} 项；未生成：{counts.get('skipped', 0)} 行",
        "",
        "## 操作步骤",
        "",
    ]
    if apply_files:
        lines.append("1. 【开通申请】本次有需要新建/申请的开通项，请使用 `01_开通申请/` 下的文件提交工单：")
        for name in apply_files:
            lines.append(f"   - `{name}`")
        lines.append("   - 工单号在提交工单后才会生成，无需预先填写；拿到工单号后可回到任务页登记（会追加到对应文案末尾）。")
    else:
        lines.append("1. 【开通申请】本次无需申请开通（数据源 / 项目空间 / 网络 / 账号 / 元数据采集任务均已具备）。")
    lines += [
        "2. 【DataWorks 导入】将 `03_DataWorks包/` 下的项目 zip 导入对应 DataWorks 项目空间。",
        f"3. 【建表与视图】执行 `02_建表与视图/建表与视图_{ver}.sql`（如尚未由建表流程执行）。",
        "4. 【核对节点与待办】参考 `04_工单文案/`：工单话术、待办提醒、变更说明（docx）；在 DataWorks 核对 DI 节点与补数待办。",
        "5. 【归档】处理完成后归档本交付包（manifest.json 记录了文件清单与校验值）。",
        "",
    ]
    if skipped_rows:
        lines += [
            "## 未生成行",
            "",
            f"有 {len(skipped_rows)} 行未进入本次交付包，详见 `05_待处理清单.md`；修正后可回到任务页重新生成。",
            "",
        ]
    if warnings:
        lines += ["## 提示", ""]
        lines += [f"- {w}" for w in warnings]
        lines.append("")
    return "\n".join(lines)


def _build_skipped_md(ver: str, skipped_rows: list[dict[str, Any]]) -> str:
    lines = [f"# 待处理清单（{ver}）", "", "以下需求行未进入本次交付包：", ""]
    lines.append("| 需求号 | 系统 | 源表 | 原因 | 建议 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for item in skipped_rows:
        lines.append(
            "| {req} | {sys} | {tbl} | {reason} | {suggest} |".format(
                req=str(item.get("req_no") or ""),
                sys=str(item.get("system_abbr_name") or ""),
                tbl=str(item.get("source_table_name") or ""),
                reason=str(item.get("reason") or "").replace("|", "/"),
                suggest=str(item.get("suggest") or "核对字段后在任务页修改并重新生成").replace("|", "/"),
            )
        )
    lines.append("")
    return "\n".join(lines)


def package(
    cfg_rows: list[TableCfgRow],
    out_dir: Path,
    run_time: datetime,
    tables_cfg_sha256: str,
    plan_rows: list[PlanRow] | None = None,
    input_files: list[Path] | None = None,
    warnings: list[str] | None = None,
    enable_docx: bool = True,
    apply_dir: Path | None = None,
    skipped_rows: list[dict[str, Any]] | None = None,
    cfg_source: str = "direct",
    counts_override: dict[str, int] | None = None,
) -> PackageResult:
    invalid = validate_cfg_rows(cfg_rows)
    if invalid:
        raise PackageInputError(invalid)

    warnings = list(warnings or [])
    skipped_rows = list(skipped_rows or [])
    run_date: date = run_time.date()
    ver = run_time.strftime("%Y%m%d%H%M%S")
    project_name = run_time.strftime("%Y%m%d_%H_%M_%S")

    deliver = out_dir / "deliver"
    if deliver.exists():
        shutil.rmtree(deliver)
    sql_dir = deliver / "02_建表与视图"
    zip_dir = deliver / "03_DataWorks包"
    text_dir = deliver / "04_工单文案"
    apply_out = deliver / "01_开通申请"
    for d in (sql_dir, zip_dir, text_dir):
        d.mkdir(parents=True, exist_ok=True)

    cfgs = normalize_cfg_rows(cfg_rows)

    create_ddls: list[str] = []
    view_ddls: list[str] = []
    di_flows: "OrderedDict[tuple[str, str], list[str]]" = OrderedDict()
    merge_flows: "OrderedDict[tuple[str, str], list[str]]" = OrderedDict()
    full_flows: "OrderedDict[str, list[str]]" = OrderedDict()
    notice_list: list[str] = []

    for cfg in cfgs:
        plan = cfg.plan or ""
        fixed = table_ddl.system_names(cfg)[1]
        flow = odps_task.get_flow_name(cfg)
        if "建表" in plan:
            create_ddls.append(table_ddl.build_table_ddl(cfg))
        if "视图" in plan:
            view_ddls.append(view_ddl.build_view_ddl(cfg))
        if any(k in plan for k in ("日DI", "月DI", "增量DI", "小时DI")):
            di_flows.setdefault((fixed, flow), []).append(odps_task.get_di_str(cfg, run_date))
        if "增量DI" in plan or "小时DI" in plan:
            merge_flows.setdefault((fixed, flow), []).append(
                odps_task.get_odpssql_str(cfg, run_date)
            )
        if "全量DI" in plan:
            if config.ENABLE_FULL_DI:
                full_flows.setdefault(fixed, []).append(odps_task.get_all_flow_str(cfg, run_date))
            else:
                warnings.append(f"全量DI 流程默认关闭，已跳过: {cfg.database_name}.{cfg.table_name}")
        if (cfg.notice or "") != "":
            notice_list.append(odps_task.get_notice_str(cfg))

    sql_path = sql_dir / f"建表与视图_{ver}.sql"
    sql_text = "".join(create_ddls) + "\n" + "".join(view_ddls)
    sql_path.write_text(sql_text, encoding="utf-8", newline="\n")

    systems: "OrderedDict[str, list[str]]" = OrderedDict()
    for fixed, flow in di_flows:
        systems.setdefault(fixed, [])
        if flow not in systems[fixed]:
            systems[fixed].append(flow)
    for fixed, flow in merge_flows:
        systems.setdefault(fixed, [])
        if flow not in systems[fixed]:
            systems[fixed].append(flow)
    for fixed in full_flows:
        systems.setdefault(fixed, [])

    for fixed, flows in systems.items():
        files: dict[str, str] = {"project.xml": _project_xml_text()}
        for flow in flows:
            di_nodes = di_flows.get((fixed, flow)) or []
            merge_nodes = merge_flows.get((fixed, flow)) or []
            if di_nodes:
                files[f"src/workflows/BUSINESS_{flow}/workflow.xml"] = odps_task.get_xml_str(
                    "\n".join(di_nodes), flow, seed=f"{fixed}|{flow}"
                )
            if merge_nodes:
                files[f"src/workflows/BUSINESS_{flow}_merge/workflow.xml"] = (
                    odps_task.get_xml_str(
                        "\n".join(merge_nodes), flow + "_merge", seed=f"{fixed}|{flow}_merge"
                    )
                )
        if full_flows.get(fixed):
            files[f"src/workflows/BUSINESS_全量_{fixed}/workflow.xml"] = "\n".join(
                full_flows[fixed]
            )
        zip_builder.write_zip(zip_dir / f"ods_{fixed}__{ver}.zip", files)

    apply_files = _copy_apply_dir(apply_dir, apply_out)
    if not apply_files and apply_out.exists():
        shutil.rmtree(apply_out, ignore_errors=True)

    if enable_docx:
        docs_plan = plan_rows if plan_rows is not None else []
        docx_builder.build_docx(
            docs_plan,
            cfgs,
            text_dir / f"变更说明_{ver}.docx",
            ver,
        )

    system_cn_list: list[str] = []
    table_count = 0
    total_capacity = 0.0
    for cfg in cfgs:
        if not _has_table_work(cfg):
            continue
        table_count += 1
        total_capacity += _estimated_storage_gb(cfg)
        name = cfg.system_chinese_name or ""
        if name and name not in system_cn_list:
            system_cn_list.append(name)

    order_text = ""
    if system_cn_list:
        names = "、".join(system_cn_list)
        n = len(system_cn_list)
        if total_capacity >= 1:
            capacity_text = f"占用容量 {total_capacity:.1f} GB。"
        else:
            capacity_text = "占用容量小于 1.0 GB。"
        order_text = (
            f"请实施数据入湖。本次涉及{names}等 {n} 个系统，共计 {table_count} 张表。"
            f"预计稳定运行一个月后，{capacity_text}"
        )
    work_order_path = text_dir / f"工单话术_{ver}.txt"
    work_order_path.write_text(order_text, encoding="utf-8", newline="\n")

    todo_path = text_dir / f"待办提醒_{ver}.txt"
    todo_path.write_text("\n".join(notice_list), encoding="utf-8", newline="\n")

    counts = {"ok": 0, "assumed": 0, "skipped": 0, "edited": 0}
    for p in plan_rows or []:
        st = getattr(p, "state", "ok") or "ok"
        if st in counts:
            counts[st] += 1
    if skipped_rows:
        counts["skipped"] = max(counts["skipped"], len(skipped_rows))
    if counts_override:
        for k in ("ok", "assumed", "skipped", "edited"):
            if k in counts_override:
                counts[k] = int(counts_override[k])

    create_count = len(create_ddls)
    view_count = len(view_ddls)
    di_count = sum(len(v) for v in di_flows.values()) + sum(len(v) for v in merge_flows.values())

    guide_path = deliver / "00_操作指引.md"
    guide_path.write_text(
        _build_guide(
            ver,
            system_cn_list,
            table_count,
            create_count,
            view_count,
            di_count,
            total_capacity,
            apply_files,
            counts,
            skipped_rows,
            warnings,
        ),
        encoding="utf-8",
        newline="\n",
    )

    skipped_path = ""
    if skipped_rows:
        sp = deliver / "05_待处理清单.md"
        sp.write_text(_build_skipped_md(ver, skipped_rows), encoding="utf-8", newline="\n")
        skipped_path = str(sp)

    manifest_files = []
    for p in sorted(deliver.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            rel = p.relative_to(deliver).as_posix()
            manifest_files.append({"path": rel, "sha256": _sha256_file(p)})
    manifest = {
        "ver": ver,
        "tables_cfg_sha256": tables_cfg_sha256,
        "cfg_source": cfg_source,
        "counts": counts,
        "files": manifest_files,
        "warnings": warnings,
    }
    (deliver / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 交付包 zip 只是 deliver 的打包副本（下载时也可即时重打，保证工单号等小更新立即生效）
    first_req = ""
    if plan_rows:
        first_req = next((p.req_no for p in plan_rows if p.req_no), "") or ""
    prefix = f"交付包_{first_req}_" if first_req else "交付包_"
    bundle_files: dict[str, bytes] = {}
    for p in sorted(deliver.rglob("*")):
        if p.is_file():
            bundle_files[p.relative_to(deliver).as_posix()] = p.read_bytes()
    bundle_zip = zip_builder.write_zip(out_dir / f"{prefix}{ver}.zip", bundle_files)

    return PackageResult(
        project_name=project_name,
        ver=ver,
        output_dir=str(deliver),
        bundle_zip=str(bundle_zip),
        files=[m["path"] for m in manifest_files],
        warnings=warnings,
        guide_path=str(guide_path),
        skipped_path=skipped_path,
    )
