# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""拖拽甩动：倾角换算纯函数、视图倾角夹取、held 单帧素材优先与缺失回退。"""
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import main as ui_main  # noqa: E402
from ui.pet_view import LEAN_MAX_DEGREES, PetView  # noqa: E402
from ui.sprite_assets import SpriteStore  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class DragLeanPureTests(unittest.TestCase):
    def test_still_is_zero(self):
        self.assertEqual(ui_main.drag_lean_target(0), 0.0)

    def test_body_trails_opposite_to_motion(self):
        # 向右快速拖动（vx>0）→ 身体向左拖尾，倾角为负。
        self.assertLess(ui_main.drag_lean_target(300), 0.0)
        self.assertGreater(ui_main.drag_lean_target(-300), 0.0)

    def test_scales_with_speed(self):
        slow = abs(ui_main.drag_lean_target(120))
        fast = abs(ui_main.drag_lean_target(360))
        self.assertGreater(fast, slow)

    def test_clamped_to_max(self):
        self.assertAlmostEqual(ui_main.drag_lean_target(100000), -ui_main.DRAG_LEAN_MAX)
        self.assertAlmostEqual(ui_main.drag_lean_target(-100000), ui_main.DRAG_LEAN_MAX)

    def test_invalid_input_is_zero(self):
        for bad in (None, "x", float("nan"), float("inf"), float("-inf")):
            self.assertEqual(ui_main.drag_lean_target(bad), 0.0)


class PetViewLeanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_clamped_and_reset(self):
        view = PetView(200)
        view.set_lean(10)
        self.assertAlmostEqual(view.lean, 10.0)
        view.set_lean(999)
        self.assertAlmostEqual(view.lean, LEAN_MAX_DEGREES)
        view.set_lean(-999)
        self.assertAlmostEqual(view.lean, -LEAN_MAX_DEGREES)
        view.set_lean(float("nan"))
        self.assertAlmostEqual(view.lean, -LEAN_MAX_DEGREES)
        view.set_lean(None)
        self.assertAlmostEqual(view.lean, -LEAN_MAX_DEGREES)
        view.set_lean(0)
        self.assertEqual(view.lean, 0.0)

    def test_lean_keeps_top_region_in_place(self):
        """绕上部被揪住点旋转：顶部中间仍在原位，底部会甩开。"""
        store = SpriteStore(assets_dir=ROOT / "assets")
        pixmap = store.get("human", "held")
        if pixmap is None:  # 素材缺失时跳过（不构建假素材）
            self.skipTest("human held 素材不存在")
        view = PetView(200)
        view.set_sprite(pixmap, animate=False)
        upright = view.grab().toImage()
        view.set_lean(18)
        tilted = view.grab().toImage()
        self.assertFalse(tilted.isNull())
        # 立绘上部 1/10 高度范围内仍有不透明像素（顶部就是被揪住的锚点）
        top = int(view.height() * 0.10)
        for y in range(max(0, top - 6), min(top + 6, view.height())):
            has_alpha = any(
                upright.pixelColor(x, y).alpha() > 0 for x in range(0, view.width(), 4)
            )
            tilted_has = any(
                tilted.pixelColor(x, y).alpha() > 0 for x in range(0, view.width(), 4)
            )
            if has_alpha:
                self.assertTrue(tilted_has, "顶部锚点附近像素不应被旋转甩空")


class HeldAssetTests(unittest.TestCase):
    def test_human_has_held_frame(self):
        store = SpriteStore(assets_dir=ROOT / "assets")
        self.assertTrue(store.has("human", "held"))

    def test_both_forms_have_held_frame(self):
        store = SpriteStore(assets_dir=ROOT / "assets")
        self.assertTrue(store.has("human", "held"))
        self.assertTrue(store.has("chibi", "held"))

    def test_missing_key_reports_false(self):
        store = SpriteStore(assets_dir=ROOT / "assets")
        self.assertFalse(store.has("human", "不存在的key"))
        self.assertFalse(store.has("human", "../etc"))
        self.assertFalse(store.has("wolf", "held"))

    def test_held_frame_is_1024_rgba(self):
        path = ROOT / "assets" / "人形态" / "人形态_held.png"
        self.assertTrue(path.is_file())
        from PySide6.QtGui import QImage

        image = QImage(str(path))
        self.assertFalse(image.isNull())
        self.assertEqual((image.width(), image.height()), (1024, 1024))
        self.assertTrue(image.hasAlphaChannel())


if __name__ == "__main__":
    unittest.main()
