# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""【待定】坟墓回忆录：只预留字段与函数占位。

宠物进入 grave 后是否生成回忆录、包含哪些内容、如何展示，规则尚未确定。
本版只保留字段名和接口，不写入、不读取、不生成任何回忆录内容。
"""
from __future__ import annotations

MEMOIR_RULES_PENDING: bool = True

# 预留字段名（未来回忆录数据/展示时使用）。
MEMOIR_FIELDS: tuple[str, ...] = (
    "pet_id",
    "created_at",
    "entries",
    "summary",
)

MEMOIR_ENTRY_FIELDS: tuple[str, ...] = (
    "timestamp",
    "kind",
    "text",
)


def can_write_memoir(save: dict) -> bool:
    """是否允许写入回忆录；规则待定，本版恒返回 False。"""
    return False


def write_memoir_entry(save: dict, entry: dict) -> bool:
    """写入一条回忆录；规则待定，本版不写入，返回 False。"""
    return False


def read_memoir(save: dict) -> dict | None:
    """读取回忆录；规则待定，本版返回 None。"""
    return None
