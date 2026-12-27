# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""灵石经济与精简后的商店：现在只有外观装扮（5 件 Q版装饰），旧商品已全部删除。"""
from __future__ import annotations

import copy
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from tests._support import ROOT  # noqa: F401
from core import items
from core.intimacy import day_ordinal
from core.life import DECAY_PERIOD_SECONDS
from core.shop import ShopSystem
from core.storage import default_pet_save, load_pet_save, normalize_pet_save, save_pet_save

BASE = int(datetime(2025, 1, 15, 12, 0, 0).timestamp())
DAY = DECAY_PERIOD_SECONDS

# 用户截图确认后全部删除的旧商品（含隐藏的假死复活币入口）。
REMOVED_ITEM_IDS = (
    "nutritious_meal", "warm_nest", "fun_toy", "spirit_fruit",
    "cat_grass_pillow", "peace_talisman", "revive_coin_shop",
    "skin_starlight", "headwear_sprout", "accessory_cloud",
)
APPEARANCE_IDS = {
    "headwear_bow", "headwear_flower", "headwear_crown",
    "headwear_halo", "accessory_stars",
}


def make_save(stones=0):
    save = default_pet_save()
    save["economy"]["spirit_stones"] = int(stones)
    save["life"]["last_check_time"] = BASE
    save["intimacy_stats"]["last_use_time"] = BASE
    save["intimacy_stats"]["last_active_day"] = day_ordinal(BASE)
    return save


class CatalogTests(unittest.TestCase):
    def test_catalog_only_has_the_five_appearance_items(self):
        catalog = items.catalog_items(status="healthy", species="cat")
        by_id = {item["id"]: item for item in catalog}
        self.assertEqual(set(by_id), APPEARANCE_IDS)
        self.assertEqual(set(items.ITEM_IDS), APPEARANCE_IDS)
        for category in ("health", "intimacy", "protection"):
            self.assertEqual(
                [item for item in catalog if item["category"] == category], [], category
            )
        self.assertEqual(
            {item["id"] for item in catalog if item["category"] == "appearance"},
            APPEARANCE_IDS,
        )
        self.assertEqual(items.CATEGORY_LABELS["appearance"], "外观装扮")
        # 任何生命状态/物种过滤下都不再出现旧商品；假死时也没有复活币入口了
        for status in ("healthy", "dying", "fakedead", "grave"):
            ids = {item["id"] for item in items.catalog_items(status=status, species="bird")}
            self.assertEqual(ids, APPEARANCE_IDS, status)
        for removed in REMOVED_ITEM_IDS:
            self.assertIsNone(items.get_item(removed), removed)
            self.assertNotIn(removed, items.ITEM_IDS)

    def test_appearance_items_are_valid_equip_definitions(self):
        expected = {
            "headwear_bow": ("headwear", "bow", 12),
            "headwear_flower": ("headwear", "flower", 10),
            "headwear_crown": ("headwear", "crown", 24),
            "headwear_halo": ("headwear", "halo", 20),
            "accessory_stars": ("accessory", "stars", 16),
        }
        for item_id, (slot, value, price) in expected.items():
            with self.subTest(item=item_id):
                item = items.get_item(item_id)
                self.assertEqual(item["category"], "appearance")
                self.assertEqual(item["price"], price)
                self.assertEqual(item["effect"], {"type": "equip", "slot": slot, "value": value})
                self.assertTrue(item["permanent"])
                self.assertTrue(items.is_universal(item))

    def test_removed_items_cannot_be_bought_or_used(self):
        save = make_save(200)
        shop = ShopSystem(save)
        before = copy.deepcopy(save)
        for removed in REMOVED_ITEM_IDS:
            with self.subTest(item=removed):
                bought = shop.buy(removed, BASE)
                self.assertFalse(bought["ok"])
                self.assertEqual(bought["reason"], "invalid_item")
                used = shop.use(removed, BASE)
                self.assertFalse(used["ok"])
                self.assertEqual(used["reason"], "invalid_item")
        self.assertEqual(shop.balance(), 200)
        self.assertEqual(save["economy"], before["economy"])
        self.assertEqual(save["inventory"], before["inventory"])
        self.assertEqual(save["purchases"], before["purchases"])

    def test_prices_are_configurable(self):
        self.assertEqual(items.get_item("headwear_bow")["price"], 12)
        overridden = items.get_item("headwear_bow", price_overrides={"headwear_bow": 3})
        self.assertEqual(overridden["price"], 3)
        save = make_save(3)
        shop = ShopSystem(save, price_overrides={"headwear_bow": 3})
        self.assertTrue(shop.buy("headwear_bow", BASE)["ok"])
        self.assertEqual(shop.balance(), 0)
        # 可通过 items.PRICE_OVERRIDES 配置，随后恢复，不影响其他测试
        try:
            items.PRICE_OVERRIDES["headwear_flower"] = 2
            self.assertEqual(items.get_item("headwear_flower")["price"], 2)
            shop2 = ShopSystem(make_save(2))
            self.assertTrue(shop2.buy("headwear_flower", BASE)["ok"])
        finally:
            items.PRICE_OVERRIDES.pop("headwear_flower", None)


