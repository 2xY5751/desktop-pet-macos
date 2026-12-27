# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""纯代码头饰 / 配饰测试：alpha 头顶探测、各装饰可绘制、PetView 接入、商店可买可装备。"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tests._support import isolated_pet_data  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui.decorations import (  # noqa: E402
    ACCESSORY_NAMES,
    HEADWEAR_NAMES,
    detect_head_anchor,
    paint_decorations,
)


def _make_app():
    return QApplication.instance() or QApplication([])


def _transparent(size=240):
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    return image


def _has_visible_alpha(image):
    w, h = image.width(), image.height()
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            if image.pixelColor(x, y).alpha() > 0:
                return True
    return False


class _Dummy:
    pass


class HeadAnchorTests(unittest.TestCase):
    def test_finds_top_band_center_of_alpha_shape(self):
        image = _transparent(200)
        painter = QPainter(image)
        painter.fillRect(60, 40, 80, 120, QColor("#334455"))
        painter.end()
        u, v = detect_head_anchor(image)
        self.assertAlmostEqual(v, 40 / 200.0, places=2)
        self.assertAlmostEqual(u, 0.5, delta=0.02)

    def test_empty_or_bad_input_falls_back(self):
        for bad in (None, QImage(), _Dummy()):
            with self.subTest(bad=type(bad).__name__):
                u, v = detect_head_anchor(bad)
                self.assertEqual((u, v), (0.5, 0.06))
        transparent = _transparent(64)
        self.assertEqual(detect_head_anchor(transparent), (0.5, 0.06))


class DecorationPaintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    def _paint(self, headwear="none", accessory="none", anchor=(0.5, 0.08), seconds=0.4):
        image = _transparent(300)
        painter = QPainter(image)
        painter.scale(300.0, 300.0)
        paint_decorations(painter, anchor, headwear, accessory, seconds)
        painter.end()
        return image

    def test_every_headwear_and_accessory_draws_something(self):
        self.assertEqual(set(HEADWEAR_NAMES), {"bow", "flower", "crown", "halo"})
        self.assertEqual(set(ACCESSORY_NAMES), {"stars"})
        for name in HEADWEAR_NAMES:
            with self.subTest(headwear=name):
                self.assertTrue(_has_visible_alpha(self._paint(headwear=name)), name)
        for name in ACCESSORY_NAMES:
            with self.subTest(accessory=name):
                self.assertTrue(_has_visible_alpha(self._paint(accessory=name)), name)

    def test_headwear_and_accessory_can_combine(self):
        one = self._paint(headwear="crown")
        two = self._paint(headwear="crown", accessory="stars")
        self.assertNotEqual(one, two)

    def test_none_and_unknown_draw_nothing(self):
        plain = self._paint()
        self.assertFalse(_has_visible_alpha(plain))
        for h, a in (
            ("dragon", "none"),
            ("none", "unknown"),
            (None, None),
            (123, "unknown"),
            # 旧的灵芽 / 流云已经删除，现在传入必须当作未知、不画任何东西
            ("sprout", "cloud"),
        ):
            with self.subTest(headwear=h, accessory=a):
                self.assertFalse(_has_visible_alpha(self._paint(headwear=h, accessory=a)))

    def test_animation_time_changes_some_pixels(self):
        a = self._paint(headwear="halo", seconds=0.0)
        b = self._paint(headwear="halo", seconds=1.2)
        self.assertNotEqual(a, b)
        # 坏的 seconds / anchor 不崩（回退默认）
        c = self._paint(headwear="crown", anchor=(float("nan"), None), seconds="oops")
        self.assertFalse(c.isNull())


class PetViewDecorationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    def _view(self, form="chibi"):
        from ui.pet_view import PetView
        from ui.sprite_assets import SpriteStore

        view = PetView(size=220)
        view.set_sprite(SpriteStore().get(form, "normal"), animate=False)
        return view

    def test_set_decorations_roundtrip_and_paints_over_sprite(self):
        view = self._view()
        baseline = view.grab().toImage()
        self.assertEqual(view.decorations, ("none", "none"))

        view.set_decorations("crown", "stars")
        self.assertEqual(view.decorations, ("crown", "stars"))
        with_crown = view.grab().toImage()
        self.assertNotEqual(with_crown, baseline)

        # 未知/非法装饰名按 none；与基线一致
        view.set_decorations("dragon", "unknown")
        self.assertEqual(view.decorations, ("none", "none"))
        self.assertEqual(view.grab().toImage(), baseline)
        view.set_decorations(None, 123)
        self.assertEqual(view.decorations, ("none", "none"))

    def test_decor_time_changes_render_and_same_names_is_stable(self):
        view = self._view("human")
        view.set_decorations("halo", "none")
        first = view.grab().toImage()
        view.tick_decorations(1.3)
        second = view.grab().toImage()
        self.assertNotEqual(first, second)
        # 没有装饰时 tick 不改画面
        view.set_decorations("none", "none")
        plain = view.grab().toImage()
        view.tick_decorations(0.5)
        self.assertEqual(view.grab().toImage(), plain)

    def test_decorations_follow_mirror_and_lean_without_crash(self):
        view = self._view("chibi")
        view.set_decorations("crown", "stars")
        view.set_mirror(True)
        self.assertFalse(view.grab().isNull())
        view.set_mirror(False)
        view.set_lean(-25.0)
        self.assertFalse(view.grab().isNull())
        view.set_lean(0.0)
        self.assertEqual(view.decorations, ("crown", "stars"))
        # 旧名字不再接受
        view.set_decorations("sprout", "cloud")
        self.assertEqual(view.decorations, ("none", "none"))

    def test_anchor_cache_reused_for_same_pixmap(self):
        view = self._view()
        pix = view.sprite()
        first = view._head_anchor(pix)
        self.assertIn(pix.cacheKey(), view._decor_anchor_cache)
        self.assertEqual(view._head_anchor(pix), first)


class DecorationShopAndAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    def test_new_cosmetics_are_in_catalog_with_equip_effects(self):
        from core import items

        by_id = {item["id"]: item for item in items.catalog_items(status="healthy", species="cat")}
        expected = {
            "headwear_bow": ("headwear", "bow", 12),
            "headwear_flower": ("headwear", "flower", 10),
            "headwear_crown": ("headwear", "crown", 24),
            "headwear_halo": ("headwear", "halo", 20),
            "accessory_stars": ("accessory", "stars", 16),
        }
        for item_id, (slot, value, price) in expected.items():
            with self.subTest(item=item_id):
                item = by_id[item_id]
                self.assertEqual(item["category"], "appearance")
                self.assertEqual(item["price"], price)
                self.assertEqual(item["effect"], {"type": "equip", "slot": slot, "value": value})
                self.assertTrue(item["permanent"])

    def test_buying_new_cosmetic_deducts_stones_and_can_equip(self):
        from core import items
        from core.shop import ShopSystem

        save = {
            "life": {"status": "healthy", "health": 100},
            "appearance": {"species": "cat", "skin": "default", "headwear": "none", "accessory": "none"},
            "economy": {"spirit_stones": 50, "lifetime_earned": 50, "lifetime_spent": 0},
            "inventory": {"owned": {}, "equipped": {"skin": "default", "headwear": "none", "accessory": "none"}, "active_effects": []},
            "purchases": [],
        }
        shop = ShopSystem(save)
        bought = shop.buy("headwear_crown", 100)
        self.assertTrue(bought["ok"], bought)
        self.assertEqual(shop.balance(), 50 - 24)
        self.assertEqual(shop.owned("headwear_crown"), 1)
        used = shop.use("headwear_crown", 100)
        self.assertTrue(used["ok"], used)
        self.assertEqual(used["reason"], "equipped")
        self.assertEqual(shop.equipped()["headwear"], "crown")
        self.assertEqual(save["appearance"]["headwear"], "crown")

    def test_pet_app_syncs_equipped_headwear_to_pet_view(self):
        from ui import core_adapter
        from ui.main import PetApp

        with isolated_pet_data():
            pet = PetApp()
            self.app.processEvents()
            pet.frame_timer.stop()
            pet.sprite_animator.stop()
            try:
                baseline = pet.view.grab().toImage()
                self.assertEqual(pet.view.decorations, ("none", "none"))
                engine = None
                try:
                    from core import pet_interface

                    engine = pet_interface._engine
                except Exception:
                    engine = None
                if engine is None:
                    self.skipTest("拿不到 core engine")
                # 直接给库存一件新头饰，走正式的 shop.use 装备路径
                engine.shop._inventory["owned"]["headwear_crown"] = 1
                self.assertTrue(engine.shop.use("headwear_crown", engine._now())["ok"])
                pet._on_frame(0.0)
                self.assertEqual(pet.view.decorations, ("crown", "none"))
                self.assertNotEqual(pet.view.grab().toImage(), baseline)
                with_crown = pet.view.grab().toImage()
                # 再换一件：画面变了，装饰槽同步
                engine.shop._inventory["owned"]["headwear_halo"] = 1
                self.assertTrue(engine.shop.use("headwear_halo", engine._now())["ok"])
                pet._on_frame(0.0)
                self.assertEqual(pet.view.decorations, ("halo", "none"))
                self.assertNotEqual(pet.view.grab().toImage(), with_crown)
                self.assertEqual(pet.view.decorations, (core_adapter.pet_get_ui_state()["appearance"]["headwear"], "none"))

                # 面板真的提供“卸下”：点击后立绘立刻取下，但所有权仍在，能再装备。
                pet.panel._refresh_ui_state()
                self.app.processEvents()
                unequip_key = ("headwear_halo", "unequip")
                self.assertIn(unequip_key, pet.panel._shop_action_buttons)
                self.assertEqual(pet.panel._shop_action_buttons[unequip_key].text(), "卸下")
                pet.panel._shop_action_buttons[unequip_key].click()
                pet._on_frame(0.0)
                self.assertEqual(pet.view.decorations, ("none", "none"))
                self.assertEqual(engine.shop.equipped()["headwear"], "none")
                self.assertEqual(engine.shop.owned("headwear_halo"), 1)
                self.assertIn(("headwear_halo", "use"), pet.panel._shop_action_buttons)
                self.assertTrue(engine.shop.use("headwear_halo", engine._now())["ok"])
                pet.panel._refresh_ui_state()
                pet._on_frame(0.0)
                self.assertEqual(pet.view.decorations, ("halo", "none"))

                # 用户要求：装饰目前只给 Q版，人形态暂不显示（装备值不动）。
                self.assertTrue(pet.set_form("human"))
                pet._on_frame(0.0)
                self.assertEqual(pet.view.decorations, ("none", "none"))
                self.assertEqual(core_adapter.pet_get_ui_state()["appearance"]["headwear"], "halo")
                self.assertTrue(pet.set_form("chibi"))
                pet._on_frame(0.0)
                self.assertEqual(pet.view.decorations, ("halo", "none"))
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
