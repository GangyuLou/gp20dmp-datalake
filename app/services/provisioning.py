"""开通事项判断：先解析需求，再判断是否已具备；多数已具备 → 不生成申请单。

- 没有任何独立的“仅开通”入口：必须先拿到需求行才知道要不要新建。
- 仅对「缺失」或用户勾选「需要申请」的项生成对应申请单。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel, Field

from app.builders import apply_docs
from app.models import RequirementRow

NO_SCHEMA_TYPES = {"mysql", "ob_mysql", "td_mysql", "mongo"}

KIND_LABELS = {
    "project": "项目空间（ods_{abbr}）",
    "datasource": "数据源",
    "network": "网络策略",
    "account": "只读账号",
    "metadata_task": "元数据采集任务",
}

# 需要生成哪类申请单
KIND_DOC = {
    "project": "project",
    "datasource": "datasource",
    "metadata_task": "datasource",
    "network": "network",
    "account": "account",
}


class ProvisionItem(BaseModel):
    key: str
    system_abbr: str = ""
    system_name: str = ""
    database_name: str = ""
    kind: str = ""
    label: str = ""
    status: str = "pending"  # ready | needed | pending
    reason: str = ""


class ProvisionResult(BaseModel):
    items: list[ProvisionItem] = Field(default_factory=list)
    kinds_by_abbr: dict[str, list[str]] = Field(default_factory=dict)

    def needed_kinds_map(self) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for abbr, kinds in self.kinds_by_abbr.items():
            if kinds:
                out[abbr] = set(kinds)
        return out


def required_field_labels(row: RequirementRow) -> list[tuple[str, str]]:
    fields = [
        ("生产主库ip:port", "main_address_prod"),
        ("生产备库或副本ip:port", "slave_address_prod"),
        ("生产database", "source_database_name"),
    ]
    db_type = row.source_database_type
    if db_type not in NO_SCHEMA_TYPES:
        fields.append(("生产schema", "source_schema_name"))
    fields += [
        ("生产建表user", "owner_user"),
        ("源端联系人", "source_contact"),
        ("需求提出人", "req_submitter"),
    ]
    return fields


def missing_fields_for(row: RequirementRow) -> list[str]:
    return [label for label, attr in required_field_labels(row) if not str(getattr(row, attr, "") or "").strip()]


def decide_provision(
    rows: list[RequirementRow],
    needed_overrides: dict[str, bool] | None = None,
) -> ProvisionResult:
    """根据需求行（enrich 后）判断每个系统/库的开通项状态。

    needed_overrides: {key: True/False} 用户对「是否需要申请」的显式开关。
    """
    needed_overrides = dict(needed_overrides or {})
    items: list[ProvisionItem] = []
    kinds_by_abbr: dict[str, list[str]] = {}

    def add_kind(abbr: str, doc_kind: str) -> None:
        kinds = kinds_by_abbr.setdefault(abbr, [])
        if doc_kind not in kinds:
            kinds.append(doc_kind)

    # 按系统聚合
    by_abbr: dict[str, list[RequirementRow]] = {}
    for row in rows:
        if row.excluded:
            continue
        abbr = (row.system_abbr_name or "").lower()
        if not abbr:
            continue
        by_abbr.setdefault(abbr, []).append(row)

    for abbr in sorted(by_abbr):
        group = by_abbr[abbr]
        sys_name = next((r.system_name for r in group if r.system_name), "")

        # ---- 项目空间 ----
        pkey = f"{abbr}||project"
        exists_vals = [r.project_exists for r in group if r.project_exists is not None]
        project_exists = True if any(v is True for v in exists_vals) else (
            False if exists_vals else None
        )
        ov = needed_overrides.get(pkey)
        if ov is True:
            p_status, p_reason = "needed", "已勾选需要申请项目空间"
        elif ov is False:
            p_status, p_reason = "ready", "已标记为已具备"
        elif project_exists is True:
            p_status, p_reason = "ready", f"项目空间 ods_{abbr} 已存在"
        elif project_exists is False:
            p_status, p_reason = "needed", f"未发现项目空间 ods_{abbr} / ods_{abbr}_secret_prod，需要申请"
        else:
            p_status, p_reason = "pending", "无法确认项目空间是否存在（ODPS 不可用），默认不申请"
        if p_status == "needed":
            add_kind(abbr, "project")
        items.append(
            ProvisionItem(
                key=pkey,
                system_abbr=abbr,
                system_name=sys_name,
                kind="project",
                label=KIND_LABELS["project"].format(abbr=abbr),
                status=p_status,
                reason=p_reason,
            )
        )

        # ---- 数据源 / 网络 / 只读账号 / 元数据采集任务（按系统 + 库）----
        dbs: dict[str, list[RequirementRow]] = {}
        for r in group:
            dbs.setdefault((r.source_database_name or "").strip().lower(), []).append(r)
        if not dbs:
            dbs[""] = group
        for db, db_rows in sorted(dbs.items()):
            covered = any(bool(getattr(r, "meta_matched", False)) for r in db_rows)
            for kind in ("datasource", "network", "account", "metadata_task"):
                key = f"{abbr}|{db}|{kind}"
                ov = needed_overrides.get(key)
                if ov is True:
                    status, reason = "needed", "已勾选需要申请"
                elif ov is False:
                    status, reason = "ready", "已标记为已具备"
                elif covered:
                    status, reason = "ready", "湖内元数据已覆盖该库，视为已具备"
                else:
                    status, reason = (
                        "pending",
                        "未匹配到湖内元数据，默认不申请；如确认是全新库，勾选「需要申请」后生成",
                    )
                if status == "needed":
                    add_kind(abbr, KIND_DOC[kind])
                label = KIND_LABELS[kind]
                if db:
                    label = f"{label}（{db}）"
                items.append(
                    ProvisionItem(
                        key=key,
                        system_abbr=abbr,
                        system_name=sys_name,
                        database_name=db,
                        kind=kind,
                        label=label,
                        status=status,
                        reason=reason,
                    )
                )

    return ProvisionResult(items=items, kinds_by_abbr=kinds_by_abbr)


def build_apply_docs(
    rows: list[RequirementRow],
    task_id: str,
    out_dir: Path,
    tickets: dict[str, str] | None = None,
    run_date: date | None = None,
    expected_date: str = "",
    account: str = "jtsjzt2020",
    kinds_by_abbr: dict[str, set[str]] | None = None,
) -> list[Path]:
    _ = task_id
    return apply_docs.build_apply_docs(
        rows,
        out_dir,
        tickets=tickets,
        run_date=run_date,
        expected_date=expected_date,
        account=account,
        kinds_by_abbr=kinds_by_abbr,
    )