class EconomyTests(unittest.TestCase):
    def test_daily_first_active_and_dialogue_interaction_accumulation(self):
        save = make_save(0)
        shop = ShopSystem(save)
        first = shop.on_dialogue(BASE)
        sources = {entry["source"]: entry["amount"] for entry in first}
        self.assertEqual(sources["daily_active"], 2)
        self.assertEqual(sources["checkin"], 1)
        self.assertEqual(shop.balance(), 3)
        self.assertEqual(shop.economy_snapshot()["checkin_streak"], 1)
        # 同一天再次对话不重复发“每日首次”；第 5 句有效对话累计 +1。
        for _ in range(3):
            self.assertEqual(shop.on_dialogue(BASE), [])
        fifth = shop.on_dialogue(BASE)
        self.assertEqual([(e["source"], e["amount"]) for e in fifth], [("dialogue", 1)])
        self.assertEqual(shop.balance(), 4)
        # 同一天不重复每日签到；10 次互动累计 +1。
        for _ in range(9):
            shop.on_interaction(BASE)
        tenth = shop.on_interaction(BASE)
        self.assertEqual([(e["source"], e["amount"]) for e in tenth], [("interaction", 1)])
        self.assertEqual(shop.balance(), 5)
        self.assertEqual(shop.economy_snapshot()["dialogue_progress"], 0)
        self.assertEqual(shop.economy_snapshot()["interaction_progress"], 0)

    def test_consecutive_checkin_streak_bonus_and_reset(self):
        save = make_save(0)
        shop = ShopSystem(save)
        day1 = shop.on_dialogue(BASE)
        self.assertEqual(sum(e["amount"] for e in day1), 3)
        day2 = shop.on_dialogue(BASE + DAY)
        self.assertEqual(sum(e["amount"] for e in day2), 3)
        self.assertEqual(shop.economy_snapshot()["checkin_streak"], 2)
        day3 = shop.on_dialogue(BASE + 2 * DAY)
        # 第 3 天连续签到：每日 2 + 签到基础 1 + 里程碑 2
        self.assertEqual(sum(e["amount"] for e in day3), 5)
        self.assertEqual(shop.economy_snapshot()["checkin_streak"], 3)
        self.assertEqual(shop.balance(), 11)
        # 断签一天后重新从 1 开始，不再有里程碑奖励
        day_after_gap = shop.on_dialogue(BASE + 5 * DAY)
        self.assertEqual(sum(e["amount"] for e in day_after_gap), 3)
        self.assertEqual(shop.economy_snapshot()["checkin_streak"], 1)
        self.assertEqual(shop.balance(), 14)

    def test_rule_unlock_reward_is_once_per_rule(self):
        save = make_save(0)
        save["rules"]["unlocked"] = ["growth_dialogue_100"]
        shop = ShopSystem(save)
        rewards = shop.sync_rule_rewards()
        self.assertEqual([(e["source"], e["amount"]) for e in rewards], [("rule_unlock", 1)])
        self.assertEqual(shop.balance(), 1)
        self.assertEqual(shop.sync_rule_rewards(), [])
        self.assertEqual(shop.balance(), 1)
        save["rules"]["unlocked"].append("growth_interaction_100")
        rewards = shop.sync_rule_rewards()
        self.assertEqual([(e["source"], e["amount"]) for e in rewards], [("rule_unlock", 1)])
        self.assertEqual(shop.balance(), 2)
        self.assertEqual(shop.economy_snapshot()["rule_rewards_claimed"],
                         ["growth_dialogue_100", "growth_interaction_100"])

    def test_balance_and_progress_persist_after_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pet_save.json"
            save = make_save(0)
            shop = ShopSystem(save)
            for index in range(5):
                shop.on_dialogue(BASE)
            self.assertEqual(shop.balance(), 4)
            self.assertTrue(save_pet_save(path, save))
            loaded = load_pet_save(path)
            self.assertEqual(loaded["economy"]["spirit_stones"], 4)
            self.assertEqual(loaded["economy"]["checkin_streak"], 1)
            self.assertEqual(loaded["economy"]["daily_active_day"], day_ordinal(BASE))
            reloaded = ShopSystem(loaded)
            self.assertEqual(reloaded.balance(), 4)
            self.assertEqual(reloaded.on_dialogue(BASE), [])


