# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""饲养规则图鉴：唯一 ID + 完整文案 + 已解锁列表。

未解锁规则的文案不会通过只读状态暴露给界面，面板只显示“？？？”。
所有规则一旦首次触发即永久写入 ``rules.unlocked``。
"""
from __future__ import annotations

RULES: tuple[dict[str, str], ...] = (
    {
        "id": "growth_dialogue_100",
        "text": "亲密度低于 50 时，每累计 100 句有效对话，亲密度 +1。",
    },
    {
        "id": "growth_interaction_100",
        "text": "亲密度低于 60 时，每累计 100 次有效互动，亲密度 +1，每天最多通过此方式 +1。",
    },
    {
        "id": "growth_active_10",
        "text": "亲密度在 60 到 79.5 之间时，连续活跃每满 10 天，亲密度 +1。",
    },
    {
        "id": "growth_interaction_10000",
        "text": "亲密度在 80 到 89.5 之间时，自进入该区间起，每新增 10000 次有效互动，亲密度 +1。",
    },
    {
        "id": "growth_active_30",
        "text": "亲密度在 90 到 99.5 之间时，连续活跃满 30 天且期间无脏话、无连续 7 天不活跃，亲密度 +1；断签或负面会重新计数。",
    },
    {
        "id": "decline_unused_7",
        "text": "连续未使用每满 7 天，亲密度 -1（按完整周结算）。",
    },
    {
        "id": "decline_unused_30",
        "text": "连续未使用满 30 天时，额外 -10 亲密度；每个连续未使用周期只触发一次。",
    },
    {
        "id": "decline_profanity",
        "text": "对话命中脏话或不善关键词时，亲密度实时 -0.5。",
    },
    {
        "id": "life_dying",
        "text": "亲密度降到 0 后，健康按现实时间每天 -1。",
    },
    {
        "id": "life_fakedead",
        "text": "健康降到 1 时停止恶化，进入假死，等待复活币。",
    },
    {
        "id": "life_revive",
        "text": "假死时使用 1 个复活币唤醒：健康上限永久 -20，健康变为新上限的一半，亲密度回到历史最高。复活币总共 5 个，用完不会补充。",
    },
    {
        "id": "life_recover_hourly",
        "text": "健康低于当前上限时，按现实时间每小时 +1，直到达到上限（不限是否复活过）。",
    },
    {
        "id": "life_grave",
        "text": "第 5 次使用复活币后，健康上限归零，进入坟墓。",
    },
    {
        "id": "life_late_night",
        "text": "凌晨 0 点到 6 点还在活动，当天健康 -1（健康不会低于 20）。",
    },
    {
        "id": "revive_coin_free",
        "text": "复活币总量固定为 5 个，用完后不会再补充，也没有免费领取入口。",
    },
)

RULE_IDS: tuple[str, ...] = tuple(rule["id"] for rule in RULES)
RULE_TEXTS: dict[str, str] = {rule["id"]: rule["text"] for rule in RULES}


class RuleBook:
    """维护一只宠物的已解锁规则列表。"""

    def __init__(self, save: dict):
        if not isinstance(save, dict):
            raise TypeError("save 必须是字典")
        section = save.get("rules")
        if not isinstance(section, dict):
            section = {}
            save["rules"] = section
        raw = section.get("unlocked")
        unlocked: list[str] = []
        if isinstance(raw, (list, tuple)):
            for rule_id in raw:
                if (
                    isinstance(rule_id, str)
                    and rule_id in RULE_TEXTS
                    and rule_id not in unlocked
                ):
                    unlocked.append(rule_id)
        section["unlocked"] = unlocked
        self._save = save
        self._section = section
        self._unlocked = unlocked

    def unlock(self, rule_id: str) -> bool:
        """首次触发时永久解锁；重复/未知 ID 返回 False。"""
        if rule_id not in RULE_TEXTS or rule_id in self._unlocked:
            return False
        self._unlocked.append(rule_id)
        return True

    def is_unlocked(self, rule_id: str) -> bool:
        return rule_id in self._unlocked

    def unlocked_ids(self) -> list[str]:
        return list(self._unlocked)

    def display_rules(self) -> list[dict]:
        """给界面用的规则列表：未解锁条目的 text 为空，避免透露内容。"""
        unlocked = set(self._unlocked)
        return [
            {
                "id": rule["id"],
                "text": rule["text"] if rule["id"] in unlocked else "",
                "unlocked": rule["id"] in unlocked,
            }
            for rule in RULES
        ]


def _self_test() -> None:
    save = {"rules": {"unlocked": []}}
    book = RuleBook(save)
    assert book.unlock("growth_dialogue_100") is True
    assert book.unlock("growth_dialogue_100") is False
    assert book.unlock("not_a_rule") is False
    assert book.is_unlocked("growth_dialogue_100") is True
    displayed = {item["id"]: item for item in book.display_rules()}
    assert displayed["growth_dialogue_100"]["text"]
    assert displayed["growth_dialogue_100"]["unlocked"] is True
    assert displayed["decline_profanity"]["text"] == ""
    assert displayed["decline_profanity"]["unlocked"] is False
    print("rules self-test ok")


if __name__ == "__main__":
    _self_test()
