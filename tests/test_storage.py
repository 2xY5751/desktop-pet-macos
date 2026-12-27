# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""两个存档文件、默认值容错、save_version 与原子写。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._support import ROOT  # noqa: F401  (确保项目根在 sys.path)
from core import storage


EXPECTED_SETTINGS = {
    "save_version": 3,
    "window": {"width": 200, "height": 200, "x": 100, "y": 100},
}
EXPECTED_PET = {
    "save_version": 3,
    "growth": {"age": 0.0, "stage": "young", "birth_time": 0, "interaction_count": 0},
    "emotion": {"current": "calm", "pad": [0.0, 0.0, 0.0]},
    "intimacy": {"current": 30.0, "max_ever": 30.0},
    "intimacy_stats": {
        "dialogue_total": 0,
        "interaction_total": 0,
        "dialogue_count_lt50": 0,
        "interaction_count_lt60": 0,
        "interaction_growth_day": 0,
        "high_interaction_count": 0,
        "high_cycle_days": 0,
        "active_streak_days": 0,
        "inactive_days": 0,
        "inactive_weeks_applied": 0,
        "inactive_30_applied": False,
        "last_use_time": 0,
        "last_active_day": 0,
    },
    "life": {
        "health": 100, "health_max": 100, "revive_coins": 5,
        "revive_count": 0, "status": "healthy", "last_check_time": 0,
        "last_late_night_day": 0,
    },
    "language": {"tone_weights": {"gentle": 1.0, "playful": 1.0, "calm": 1.0}},
    "appearance": {
        "skin": "default", "mode": "idle", "headwear": "none",
        "accessory": "none", "species": "cat",
    },
    "lease": {"pet_id": "", "device_id": "", "expire_at": 0},
    "records": {"mood": [], "speech": [], "trajectory": []},
    "rules": {"unlocked": []},
    "economy": {
        "spirit_stones": 0,
        "lifetime_earned": 0,
        "lifetime_spent": 0,
        "daily_active_day": 0,
        "checkin_streak": 0,
        "checkin_last_day": 0,
        "dialogue_progress": 0,
        "interaction_progress": 0,
        "rule_rewards_claimed": [],
    },
    "inventory": {
        "owned": {},
        "equipped": {"skin": "default", "headwear": "none", "accessory": "none"},
        "active_effects": [],
    },
    "purchases": [],
    "dialogue": {"messages": []},
    "response": {
        "turn_count": 0,
        "last_intent": "",
        "last_user_text": "",
        "last_reply": "",
        "last_style": "",
        "last_emotion": "",
        "recent_replies": [],
    },
    "keymouse": {"enabled": False, "privacy_mode": True},
}


