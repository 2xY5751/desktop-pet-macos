# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""待定项只留占位：模型、道具、回忆录、免费复活币、跨端迁移。"""
from __future__ import annotations

import copy
import unittest

from tests._support import ROOT  # noqa: F401
from core import items, memoir, migration, pet_model, revive_coin
from core.storage import default_pet_save


class PlaceholderTests(unittest.TestCase):
    def test_pet_model_is_explicit_placeholder(self):
        self.assertTrue(pet_model.PET_MODEL_PENDING)
        model = pet_model.PetModel()
        self.assertEqual(model.describe()["implemented"], False)
        with self.assertRaises(NotImplementedError):
            model.build({})
        with self.assertRaises(NotImplementedError):
            model.update({}, 0.1)
        with self.assertRaises(NotImplementedError):
            pet_model.build_model({})

    def test_items_placeholders_do_not_modify_save(self):
        save = default_pet_save()
        before = copy.deepcopy(save)
        # 恢复规则已定稿（营养餐 +15、暖棉窝 24h x2），旧占位接口仍不写存档
        self.assertFalse(items.RECOVERY_RULES_PENDING)
        self.assertFalse(items.use_recovery_item(save, "any", 100))
        self.assertFalse(items.apply_recovery_item(save, {}, 100))
        self.assertEqual(items.acceleration_rate(save), 1.0)
        self.assertEqual(save, before)

    def test_memoir_placeholders(self):
        save = default_pet_save()
        before = copy.deepcopy(save)
        self.assertTrue(memoir.MEMOIR_RULES_PENDING)
        self.assertFalse(memoir.can_write_memoir(save))
        self.assertFalse(memoir.write_memoir_entry(save, {"text": "x"}))
        self.assertIsNone(memoir.read_memoir(save))
        self.assertEqual(save, before)

    def test_free_coin_rules_closed_no_grant(self):
        save = default_pet_save()
        before = copy.deepcopy(save)
        # 复活币规则已定稿：总共 5 个、用完不补、没有免费入口
        self.assertFalse(revive_coin.FREE_COIN_RULES_PENDING)
        self.assertFalse(revive_coin.claim_free_coin(save, 100))
        self.assertFalse(revive_coin.free_coin_available(save, 100))
        self.assertEqual(save, before)
        self.assertEqual(save["life"]["revive_coins"], 5)

    def test_migration_is_design_only(self):
        self.assertFalse(migration.MIGRATION_IMPLEMENTED)
        save = default_pet_save()
        self.assertEqual(set(save["lease"]), set(migration.LEASE_FIELDS))
        with self.assertRaises(migration.MigrationNotImplemented):
            migration.heartbeat(save, "device", 100, 60)
        with self.assertRaises(migration.MigrationNotImplemented):
            migration.release_lease(save, "device", 100)
        with self.assertRaises(migration.MigrationNotImplemented):
            migration.take_over(save, "device", 100, 60)
        self.assertFalse(migration.can_take_over(save, "device", 100))


if __name__ == "__main__":
    unittest.main()
