# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""v3 存档：升级、v2→v3 自动迁移、新字段补默认、脏数据容错与历史上限。"""
from __future__ import annotations

import copy
import json
import time
import unittest

from tests._support import isolated_pet_data
from core import dialogue, pet_interface, storage
from core.intimacy import day_ordinal
from core.keymouse import normalize_keymouse_settings
from core.response_engine import MAX_RECENT_REPLIES, normalize_response_state
from core.shop import (
    MAX_PURCHASE_RECORDS,
    ShopSystem,
    normalize_economy_state,
    normalize_inventory_state,
    normalize_purchases_state,
)


def make_v2_save(now):
    return {
        "save_version": 2,
        "growth": {"age": 3.5, "stage": "young", "birth_time": 123, "interaction_count": 7},
        "emotion": {"current": "love", "pad": [0.5, 0.25, 0.1]},
        "intimacy": {"current": 37.5, "max_ever": 42.0},
        "intimacy_stats": {
            "dialogue_total": 23, "interaction_total": 11,
            "dialogue_count_lt50": 23, "interaction_count_lt60": 11,
            "interaction_growth_day": 0, "high_interaction_count": 0,
            "high_cycle_days": 0, "active_streak_days": 4,
            "inactive_days": 0, "inactive_weeks_applied": 0,
            "inactive_30_applied": False, "last_use_time": now,
            "last_active_day": day_ordinal(now),
        },
        "life": {
            "health": 60, "health_max": 80, "revive_coins": 2,
            "revive_count": 1, "status": "healthy", "last_check_time": now,
        },
        "language": {"tone_weights": {"gentle": 2.5, "playful": 0.8, "calm": 1.2}},
        "appearance": {"skin": "pink", "mode": "idle"},
        "lease": {"pet_id": "old-pet-001", "device_id": "", "expire_at": 0},
        "records": {
            "mood": [{"time": now - 2, "emotion": "happy"}],
            "speech": [{"time": now - 1, "text": "旧版里说过的话"}],
            "trajectory": [{"time": now, "x": 321, "y": 123}],
        },
        "rules": {"unlocked": ["growth_dialogue_100"]},
    }


class DefaultsTests(unittest.TestCase):
    def test_v3_defaults_include_all_new_sections(self):
        self.assertEqual(storage.SAVE_VERSION, 3)
        settings = storage.default_settings()
        self.assertEqual(settings["save_version"], 3)
        save = storage.default_pet_save()
        self.assertEqual(save["save_version"], 3)
        for section in ("economy", "inventory", "purchases", "dialogue", "response", "keymouse"):
            self.assertIn(section, save)
        self.assertEqual(save["appearance"], {
            "skin": "default", "mode": "idle", "headwear": "none",
            "accessory": "none", "species": "cat",
        })
        self.assertEqual(save["economy"]["spirit_stones"], 0)
        self.assertEqual(save["inventory"]["owned"], {})
        self.assertEqual(save["purchases"], [])
        self.assertEqual(save["dialogue"], {"messages": []})
        self.assertEqual(save["response"]["recent_replies"], [])
        self.assertEqual(save["keymouse"], {"enabled": False, "privacy_mode": True})
        self.assertEqual(storage.load_settings("不存在/settings.json")["save_version"], 3)

    def test_settings_version_is_three_and_old_window_migrates(self):
        migrated = storage.normalize_settings({"save_version": 2, "window": {"width": 240, "height": 260}})
        self.assertEqual(migrated["save_version"], 3)
        self.assertEqual(migrated["window"]["width"], 240)
        self.assertEqual(migrated["window"]["height"], 260)


