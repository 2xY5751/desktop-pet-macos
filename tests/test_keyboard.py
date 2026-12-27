# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""补充改造：纯代码参数化键盘几何、按键高亮/下沉、隐私整体反馈、开关/持久化。

本文件为新增测试，不改动此前 188 个测试。
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from tests._support import isolated_pet_data  # noqa: E402
from core import appearance, keyboard_layout as layout, storage  # noqa: E402
from core.geometry import rounded_rect_points  # noqa: E402
from core.keymouse import (  # noqa: E402
    MAX_KEY_HOLD_SECONDS,
    OVERALL_KEY_HOLD_SECONDS,
    KeyMouseSync,
)


def _keyboard_shapes(scene):
    count = 1 + len(layout.key_definitions())
    # scene 末尾可能追加浮动键名 text 图元；键盘几何只数 polygon 图元。
    polygons = [shape for shape in scene["shapes"] if shape.get("type") != "text"]
    return polygons[-count:]


def _key_index(key_id):
    return 1 + layout.KEY_IDS.index(key_id)


def _transparent_keyboard_count(scene):
    return sum(
        1
        for shape in _keyboard_shapes(scene)
        if isinstance(shape.get("fill"), list)
        and len(shape["fill"]) == 4
        and shape["fill"][3] == 0
        and shape.get("stroke") is None
    )