class PurchaseAndInventoryTests(unittest.TestCase):
    def test_buy_success_deducts_stones_and_persists_inventory_and_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pet_save.json"
            save = make_save(20)
            shop = ShopSystem(save)
            result = shop.buy("headwear_bow", BASE)
            self.assertTrue(result["ok"])
            self.assertEqual(result["price"], 12)
            self.assertEqual(shop.balance(), 8)
            self.assertEqual(shop.owned("headwear_bow"), 1)
            self.assertEqual(shop.purchases()[0]["item_id"], "headwear_bow")
            self.assertEqual(shop.purchases()[0]["price"], 12)
            self.assertEqual(shop.purchases()[0]["time"], BASE)
            self.assertEqual(shop.economy_snapshot()["lifetime_spent"], 12)
            self.assertTrue(save_pet_save(path, save))
            loaded = load_pet_save(path)
            reloaded = ShopSystem(loaded)
            self.assertEqual(reloaded.balance(), 8)
            self.assertEqual(reloaded.owned("headwear_bow"), 1)
            self.assertEqual(reloaded.purchases()[0]["item_id"], "headwear_bow")

    def test_insufficient_stones_blocks_without_side_effects(self):
        save = make_save(3)
        shop = ShopSystem(save)
        before = copy.deepcopy(save)
        result = shop.buy("headwear_bow", BASE)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "insufficient_stones")
        self.assertEqual(result["shortage"], 9)
        self.assertEqual(save, before)
        self.assertEqual(shop.balance(), 3)
        self.assertEqual(shop.owned("headwear_bow"), 0)
        self.assertEqual(shop.purchases(), [])

    def test_use_requires_inventory(self):
        save = make_save(20)
        shop = ShopSystem(save)
        before = copy.deepcopy(save)
        result = shop.use("accessory_stars", BASE)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "no_inventory")
        self.assertEqual(save, before)

    def test_permanent_appearance_cannot_be_bought_twice_and_equips(self):
        save = make_save(100)
        shop = ShopSystem(save)
        self.assertTrue(shop.buy("headwear_crown", BASE)["ok"])
        self.assertEqual(shop.balance(), 76)
        again = shop.buy("headwear_crown", BASE)
        self.assertFalse(again["ok"])
        self.assertEqual(again["reason"], "already_owned")
        self.assertEqual(shop.balance(), 76)
        self.assertEqual(shop.owned("headwear_crown"), 1)
        equip = shop.use("headwear_crown", BASE)
        self.assertTrue(equip["ok"])
        self.assertEqual(equip["slot"], "headwear")
        self.assertEqual(equip["effect_type"], "equip")
        self.assertEqual(shop.equipped()["headwear"], "crown")
        self.assertEqual(save["appearance"]["headwear"], "crown")
        # 装备永久装扮不消耗库存
        self.assertEqual(shop.owned("headwear_crown"), 1)
        normalized = normalize_pet_save(save)
        self.assertEqual(normalized["inventory"]["equipped"]["headwear"], "crown")
        self.assertEqual(normalized["appearance"]["headwear"], "crown")

    def test_headwear_and_accessory_equip_persist(self):
        save = make_save(100)
        shop = ShopSystem(save)
        for item_id, slot, value in (
            ("headwear_halo", "headwear", "halo"),
            ("accessory_stars", "accessory", "stars"),
        ):
            self.assertTrue(shop.buy(item_id, BASE)["ok"])
            result = shop.use(item_id, BASE)
            self.assertTrue(result["ok"])
            self.assertEqual(result["slot"], slot)
            self.assertEqual(shop.equipped()[slot], value)
        normalized = normalize_pet_save(save)
        self.assertEqual(normalized["inventory"]["equipped"]["headwear"], "halo")
        self.assertEqual(normalized["inventory"]["equipped"]["accessory"], "stars")
        self.assertEqual(normalized["appearance"]["headwear"], "halo")
        self.assertEqual(normalized["appearance"]["accessory"], "stars")

    def test_decoration_can_be_unequipped_while_still_owned(self):
        save = make_save(100)
        shop = ShopSystem(save)
        self.assertTrue(shop.buy("headwear_crown", BASE)["ok"])
        self.assertTrue(shop.use("headwear_crown", BASE)["ok"])
        removed = shop.unequip("headwear_crown")
        self.assertTrue(removed["ok"], removed)
        self.assertEqual(removed["reason"], "unequipped")
        self.assertEqual(removed["slot"], "headwear")
        self.assertEqual(shop.equipped()["headwear"], "none")
        self.assertEqual(save["appearance"]["headwear"], "none")
        # 卸下只是不佩戴，所有权和库存还在，可以再次装备，也不需要重复购买。
        self.assertEqual(shop.owned("headwear_crown"), 1)
        again = shop.buy("headwear_crown", BASE)
        self.assertFalse(again["ok"])
        self.assertEqual(again["reason"], "already_owned")
        self.assertTrue(shop.use("headwear_crown", BASE)["ok"])
        self.assertEqual(shop.equipped()["headwear"], "crown")
        normalized = normalize_pet_save(save)
        self.assertEqual(normalized["inventory"]["owned"]["headwear_crown"], 1)
        self.assertEqual(normalized["inventory"]["equipped"]["headwear"], "crown")

    def test_unequip_requires_the_matching_equipped_decoration(self):
        save = make_save(100)
        shop = ShopSystem(save)
        result = shop.unequip("headwear_crown")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "not_equipped")
        self.assertTrue(shop.buy("accessory_stars", BASE)["ok"])
        self.assertTrue(shop.use("accessory_stars", BASE)["ok"])
        self.assertTrue(shop.buy("headwear_crown", BASE)["ok"])
        self.assertEqual(shop.unequip("headwear_crown")["reason"], "not_equipped")
        self.assertEqual(shop.equipped()["accessory"], "stars")
        self.assertEqual(shop.equipped()["headwear"], "none")

    def test_removed_effect_items_in_old_saves_are_cleaned(self):
        # 旧存档里还留着的已下架商品：归一化时清掉库存/装备里的旧值与失效效果，余额保留。
        save = make_save(50)
        save["inventory"]["owned"].update({"nutritious_meal": 2, "peace_talisman": 1, "skin_starlight": 1})
        save["inventory"]["active_effects"] = [
            {"type": "ward", "item_id": "peace_talisman", "started_at": BASE, "expires_at": 0, "charges": 1},
        ]
        save["appearance"].update({"skin": "starlight", "headwear": "sprout", "accessory": "cloud"})
        normalized = normalize_pet_save(save)
        self.assertEqual(normalized["inventory"]["owned"], {})
        self.assertEqual(normalized["inventory"]["active_effects"], [])
        self.assertEqual(normalized["inventory"]["equipped"],
                         {"skin": "default", "headwear": "none", "accessory": "none"})
        self.assertEqual(normalized["appearance"]["headwear"], "none")
        self.assertEqual(normalized["appearance"]["accessory"], "none")
        self.assertEqual(normalized["appearance"]["skin"], "default")
        self.assertEqual(normalized["economy"]["spirit_stones"], 50)