class V2MigrationTests(unittest.TestCase):
    def test_v2_to_v3_keeps_all_old_progress_and_fills_new_fields(self):
        now = int(time.time())
        old = make_v2_save(now)
        migrated = storage.normalize_pet_save(old)
        self.assertEqual(migrated["save_version"], 3)
        # 旧字段全部保留
        self.assertEqual(migrated["growth"], old["growth"])
        self.assertEqual(migrated["emotion"], old["emotion"])
        self.assertEqual(migrated["intimacy"], old["intimacy"])
        self.assertEqual(migrated["intimacy_stats"], old["intimacy_stats"])
        # 生命进度全部保留，只补上熬夜结算用的新字段
        self.assertEqual(migrated["life"], dict(old["life"], last_late_night_day=0))
        self.assertEqual(migrated["language"], old["language"])
        self.assertEqual(migrated["lease"], old["lease"])
        self.assertEqual(migrated["records"], old["records"])
        self.assertIn("growth_dialogue_100", migrated["rules"]["unlocked"])
        # 外观从 v2 的皮肤出发，同步进新增的库存装备槽
        self.assertEqual(migrated["appearance"]["skin"], "pink")
        self.assertEqual(migrated["inventory"]["equipped"]["skin"], "pink")
        self.assertEqual(migrated["appearance"]["headwear"], "none")
        self.assertEqual(migrated["appearance"]["accessory"], "none")
        # 新字段取默认值，不丢旧数据也不伪造进度
        self.assertEqual(migrated["economy"]["spirit_stones"], 0)
        self.assertEqual(migrated["inventory"]["owned"], {})
        self.assertEqual(migrated["inventory"]["active_effects"], [])
        self.assertEqual(migrated["purchases"], [])
        self.assertEqual(migrated["dialogue"], {"messages": []})
        self.assertEqual(migrated["response"]["turn_count"], 0)
        self.assertEqual(migrated["keymouse"], {"enabled": False, "privacy_mode": True})

    def test_v2_to_v3_preserves_existing_v3_style_sections_if_present(self):
        now = int(time.time())
        old = make_v2_save(now)
        old["save_version"] = 2
        old["economy"] = {"spirit_stones": 77, "daily_active_day": 12, "checkin_streak": 4}
        old["inventory"] = {
            "owned": {"spirit_fruit": 3, "skin_starlight": 1},
            "equipped": {"skin": "starlight", "headwear": "sprout", "accessory": "cloud"},
            "active_effects": [{
                "type": "ward", "item_id": "peace_talisman",
                "started_at": now, "expires_at": 0, "charges": 1,
            }],
        }
        old["purchases"] = [{"time": now, "item_id": "spirit_fruit", "price": 6, "quantity": 1}]
        old["dialogue"] = {"messages": [{"role": "user", "text": "旧对话", "time": now}]}
        old["response"] = {
            "turn_count": 1, "last_intent": "greeting", "last_user_text": "旧对话",
            "last_reply": "旧回复", "recent_replies": ["旧回复"],
        }
        old["keymouse"] = {"enabled": True, "privacy_mode": False}
        migrated = storage.normalize_pet_save(old)
        self.assertEqual(migrated["economy"]["spirit_stones"], 77)
        self.assertEqual(migrated["economy"]["checkin_streak"], 4)
        # 旧的星辉皮肤 / 灵芽 / 流云已删除：旧存档里的这些值在归一化时被清掉；
        # 皮肤回退到外观字段里仍然有效的旧配色 pink，头饰/配饰回退 none。
        self.assertEqual(migrated["inventory"]["equipped"]["skin"], "pink")
        self.assertEqual(migrated["appearance"]["skin"], "pink")
        self.assertEqual(migrated["inventory"]["equipped"]["headwear"], "none")
        self.assertEqual(migrated["inventory"]["equipped"]["accessory"], "none")
        # 旧商品（灵果、星辉皮肤）已下架：库存、旧效果、旧购买记录都在归一化时清掉
        self.assertEqual(migrated["inventory"]["owned"], {})
        self.assertEqual(migrated["inventory"]["active_effects"], [])
        self.assertEqual(migrated["purchases"], [])
        self.assertEqual(migrated["economy"]["spirit_stones"], 77)
        self.assertEqual(migrated["dialogue"]["messages"][0]["text"], "旧对话")
        self.assertEqual(migrated["response"]["last_intent"], "greeting")
        self.assertEqual(migrated["response"]["recent_replies"], ["旧回复"])
        self.assertEqual(migrated["keymouse"], {"enabled": True, "privacy_mode": False})

    def test_loading_v2_file_and_engine_init_writes_v3_without_losing_progress(self):
        now = int(time.time())
        old = make_v2_save(now)
        with isolated_pet_data() as data:
            path = data / "pet_save.json"
            path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            loaded = storage.load_pet_save(path)
            self.assertEqual(loaded["save_version"], 3)
            self.assertEqual(loaded["intimacy"]["current"], 37.5)
            pet_interface.pet_init(800, 600)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["save_version"], 3)
            self.assertEqual(state["emotion"], "love")
            self.assertEqual(state["intimacy"], {"current": 37.5, "max_ever": 42.0})
            self.assertEqual(state["growth"]["interaction_count"], 7)
            self.assertEqual(state["life"]["health"], 60)
            self.assertEqual(state["life"]["health_max"], 80)
            self.assertEqual(state["pet_id"], "old-pet-001")
            self.assertEqual(state["appearance"]["skin"], "pink")
            self.assertEqual(state["appearance"]["label"], "粉色")
            self.assertEqual(state["records"]["speech"][0]["text"], "旧版里说过的话")
            self.assertEqual(state["records"]["trajectory"][0]["x"], 321)
            self.assertEqual(state["dialogue"], {"messages": []})
            # 首次初始化立即原子落盘为 v3（旧文件被升级）
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["save_version"], 3)
            self.assertEqual(raw["intimacy"]["current"], 37.5)
            self.assertEqual(raw["inventory"]["equipped"]["skin"], "pink")
            for key in ("economy", "inventory", "purchases", "dialogue", "response", "keymouse"):
                self.assertIn(key, raw)
            pet_interface.pet_shutdown()