class KeyboardGeometryTests(unittest.TestCase):
    def test_layout_is_parametric_with_main_area_and_space(self):
        keys = layout.key_definitions()
        self.assertEqual(len(keys), len(layout.KEY_IDS))
        self.assertEqual(len(layout.KEY_IDS), len(set(layout.KEY_IDS)))
        self.assertEqual(len(layout.KEYBOARD_ROWS), 5)
        for row in layout.KEYBOARD_ROWS:
            self.assertAlmostEqual(sum(item[1] for item in row), layout.KEYBOARD_ROW_UNITS)
        by_id = {key["id"]: key for key in keys}
        self.assertIn("SPACE", by_id)
        self.assertIn("A", by_id)
        self.assertIn("ENTER", by_id)
        self.assertGreater(by_id["SPACE"]["width"], by_id["A"]["width"] * 4)
        for key in keys:
            self.assertGreater(key["width"], 0)
            self.assertEqual(key["height"], layout.KEY_HEIGHT)
            self.assertGreater(key["radius"], 0)
        # 左右修饰键各有独立物理键位；监听器的显示名能映射到对应键帽
        from ui.keymouse_listener import key_name_from_vk

        for vk, expected_id in (
            (0xA0, "LSHIFT"), (0xA1, "RSHIFT"), (0xA2, "LCTRL"), (0xA3, "RCTRL"),
            (0xA4, "LALT"), (0xA5, "RALT"), (0x5B, "LWIN"), (0x5C, "RWIN"),
        ):
            self.assertEqual(layout.key_id_for_label(key_name_from_vk(vk)), expected_id, vk)

    def test_keyboard_geometry_stays_inside_base_canvas_and_below_head(self):
        bounds = layout.keyboard_bounds()
        self.assertGreaterEqual(bounds["min_x"], 0)
        self.assertLessEqual(bounds["max_x"], 200)
        self.assertGreaterEqual(bounds["min_y"], 0)
        self.assertLessEqual(bounds["max_y"], 200)
        scene = appearance.build_scene(show_keyboard=True)
        self.assertEqual(scene["canvas"], {"width": 200, "height": 200})
        kb = _keyboard_shapes(scene)
        for shape in kb:
            self.assertTrue(shape["points"])
            for x, y in shape["points"]:
                self.assertGreaterEqual(x, 0)
                self.assertLessEqual(x, 200)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(y, 200)
        # 显示键盘时本体上移缩小：键盘的所有点都位于头部主体下方（阴影/底板允许轻微贴近）。
        all_polygons = [shape for shape in scene["shapes"] if shape.get("type") != "text"]
        pet_shapes = all_polygons[: -len(kb)]
        # pet_shapes[0] 是缩放后的贴地阴影；其余为头部/光环本体。
        head_body_bottom = max(
            point[1] for shape in pet_shapes[1:] for point in shape["points"]
        )
        keyboard_top = min(point[1] for shape in kb for point in shape["points"])
        self.assertLess(head_body_bottom, keyboard_top)

    def test_rounded_rect_points_are_closed_parametric_corner_lists(self):
        points = rounded_rect_points(10, 20, 30, 12, radius=3, segments=3)
        self.assertEqual(len(points), 4 * (3 + 1))
        for x, y in points:
            self.assertGreaterEqual(x, 10 - 1e-9)
            self.assertLessEqual(x, 40 + 1e-9)
            self.assertGreaterEqual(y, 20 - 1e-9)
            self.assertLessEqual(y, 32 + 1e-9)
        # 有圆角时不应出现尖角顶点 (10,20)/(40,20)/(40,32)/(10,32)
        sharp = {(10.0, 20.0), (40.0, 20.0), (40.0, 32.0), (10.0, 32.0)}
        self.assertFalse(any((x, y) in sharp for x, y in points))
        self.assertEqual(rounded_rect_points(0, 0, 10, 5, radius=0), [
            [0.0, 0.0], [10.0, 0.0], [10.0, 5.0], [0.0, 5.0],
        ])
        self.assertEqual(rounded_rect_points(0, 0, 0, 5, 1), [])
        self.assertEqual(rounded_rect_points("bad", 0, 5, 5, 1), [])
        # 半径超过短边一半时安全收敛，不产生越界点
        clamped = rounded_rect_points(0, 0, 20, 6, radius=100, segments=2)
        self.assertTrue(all(0 <= x <= 20 and 0 <= y <= 6 for x, y in clamped))

    def test_hidden_keyboard_is_transparent_placeholder_visible_is_drawn(self):
        hidden = appearance.build_scene(show_keyboard=False)
        shown = appearance.build_scene(show_keyboard=True)
        kb_count = 1 + len(layout.key_definitions())
        self.assertEqual(len(_keyboard_shapes(hidden)), kb_count)
        self.assertEqual(len(_keyboard_shapes(shown)), kb_count)
        self.assertEqual(_transparent_keyboard_count(hidden), kb_count)
        self.assertEqual(_transparent_keyboard_count(shown), 0)
        self.assertNotEqual(hidden["shapes"], shown["shapes"])
        fills = [shape["fill"] for shape in _keyboard_shapes(shown)]
        self.assertEqual(fills[0], appearance.KEYBOARD_BACKPLATE_FILL)
        self.assertIn(appearance.KEYBOARD_KEY_FILL, fills)
        self.assertNotIn(appearance.KEYBOARD_KEY_PRESSED_FILL, fills)
        # 隐藏状态默认场景的可见部分不被误画：仅透明占位，无可见键帽颜色
        hidden_fills = [shape["fill"] for shape in _keyboard_shapes(hidden)]
        self.assertNotIn(appearance.KEYBOARD_KEY_FILL, hidden_fills)
        self.assertNotIn(appearance.KEYBOARD_KEY_PRESSED_FILL, hidden_fills)

    def test_pressed_keys_highlight_and_sink_while_other_keys_stay_idle(self):
        base = _keyboard_shapes(appearance.build_scene(show_keyboard=True))
        pressed = _keyboard_shapes(appearance.build_scene(
            show_keyboard=True, pressed_keys=["A", "空格"], overall_press=0.0,
        ))
        idx_a = _key_index("A")
        idx_space = _key_index("SPACE")
        idx_b = _key_index("B")
        for idx in (idx_a, idx_space):
            self.assertEqual(pressed[idx]["fill"], appearance.KEYBOARD_KEY_PRESSED_FILL)
            self.assertEqual(pressed[idx]["stroke"], appearance.KEYBOARD_KEY_PRESSED_STROKE)
            self.assertGreater(pressed[idx]["stroke_width"], base[idx]["stroke_width"])
            for base_pt, pressed_pt in zip(base[idx]["points"], pressed[idx]["points"]):
                self.assertAlmostEqual(pressed_pt[0], base_pt[0], places=6)
                self.assertAlmostEqual(
                    pressed_pt[1] - base_pt[1], layout.KEY_PRESS_SINK, places=6
                )
        self.assertEqual(pressed[idx_b]["fill"], appearance.KEYBOARD_KEY_FILL)
        self.assertEqual(pressed[idx_b]["points"], base[idx_b]["points"])
        # 再次传入 key_id 与标签等价、结果去重稳定
        labels = _keyboard_shapes(appearance.build_scene(
            show_keyboard=True, pressed_keys=("A", "空格"),
        ))
        self.assertEqual(labels, pressed)
        # 松开（移除按下集合）即完全回弹
        released = _keyboard_shapes(appearance.build_scene(show_keyboard=True, pressed_keys=()))
        self.assertEqual(released, base)
        self.assertEqual(base[0]["fill"], appearance.KEYBOARD_BACKPLATE_FILL)
        # 不认识的键（F12）不会错误高亮任何具体键帽
        unknown = _keyboard_shapes(appearance.build_scene(
            show_keyboard=True, pressed_keys=["F12"],
        ))
        self.assertEqual(unknown, base)

    def test_overall_press_is_global_and_never_targets_one_key(self):
        base = _keyboard_shapes(appearance.build_scene(show_keyboard=True))
        overall = _keyboard_shapes(appearance.build_scene(
            show_keyboard=True, pressed_keys=(), overall_press=1.0,
        ))
        for idx in range(1, len(overall)):
            self.assertEqual(overall[idx]["fill"], appearance.KEYBOARD_KEY_OVERALL_FILL)
            self.assertEqual(overall[idx]["stroke"], appearance.KEYBOARD_KEY_OVERALL_STROKE)
            for base_pt, got_pt in zip(base[idx]["points"], overall[idx]["points"]):
                self.assertAlmostEqual(
                    got_pt[1] - base_pt[1], layout.KEY_OVERALL_SINK, places=6
                )
            self.assertAlmostEqual(got_pt[0], base_pt[0], places=6)
        self.assertNotIn(appearance.KEYBOARD_KEY_PRESSED_FILL, [s["fill"] for s in overall])
        half = _keyboard_shapes(appearance.build_scene(
            show_keyboard=True, overall_press=0.5,
        ))
        for idx in range(1, len(half)):
            self.assertEqual(half[idx]["fill"], appearance.KEYBOARD_KEY_OVERALL_FILL)
            delta = half[idx]["points"][0][1] - base[idx]["points"][0][1]
            self.assertAlmostEqual(delta, layout.KEY_OVERALL_SINK * 0.5, places=6)

    def test_keyboard_geometry_scales_without_canvas_change_under_animation(self):
        from core.emotion import EMOTIONS

        for emotion in EMOTIONS:
            for mode in ("idle", "look", "approach", "quiet", "company"):
                scene = appearance.build_scene(
                    emotion=emotion, mode=mode, show_keyboard=True,
                    pressed_keys=("A",), overall_press=0.4,
                    gaze_x=1.0, gaze_y=-1.0, hop=6.0, breath_phase=0.8,
                    mode_progress=0.5,
                )
                self.assertEqual(scene["canvas"], {"width": 200, "height": 200})
                for shape in scene["shapes"]:
                    if shape.get("type") == "text":
                        self.assertTrue(0 <= shape["x"] <= 200)
                        self.assertTrue(0 <= shape["y"] <= 200)
                        continue
                    for x, y in shape["points"]:
                        self.assertGreaterEqual(x, 0, (emotion, mode))
                        self.assertLessEqual(x, 200, (emotion, mode))
                        self.assertGreaterEqual(y, 0, (emotion, mode))
                        self.assertLessEqual(y, 200, (emotion, mode))
        for status in ("healthy", "dying", "fakedead", "grave"):
            scene = appearance.build_scene(status=status, show_keyboard=True, pressed_keys=("空格",))
            self.assertEqual(scene["canvas"], {"width": 200, "height": 200})
            for shape in scene["shapes"]:
                if shape.get("type") == "text":
                    self.assertTrue(0 <= shape["x"] <= 200 and 0 <= shape["y"] <= 200, status)
                    continue
                for x, y in shape["points"]:
                    self.assertTrue(0 <= x <= 200 and 0 <= y <= 200, status)

    def test_pet_view_renders_png_sprite_not_scene_point_list(self):
        from PySide6.QtWidgets import QApplication
        from ui.pet_view import PetView
        from ui.sprite_assets import DEFAULT_FORM, SpriteStore

        app = QApplication.instance() or QApplication([])
        normal = SpriteStore().get(DEFAULT_FORM, "normal")
        self.assertIsNotNone(normal)
        view = PetView(size=151)
        view.set_sprite(normal)
        pixmap = view.grab()
        self.assertFalse(pixmap.isNull())
        # 键盘点列仍由 core 生成（上面的测试覆盖），但 PetView 不再调用 paint_scene 画它。
        scene = appearance.build_scene(show_keyboard=True, pressed_keys=("A",))
        self.assertGreater(len(scene["shapes"]), 60)
        view.set_scene(scene)
        self.assertEqual(view.sprite().cacheKey(), normal.cacheKey())
        self.assertEqual(view.scene()["shapes"], [])
        v2 = PetView(size=360)
        v2.set_sprite(normal)
        self.assertEqual(v2.sprite().cacheKey(), normal.cacheKey())
        self.assertFalse(v2.grab().isNull())
        view.deleteLater()
        v2.deleteLater()


