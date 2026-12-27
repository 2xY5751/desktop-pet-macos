# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""复活币规则（已定稿）：总量固定 5 个，用完不补充，也没有免费领取入口。

早期版本把这里留成“待定占位”，现已按课程设计敲定的规则收口：
- 初始 5 个复活币（见 core.life.INITIAL_REVIVE_COINS）；
- 复活消耗 1 个，最多复活 5 次，第 5 次后健康上限归零进入坟墓；
- 不提供任何补充途径：没有签到赠送、没有商店购买、没有每日领取。

``claim_free_coin`` / ``free_coin_available`` 保留为固定返回 False 的兼容接口，
让旧的入口代码继续可用，界面据此提示“不会再补”。
"""
from __future__ import annotations

FREE_COIN_RULES_PENDING: bool = False
FREE_COIN_ENABLED: bool = False

FREE_COIN_FIELDS: tuple[str, ...] = (
    "claim_id",
    "source",
    "granted_at",
)


def claim_free_coin(save: dict, now: int) -> bool:
    """尝试领取一枚免费复活币：按当前规则永远不可领取，返回 False。"""
    return False


def free_coin_available(save: dict, now: int) -> bool:
    """当前是否有可领取的免费复活币：永远为 False。"""
    return False


__all__ = [
    "FREE_COIN_RULES_PENDING",
    "FREE_COIN_ENABLED",
    "FREE_COIN_FIELDS",
    "claim_free_coin",
    "free_coin_available",
]
