"""validate 阶段：校验 + 自动推定（不阻断）。

- 项目空间不存在 → assumed（继续生成，按需只生成环境申请单）
- 生产 database 白名单未命中 → 先模糊匹配，仍无则采用小写原值 assumed
- ODPS 查询失败 → 记 warning / assumed，不阻断整个任务
"""
from __future__ import annotations

import difflib
from typing import Any

from pydantic import BaseModel, Field

from app.metadata.provider import BaseProvider, OdpsError
from app.models import RequirementRow


class ValidateResult(BaseModel):
    rows: list[RequirementRow] = Field(default_factory=list)
    task_errors: list[str] = Field(default_factory=list)


def infer_owners(environment: int, method: str) -> str:
    owners: list[str] = []
    if environment == 2:
        owners = ["钱涌"]
    elif environment == 3:
        owners = ["钱涌", "石啟"]
    m = (method or "").lower()
    method_code = 1
    if "增量" in m:
        method_code = 2
    elif "实时" in m:
        method_code = 3
    if method_code == 2:
        owners = ["贺朝辉" if o == "钱涌" else o for o in owners]
    elif method_code == 3:
        if "贺朝辉" not in owners:
            owners.append("贺朝辉")
    return "|".join(owners)


def _add_assumption(row: RequirementRow, message: str) -> None:
    if message not in row.assumptions:
        row.assumptions = list(row.assumptions) + [message]


def _fuzzy_db_match(whitelist: list[tuple[str, str]], row: RequirementRow) -> str:
    cell = (row.source_database_name or "").strip().lower()
    if not cell:
        return ""
    system = (row.system_abbr_name or row.system_name).strip().lower()
    matched = sorted(
        {
            db.strip().lower()
            for sys, db in whitelist
            if db and db.strip().lower() and db.strip().lower() in cell
        },
        key=len,
        reverse=True,
    )
    if not matched:
        return ""
    # 同系统的优先；没有同系统记录时取全局最长匹配
    owned = sorted(
        {
            db.strip().lower()
            for sys, db in whitelist
            if sys.strip().lower() == system and db.strip().lower() in cell
        },
        key=len,
        reverse=True,
    )
    return (owned or matched)[0]


def validate(rows: list[RequirementRow], provider: BaseProvider) -> ValidateResult:
    result = ValidateResult(rows=[r.model_copy(deep=True) for r in rows])

    project_cache: dict[str, bool | None] = {}
    project_list: list[str] | None = None
    whitelist: list[tuple[str, str]] | None = None
    whitelist_error = ""
    try:
        whitelist = provider.collect_database()
    except OdpsError as exc:
        whitelist_error = f"ODPS 不可用，跳过生产 database 白名单校验: {exc}"

    for row in result.rows:
        if row.excluded:
            continue
        abbr = row.system_abbr_name.lower()
        if abbr:
            if abbr not in project_cache:
                try:
                    exists = provider.exist_project(f"ods_{abbr}") or provider.exist_project(
                        f"ods_{abbr}_secret_prod"
                    )
                    project_cache[abbr] = bool(exists)
                except OdpsError as exc:
                    project_cache[abbr] = None
                    row.warnings.append(f"项目空间检查失败: {exc}")
            row.project_exists = project_cache[abbr]
            if row.project_exists is False:
                if project_list is None:
                    try:
                        project_list = provider.list_ods_projects()
                    except OdpsError:
                        project_list = []
                candidates = difflib.get_close_matches(
                    f"ods_{abbr}", project_list, n=5, cutoff=0.5
                )
                cand_text = "、".join(candidates) if candidates else "无"
                row.warnings.append(
                    f"项目空间 ods_{abbr} / ods_{abbr}_secret_prod 不存在，候选: {cand_text}"
                )
                _add_assumption(
                    row,
                    f"项目空间 ods_{abbr} 不存在，已按目标项目继续并生成环境申请单",
                )
            elif row.project_exists is None:
                _add_assumption(row, "未能确认项目空间是否存在，已按目标项目继续")

        if row.source_database_name:
            if whitelist_error:
                _add_assumption(row, "ODPS 不可用，未校验生产 database 白名单（按原值继续）")
            elif whitelist is not None:
                matched = _fuzzy_db_match(whitelist, row)
                if matched:
                    row.database_canonical = matched
                    row.source_database_name = matched
                else:
                    row.source_database_name = row.source_database_name.strip().lower()
                    _add_assumption(
                        row,
                        f"生产 database「{row.source_database_name}」不在近 2 天元数据白名单，按原值继续",
                    )
    if whitelist_error:
        result.task_errors.append(whitelist_error)
    return result
