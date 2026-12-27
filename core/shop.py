# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""灵石经济与道具商店（纯数据/规则层）。

- 货币：灵石。只能通过陪伴免费获得，不接任何支付；
- 获取：每日首次有效活跃、连续签到（含里程碑）、累计有效对话/互动、首次解锁规则；
- 消耗：购买道具（余额不足拦截）、使用道具（库存不足拦截）、装扮买断后可反复装备/卸下；
- 存档段：``economy`` / ``inventory`` / ``purchases``，全部可序列化并容错。
- 所有时间都使用调用方传入的 Unix 时间戳/自然日，离线后按现实时间结算。

道具定义与价格、经济规则集中在 ``core/items.py``，本模块不写死具体物种或商品。
"""
from __future__ import annotations

import copy

from . import appearance
from .intimacy import day_ordinal, quantize_intimacy
from .items import (
    CATEGORY_IDS,
    DEFAULT_SPECIES,
    ECONOMY_RULES,
    ITEM_CATALOG,
    ITEM_IDS,
    catalog_items,
    get_item,
    item_available_for_species,
    item_available_for_status,
)
from .rules import RULE_TEXTS

MAX_PURCHASE_RECORDS: int = 200
MAX_OWNED_COUNT: int = 999
EQUIP_SLOTS: tuple[str, ...] = ("skin", "headwear", "accessory")
DEFAULT_EQUIPPED: dict[str, str] = {"skin": "default", "headwear": "none", "accessory": "none"}
ACTIVE_EFFECT_TYPES: tuple[str, ...] = ("regen_boost", "interaction_bonus", "ward")


# ---------------------------------------------------------------------------
# 默认值与容错
# ---------------------------------------------------------------------------
def default_economy_state() -> dict:
    return {
        "spirit_stones": 0,
        "lifetime_earned": 0,
        "lifetime_spent": 0,
        "daily_active_day": 0,
        "checkin_streak": 0,
        "checkin_last_day": 0,
        "dialogue_progress": 0,
        "interaction_progress": 0,
        "rule_rewards_claimed": [],
    }


def _safe_nonneg_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(0, number)


def normalize_economy_state(raw) -> dict:
    source = raw if isinstance(raw, dict) else {}
    result = default_economy_state()
    for key in (
        "spirit_stones", "lifetime_earned", "lifetime_spent", "daily_active_day",
        "checkin_streak", "checkin_last_day", "dialogue_progress", "interaction_progress",
    ):
        result[key] = _safe_nonneg_int(source.get(key), result[key])
    claimed_raw = source.get("rule_rewards_claimed")
    claimed: list[str] = []
    if isinstance(claimed_raw, (list, tuple)):
        for rule_id in claimed_raw:
            if isinstance(rule_id, str) and rule_id in RULE_TEXTS and rule_id not in claimed:
                claimed.append(rule_id)
    result["rule_rewards_claimed"] = claimed
    return result


def _known_equip_values(slot: str) -> set[str]:
    if slot == "skin":
        values = set(appearance.list_all_skins())
    else:
        values = {"none"}
    for item in ITEM_CATALOG:
        effect = item.get("effect", {})
        if effect.get("type") == "equip" and effect.get("slot") == slot:
            values.add(str(effect.get("value", "")))
    values.discard("")
    return values


def default_inventory_state(default_skin: str = "default") -> dict:
    equipped = dict(DEFAULT_EQUIPPED)
    equipped["skin"] = default_skin if appearance.skin_exists(default_skin) else "default"
    return {"owned": {}, "equipped": equipped, "active_effects": []}


def _normalize_effect(raw, now_hint: int = 0) -> dict | None:
    if not isinstance(raw, dict):
        return None
    effect_type = raw.get("type")
    if effect_type not in ACTIVE_EFFECT_TYPES:
        return None
    item_id = raw.get("item_id")
    if not isinstance(item_id, str) or item_id not in ITEM_IDS:
        return None
    started_at = max(0, _safe_nonneg_int(raw.get("started_at", now_hint), 0))
    expires_at = max(0, _safe_nonneg_int(raw.get("expires_at", 0), 0))
    normalized = {
        "type": effect_type,
        "item_id": item_id,
        "started_at": started_at,
        "expires_at": expires_at,
    }
    if effect_type == "regen_boost":
        try:
            multiplier = int(raw.get("multiplier", 2))
        except (TypeError, ValueError, OverflowError):
            multiplier = 2
        normalized["multiplier"] = max(1, min(10, multiplier))
        if expires_at <= 0:
            return None
    elif effect_type == "interaction_bonus":
        normalized["extra_counts"] = max(1, min(20, _safe_nonneg_int(raw.get("extra_counts", 1), 1)))
        if expires_at <= 0:
            return None
    elif effect_type == "ward":
        if "charges" in raw and _safe_nonneg_int(raw.get("charges"), 0) <= 0:
            return None
        normalized["charges"] = max(1, min(99, _safe_nonneg_int(raw.get("charges", 1), 1)))
        normalized["expires_at"] = 0
    return normalized


def normalize_inventory_state(raw, default_skin: str | None = None) -> dict:
    source = raw if isinstance(raw, dict) else {}
    equipped_raw = source.get("equipped") if isinstance(source.get("equipped"), dict) else {}
    preferred_skin = equipped_raw.get("skin") if isinstance(equipped_raw.get("skin"), str) else None
    if preferred_skin is None or not appearance.skin_exists(preferred_skin):
        preferred_skin = default_skin
    equipped = dict(DEFAULT_EQUIPPED)
    equipped["skin"] = appearance.resolve_skin(preferred_skin)
    for slot in ("headwear", "accessory"):
        value = equipped_raw.get(slot)
        if isinstance(value, str) and value in _known_equip_values(slot):
            equipped[slot] = value
        else:
            equipped[slot] = "none"

    owned: dict[str, int] = {}
    owned_raw = source.get("owned") if isinstance(source.get("owned"), dict) else {}
    for item_id, count in owned_raw.items():
        if item_id not in ITEM_IDS:
            continue
        number = _safe_nonneg_int(count, 0)
        if number <= 0:
            continue
        item = get_item(item_id)
        limit = 1 if item and item.get("permanent") else MAX_OWNED_COUNT
        owned[item_id] = min(limit, number)

    # 装备了永久装扮却没有任何库存记录时，补齐为 1（容错不一致存档）。
    for item in ITEM_CATALOG:
        if not item.get("permanent"):
            continue
        effect = item.get("effect", {})
        if effect.get("type") == "equip" and equipped.get(effect.get("slot")) == effect.get("value"):
            owned.setdefault(item["id"], 1)

    effects: list[dict] = []
    effects_raw = source.get("active_effects")
    if isinstance(effects_raw, (list, tuple)):
        for raw_effect in effects_raw:
            normalized = _normalize_effect(raw_effect)
            if normalized is not None:
                effects.append(normalized)
    return {"owned": owned, "equipped": equipped, "active_effects": effects[-50:]}


def default_purchases_state() -> list:
    return []


def normalize_purchases_state(raw) -> list[dict]:
    source = raw if isinstance(raw, list) else []
    purchases: list[dict] = []
    for entry in source:
        if not isinstance(entry, dict):
            continue
        item_id = entry.get("item_id")
        if not isinstance(item_id, str) or item_id not in ITEM_IDS:
            continue
        price = entry.get("price")
        if isinstance(price, bool):
            continue
        try:
            price_int = int(price)
        except (TypeError, ValueError, OverflowError):
            continue
        if price_int < 0:
            continue
        purchases.append({
            "time": _safe_nonneg_int(entry.get("time", 0), 0),
            "item_id": item_id,
            "price": price_int,
            "quantity": max(1, min(999, _safe_nonneg_int(entry.get("quantity", 1), 1))),
        })
    return purchases[-MAX_PURCHASE_RECORDS:]


# ---------------------------------------------------------------------------
# ShopSystem
# ---------------------------------------------------------------------------
class ShopSystem:
    """操作 save 中 economy / inventory / purchases / life / rules 的规则对象。"""

    def __init__(self, save: dict, *, price_overrides: dict | None = None, economy_rules: dict | None = None):
        if not isinstance(save, dict):
            raise TypeError("save 必须是字典")
        for key, default in (("life", {}), ("intimacy", {}), ("rules", {}), ("appearance", {})):
            if not isinstance(save.get(key), dict):
                save[key] = default
        self._save = save
        self._price_overrides = dict(price_overrides) if isinstance(price_overrides, dict) else {}
        cfg = dict(ECONOMY_RULES)
        if isinstance(economy_rules, dict):
            cfg.update(economy_rules)
        self._rules_config = cfg

        # 先确定默认皮肤（从外观段读取），再规范化库存与装备。
        raw_appearance = save.get("appearance", {})
        saved_skin = raw_appearance.get("skin") if isinstance(raw_appearance.get("skin"), str) else "default"
        economy = normalize_economy_state(save.get("economy"))
        inventory = normalize_inventory_state(save.get("inventory"), default_skin=saved_skin)
        purchases = normalize_purchases_state(save.get("purchases"))
        save["economy"] = economy
        save["inventory"] = inventory
        save["purchases"] = purchases
        save["appearance"]["skin"] = inventory["equipped"]["skin"]
        save["appearance"]["headwear"] = inventory["equipped"]["headwear"]
        save["appearance"]["accessory"] = inventory["equipped"]["accessory"]
        save["appearance"].setdefault("species", DEFAULT_SPECIES)
        self._economy = economy
        self._inventory = inventory
        self._purchases = purchases

    # ---------------- 查询 ----------------
    def balance(self) -> int:
        return int(self._economy.get("spirit_stones", 0))

    def owned(self, item_id: str) -> int:
        return int(self._inventory.get("owned", {}).get(item_id, 0))

    def owned_snapshot(self) -> dict[str, int]:
        return dict(self._inventory.get("owned", {}))

    def equipped(self) -> dict[str, str]:
        return dict(self._inventory.get("equipped", DEFAULT_EQUIPPED))

    def mark_equipped(self, slot: str, value: str) -> bool:
        """同步装备槽（例如免费皮肤切换）；非法槽位或值返回 False。"""
        if slot not in EQUIP_SLOTS or not isinstance(value, str):
            return False
        if value not in _known_equip_values(slot):
            return False
        self._inventory["equipped"][slot] = value
        self._save["appearance"][slot] = value
        return True

    def purchases(self) -> list[dict]:
        return copy.deepcopy(self._purchases)

    def economy_snapshot(self) -> dict:
        return copy.deepcopy(self._economy)

    def inventory_snapshot(self) -> dict:
        return copy.deepcopy(self._inventory)

    def _life_status(self) -> str:
        return str(self._save.get("life", {}).get("status", "healthy"))

    def _species(self) -> str:
        species = self._save.get("appearance", {}).get("species", DEFAULT_SPECIES)
        return species if isinstance(species, str) and species else DEFAULT_SPECIES

    def _current_item(self, item_id: str) -> dict | None:
        return get_item(item_id, price_overrides=self._price_overrides)

    def catalog(self, status: str | None = None, species: str | None = None) -> list[dict]:
        """当前可见货架：按生命状态与物种过滤；未触发对应状态时隐藏入口。"""
        life_status = status if isinstance(status, str) else self._life_status()
        current_species = species if isinstance(species, str) else self._species()
        result: list[dict] = []
        for item in catalog_items(
            status=life_status,
            species=current_species,
            price_overrides=self._price_overrides,
        ):
            enriched = copy.deepcopy(item)
            enriched["owned"] = self.owned(item["id"])
            enriched["affordable"] = (
                item.get("price") is not None and self.balance() >= int(item["price"])
            )
            result.append(enriched)
        return result

    def prune(self, now: int) -> bool:
        """清理已到期的限时效果；返回是否有变化。"""
        now = _safe_nonneg_int(now, 0)
        effects = self._inventory.get("active_effects", [])
        kept: list[dict] = []
        changed = False
        for effect in effects:
            expires_at = _safe_nonneg_int(effect.get("expires_at", 0), 0)
            if expires_at > 0 and expires_at <= now:
                changed = True
                continue
            kept.append(effect)
        if changed:
            self._inventory["active_effects"] = kept
        return changed

    def active_effects(self, now: int) -> list[dict]:
        self.prune(now)
        return copy.deepcopy(self._inventory.get("active_effects", []))

    def recovery_multiplier(self, now: int) -> int:
        """当前健康恢复倍率（暖棉窝等限时效果取最大值，至少 1）。"""
        self.prune(now)
        multipliers = [1]
        for effect in self._inventory.get("active_effects", []):
            if effect.get("type") == "regen_boost":
                multipliers.append(int(effect.get("multiplier", 1)))
        return max(multipliers)

    def interaction_extra_counts(self, now: int) -> int:
        self.prune(now)
        total = 0
        for effect in self._inventory.get("active_effects", []):
            if effect.get("type") == "interaction_bonus":
                total += int(effect.get("extra_counts", 0))
        return max(0, total)

    def ward_charges(self, now: int) -> int:
        self.prune(now)
        return sum(
            max(0, int(effect.get("charges", 0)))
            for effect in self._inventory.get("active_effects", [])
            if effect.get("type") == "ward"
        )

    def consume_ward(self, now: int) -> bool:
        """消耗一层护佑；由生命结算在确实发生健康衰减时调用。"""
        self.prune(now)
        for effect in self._inventory.get("active_effects", []):
            if effect.get("type") != "ward":
                continue
            charges = max(0, int(effect.get("charges", 0)))
            if charges <= 0:
                continue
            effect["charges"] = charges - 1
            self._inventory["active_effects"] = [
                item for item in self._inventory.get("active_effects", [])
                if not (item is effect and int(item.get("charges", 0)) <= 0)
            ]
            return True
        return False

    # ---------------- 经济：陪伴免费获得 ----------------
    def _credit(self, amount: int) -> int:
        value = max(0, _safe_nonneg_int(amount, 0))
        if value:
            self._economy["spirit_stones"] += value
            self._economy["lifetime_earned"] += value
        return value

    def _award_daily(self, now: int, entries: list[dict]) -> None:
        today = day_ordinal(now)
        if today <= 0:
            return
        last_day = _safe_nonneg_int(self._economy.get("daily_active_day", 0), 0)
        if today <= last_day:
            return
        self._economy["daily_active_day"] = today
        last_checkin = _safe_nonneg_int(self._economy.get("checkin_last_day", 0), 0)
        streak = _safe_nonneg_int(self._economy.get("checkin_streak", 0), 0)
        if last_checkin == today - 1:
            streak += 1
        else:
            streak = 1
        self._economy["checkin_last_day"] = today
        self._economy["checkin_streak"] = streak

        daily_reward = self._credit(self._rules_config.get("daily_active_reward", 0))
        if daily_reward:
            entries.append({"source": "daily_active", "amount": daily_reward, "day": today})
        bonus_map = self._rules_config.get("checkin_streak_bonus", {})
        milestone_bonus = 0
        if isinstance(bonus_map, dict):
            milestone_bonus = _safe_nonneg_int(bonus_map.get(streak, 0), 0)
        checkin_reward = self._credit(
            _safe_nonneg_int(self._rules_config.get("checkin_base_reward", 0), 0) + milestone_bonus
        )
        if checkin_reward:
            entries.append({
                "source": "checkin", "amount": checkin_reward,
                "streak": streak, "bonus": milestone_bonus, "day": today,
            })

    def _award_rule_rewards(self, entries: list[dict]) -> None:
        unlocked = self._save.get("rules", {}).get("unlocked", [])
        if not isinstance(unlocked, (list, tuple)):
            return
        claimed = self._economy.setdefault("rule_rewards_claimed", [])
        reward = _safe_nonneg_int(self._rules_config.get("rule_unlock_reward", 0), 0)
        for rule_id in unlocked:
            if rule_id not in RULE_TEXTS or rule_id in claimed:
                continue
            claimed.append(rule_id)
            value = self._credit(reward)
            if value:
                entries.append({"source": "rule_unlock", "amount": value, "rule_id": rule_id})

    def sync_rule_rewards(self) -> list[dict]:
        """给尚未发奖的已解锁规则补发一次性灵石（重复调用不会重复发）。"""
        entries: list[dict] = []
        self._award_rule_rewards(entries)
        return entries

    def _award_progress(self, now: int, kind: str, entries: list[dict]) -> None:
        if kind == "dialogue":
            every_key, reward_key, progress_key = "dialogue_every", "dialogue_reward", "dialogue_progress"
        else:
            every_key, reward_key, progress_key = "interaction_every", "interaction_reward", "interaction_progress"
        every = max(1, _safe_nonneg_int(self._rules_config.get(every_key, 1), 1))
        reward = _safe_nonneg_int(self._rules_config.get(reward_key, 1), 1)
        progress = _safe_nonneg_int(self._economy.get(progress_key, 0), 0) + 1
        while progress >= every:
            progress -= every
            value = self._credit(reward)
            if value:
                entries.append({"source": kind, "amount": value})
        self._economy[progress_key] = progress

    def on_dialogue(self, now: int) -> list[dict]:
        """一条有效对话后的免费灵石结算；返回本次奖励明细。"""
        entries: list[dict] = []
        self.prune(now)
        self._award_daily(now, entries)
        self._award_progress(now, "dialogue", entries)
        self._award_rule_rewards(entries)
        return entries

    def on_interaction(self, now: int) -> list[dict]:
        """一次有效互动后的免费灵石结算；返回本次奖励明细。"""
        entries: list[dict] = []
        self.prune(now)
        self._award_daily(now, entries)
        self._award_progress(now, "interaction", entries)
        self._award_rule_rewards(entries)
        return entries

    # ---------------- 购买 ----------------
    def buy(self, item_id, now: int) -> dict:
        """购买一个道具；任何失败都不扣灵石、不改库存/购买记录。"""
        item = self._current_item(item_id) if isinstance(item_id, str) else None
        if item is None:
            return {"ok": False, "reason": "invalid_item", "item_id": str(item_id or "")}
        if not item_available_for_status(item, self._life_status()):
            return {"ok": False, "reason": "unavailable", "item_id": item["id"], "name": item["name"]}
        if not item_available_for_species(item, self._species()):
            return {"ok": False, "reason": "species_mismatch", "item_id": item["id"], "name": item["name"]}
        effect_type = item.get("effect", {}).get("type")
        if effect_type == "claim_free_coin":
            return {"ok": False, "reason": "no_restock", "item_id": item["id"], "name": item["name"]}
        limit = 1 if item.get("permanent") else MAX_OWNED_COUNT
        if item.get("permanent") and self.owned(item["id"]) >= 1:
            return {"ok": False, "reason": "already_owned", "item_id": item["id"], "name": item["name"]}
        if not item.get("permanent") and self.owned(item["id"]) >= limit:
            return {"ok": False, "reason": "inventory_full", "item_id": item["id"], "name": item["name"]}
        price = item.get("price")
        if price is None:
            return {"ok": False, "reason": "not_for_sale", "item_id": item["id"], "name": item["name"]}
        price = _safe_nonneg_int(price, 0)
        if self.balance() < price:
            return {
                "ok": False, "reason": "insufficient_stones", "item_id": item["id"],
                "name": item["name"], "price": price, "balance": self.balance(),
                "shortage": price - self.balance(),
            }
        # 成交：扣余额、记库存与购买记录（全过程只操作内存中的 save，由引擎原子落盘）。
        self._economy["spirit_stones"] -= price
        self._economy["lifetime_spent"] += price
        self._inventory["owned"][item["id"]] = min(limit, self.owned(item["id"]) + 1)
        self._purchases.append({
            "time": _safe_nonneg_int(now, 0),
            "item_id": item["id"],
            "price": price,
            "quantity": 1,
        })
        if len(self._purchases) > MAX_PURCHASE_RECORDS:
            del self._purchases[: len(self._purchases) - MAX_PURCHASE_RECORDS]
        return {
            "ok": True, "reason": "purchased", "item_id": item["id"],
            "name": item["name"], "price": price, "balance": self.balance(),
            "owned": self.owned(item["id"]),
        }

    # ---------------- 使用 ----------------
    def _consume_owned(self, item_id: str) -> bool:
        owned = self.owned(item_id)
        if owned <= 0:
            return False
        if owned == 1:
            self._inventory["owned"].pop(item_id, None)
        else:
            self._inventory["owned"][item_id] = owned - 1
        return True

    def _fail_use(self, item: dict, reason: str) -> dict:
        return {"ok": False, "reason": reason, "item_id": item["id"], "name": item["name"]}

    def use(self, item_id, now: int) -> dict:
        """使用/装备一个已拥有道具；失败不消耗库存。"""
        item = self._current_item(item_id) if isinstance(item_id, str) else None
        if item is None:
            return {"ok": False, "reason": "invalid_item", "item_id": str(item_id or "")}
        if self.owned(item["id"]) <= 0:
            return self._fail_use(item, "no_inventory")
        now = _safe_nonneg_int(now, 0)
        effect = item.get("effect", {})
        effect_type = effect.get("type")
        status = self._life_status()
        life = self._save["life"]

        if effect_type == "heal":
            if status in ("fakedead", "grave"):
                return self._fail_use(item, "unavailable")
            health = _safe_nonneg_int(life.get("health", 0), 0)
            health_max = _safe_nonneg_int(life.get("health_max", 100), 100)
            if health >= health_max:
                return self._fail_use(item, "full")
            healed = min(health_max, health + max(1, _safe_nonneg_int(effect.get("amount", 1), 1)))
            if healed <= health:
                return self._fail_use(item, "full")
            life["health"] = healed
            self._consume_owned(item["id"])
            return {
                "ok": True, "reason": "used", "item_id": item["id"], "name": item["name"],
                "effect_type": effect_type, "healed": healed - health, "health": healed,
            }

        if effect_type in ("regen_boost", "interaction_bonus"):
            duration = max(1, _safe_nonneg_int(effect.get("duration_seconds", 60), 60))
            expires_at = now + duration
            effects = self._inventory["active_effects"]
            existing = next(
                (
                    current for current in effects
                    if current.get("type") == effect_type and current.get("item_id") == item["id"]
                    and _safe_nonneg_int(current.get("expires_at", 0), 0) > now
                ),
                None,
            )
            if existing is not None:
                existing["expires_at"] = max(int(existing.get("expires_at", 0)), expires_at)
                existing["started_at"] = now
            elif effect_type == "regen_boost":
                effects.append({
                    "type": "regen_boost", "item_id": item["id"], "started_at": now,
                    "expires_at": expires_at, "multiplier": max(1, min(10, int(effect.get("multiplier", 2)))),
                })
            else:
                effects.append({
                    "type": "interaction_bonus", "item_id": item["id"], "started_at": now,
                    "expires_at": expires_at,
                    "extra_counts": max(1, min(20, int(effect.get("extra_counts", 1)))),
                })
            self._consume_owned(item["id"])
            return {
                "ok": True, "reason": "used", "item_id": item["id"], "name": item["name"],
                "effect_type": effect_type, "expires_at": expires_at,
            }

        if effect_type == "intimacy_flat":
            intimacy = self._save["intimacy"]
            current = quantize_intimacy(intimacy.get("current", 0.0))
            if current >= 100.0:
                return self._fail_use(item, "maxed")
            new_value = quantize_intimacy(current + float(effect.get("amount", 0.0)))
            if new_value <= current:
                return self._fail_use(item, "maxed")
            intimacy["current"] = new_value
            if new_value > quantize_intimacy(intimacy.get("max_ever", 0.0)):
                intimacy["max_ever"] = new_value
            self._consume_owned(item["id"])
            return {
                "ok": True, "reason": "used", "item_id": item["id"], "name": item["name"],
                "effect_type": effect_type, "gain": round(new_value - current, 2),
                "intimacy": new_value,
            }

        if effect_type == "ward":
            charges = max(1, min(99, _safe_nonneg_int(effect.get("charges", 1), 1)))
            self._inventory["active_effects"].append({
                "type": "ward", "item_id": item["id"], "started_at": now,
                "expires_at": 0, "charges": charges,
            })
            self._consume_owned(item["id"])
            return {
                "ok": True, "reason": "used", "item_id": item["id"], "name": item["name"],
                "effect_type": effect_type, "charges": self.ward_charges(now),
            }

        if effect_type == "equip":
            slot = effect.get("slot")
            value = effect.get("value")
            if slot not in EQUIP_SLOTS or not isinstance(value, str) or value not in _known_equip_values(slot):
                return self._fail_use(item, "invalid_effect")
            self._inventory["equipped"][slot] = value
            self._save["appearance"][slot] = value
            if slot == "skin":
                self._save["appearance"]["skin"] = value
            # 买断装扮不消耗库存，可反复装备，也可随时卸下。
            return {
                "ok": True, "reason": "equipped", "item_id": item["id"],
                "name": item["name"], "effect_type": effect_type, "slot": slot, "value": value,
            }

        return self._fail_use(item, "invalid_effect")

    def unequip(self, item_id: str) -> dict:
        """取下一件已佩戴的头饰/配饰；保留所有权，之后可随时再装备。"""
        item = self._current_item(item_id) if isinstance(item_id, str) else None
        if item is None:
            return {"ok": False, "reason": "invalid_item", "item_id": str(item_id or "")}
        effect = item.get("effect", {})
        if effect.get("type") != "equip":
            return self._fail_use(item, "not_equippable")
        slot = effect.get("slot")
        value = effect.get("value")
        if slot not in ("headwear", "accessory"):
            return self._fail_use(item, "not_removable")
        if not isinstance(value, str) or not value:
            return self._fail_use(item, "invalid_effect")
        if self.equipped().get(slot) != value:
            return self._fail_use(item, "not_equipped")
        self._inventory["equipped"][slot] = "none"
        self._save["appearance"][slot] = "none"
        return {
            "ok": True, "reason": "unequipped", "item_id": item["id"], "name": item["name"],
            "effect_type": "equip", "slot": slot, "value": "none",
        }

    # ---------------- 视图 ----------------
    def view_snapshot(self, *, notice: str = "", notice_kind: str = "") -> dict:
        """给 UI 的状态快照；不暴露任何隐藏入口以外的内容。"""
        return {
            "balance": self.balance(),
            "currency": "灵石",
            "lifetime_earned": int(self._economy.get("lifetime_earned", 0)),
            "lifetime_spent": int(self._economy.get("lifetime_spent", 0)),
            "checkin_streak": int(self._economy.get("checkin_streak", 0)),
            "catalog": self.catalog(),
            "categories": [
                {"id": category, "label": label}
                for category, label in (
                    ("health", "健康养生"), ("intimacy", "亲密玩具"),
                    ("protection", "保命符箓"), ("appearance", "外观装扮"),
                )
            ],
            "owned": self.owned_snapshot(),
            "equipped": self.equipped(),
            "active_effects": copy.deepcopy(self._inventory.get("active_effects", [])),
            "purchases": self.purchases(),
            "notice": notice if isinstance(notice, str) else "",
            "notice_kind": notice_kind if isinstance(notice_kind, str) else "",
        }
