# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""数据驱动道具表：通用货币「灵石」的商店货架数据。

- 2026-12-26 起用户要求旧商品全部删除：商店只剩「外观装扮」的 5 件 Q版纯代码装饰。
  CATEGORIES 里的旧分类保留给历史存档/接口兼容，空分类不会在界面显示。
- 每个道具带有 ``species``：``"any"`` 为通用道具，其它值为物种专属示例；
- 每个道具的 ``price`` 与 ``effect`` 都可直接在此数据表配置，
  ``ShopSystem(price_overrides=...)`` 还支持运行时覆盖价格（测试/运营配置）。
- 旧版为“待定占位”保留的接口（use_recovery_item 等）仍在这里，行为不变。

本模块不依赖 GUI / 网络。
"""
from __future__ import annotations

import copy

# ---------------------------------------------------------------------------
# 数据表
# ---------------------------------------------------------------------------
CATEGORIES: tuple[dict[str, str], ...] = (
    {"id": "health", "label": "健康养生"},
    {"id": "intimacy", "label": "亲密玩具"},
    {"id": "protection", "label": "保命符箓"},
    {"id": "appearance", "label": "外观装扮"},
)
CATEGORY_LABELS: dict[str, str] = {item["id"]: item["label"] for item in CATEGORIES}
CATEGORY_IDS: tuple[str, ...] = tuple(item["id"] for item in CATEGORIES)

SPECIES_ANY = "any"
SPECIES_CAT = "cat"
DEFAULT_SPECIES = SPECIES_CAT

# 每个道具字段说明：
#   id/name/category/species/price/description/effect/permanent/requires_status
#   effect.type:
#     heal                 立即恢复 health（不超过当前 health_max）
#     regen_boost          限时提高恢复速度（multiplier 倍，duration_seconds 秒）
#     interaction_bonus    限时每次有效互动额外计入 extra_counts 次
#     intimacy_flat        一次性小幅提升亲密度 amount
#     ward                 获得 charges 层护佑，抵挡健康衰减/临界状态
#     equip                买断装扮：slot=skin/headwear/accessory，value 为目标（头饰/配饰可卸下）
#     claim_free_coin      免费入口占位（规则待定，不直接成交）
# 2026-12-26：用户要求把非装饰的旧商品全部下架删除；商店现在只有「外观装扮」的 5 件装饰。
ITEM_CATALOG: tuple[dict, ...] = (
    {
        "id": "headwear_bow",
        "name": "樱粉蝴蝶结",
        "category": "appearance",
        "species": SPECIES_ANY,
        "price": 12,
        "description": "别在耳侧的樱粉色蝴蝶结，会随动作轻轻晃。",
        "effect": {"type": "equip", "slot": "headwear", "value": "bow"},
        "permanent": True,
        "requires_status": None,
    },
    {
        "id": "headwear_flower",
        "name": "雏菊花饰",
        "category": "appearance",
        "species": SPECIES_ANY,
        "price": 10,
        "description": "一朵别在发间的小白花，清新又安静。",
        "effect": {"type": "equip", "slot": "headwear", "value": "flower"},
        "permanent": True,
        "requires_status": None,
    },
    {
        "id": "headwear_crown",
        "name": "碎星小皇冠",
        "category": "appearance",
        "species": SPECIES_ANY,
        "price": 24,
        "description": "一顶迷你的金色小皇冠，嵌着三颗小宝石。",
        "effect": {"type": "equip", "slot": "headwear", "value": "crown"},
        "permanent": True,
        "requires_status": None,
    },
    {
        "id": "headwear_halo",
        "name": "月晕光环",
        "category": "appearance",
        "species": SPECIES_ANY,
        "price": 20,
        "description": "头顶一圈会轻轻呼吸的暖金柔光。",
        "effect": {"type": "equip", "slot": "headwear", "value": "halo"},
        "permanent": True,
        "requires_status": None,
    },
    {
        "id": "accessory_stars",
        "name": "星屑伴饰",
        "category": "appearance",
        "species": SPECIES_ANY,
        "price": 16,
        "description": "几颗绕在身边一闪一闪的小星星。",
        "effect": {"type": "equip", "slot": "accessory", "value": "stars"},
        "permanent": True,
        "requires_status": None,
    },
)
ITEM_IDS: tuple[str, ...] = tuple(item["id"] for item in ITEM_CATALOG)

# 运行时可临时覆盖价格（item_id -> 新价格）；测试或后续配置界面可直接改这个字典。
PRICE_OVERRIDES: dict[str, int] = {}

# 经济规则（数值集中在这里，便于配置与测试）：
# - 每日首次有效活跃：daily_active_reward；
# - 当天连续签到：checkin_base_reward，每连续第 3/7/14 天额外发 streak_bonus 灵石；
# - 每累计 dialogue_every 句有效对话 / interaction_every 次有效互动各得 1 灵石；
# - 每条首次解锁的饲养规则一次性奖励 rule_unlock_reward 灵石。
ECONOMY_RULES: dict = {
    "daily_active_reward": 2,
    "checkin_base_reward": 1,
    "checkin_streak_bonus": {3: 2, 7: 5, 14: 10},
    "dialogue_every": 5,
    "dialogue_reward": 1,
    "interaction_every": 10,
    "interaction_reward": 1,
    "rule_unlock_reward": 1,
}
PRICES: dict[str, int | None] = {item["id"]: item["price"] for item in ITEM_CATALOG}


def _positive_price(value):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number >= 0 else None


def get_item(item_id, price_overrides: dict | None = None) -> dict | None:
    """按 ID 取道具定义副本并应用价格覆盖；未知 ID 返回 None。"""
    base = next((item for item in ITEM_CATALOG if item["id"] == item_id), None)
    if base is None:
        return None
    item = copy.deepcopy(base)
    price = item.get("price")
    overrides = price_overrides if isinstance(price_overrides, dict) else {}
    if item_id in overrides:
        price = overrides[item_id]
    elif item_id in PRICE_OVERRIDES:
        price = PRICE_OVERRIDES[item_id]
    item["price"] = _positive_price(price)
    return item


def is_species_specific(item) -> bool:
    return isinstance(item, dict) and item.get("species", SPECIES_ANY) != SPECIES_ANY


def is_universal(item) -> bool:
    return isinstance(item, dict) and item.get("species", SPECIES_ANY) == SPECIES_ANY


def item_available_for_species(item, species) -> bool:
    if not isinstance(item, dict):
        return False
    target = item.get("species", SPECIES_ANY)
    return target == SPECIES_ANY or target == species


def item_available_for_status(item, status) -> bool:
    if not isinstance(item, dict):
        return False
    required = item.get("requires_status")
    return not required or required == status


def catalog_items(
    status: str = "healthy",
    species: str = DEFAULT_SPECIES,
    *,
    category: str | None = None,
    include_hidden: bool = False,
    include_other_species: bool = False,
    price_overrides: dict | None = None,
) -> list[dict]:
    """按生命状态/物种过滤后的道具表副本（UI 与 ShopSystem 共用）。"""
    result: list[dict] = []
    for base in ITEM_CATALOG:
        item = get_item(base["id"], price_overrides=price_overrides)
        if item is None:
            continue
        if category is not None and item["category"] != category:
            continue
        if not include_hidden and not item_available_for_status(item, status):
            continue
        if not include_other_species and not item_available_for_species(item, species):
            continue
        result.append(item)
    return result


def categories_snapshot() -> list[dict]:
    return [dict(category) for category in CATEGORIES]


# ---------------------------------------------------------------------------
# 旧版占位接口（兼容早期调用；新版商店/效果由 core.shop.ShopSystem 实现）
# ---------------------------------------------------------------------------
# 恢复规则已定稿：营养餐 +15 健康立即生效、暖棉窝 24 小时恢复速度 x2，
# 效果实现位于 core.shop.ShopSystem（use / heal / recovery_multiplier）。
RECOVERY_RULES_PENDING: bool = False

# 预留字段名（旧占位文档沿用；新表在其基础上扩展）。
ITEM_FIELDS: tuple[str, ...] = (
    "item_id", "name", "kind", "count", "effect_value", "duration_seconds",
)
RECOVERY_ITEM_FIELDS: tuple[str, ...] = ITEM_FIELDS


def use_recovery_item(save: dict, item_id: str, now: int) -> bool:
    """旧占位接口：恒返回 False，不修改存档。新逻辑请用 ShopSystem.use。"""
    return False


def apply_recovery_item(save: dict, item: dict, now: int) -> bool:
    """旧占位接口：恒返回 False，不修改存档。"""
    return False


def acceleration_rate(save: dict) -> float:
    """旧占位接口：无道具上下文时返回基础倍率 1.0。"""
    return 1.0
