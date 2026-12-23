"""工单话术与待办提醒文本（纯函数）。"""
from __future__ import annotations

NOTICE_RULES: list[tuple[str, str]] = [
    ("建表", "需要建表"),
    ("建视图", "需要建视图"),
    ("日DI", "需要配置日DI"),
    ("月DI", "需要配置月DI"),
    ("增量DI", "需要配置增量DI"),
    ("小时DI", "需要配置小时DI并配置合并节点"),
    ("全量DI", "需要配置全量DI"),
    ("重抽", "需要配置周重抽"),
    ("报告", "需要配置报告"),
]


def build_notice(plan: str) -> str:
    plan = plan or ""
    return "；".join(text for key, text in NOTICE_RULES if key in plan)


def work_order_text(system_names: list[str], table_count: int, capacity_gb: float) -> str:
    names = sorted({n for n in system_names if n})
    systems = "、".join(names) if names else "相关系统"
    if capacity_gb < 1.0:
        cap = "小于 1.0 GB"
    else:
        cap = f"{capacity_gb:.1f} GB"
    return (
        f"请实施数据入湖。本次涉及{systems}等 {len(names)} 个系统，共计 {table_count} 张表。"
        f"预计稳定运行一个月后，占用容量 {cap}。"
    )


def todo_lines(items: list[tuple[str, str]]) -> list[str]:
    return [f"{table}\t{notice}" for table, notice in items if notice and notice.strip()]