class KeyboardStateTests(unittest.TestCase):
    def test_show_keyboard_defaults_follow_master_switch(self):
        sync = KeyMouseSync({})
        self.assertFalse(sync.enabled)
        self.assertFalse(sync.show_keyboard)
        sync.configure(enabled=True)
        self.assertTrue(sync.enabled)
        self.assertTrue(sync.show_keyboard, "开启键鼠同步后键盘显示状态应默认跟随")
        sync.configure(enabled=False)
        self.assertFalse(sync.show_keyboard)
        sync.configure(show_keyboard=True)
        self.assertTrue(sync.show_keyboard)
        self.assertFalse(sync.enabled, "键盘是独立场景道具，可单独显示")
        sync.configure(enabled=True, show_keyboard=False)
        self.assertTrue(sync.enabled)
        self.assertFalse(sync.show_keyboard)
        sync.configure(privacy_mode=False)
        self.assertFalse(sync.show_keyboard, "显式隐藏后其他设置的切换不应改变键盘显示状态")
        sync.configure(show_keyboard=True)
        sync.configure(enabled=False)
        self.assertFalse(sync.show_keyboard)
        sync.configure(enabled=True)
        self.assertTrue(sync.show_keyboard, "再次开启总开关默认重新显示键盘")
        # 从已有存档段构造：未显式传入时遵循总开关
        self.assertTrue(KeyMouseSync({"enabled": True, "privacy_mode": True}).show_keyboard)
        self.assertFalse(KeyMouseSync({"enabled": False, "privacy_mode": True}).show_keyboard)
        # 设备设置显式给出时优先（即使总开关关闭也可显示静态键盘）
        self.assertTrue(KeyMouseSync({"enabled": False, "privacy_mode": True}, show_keyboard=True).show_keyboard)
        self.assertFalse(KeyMouseSync({"enabled": True, "privacy_mode": True}, show_keyboard=False).show_keyboard)

    def test_keydown_keyup_tracks_specific_keys_and_generic_fallback(self):
        sync = KeyMouseSync({})
        sync.configure(enabled=True, privacy_mode=False)
        result = sync.on_key("A")
        self.assertEqual(result["pressed_key_id"], "A")
        self.assertEqual(result["display_label"], "A")
        self.assertEqual(sync.pressed_keys, ("A",))
        self.assertEqual(sync.overall_feedback, 0.0)
        self.assertIn("A", sync.snapshot()["pressed_keys"])
        sync.on_key("空格")
        self.assertEqual(set(sync.pressed_keys), {"A", "SPACE"})
        # 自动重复的 keydown 不产生重复键位；按住持续存在
        sync.on_key("A")
        self.assertEqual(sync.pressed_keys.count("A"), 1)
        sync.tick(0.2)
        self.assertEqual(set(sync.pressed_keys), {"A", "SPACE"})
        up = sync.on_key_up("A")
        self.assertTrue(up["accepted"])
        self.assertTrue(up["released"])
        self.assertEqual(up["released_key_id"], "A")
        self.assertEqual(sync.pressed_keys, ("SPACE",))
        sync.on_key_up("空格")
        self.assertEqual(sync.pressed_keys, ())
        self.assertFalse(sync.on_key_up("A")["released"])
        # 无对应键帽的键：不指向具体键位，只做整体反馈；松开立即归零
        generic = sync.on_key("F12")
        self.assertIsNone(generic["pressed_key_id"])
        self.assertEqual(sync.pressed_keys, ())
        self.assertEqual(sync.overall_feedback, 1.0)
        self.assertEqual(sync.last_key, "F12")
        sync.tick(0.1)
        self.assertGreater(sync.overall_feedback, 0.0)
        self.assertLess(sync.overall_feedback, 1.0)
        up = sync.on_key_up("F12")
        self.assertTrue(up["released"])
        self.assertEqual(sync.overall_feedback, 0.0)
        # 大小写/别名映射
        sync.on_key("q")
        self.assertEqual(sync.pressed_keys, ("Q",))
        sync.on_key_up("Q")
        sync.on_key("回车")
        self.assertEqual(sync.pressed_keys, ("ENTER",))
        sync.on_key_up("回车")

    def test_keyup_and_hold_timeout_rebound(self):
        sync = KeyMouseSync({})
        sync.configure(enabled=True, privacy_mode=False)
        sync.on_key("B")
        sync.tick(MAX_KEY_HOLD_SECONDS - 0.05)
        self.assertEqual(sync.pressed_keys, ("B",))
        sync.tick(0.1)
        self.assertEqual(sync.pressed_keys, (), "缺少松开事件时也应在短暂保持后自动回弹")
        sync.on_key("F11")
        self.assertEqual(sync.overall_feedback, 1.0)
        sync.tick(OVERALL_KEY_HOLD_SECONDS + 0.01)
        self.assertEqual(sync.overall_feedback, 0.0)
        sync.on_key("C")
        self.assertEqual(sync.pressed_keys, ("C",))
        sync.configure(enabled=False)
        self.assertEqual(sync.pressed_keys, ())
        self.assertEqual(sync.overall_feedback, 0.0)

    def test_privacy_mode_uses_only_overall_feedback_and_never_keeps_key_id(self):
        section = {}
        sync = KeyMouseSync(section)
        sync.configure(enabled=True, privacy_mode=True)
        result = sync.on_key("S")
        self.assertTrue(result["accepted"])
        self.assertEqual(result["display_label"], "")
        self.assertIsNone(result["pressed_key_id"])
        self.assertEqual(result["privacy_mode"], True)
        self.assertEqual(sync.pressed_keys, ())
        self.assertEqual(sync._pressed_keyboard_keys, set())
        self.assertEqual(sync.overall_feedback, 1.0)
        snapshot = sync.snapshot()
        self.assertEqual(snapshot["last_key"], "")
        self.assertEqual(snapshot["pressed_keys"], [])
        self.assertEqual(snapshot["overall_feedback"], 1.0)
        self.assertNotIn("S", snapshot["pressed_keys"])
        self.assertNotIn("SecretKey", json.dumps(sync.snapshot(), ensure_ascii=False))
        # 场景：所有键帽都是整体反馈色，没有单个键的按下高亮
        kb_shapes = _keyboard_shapes(appearance.build_scene(
            show_keyboard=True, pressed_keys=snapshot["pressed_keys"],
            overall_press=snapshot["overall_feedback"],
        ))
        fills = [shape["fill"] for shape in kb_shapes[1:]]
        self.assertEqual(set(fills), {appearance.KEYBOARD_KEY_OVERALL_FILL})
        self.assertNotIn(appearance.KEYBOARD_KEY_PRESSED_FILL, fills)
        up = sync.on_key_up("S")
        self.assertTrue(up["released"])
        self.assertTrue(up["privacy_mode"])
        self.assertEqual(sync.overall_feedback, 0.0)
        self.assertEqual(sync.snapshot()["overall_feedback"], 0.0)
        self.assertEqual(sync.snapshot()["pressed_keys"], [])
        # 关闭隐私模式后，之前隐私期间的具体键名不会“复活”
        sync.configure(privacy_mode=False)
        self.assertEqual(sync.pressed_keys, ())
        self.assertEqual(sync.overall_feedback, 0.0)
        self.assertEqual(sync.last_key, "")
        self.assertEqual(sync.on_key("A")["pressed_key_id"], "A")
        # 原生 keymouse 存档段仍只有总开关/隐私两个字段，设备呈现状态单独持久化
        self.assertEqual(set(section), {"enabled", "privacy_mode"})
        self.assertEqual(sync.settings(), {"enabled": True, "privacy_mode": False})
        self.assertEqual(sync.snapshot()["show_keyboard"], sync.show_keyboard)


