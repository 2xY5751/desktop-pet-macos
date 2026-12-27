# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""按键字块雨测试：label 整理、纯逻辑粒子（生成/重力/过期/上限）、PetView 绘制与 PetApp 接线。"""
from __future__ import annotations

import os
import random
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests._support import isolated_pet_data  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui.key_rain import (  # noqa: E402
    GRAVITY,
    KEYCAP_COLORS,
    MAX_DROPS,
    MAX_LABEL_CHARS,
    KeyDrop,
    KeyRain,
    normalize_key_label,
)


class KeyLabelTests(unittest.TestCase):
    def test_letters_digits_and_special_symbols_keep_the_key_text(self):
        for label in ("A", "z", "7", ";", "[", "\\", "←", "空格", "回车", "Shift"):
            with self.subTest(label=label):
                self.assertEqual(normalize_key_label(label), label)

    def test_whitespace_is_collapsed_and_blank_falls_back_to_placeholder(self):
        self.assertEqual(normalize_key_label(" A \n"), "A")
        self.assertEqual(normalize_key_label("   "), "?")
        self.assertEqual(normalize_key_label(""), "?")
        self.assertEqual(normalize_key_label(None), "?")

    def test_overlong_label_is_truncated(self):
        label = normalize_key_label("PrintScreenLong")
        self.assertEqual(len(label), MAX_LABEL_CHARS)
        self.assertEqual(label, "PrintScr")


class KeyRainLogicTests(unittest.TestCase):
    def _rain(self, seed=7, **kwargs):
        return KeyRain(rng=random.Random(seed), **kwargs)

    def test_spawn_creates_labelled_drop_around_the_body(self):
        rain = self._rain()
        drop = rain.spawn("Q", 200, 200)
        self.assertIsNotNone(drop)
        self.assertEqual(len(rain), 1)
        self.assertEqual(rain.drops, (drop,))
        self.assertEqual(drop.label, "Q")
        self.assertIn(drop.color, KEYCAP_COLORS)
        self.assertGreater(drop.ttl, 0.0)
        self.assertGreater(drop.size, 0.0)
        self.assertEqual(drop.age, 0.0)
        self.assertTrue(0.0 <= drop.x <= 200.0)
        self.assertTrue(0.0 <= drop.y <= 200.0)

    def test_spawn_scales_with_view_size(self):
        small = KeyRain(rng=random.Random(1)).spawn("A", 100, 100)
        big = KeyRain(rng=random.Random(1)).spawn("A", 400, 400)
        self.assertIsNotNone(small)
        self.assertIsNotNone(big)
        self.assertAlmostEqual(big.size, small.size * 4.0, places=6)

    def test_tick_applies_gravity_and_velocity(self):
        rain = self._rain()
        drop = rain.spawn("A", 200, 200)
        rain.tick(0.1, 200, 200)
        first = rain.drops[0]
        self.assertAlmostEqual(first.vy, drop.vy + GRAVITY * drop.unit * 0.1, places=6)
        self.assertAlmostEqual(first.x, drop.x + drop.vx * 0.1, places=6)
        self.assertAlmostEqual(first.y, drop.y + first.vy * 0.1, places=6)
        self.assertAlmostEqual(first.age, 0.1, places=6)
        self.assertAlmostEqual(first.angle, drop.angle + drop.spin * 0.1, places=6)
        # 快照是不可变对象：tick 生成新对象，旧快照不会被悄悄改掉（视图靠比较新快照重绘）。
        self.assertNotEqual(rain.drops[0], drop)
        self.assertEqual(drop.age, 0.0)

    def test_drop_falls_down_over_time_and_leaves_the_view(self):
        rain = self._rain()
        drop = rain.spawn("A", 200, 200)
        lowest = drop.y
        for _ in range(400):
            rain.tick(0.05, 200, 200)
            if not rain:
                break
            lowest = max(lowest, rain.drops[0].y)
        self.assertEqual(len(rain), 0)
        self.assertGreater(lowest, drop.y)

    def test_drop_expires_at_its_ttl(self):
        rain = self._rain()
        drop = rain.spawn("A", 200, 200)
        rain.tick(drop.ttl + 0.01, 200, 200)
        self.assertEqual(len(rain), 0)

    def test_max_drops_cap_keeps_the_newest(self):
        rain = KeyRain(rng=random.Random(1), max_drops=3)
        for index in range(6):
            rain.spawn(str(index), 200, 200)
        self.assertEqual(len(rain), 3)
        self.assertEqual([d.label for d in rain.drops], ["3", "4", "5"])

    def test_invalid_spawn_size_returns_none(self):
        rain = self._rain()
        for width, height in ((0, 200), (200, 0), (-5, 200), ("x", 200), (float("nan"), 200)):
            with self.subTest(width=width, height=height):
                self.assertIsNone(rain.spawn("A", width, height))
        self.assertEqual(len(rain), 0)

    def test_invalid_dt_does_not_change_drops(self):
        rain = self._rain()
        rain.spawn("A", 200, 200)
        before = rain.drops
        for bad in (None, "x", float("nan"), -1.0, 0.0, float("inf")):
            rain.tick(bad, 200, 200)
        self.assertEqual(rain.drops, before)

    def test_clear_removes_everything(self):
        rain = self._rain()
        rain.spawn("A", 200, 200)
        rain.spawn("B", 200, 200)
        rain.clear()
        self.assertEqual(len(rain), 0)
        self.assertEqual(rain.drops, ())

    def test_max_drops_default_is_sane(self):
        self.assertGreaterEqual(MAX_DROPS, 16)
        rain = self._rain()
        for _ in range(MAX_DROPS + 5):
            rain.spawn("A", 200, 200)
        self.assertEqual(len(rain), MAX_DROPS)


class KeyRainViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _view(self):
        from ui.pet_view import PetView
        from ui.sprite_assets import DEFAULT_FORM, SpriteStore

        view = PetView(size=200)
        view.set_sprite(SpriteStore().get(DEFAULT_FORM, "normal"), animate=False)
        return view

    def _drop(self, **overrides):
        values = dict(
            label="A", x=100.0, y=100.0, vx=0.0, vy=0.0, age=0.5, ttl=1.0,
            size=28.0, angle=0.0, spin=0.0, color="#FFD166", unit=1.0,
        )
        values.update(overrides)
        return KeyDrop(**values)

    def test_set_key_drops_roundtrip_and_paints_over_sprite(self):
        view = self._view()
        baseline = view.grab().toImage()
        self.assertEqual(view.key_drops(), ())
        drop = self._drop()
        view.set_key_drops((drop,))
        self.assertEqual(view.key_drops(), (drop,))
        self.assertNotEqual(view.grab().toImage(), baseline)
        view.set_key_drops(())
        self.assertEqual(view.key_drops(), ())
        self.assertEqual(view.grab().toImage(), baseline)

    def test_long_label_and_rotation_paint_without_crash(self):
        view = self._view()
        baseline = view.grab().toImage()
        view.set_key_drops((
            self._drop(label="左Shift", size=14.0, angle=31.0, color="#8FD3FF"),
            self._drop(label="←", x=30.0, size=22.0, angle=-22.0, color="#not-a-color"),
        ))
        image = view.grab().toImage()
        self.assertFalse(image.isNull())
        self.assertNotEqual(image, baseline)

    def test_invisible_or_bad_drops_are_skipped_without_crash(self):
        view = self._view()
        baseline = view.grab().toImage()
        view.set_key_drops((
            self._drop(age=0.0),                     # 淡入起点：完全透明
            self._drop(age=1.0, ttl=1.0),            # 已过期
            self._drop(label=""),                    # 空 label
            object(),                                # 垃圾对象
        ))
        image = view.grab().toImage()
        self.assertFalse(image.isNull())
        self.assertEqual(image, baseline)  # 这些都不可见

    def test_set_key_drops_accepts_none_and_garbage(self):
        view = self._view()
        view.set_key_drops(None)
        self.assertEqual(view.key_drops(), ())
        view.set_key_drops(123)  # 不可迭代 → 当作清空，不抛异常
        self.assertEqual(view.key_drops(), ())


class KeyRainPetAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_pet(self):
        from ui.main import PetApp

        pet = PetApp()
        self.app.processEvents()
        pet.frame_timer.stop()
        pet.sprite_animator.stop()
        return pet

    @staticmethod
    def _enable_keyboard(pet, *, privacy=False):
        pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE, {
            "enabled": True, "privacy_mode": privacy, "show_keyboard": True,
        })

    def test_keyboard_shown_keypress_spawns_matching_glyph_and_paints(self):
        with isolated_pet_data():
            pet = self._make_pet()
            try:
                self.assertEqual(len(pet.key_rain), 0)
                self._enable_keyboard(pet)
                self.assertTrue(pet._sync_active)
                pet._on_frame(0.0)
                baseline = pet.view.grab().toImage()

                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "Q"})
                self.assertEqual(len(pet.key_rain), 1)
                self.assertEqual(pet.key_rain.drops[0].label, "Q")
                pet._on_frame(0.0)
                self.assertGreater(len(pet.view.key_drops()), 0)
                self.assertNotEqual(pet.view.grab().toImage(), baseline)

                # 松键不会再生成字块；只有按下沿才生成。
                count = len(pet.key_rain)
                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY_UP, {"key": "Q"})
                self.assertEqual(len(pet.key_rain), count)

                # 特殊符号原样显示。
                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": ";"})
                self.assertEqual([d.label for d in pet.key_rain.drops], ["Q", ";"])
            finally:
                pet.quit()

    def test_frame_loop_advances_glyphs_and_clears_when_keyboard_hidden(self):
        with isolated_pet_data():
            pet = self._make_pet()
            try:
                self._enable_keyboard(pet)
                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "A"})
                pet._on_frame(0.0)
                first = pet.view.key_drops()[0]
                pet._on_frame(0.1)
                moved = pet.view.key_drops()[0]
                self.assertAlmostEqual(moved.age, first.age + 0.1, places=6)
                self.assertNotEqual((moved.x, moved.y), (first.x, first.y))

                # 隐藏键盘：下一帧清空并停止生成。
                pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE, {"show_keyboard": False})
                pet._on_frame(0.0)
                self.assertEqual(len(pet.key_rain), 0)
                self.assertEqual(pet.view.key_drops(), ())
                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "B"})
                self.assertEqual(len(pet.key_rain), 0)
            finally:
                pet.quit()

    def test_privacy_mode_only_spawns_neutral_dots_and_clears_old_letters(self):
        with isolated_pet_data():
            pet = self._make_pet()
            try:
                self._enable_keyboard(pet, privacy=False)
                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "Z"})
                self.assertEqual([d.label for d in pet.key_rain.drops], ["Z"])
                self.assertTrue(pet._keyboard_glyphs_active())

                # 切隐私：旧的字母字块立刻清掉；之后敲键只得到中性圆点。
                pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE, {"privacy_mode": True})
                self.assertEqual(len(pet.key_rain), 0)
                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "Y"})
                labels = [d.label for d in pet.key_rain.drops]
                self.assertEqual(labels, ["•"])
                self.assertNotIn("Y", labels)
                pet._on_frame(0.0)
                self.assertEqual([d.label for d in pet.view.key_drops()], ["•"])
            finally:
                pet.quit()

    def test_keyboard_disabled_spawns_nothing(self):
        with isolated_pet_data():
            pet = self._make_pet()
            try:
                # 仅开启键鼠同步但显式隐藏键盘 → 不属于“显示键盘”，不生成字块。
                pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE, {
                    "enabled": True, "privacy_mode": False, "show_keyboard": False,
                })
                pet._on_frame(0.0)
                pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "A"})
                pet._on_frame(0.0)
                self.assertEqual(len(pet.key_rain), 0)
                self.assertEqual(pet.view.key_drops(), ())
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