class StorageTests(unittest.TestCase):
    def test_default_structures_exactly_match_spec(self):
        self.assertEqual(storage.default_settings(), EXPECTED_SETTINGS)
        self.assertEqual(storage.default_pet_save(), EXPECTED_PET)
        self.assertNotIn("window", storage.default_pet_save())
        self.assertNotIn("life", storage.default_settings())

    def test_missing_fields_use_defaults(self):
        save = storage.normalize_pet_save({"intimacy": {"current": 7}})
        self.assertEqual(save["intimacy"], {"current": 7.0, "max_ever": 7.0})
        self.assertEqual(save["life"], EXPECTED_PET["life"])
        self.assertEqual(save["emotion"], EXPECTED_PET["emotion"])
        settings = storage.normalize_settings({})
        self.assertEqual(settings, EXPECTED_SETTINGS)

    def test_type_errors_are_tolerated(self):
        save = storage.normalize_pet_save({
            "life": {"health": "bad", "health_max": 80, "status": "??", "revive_coins": -4},
            "emotion": {"current": "", "pad": "bad"},
            "lease": {"expire_at": "x"},
            "appearance": {"skin": 123},
        })
        self.assertEqual(save["life"]["health"], 80)
        self.assertEqual(save["life"]["health_max"], 80)
        self.assertEqual(save["life"]["status"], "healthy")
        self.assertEqual(save["life"]["revive_coins"], 0)
        self.assertEqual(save["emotion"]["current"], "calm")
        self.assertEqual(save["emotion"]["pad"], [0.0, 0.0, 0.0])
        self.assertEqual(save["lease"]["expire_at"], 0)
        self.assertEqual(save["appearance"]["skin"], "default")

    def test_old_settings_top_level_width_height_migrates(self):
        settings = storage.normalize_settings({"width": 333, "height": 444})
        self.assertEqual(settings["window"]["width"], 333)
        self.assertEqual(settings["window"]["height"], 444)
        self.assertEqual(settings["window"]["x"], 100)
        self.assertEqual(settings["save_version"], 3)

    def test_v1_pet_save_migrates_to_v3(self):
        migrated = storage.normalize_pet_save({
            "save_version": 1,
            "intimacy": {"current": 208, "max_ever": 208},
            "life": {
                "health": 1, "health_max": 80, "revive_coins": 0,
                "revive_count": 1, "status": "fakedead", "last_check_time": 123456,
            },
        })
        self.assertEqual(migrated["save_version"], 3)
        self.assertEqual(migrated["intimacy"], {"current": 100.0, "max_ever": 100.0})
        self.assertEqual(migrated["intimacy_stats"]["last_use_time"], 123456)
        self.assertEqual(migrated["records"], {"mood": [], "speech": [], "trajectory": []})
        unlocked = set(migrated["rules"]["unlocked"])
        self.assertTrue({"life_dying", "life_fakedead", "life_revive",
                         "life_recover_hourly", "revive_coin_free"} <= unlocked)
        # v3 新字段全部补齐，旧亲密度/生命/规则进度不丢。
        for section in ("economy", "inventory", "purchases", "dialogue", "response", "keymouse"):
            self.assertIn(section, migrated)
        self.assertEqual(migrated["economy"]["spirit_stones"], 0)
        self.assertEqual(migrated["life"]["health"], 1)
        self.assertEqual(migrated["life"]["status"], "fakedead")

    def test_records_are_capped_during_normalize(self):
        raw = {
            "records": {
                "mood": [{"time": index, "emotion": "happy"} for index in range(80)],
                "speech": [{"time": index, "text": "x"} for index in range(80)],
                "trajectory": [{"time": index, "x": index, "y": -index} for index in range(80)],
            }
        }
        save = storage.normalize_pet_save(raw)
        self.assertEqual(len(save["records"]["mood"]), 50)
        self.assertEqual(len(save["records"]["speech"]), 50)
        self.assertEqual(len(save["records"]["trajectory"]), 50)
        self.assertEqual(save["records"]["mood"][-1]["time"], 79)

    def test_interaction_intensity_is_optional_device_preference(self):
        base = storage.normalize_settings(storage.default_settings())
        self.assertNotIn("interaction", base)
        with_interaction = storage.normalize_settings({"interaction": {"intensity": "high"}})
        self.assertEqual(with_interaction["interaction"]["intensity"], "high")
        bad = storage.normalize_settings({"interaction": {"intensity": "crazy"}})
        self.assertNotIn("interaction", bad)

    def test_chat_and_voice_preferences_survive_roundtrip(self):
        settings = storage.normalize_settings({
            "chat": {"local_model": False},
            "voice": {"reply": True, "profile": " 序列1-阳子 ", "hotkey": " f9 "},
        })
        self.assertEqual(settings["chat"], {"local_model": False})
        self.assertEqual(
            settings["voice"], {"reply": True, "profile": "序列1-阳子", "hotkey": "F9"}
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            self.assertTrue(storage.save_settings(path, settings))
            loaded = storage.load_settings(path)
            self.assertEqual(loaded["chat"], {"local_model": False})
            self.assertEqual(loaded["voice"]["reply"], True)
            self.assertEqual(loaded["voice"]["profile"], "序列1-阳子")
            self.assertEqual(loaded["voice"]["hotkey"], "F9")
        # 旧版本保存的“我的声音”读取时迁移到新名称。
        legacy = storage.normalize_settings({"voice": {"profile": "我的声音"}})
        self.assertEqual(legacy["voice"]["profile"], "序列1-阳子")
        guided = storage.normalize_settings({
            "chat": {"local_model": True}, "guide": {"seen": True},
        })
        self.assertIs(guided["guide"]["seen"], True)

    def test_invalid_chat_and_voice_preferences_are_dropped(self):
        settings = storage.normalize_settings({
            "chat": {"local_model": "yes"},
            "voice": {"reply": 1, "profile": "   ", "hotkey": "F99"},
        })
        self.assertNotIn("chat", settings)
        self.assertNotIn("voice", settings)
        self.assertNotIn("guide", storage.normalize_settings({"guide": {"seen": "yes"}}))
        off = storage.normalize_settings({"voice": {"reply": False}})
        self.assertEqual(off["voice"], {"reply": False})

    def test_load_missing_or_corrupt_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(storage.load_pet_save(root / "pet_save.json"), EXPECTED_PET)
            self.assertEqual(storage.load_settings(root / "settings.json"), EXPECTED_SETTINGS)
            (root / "pet_save.json").write_text("{broken", encoding="utf-8")
            self.assertEqual(storage.load_pet_save(root / "pet_save.json"), EXPECTED_PET)

    def test_split_files_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pet_path = root / "pet_save.json"
            settings_path = root / "settings.json"
            pet = storage.default_pet_save()
            pet["life"]["health"] = 42
            settings = storage.default_settings()
            settings["window"]["x"] = 222
            self.assertTrue(storage.save_pet_save(pet_path, pet))
            self.assertTrue(storage.save_settings(settings_path, settings))
            self.assertEqual(storage.load_pet_save(pet_path)["life"]["health"], 42)
            self.assertEqual(storage.load_settings(settings_path)["window"]["x"], 222)
            # 两个文件互不包含对方字段
            self.assertNotIn("window", json.loads(pet_path.read_text(encoding="utf-8")))
            self.assertNotIn("life", json.loads(settings_path.read_text(encoding="utf-8")))

    def test_atomic_write_keeps_original_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "pet_save.json"
            original = storage.default_pet_save()
            original["life"]["health"] = 55
            self.assertTrue(storage.save_pet_save(path, original))
            before = path.read_text(encoding="utf-8")
            broken = storage.default_pet_save()
            broken["life"]["health"] = 1
            with mock.patch("core.storage.os.replace", side_effect=OSError("disk full")):
                self.assertFalse(storage.atomic_write_json(path, broken))
            self.assertEqual(path.read_text(encoding="utf-8"), before)
            self.assertEqual(list(root.glob("*.tmp")), [])

    def test_atomic_write_leaves_no_temp_files_on_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "settings.json"
            self.assertTrue(storage.save_settings(path, storage.default_settings()))
            self.assertTrue(path.exists())
            self.assertEqual(list(root.glob("*.tmp")), [])
            # 文件是正常 JSON
            json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