class EngineKeyboardIntegrationTests(unittest.TestCase):
    def test_engine_press_release_highlights_keyboard_and_privacy_overall(self):
        from core.pet_interface import _PetEngine

        clock = [1_700_000_000]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = _PetEngine(1920, 1080, root, clock=lambda: clock[0])
            initial = engine.view_state()["keymouse"]
            self.assertFalse(initial["enabled"])
            self.assertFalse(initial["show_keyboard"], "默认键盘显示状态与键鼠总开关一致（均关闭）")
            self.assertEqual(initial["pressed_keys"], [])
            self.assertEqual(initial["overall_feedback"], 0.0)
            self.assertEqual(_transparent_keyboard_count(engine.scene()), 1 + len(layout.key_definitions()))

            # 开启键鼠同步：键盘默认跟着显示
            engine.handle_input("panel_set_keymouse", {"enabled": True, "privacy_mode": False})
            state = engine.view_state()["keymouse"]
            self.assertTrue(state["show_keyboard"])
            self.assertEqual(_transparent_keyboard_count(engine.scene()), 0)
            self.assertIn(appearance.KEYBOARD_KEY_FILL, [shape["fill"] for shape in _keyboard_shapes(engine.scene())])

            # 按下 A：对应键帽变橙并下沉；常驻键帽标签仍在，不回退为浮动键名或头顶气泡
            engine.handle_input("keymouse_key", {"key": "A"})
            state = engine.view_state()["keymouse"]
            self.assertEqual(state["pressed_keys"], ["A"])
            self.assertEqual(state["overall_feedback"], 0.0)
            self.assertEqual(state["last_key"], "A")
            scene = engine.scene()
            kb = _keyboard_shapes(scene)
            idx_a = _key_index("A")
            self.assertEqual(kb[idx_a]["fill"], appearance.KEYBOARD_KEY_PRESSED_FILL)
            self.assertEqual(sum(1 for shape in kb[1:] if shape["fill"] == appearance.KEYBOARD_KEY_PRESSED_FILL), 1)
            frame = engine.update(0.0)
            self.assertEqual(frame["bubble_text"], "")
            self.assertFalse(frame["show_bubble"])
            floating = [shape for shape in engine.scene()["shapes"] if shape.get("type") == "text"]
            self.assertEqual([shape["text"] for shape in floating],
                             [key["label"] for key in layout.key_definitions()])
            # 同时按下空格 → 两个键高亮；松开 A 只有 A 回弹
            engine.handle_input("keymouse_key", {"key": "空格"})
            self.assertEqual(engine.view_state()["keymouse"]["pressed_keys"], ["A", "SPACE"])
            engine.handle_input("keymouse_key_up", {"key": "A"})
            state = engine.view_state()["keymouse"]
            self.assertEqual(state["pressed_keys"], ["SPACE"])
            kb = _keyboard_shapes(engine.scene())
            self.assertEqual(kb[_key_index("A")]["fill"], appearance.KEYBOARD_KEY_FILL)
            self.assertEqual(kb[_key_index("SPACE")]["fill"], appearance.KEYBOARD_KEY_PRESSED_FILL)
            engine.handle_input("keymouse_key_up", {"key": "空格"})
            state = engine.view_state()["keymouse"]
            self.assertEqual(state["pressed_keys"], [])
            kb = _keyboard_shapes(engine.scene())
            self.assertNotIn(appearance.KEYBOARD_KEY_PRESSED_FILL, [shape["fill"] for shape in kb])
            self.assertEqual(_transparent_keyboard_count(engine.scene()), 0)
            self.assertEqual(
                [shape["text"] for shape in engine.scene()["shapes"] if shape.get("type") == "text"],
                [key["label"] for key in layout.key_definitions()],
            )
            # 松开后键位按下状态消失；常驻键帽标签仍一直显示
            self.assertEqual(state["overall_feedback"], 0.0)

            # 隐私模式：按 A 不再映射具体键位，只做全体键盘反馈，无键名气泡
            engine.handle_input("panel_set_keymouse", {"privacy_mode": True})
            engine.handle_input("keymouse_key", {"key": "A"})
            state = engine.view_state()["keymouse"]
            self.assertTrue(state["enabled"])
            self.assertTrue(state["show_keyboard"])
            self.assertEqual(state["pressed_keys"], [])
            self.assertEqual(state["last_key"], "")
            self.assertEqual(state["overall_feedback"], 1.0)
            self.assertEqual(
                [shape for shape in engine.scene()["shapes"] if shape.get("type") == "text"], []
            )
            frame = engine.update(0.0)
            self.assertFalse(frame["show_bubble"])
            self.assertEqual(frame["bubble_text"], "")
            kb = _keyboard_shapes(engine.scene())
            self.assertEqual({shape["fill"] for shape in kb[1:]}, {appearance.KEYBOARD_KEY_OVERALL_FILL})
            self.assertNotIn(appearance.KEYBOARD_KEY_PRESSED_FILL, [shape["fill"] for shape in kb])
            engine.handle_input("keymouse_key_up", {"key": "A"})
            self.assertEqual(engine.view_state()["keymouse"]["overall_feedback"], 0.0)
            kb = _keyboard_shapes(engine.scene())
            self.assertEqual({shape["fill"] for shape in kb[1:]}, {appearance.KEYBOARD_KEY_FILL})

            # 显式隐藏键盘：只影响场景道具，不影响键鼠联动/按键气泡
            engine.handle_input("panel_set_keymouse", {"show_keyboard": False})
            state = engine.view_state()["keymouse"]
            self.assertTrue(state["enabled"])
            self.assertFalse(state["show_keyboard"])
            self.assertEqual(_transparent_keyboard_count(engine.scene()), 1 + len(layout.key_definitions()))
            engine.handle_input("panel_set_keymouse", {"privacy_mode": False})
            engine.handle_input("keymouse_key", {"key": "B"})
            self.assertEqual(engine.view_state()["keymouse"]["pressed_keys"], ["B"])
            hidden_frame = engine.update(0.0)
            self.assertEqual(hidden_frame["bubble_text"], "")
            self.assertFalse(hidden_frame["show_bubble"])
            self.assertEqual(
                [shape for shape in engine.scene()["shapes"] if shape.get("type") == "text"], []
            )
            self.assertEqual(_transparent_keyboard_count(engine.scene()), 1 + len(layout.key_definitions()))
            engine.handle_input("keymouse_key_up", {"key": "B"})
            # 重新显示：隐藏期间的状态清空后键盘回到可见
            engine.handle_input("panel_set_keymouse", {"show_keyboard": True})
            self.assertTrue(engine.view_state()["keymouse"]["show_keyboard"])
            self.assertEqual(_transparent_keyboard_count(engine.scene()), 0)
            # 关闭总开关：键盘默认跟随隐藏，按压状态清空
            engine.handle_input("keymouse_key", {"key": "C"})
            engine.handle_input("panel_set_keymouse", {"enabled": False})
            state = engine.view_state()["keymouse"]
            self.assertFalse(state["enabled"])
            self.assertFalse(state["show_keyboard"])
            self.assertEqual(state["pressed_keys"], [])
            self.assertEqual(_transparent_keyboard_count(engine.scene()), 1 + len(layout.key_definitions()))

            # 私有运行态不进入 pet_save.json
            engine.flush()
            saved = json.loads((root / "pet_save.json").read_text(encoding="utf-8"))
            self.assertEqual(set(saved["keymouse"]), {"enabled", "privacy_mode"})
            raw = json.dumps(saved, ensure_ascii=False)
            for token in ("pressed_keys", "overall_feedback", "show_keyboard"):
                self.assertNotIn(token, raw)