class DirtyDataToleranceTests(unittest.TestCase):
    def test_new_sections_do_not_crash_on_dirty_data(self):
        dirty = {
            "save_version": "v3?",
            "economy": {
                "spirit_stones": -100, "lifetime_earned": "oops",
                "lifetime_spent": True, "daily_active_day": None,
                "checkin_streak": -3, "checkin_last_day": [],
                "dialogue_progress": "9", "interaction_progress": {},
                "rule_rewards_claimed": ["unknown", "growth_dialogue_100", 123,
                                         "growth_dialogue_100"],
            },
            "inventory": {
                "owned": {"spirit_fruit": "3", "unknown_item": 5, "skin_starlight": 99,
                          "fun_toy": -4, "warm_nest": "bad"},
                "equipped": {"skin": "nope", "headwear": "dragon", "accessory": None},
                "active_effects": [
                    "bad", {"type": "nope", "item_id": "fun_toy"},
                    {"type": "ward", "item_id": "peace_talisman", "charges": 0, "expires_at": 99},
                    {"type": "regen_boost", "item_id": "warm_nest", "started_at": 1,
                     "expires_at": 1, "multiplier": "bad"},
                    {"type": "interaction_bonus", "item_id": "fun_toy", "started_at": 5,
                     "expires_at": 100, "extra_counts": -8},
                ],
            },
            "purchases": ["bad", {"item_id": "nope", "price": 1},
                          {"item_id": "spirit_fruit", "price": -2},
                          {"item_id": "spirit_fruit", "price": "bad"},
                          {"item_id": "spirit_fruit", "price": 6, "time": "x", "quantity": "2"}],
            "dialogue": {"messages": [
                "bad", {"role": "system", "text": "x"}, {"role": "user", "text": ""},
                {"role": "pet", "text": "你好", "time": "bad"},
                {"role": "user", "text": "再聊一句", "time": 5},
            ]},
            "response": {
                "turn_count": "abc", "last_intent": "not_intent",
                "last_style": "silly", "last_emotion": "unknown",
                "last_reply": 123, "recent_replies": "bad",
            },
            "keymouse": {"enabled": "maybe", "privacy_mode": None, "last_key": "SHOULD_NOT_SAVE"},
            "appearance": {"skin": 123, "headwear": "dragon", "accessory": 5,
                           "species": "   ", "extra": "ignored"},
            "language": {"tone_weights": {"gentle": "bad", "playful": None, "calm": float("nan")}},
            "rules": {"unlocked": ["growth_dialogue_100", "bad", 123]},
        }
        save = storage.normalize_pet_save(dirty)
        self.assertEqual(save["save_version"], 3)
        self.assertEqual(save["economy"]["spirit_stones"], 0)
        self.assertEqual(save["economy"]["lifetime_spent"], 0)
        self.assertEqual(save["economy"]["rule_rewards_claimed"], ["growth_dialogue_100"])
        # 旧商品全部下架后，脏数据里的旧库存 / 旧效果 / 旧购买记录都在归一化时清掉
        self.assertEqual(save["inventory"]["owned"], {})
        self.assertEqual(save["inventory"]["equipped"], {
            "skin": "default", "headwear": "none", "accessory": "none",
        })
        self.assertEqual(save["appearance"]["skin"], "default")
        self.assertEqual(save["appearance"]["headwear"], "none")
        self.assertEqual(save["appearance"]["accessory"], "none")
        self.assertEqual(save["appearance"]["species"], "cat")
        self.assertEqual(save["inventory"]["active_effects"], [])
        self.assertEqual(save["purchases"], [])
        self.assertEqual(save["dialogue"]["messages"], [
            {"role": "pet", "text": "你好", "time": 0},
            {"role": "user", "text": "再聊一句", "time": 5},
        ])
        self.assertEqual(save["response"]["turn_count"], 0)
        self.assertEqual(save["response"]["last_intent"], "")
        self.assertEqual(save["response"]["last_style"], "")
        self.assertEqual(save["response"]["last_emotion"], "")
        self.assertEqual(save["response"]["recent_replies"], [])
        self.assertEqual(save["keymouse"], {"enabled": False, "privacy_mode": True})
        self.assertNotIn("SHOULD_NOT_SAVE", save["keymouse"])
        self.assertEqual(save["language"]["tone_weights"], {"gentle": 1.0, "playful": 1.0, "calm": 1.0})

    def test_wrong_top_level_types_fall_back_to_defaults(self):
        for raw in (None, [], "bad", 42):
            save = storage.normalize_pet_save(raw)
            self.assertEqual(save["save_version"], 3)
            self.assertEqual(save["economy"], storage.default_pet_save()["economy"])
            self.assertEqual(save["dialogue"], {"messages": []})
        save = storage.normalize_pet_save({
            "economy": [], "inventory": "bad", "purchases": {}, "dialogue": [],
            "response": "bad", "keymouse": 3, "appearance": [],
        })
        self.assertEqual(save["keymouse"], {"enabled": False, "privacy_mode": True})
        self.assertEqual(save["inventory"]["equipped"]["skin"], "default")


