# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""宠物档案记录、规则图鉴解锁与离线跨规则结算。"""
from __future__ import annotations

import json
import time
import unittest
from datetime import datetime
from pathlib import Path

from tests._support import isolated_pet_data
from core import pet_interface
from core.intimacy import DAY_SECONDS, day_ordinal
from core.pet_interface import _PetEngine
from core.storage import default_pet_save, save_pet_save


class ProfileRecordTests(unittest.TestCase):
    def test_mood_speech_trajectory_are_recorded_and_persisted(self):
        with isolated_pet_data() as data:
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("click_left", {"x": 100, "y": 116})
            pet_interface.pet_input("panel_talk", {"text": "你好"})
            pet_interface.pet_input("window_position", {"x": 11, "y": 22})
            pet_interface.pet_input("drag_end", {"x": 123, "y": 234})
            pet_interface.pet_update(0.1)

            state = pet_interface.pet_get_view_state()
            records = state["records"]
            self.assertTrue(records["mood"])
            self.assertTrue(records["speech"])
            self.assertIn({"time": records["trajectory"][0]["time"], "x": 123, "y": 234},
                          records["trajectory"])
            self.assertIn({"time": records["trajectory"][1]["time"], "x": 11, "y": 22},
                          records["trajectory"])
            self.assertTrue(any("我在呢" in item["text"] for item in records["speech"]))
            # 最新在前：拖拽结束 shy ← 对话 trust（"你好"没命中词库，走"在听"兜底）← 点击 happy
            self.assertEqual(
                [item["emotion"] for item in records["mood"]],
                ["shy", "trust", "happy"],
            )

            pet_interface.pet_flush()
            saved = json.loads((data / "pet_save.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["records"]["mood"]), len(records["mood"]))
            self.assertEqual(len(saved["records"]["speech"]), len(records["speech"]))
            self.assertEqual(len(saved["records"]["trajectory"]), len(records["trajectory"]))

            # 重新加载后三类记录仍在
            pet_interface.pet_shutdown()
            pet_interface.pet_init(800, 600)
            reloaded = pet_interface.pet_get_view_state()["records"]
            self.assertEqual(reloaded, records)

    def test_intimacy_fraction_persisted(self):
        with isolated_pet_data() as data:
            save = default_pet_save()
            now = int(time.time())
            save["life"]["last_check_time"] = now
            save["intimacy"] = {"current": 12.5, "max_ever": 12.5}
            save["intimacy_stats"].update({
                "last_use_time": now,
                "last_active_day": day_ordinal(now),
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"], {"current": 12.5, "max_ever": 12.5})
            self.assertTrue((data / "pet_save.json").exists())


class RuleBookEngineTests(unittest.TestCase):
    def test_locked_rule_text_is_not_exposed(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            rules = pet_interface.pet_get_view_state()["rules"]
            self.assertTrue(rules)
            self.assertTrue(all(rule["unlocked"] is False for rule in rules))
            self.assertTrue(all(rule["text"] == "" for rule in rules))

    def test_profanity_unlock_persists(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["life"]["last_check_time"] = now
            save["intimacy"] = {"current": 0.5, "max_ever": 0.5}
            save["intimacy_stats"].update({
                "last_use_time": now,
                "last_active_day": day_ordinal(now),
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_talk", {"text": "滚开"})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"]["current"], 0.0)
            self.assertEqual(state["life"]["status"], "dying")
            unlocked = {rule["id"] for rule in state["rules"] if rule["unlocked"]}
            self.assertIn("decline_profanity", unlocked)
            self.assertIn("life_dying", unlocked)
            by_id = {rule["id"]: rule for rule in state["rules"]}
            self.assertTrue(by_id["life_dying"]["text"])
            self.assertEqual(by_id["growth_dialogue_100"]["text"], "")

            # 持久化：重新加载后解锁列表仍在
            pet_interface.pet_shutdown()
            pet_interface.pet_init(800, 600)
            reloaded = {rule["id"] for rule in pet_interface.pet_get_view_state()["rules"]
                        if rule["unlocked"]}
            self.assertIn("decline_profanity", reloaded)
            self.assertIn("life_dying", reloaded)

    def test_revive_unlocks_revive_and_recover_rules(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["life"].update({
                "health": 1, "health_max": 100, "revive_coins": 1,
                "status": "fakedead", "last_check_time": now,
            })
            save["intimacy"] = {"current": 0.0, "max_ever": 10.0}
            save["intimacy_stats"].update({
                "last_use_time": now,
                "last_active_day": day_ordinal(now),
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            # 默认只隐藏：假死规则在启动时解锁，复活规则尚未解锁
            ids = {rule["id"] for rule in pet_interface.pet_get_view_state()["rules"]
                   if rule["unlocked"]}
            self.assertIn("life_fakedead", ids)
            self.assertNotIn("life_revive", ids)
            pet_interface.pet_input("panel_revive", {})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["life"]["status"], "healthy")
            self.assertEqual(state["life"]["health_max"], 80)
            self.assertEqual(state["life"]["health"], 40)
            ids = {rule["id"] for rule in state["rules"] if rule["unlocked"]}
            self.assertIn("life_revive", ids)
            self.assertIn("life_recover_hourly", ids)

    def test_free_coin_rule_when_dead_without_coins(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["life"].update({
                "health": 1, "health_max": 100, "revive_coins": 0,
                "status": "fakedead", "last_check_time": now,
            })
            save["intimacy"] = {"current": 0.0, "max_ever": 5.0}
            save["intimacy_stats"].update({
                "last_use_time": now,
                "last_active_day": day_ordinal(now),
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            ids = {rule["id"] for rule in pet_interface.pet_get_view_state()["rules"]
                   if rule["unlocked"]}
            self.assertIn("revive_coin_free", ids)


class OfflineCrossRuleTests(unittest.TestCase):
    def test_offline_intimacy_zero_triggers_health_decay_from_crossing_time(self):
        base = int(datetime(2025, 1, 15, 12, 0, 0).timestamp())
        day = DAY_SECONDS
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["life"].update({
                "health": 100, "health_max": 100, "status": "healthy",
                "last_check_time": base,
            })
            save["intimacy"] = {"current": 2.0, "max_ever": 2.0}
            save["intimacy_stats"].update({
                "last_use_time": base,
                "last_active_day": day_ordinal(base),
            })
            save_pet_save(data / "pet_save.json", save)

            clock_value = [base + 30 * day]
            engine = _PetEngine(800, 600, data, clock=lambda: clock_value[0])
            # 2.0 在第 7 天 -> 1.0，在第 14 天 -> 0；之后健康从第 14 天开始每天 -1，
            # 到第 30 天共 16 天，健康 = 100 - 16 = 84
            self.assertEqual(engine.intimacy.current, 0.0)
            self.assertEqual(engine.life.status(), "dying")
            self.assertEqual(engine.life.health(), 84)
            engine.flush()


class PublicInterfaceGrowthTests(unittest.TestCase):
    def test_dialogue_rule_via_pet_input(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["life"]["last_check_time"] = now
            save["intimacy"] = {"current": 20.0, "max_ever": 20.0}
            save["intimacy_stats"].update({
                "last_use_time": now,
                "last_active_day": day_ordinal(now),
                "dialogue_count_lt50": 99,
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_talk", {"text": "你好"})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"]["current"], 21.0)
            unlocked = {rule["id"] for rule in state["rules"] if rule["unlocked"]}
            self.assertIn("growth_dialogue_100", unlocked)

    def test_interaction_rule_via_pet_input(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["life"]["last_check_time"] = now
            save["intimacy"] = {"current": 55.0, "max_ever": 55.0}
            save["intimacy_stats"].update({
                "last_use_time": now,
                "last_active_day": day_ordinal(now),
                "interaction_count_lt60": 99,
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("click_left", {"x": 100, "y": 116})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"]["current"], 56.0)
            unlocked = {rule["id"] for rule in state["rules"] if rule["unlocked"]}
            self.assertIn("growth_interaction_100", unlocked)


if __name__ == "__main__":
    unittest.main()