class EngineShopIntegrationTests(unittest.TestCase):
    def test_engine_buy_use_effects_dialogue_rewards_and_persistence(self):
        from core.pet_interface import _PetEngine

        clock = [BASE]
        with tempfile.TemporaryDirectory() as tmp:
            engine = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])
            # 旧的星辉皮肤已随旧商店外观一起删除：不在可用皮肤里，set_skin 也拒绝。
            self.assertNotIn("starlight", engine.available_skins())
            self.assertFalse(engine.set_skin("starlight"))
            self.assertEqual(engine.skin, "default")
            self.assertEqual(len(engine.available_skins()), 7)
            # 商店只剩 5 件装饰
            state = engine.view_state()
            self.assertEqual({item["id"] for item in state["shop"]["catalog"]}, APPEARANCE_IDS)
            # 新引擎初始灵石为 0；五次有效对话触发每日奖励 + 累计奖励
            for _ in range(5):
                engine.handle_input("panel_talk", {"text": "你好呀"})
            state = engine.view_state()
            self.assertEqual(state["economy"]["spirit_stones"], 4)
            self.assertEqual(len(state["dialogue"]["messages"]), 10)
            self.assertEqual(state["response"]["turn_count"], 5)

            # 补足余额以测试引擎层的购买/装备/互动计数
            engine._save["economy"]["spirit_stones"] = 100
            engine.handle_input("panel_shop_buy", {"item_id": "headwear_crown"})
            engine.handle_input("panel_shop_use", {"item_id": "headwear_crown"})
            state = engine.view_state()
            self.assertEqual(state["economy"]["spirit_stones"], 76)
            self.assertEqual(state["appearance"]["headwear"], "crown")
            self.assertEqual(state["shop"]["equipped"]["headwear"], "crown")
            self.assertEqual(engine.shop.equipped()["headwear"], "crown")
            self.assertEqual(state["shop"]["owned"].get("headwear_crown"), 1)
            self.assertEqual(state["shop"]["notice_kind"], "success")
            before_total = state["intimacy_stats"]["interaction_total"]
            before_growth = state["growth"]["interaction_count"]
            engine.handle_input("click_left", {"x": 100, "y": 116})
            state = engine.view_state()
            # 旧的逗趣玩具互动加成已删除，现在一次点击只计 1 次互动
            self.assertEqual(state["intimacy_stats"]["interaction_total"], before_total + 1)
            self.assertEqual(state["growth"]["interaction_count"], before_growth + 1)

            # 购买失败：余额不足不成交且给出提示
            engine._save["economy"]["spirit_stones"] = 1
            owned_before = engine.shop.owned("accessory_stars")
            engine.handle_input("panel_shop_buy", {"item_id": "accessory_stars"})
            state = engine.view_state()
            self.assertIn("灵石不足", state["shop"]["notice"])
            self.assertEqual(state["shop"]["notice_kind"], "error")
            self.assertEqual(state["shop"]["balance"], 1)
            self.assertEqual(engine.shop.owned("accessory_stars"), owned_before)
            # 旧商品在引擎层也买不到
            engine.handle_input("panel_shop_buy", {"item_id": "fun_toy"})
            state = engine.view_state()
            self.assertEqual(state["shop"]["notice_kind"], "error")
            self.assertEqual(engine.shop.owned("fun_toy"), 0)
            engine.flush()

            reloaded = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])
            rstate = reloaded.view_state()
            self.assertEqual(rstate["appearance"]["headwear"], "crown")
            self.assertEqual(rstate["shop"]["equipped"]["headwear"], "crown")
            self.assertEqual(len(rstate["dialogue"]["messages"]), 10)
            self.assertEqual(len(rstate["shop"]["purchases"]), 1)
            self.assertEqual(rstate["shop"]["purchases"][0]["item_id"], "headwear_crown")

    def test_engine_unequip_persists_without_losing_decoration(self):
        from core.pet_interface import _PetEngine

        clock = [BASE]
        with tempfile.TemporaryDirectory() as tmp:
            engine = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])
            engine._save["economy"]["spirit_stones"] = 100
            engine.handle_input("panel_shop_buy", {"item_id": "headwear_crown"})
            engine.handle_input("panel_shop_use", {"item_id": "headwear_crown"})
            self.assertEqual(engine.view_state()["appearance"]["headwear"], "crown")

            engine.handle_input("panel_shop_unequip", {"item_id": "headwear_crown"})
            state = engine.view_state()
            self.assertEqual(state["appearance"]["headwear"], "none")
            self.assertEqual(state["shop"]["equipped"]["headwear"], "none")
            self.assertEqual(state["shop"]["owned"]["headwear_crown"], 1)
            self.assertEqual(state["shop"]["notice_kind"], "success")
            self.assertIn("已取下", state["shop"]["notice"])
            self.assertEqual(state["economy"]["spirit_stones"], 76)

            reloaded = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])
            rstate = reloaded.view_state()
            self.assertEqual(rstate["appearance"]["headwear"], "none")
            self.assertEqual(rstate["shop"]["equipped"]["headwear"], "none")
            self.assertEqual(rstate["shop"]["owned"]["headwear_crown"], 1)
            # 已买下的装饰还能重新戴上，不用再花灵石。
            reloaded.handle_input("panel_shop_use", {"item_id": "headwear_crown"})
            rstate = reloaded.view_state()
            self.assertEqual(rstate["appearance"]["headwear"], "crown")
            self.assertEqual(rstate["economy"]["spirit_stones"], 76)
            # 再卸一次并重载，确认“不佩戴”不会被旧存档规范化误恢复。
            reloaded.handle_input("panel_shop_unequip", {"item_id": "headwear_crown"})
            reloaded.flush()
            final = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0]).view_state()
            self.assertEqual(final["appearance"]["headwear"], "none")
            self.assertEqual(final["shop"]["owned"]["headwear_crown"], 1)


if __name__ == "__main__":
    unittest.main()