class HistoryLimitTests(unittest.TestCase):
    def test_dialogue_history_caps_at_200_and_roundtrips(self):
        save = {}
        history = dialogue.DialogueHistory(save)
        for index in range(dialogue.MAX_DIALOGUE_MESSAGES + 15):
            self.assertTrue(history.append("user" if index % 2 == 0 else "pet", "消息%d" % index, index))
        self.assertEqual(len(history), dialogue.MAX_DIALOGUE_MESSAGES)
        messages = history.messages()
        self.assertEqual(messages[0]["text"], "消息15")
        self.assertEqual(messages[-1]["text"], "消息%d" % (dialogue.MAX_DIALOGUE_MESSAGES + 14))
        self.assertFalse(history.append("system", "x", 1))
        self.assertFalse(history.append("user", "   ", 1))
        normalized = dialogue.normalize_dialogue_state({
            "messages": [{"role": "user", "text": "x%d" % i, "time": i}
                         for i in range(dialogue.MAX_DIALOGUE_MESSAGES + 20)]
        })
        self.assertEqual(len(normalized["messages"]), dialogue.MAX_DIALOGUE_MESSAGES)
        self.assertEqual(normalized["messages"][0]["text"], "x20")

    def test_response_recent_queue_and_purchases_are_capped(self):
        state = normalize_response_state({
            "turn_count": 5,
            "recent_replies": ["r%d" % i for i in range(MAX_RECENT_REPLIES + 25)],
        })
        self.assertEqual(len(state["recent_replies"]), MAX_RECENT_REPLIES)
        self.assertEqual(state["recent_replies"][0], "r25")
        self.assertEqual(state["recent_replies"][-1], "r%d" % (MAX_RECENT_REPLIES + 24))

        purchases = normalize_purchases_state([
            {"time": i, "item_id": "headwear_bow", "price": 12, "quantity": 1}
            for i in range(MAX_PURCHASE_RECORDS + 10)
        ])
        self.assertEqual(len(purchases), MAX_PURCHASE_RECORDS)
        self.assertEqual(purchases[0]["time"], 10)
        self.assertEqual(purchases[-1]["time"], MAX_PURCHASE_RECORDS + 9)

    def test_shop_roundtrip_after_dirty_normalization(self):
        save = storage.normalize_pet_save({
            "economy": {"spirit_stones": 20},
            "inventory": {
                "owned": {"nutritious_meal": 2, "headwear_crown": 1},
                "equipped": {"skin": "pink", "headwear": "crown"},
            },
        })
        shop = ShopSystem(save)
        self.assertEqual(shop.balance(), 20)
        # 旧商品被清掉；现在的装饰商品保留
        self.assertEqual(shop.owned("nutritious_meal"), 0)
        self.assertEqual(shop.owned("headwear_crown"), 1)
        self.assertEqual(shop.equipped()["skin"], "pink")
        self.assertEqual(shop.equipped()["headwear"], "crown")
        self.assertEqual(normalize_keymouse_settings(save["keymouse"]),
                         {"enabled": False, "privacy_mode": True})
        self.assertEqual(normalize_economy_state(save["economy"])["spirit_stones"], 20)
        self.assertEqual(normalize_inventory_state(save["inventory"])["equipped"]["skin"], "pink")


if __name__ == "__main__":
    unittest.main()