class SettingsKeyboardPersistenceTests(unittest.TestCase):
    def test_settings_keyboard_visibility_is_optional_and_tolerant(self):
        self.assertNotIn("keyboard", storage.default_settings())
        self.assertNotIn("keyboard", storage.normalize_settings({}))
        with_true = storage.normalize_settings({"keyboard": {"visible": True}})
        self.assertEqual(with_true["keyboard"], {"visible": True})
        self.assertEqual(with_true["save_version"], 3)
        self.assertEqual(
            storage.normalize_settings({"keyboard": {"visible": False}})["keyboard"],
            {"visible": False},
        )
        # 非法类型不进入结果，回退为“未设置→跟随总开关”
        for bad in (
            {"keyboard": {"visible": "yes"}}, {"keyboard": {"visible": 1}},
            {"keyboard": {"visible": None}}, {"keyboard": "true"}, {"keyboard": []},
        ):
            self.assertNotIn("keyboard", storage.normalize_settings(bad))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            data = storage.default_settings()
            data["keyboard"] = {"visible": False}
            self.assertTrue(storage.save_settings(path, data))
            loaded = storage.load_settings(path)
            self.assertEqual(loaded["keyboard"], {"visible": False})
            self.assertEqual(loaded["window"]["width"], 200)

    def test_pet_app_toggle_persists_settings_and_restores_keyboard(self):
        from PySide6.QtWidgets import QApplication
        from ui import core_adapter
        from ui import interface as iface
        from ui.main import PetApp

        app = QApplication.instance() or QApplication([])
        with isolated_pet_data() as data:
            pet = PetApp()
            app.processEvents()
            button = pet.panel._keyboard_toggle_button
            self.assertFalse(button.isChecked())
            self.assertEqual(button.text(), "显示键盘")
            self.assertFalse(core_adapter.pet_get_ui_state()["keymouse"]["show_keyboard"])
            settings_path = data / "settings.json"
            self.assertNotIn("keyboard", json.loads(settings_path.read_text(encoding="utf-8")))

            # 开启键鼠总开关：键盘默认跟随显示，并立即持久化到 settings.json
            pet.panel._keymouse_enabled_check.setChecked(True)
            app.processEvents()
            keyboard_state = core_adapter.pet_get_ui_state()["keymouse"]
            self.assertTrue(keyboard_state["enabled"])
            self.assertTrue(keyboard_state["show_keyboard"])
            self.assertTrue(button.isChecked())
            self.assertEqual(button.text(), "隐藏键盘")
            saved_settings = json.loads(settings_path.read_text(encoding="utf-8"))
            self.assertEqual(saved_settings["keyboard"], {"visible": True})
            self.assertEqual(core_adapter.pet_get_ui_state()["keymouse"]["enabled"], True)

            # 主程序监听回调 → core：默认隐私模式下按下只给整体反馈，松开归零
            pet._on_global_key("A")
            pet._on_frame(0.01)
            state = core_adapter.pet_get_ui_state()["keymouse"]
            self.assertEqual(state["pressed_keys"], [])
            self.assertGreater(state["overall_feedback"], 0.0)
            pet._on_global_key_up("A")
            self.assertEqual(core_adapter.pet_get_ui_state()["keymouse"]["overall_feedback"], 0.0)

            # 独立“显示/隐藏键盘”开关：隐藏后联动仍开启，可再次显示
            button.click()
            app.processEvents()
            state = core_adapter.pet_get_ui_state()["keymouse"]
            self.assertTrue(state["enabled"])
            self.assertFalse(state["show_keyboard"])
            self.assertFalse(button.isChecked())
            self.assertEqual(button.text(), "显示键盘")
            self.assertEqual(
                json.loads(settings_path.read_text(encoding="utf-8"))["keyboard"],
                {"visible": False},
            )
            self.assertEqual(
                _transparent_keyboard_count(core_adapter.pet_get_scene()),
                1 + len(layout.key_definitions()),
            )
            button.click()
            app.processEvents()
            self.assertTrue(core_adapter.pet_get_ui_state()["keymouse"]["show_keyboard"])
            self.assertTrue(button.isChecked())
            self.assertEqual(button.text(), "隐藏键盘")
            self.assertEqual(_transparent_keyboard_count(core_adapter.pet_get_scene()), 0)

            # 关闭总开关：键盘默认跟随隐藏并持久化；之后重启恢复同样状态
            pet.panel._keymouse_enabled_check.setChecked(False)
            app.processEvents()
            self.assertFalse(button.isChecked())
            self.assertEqual(
                json.loads(settings_path.read_text(encoding="utf-8"))["keyboard"],
                {"visible": False},
            )
            pet.frame_timer.stop()
            pet.quit()
            # 独立再构造一个引擎读取同一份 settings.json / pet_save.json，验证设备开关生效
            from core.pet_interface import _PetEngine

            restored = _PetEngine(800, 600, Path(data))
            rstate = restored.view_state()["keymouse"]
            self.assertFalse(rstate["enabled"])
            self.assertFalse(rstate["show_keyboard"])
            self.assertEqual(_transparent_keyboard_count(restored.scene()), 1 + len(layout.key_definitions()))

            # 持久化“静态显示”：总开关关闭但显式勾选显示键盘，重启后仍显示
            data2 = json.loads(settings_path.read_text(encoding="utf-8"))
            data2["keyboard"] = {"visible": True}
            storage.save_settings(settings_path, data2)
            restored2 = _PetEngine(800, 600, Path(data))
            rstate2 = restored2.view_state()["keymouse"]
            self.assertFalse(rstate2["enabled"])
            self.assertTrue(rstate2["show_keyboard"])
            self.assertEqual(_transparent_keyboard_count(restored2.scene()), 0)


class KeyReleaseListenerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_listener_forwards_key_release_to_signals_and_win32_constants(self):
        from ui import keymouse_listener as listener_module
        from ui.keymouse_listener import KeyMouseListener

        class ReleaseBackend:
            name = "fake-release"
            available = True
            last_error = ""

            def __init__(self):
                self.started = 0
                self.stopped = 0
                self.on_key = None
                self.on_key_up = None
                self.on_mouse = None

            def start(self, on_key, on_mouse):
                self.started += 1
                self.on_key = on_key
                self.on_mouse = on_mouse
                return True

            def set_key_up_callback(self, callback):
                self.on_key_up = callback

            def stop(self):
                self.stopped += 1

            def emit_down(self, name):
                self.on_key(name)

            def emit_up(self, name):
                self.on_key_up(name)

        backend = ReleaseBackend()
        listener = KeyMouseListener(backend=backend)
        downs, ups, points = [], [], []
        listener.key_pressed.connect(downs.append)
        listener.key_released.connect(ups.append)
        listener.mouse_moved.connect(lambda x, y: points.append((x, y)))
        self.assertTrue(listener.start())
        self.assertIsNotNone(backend.on_key_up)
        backend.emit_down("A")
        backend.emit_up("A")
        backend.emit_down("空格")
        backend.emit_up("空格")
        self.app.processEvents()
        self.assertEqual(downs, ["A", "空格"])
        self.assertEqual(ups, ["A", "空格"])
        listener.stop()
        self.assertFalse(listener.running)
        self.assertEqual(backend.stopped, 1)

        self.assertEqual(listener_module.WM_KEYUP, 0x0101)
        self.assertEqual(listener_module.WM_SYSKEYUP, 0x0105)
        source = (Path(storage.__file__).resolve().parent.parent / "ui" / "keymouse_listener.py").read_text(encoding="utf-8")
        self.assertIn("WM_KEYUP", source)
        self.assertIn("WM_SYSKEYUP", source)
        self.assertIn("key_released", source)
        self.assertIn("set_key_up_callback", source)
        self.assertIn("_on_key_up", source)

    def test_old_two_arg_backend_still_supports_down_only(self):
        from ui.keymouse_listener import KeyMouseListener

        class OldBackend:
            name = "old-two-arg"
            available = True
            last_error = ""

            def __init__(self):
                self.started = 0
                self.stopped = 0
                self.on_key = None

            def start(self, on_key, on_mouse):
                self.started += 1
                self.on_key = on_key
                return True

            def stop(self):
                self.stopped += 1

        backend = OldBackend()
        listener = KeyMouseListener(backend=backend)
        downs = []
        listener.key_pressed.connect(downs.append)
        self.assertTrue(listener.start(), "没有 key-up 扩展的旧后端仍可正常使用")
        backend.on_key("Q")
        self.app.processEvents()
        self.assertEqual(downs, ["Q"])
        listener.stop()


if __name__ == "__main__":
    unittest.main()
