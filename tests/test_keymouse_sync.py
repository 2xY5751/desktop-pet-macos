# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""原创键鼠同步联动：纯核心状态机、隐私模式、总开关、视线/弹跳、预留动作与监听器。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests._support import ROOT  # noqa: F401
from core import keyboard_layout as layout
from core.keymouse import (
    KEYMOUSE_DEFAULTS,
    MAX_HOP,
    RESERVED_ACTION_IDS,
    RESERVED_MOTION_EVENT,
    KeyMouseSync,
    compute_gaze,
    default_keymouse_settings,
    make_reserved_motion_event,
    normalize_keymouse_settings,
    reserved_actions,
)
from core.storage import default_pet_save


class CoreKeyMouseTests(unittest.TestCase):
    def test_settings_defaults_and_dirty_data_tolerance(self):
        self.assertEqual(default_keymouse_settings(), {"enabled": False, "privacy_mode": True})
        self.assertEqual(normalize_keymouse_settings(None), KEYMOUSE_DEFAULTS)
        self.assertEqual(normalize_keymouse_settings("bad"), KEYMOUSE_DEFAULTS)
        self.assertEqual(
            normalize_keymouse_settings({"enabled": 1, "privacy_mode": 0}),
            {"enabled": True, "privacy_mode": False},
        )
        self.assertEqual(
            normalize_keymouse_settings({"enabled": "yes", "privacy_mode": None}),
            KEYMOUSE_DEFAULTS,
        )

    def test_master_switch_and_runtime_reset(self):
        section = {}
        sync = KeyMouseSync(section)
        self.assertFalse(sync.enabled)
        self.assertFalse(sync.on_key("A")["accepted"])
        self.assertFalse(sync.on_mouse(normalized_x=1, normalized_y=1)["accepted"])
        self.assertEqual(sync.bounce_offset, 0.0)
        self.assertEqual(sync.gaze, (0.0, 0.0))

        sync.configure(enabled=True)
        self.assertTrue(sync.enabled)
        self.assertTrue(sync.on_key("A")["accepted"])
        self.assertGreater(sync.bounce_offset, 0.0)
        sync.on_mouse(normalized_x=0.8, normalized_y=-0.4)
        self.assertEqual(sync.gaze, (0.8, -0.4))

        sync.configure(enabled=False)
        self.assertEqual(sync.settings(), {"enabled": False, "privacy_mode": True})
        self.assertEqual(sync.bounce_offset, 0.0)
        self.assertEqual(sync.gaze, (0.0, 0.0))
        self.assertEqual(sync.last_key, "")
        self.assertFalse(sync.on_key("B")["accepted"])
        self.assertEqual(section, {"enabled": False, "privacy_mode": True})

    def test_privacy_mode_hides_key_names_but_keeps_actions(self):
        section = {}
        sync = KeyMouseSync(section)
        sync.configure(enabled=True, privacy_mode=False)
        first = sync.on_key("F12")
        self.assertTrue(first["accepted"])
        self.assertEqual(first["display_label"], "F12")
        self.assertEqual(sync.last_key, "F12")
        self.assertEqual(sync.snapshot()["last_key"], "F12")
        self.assertGreater(sync.bounce_offset, 0.0)

        sync.configure(privacy_mode=True)
        self.assertEqual(sync.last_key, "")
        result = sync.on_key("SecretKey")
        self.assertTrue(result["accepted"])
        self.assertEqual(result["display_label"], "")
        self.assertEqual(sync.last_key, "")
        self.assertEqual(sync.snapshot()["last_key"], "")
        # 动作仍然发生：弹跳能量增加
        energy_before = sync.bounce_offset
        sync.tick(0.25)
        after_decay = sync.bounce_offset
        sync.on_key("AnotherKey")
        self.assertGreater(sync.bounce_offset, after_decay)
        self.assertGreater(energy_before, 0.0)
        # 隐私模式下设置段永远不出现具体键名
        self.assertEqual(set(section), {"enabled", "privacy_mode"})
        self.assertNotIn("SecretKey", json.dumps(sync.snapshot(), ensure_ascii=False))
        self.assertEqual(sync.snapshot()["last_key"], "")

        # 关闭隐私模式后按新键可显示，旧隐私键名不会“复活”
        sync.configure(privacy_mode=False)
        self.assertEqual(sync.last_key, "")
        self.assertEqual(sync.on_key("A")["display_label"], "A")

    def test_bounce_energy_accumulates_and_decays(self):
        sync = KeyMouseSync({})
        sync.configure(enabled=True, privacy_mode=True)
        sync.on_key("A")
        first = sync.bounce_offset
        self.assertGreater(first, 0.0)
        self.assertLessEqual(first, MAX_HOP)
        sync.on_key("B")
        self.assertGreater(sync.bounce_offset, first)
        for _ in range(10):
            sync.on_key("C")
        self.assertLessEqual(sync.bounce_offset, MAX_HOP + 1e-6)
        sync.tick(10.0)
        self.assertEqual(sync.bounce_offset, 0.0)
        sync.on_key("D")
        self.assertGreater(sync.bounce_offset, 0.0)
        sync.reset_runtime()
        self.assertEqual(sync.bounce_offset, 0.0)
        self.assertEqual(sync.last_key, "")

    def test_mouse_gaze_follows_pointer_direction(self):
        sync = KeyMouseSync({})
        self.assertEqual(sync.on_mouse(100, 100)["accepted"], False)
        sync.configure(enabled=True, privacy_mode=True)
        right = sync.on_mouse(900, 500, screen_width=1000, screen_height=600)
        self.assertTrue(right["accepted"])
        self.assertEqual(right["gaze_x"], 1.0)
        left = sync.on_mouse(100, 500, screen_width=1000, screen_height=600)
        self.assertEqual(left["gaze_x"], -1.0)
        up = sync.on_mouse(500, 20, screen_width=1000, screen_height=600)
        self.assertLess(up["gaze_y"], 0.0)
        normalized = sync.on_mouse(normalized_x=-0.5, normalized_y=0.25)
        self.assertEqual((normalized["gaze_x"], normalized["gaze_y"]), (-0.5, 0.25))
        self.assertEqual(sync.gaze, (-0.5, 0.25))
        # 非法输入安全回退为 0 视线
        bad = sync.on_mouse("bad", None, screen_width="x", screen_height=None)
        self.assertEqual((bad["gaze_x"], bad["gaze_y"]), (0.0, 0.0))
        # compute_gaze 支持指定伙伴窗口锚点
        gx, gy = compute_gaze(100, 100, 1000, 1000, pet_x=900, pet_y=900, pet_width=200, pet_height=200)
        self.assertLess(gx, 0.0)
        self.assertLess(gy, 0.0)

    def test_reserved_limb_actions_are_events_only_not_implemented(self):
        actions = reserved_actions()
        self.assertEqual(len(actions), 3)
        self.assertEqual(set(RESERVED_ACTION_IDS), {
            "limb_alternate_typing", "limb_grip_pointer", "form_handoff",
        })
        for action in RESERVED_ACTION_IDS:
            event = make_reserved_motion_event(action, {"side": "left"})
            self.assertEqual(event["event"], RESERVED_MOTION_EVENT)
            self.assertEqual(event["action"], action)
            self.assertIs(event["implemented"], False)
            self.assertEqual(event["payload"], {"side": "left"})
        with self.assertRaises(ValueError):
            make_reserved_motion_event("not_an_action")
        # 预留动作不会改变运行时弹跳/视线
        sync = KeyMouseSync({})
        sync.configure(enabled=True)
        before = sync.snapshot()
        for action in RESERVED_ACTION_IDS:
            make_reserved_motion_event(action)
        after = sync.snapshot()
        self.assertEqual(before["bounce_offset"], after["bounce_offset"])
        self.assertEqual((before["gaze_x"], before["gaze_y"]), (after["gaze_x"], after["gaze_y"]))


class EngineKeyMouseIntegrationTests(unittest.TestCase):
    def test_engine_switch_privacy_bubble_bounce_gaze_and_no_key_persistence(self):
        from core.pet_interface import _PetEngine

        clock = [1_700_000_000]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = _PetEngine(1920, 1080, root, clock=lambda: clock[0])
            baseline_scene = engine.scene()
            state = engine.view_state()
            self.assertEqual(state["keymouse"]["enabled"], False)
            self.assertEqual(state["keymouse"]["privacy_mode"], True)
            self.assertEqual(state["keymouse"]["bounce_offset"], 0.0)

            # 关闭时按键/鼠标事件被忽略，不产生气泡
            engine.handle_input("keymouse_key", {"key": "AB12"})
            engine.handle_input("keymouse_mouse", {"normalized_x": 1.0, "normalized_y": 1.0})
            frame = engine.update(0.0)
            self.assertFalse(frame["show_bubble"])
            self.assertEqual(engine.scene()["shapes"], baseline_scene["shapes"])

            # 开启键鼠并关闭隐私：键盘显示常驻键帽标签，键名只在本机场景，不走头顶气泡、不进记录/对话/存档
            engine.handle_input("panel_set_keymouse", {"enabled": True, "privacy_mode": False})
            state = engine.view_state()
            self.assertTrue(state["keymouse"]["enabled"])
            self.assertFalse(state["keymouse"]["privacy_mode"])
            engine.handle_input("keymouse_key", {"key": "F12"})
            state = engine.view_state()
            self.assertEqual(state["keymouse"]["last_key"], "F12")
            self.assertGreater(state["keymouse"]["bounce_offset"], 0.0)
            frame = engine.update(0.0)
            self.assertFalse(frame["show_bubble"])
            self.assertEqual(frame["bubble_text"], "")
            scene = engine.scene()
            self.assertNotEqual(scene["shapes"], baseline_scene["shapes"])
            labels = [shape for shape in scene["shapes"] if shape.get("type") == "text"]
            self.assertEqual([shape["text"] for shape in labels],
                             [key["label"] for key in layout.key_definitions()])
            self.assertFalse(any(shape["text"] == "F12" for shape in labels))
            self.assertFalse(any(item["text"] == "F12" for item in state["records"]["speech"]))
            self.assertEqual(state["dialogue"]["messages"], [])
            self.assertEqual(state["response"]["turn_count"], 0)
            engine.flush()
            raw = (root / "pet_save.json").read_text(encoding="utf-8")
            saved = json.loads(raw)
            self.assertNotIn("F12", raw)
            self.assertEqual(set(saved["keymouse"]), {"enabled", "privacy_mode"})
            self.assertEqual(saved["keymouse"], {"enabled": True, "privacy_mode": False})

            # 鼠标跟随：视线向量变化，场景跟随变化（不落盘任何坐标）
            engine.handle_input("window_position", {"x": 800, "y": 500})
            engine.handle_input("keymouse_mouse", {
                "x": 1900, "y": 100, "screen_width": 1920, "screen_height": 1080,
            })
            state = engine.view_state()
            self.assertGreater(state["keymouse"]["gaze_x"], 0.0)
            self.assertLess(state["keymouse"]["gaze_y"], 0.0)
            engine.keymouse.tick(5.0)
            with_gaze_scene = engine.scene()
            # 键盘显示时比隐藏基线多出每个键帽一个常驻 text 标签（polygon 数量不变）
            self.assertEqual(
                len(with_gaze_scene["shapes"]),
                len(baseline_scene["shapes"]) + len(layout.KEY_IDS),
            )
            self.assertNotEqual(with_gaze_scene["shapes"], baseline_scene["shapes"])

            # 隐私模式：仍然弹跳/跟随，但不显示键名
            engine.handle_input("panel_set_keymouse", {"privacy_mode": True})
            engine.handle_input("keymouse_key", {"key": "隐私测试键"})
            state = engine.view_state()
            self.assertEqual(state["keymouse"]["last_key"], "")
            self.assertGreater(state["keymouse"]["bounce_offset"], 0.0)
            frame = engine.update(0.0)
            self.assertFalse(frame["show_bubble"])
            self.assertEqual(frame["bubble_text"], "")
            self.assertNotIn("隐私测试键", (root / "pet_save.json").read_text(encoding="utf-8"))

            # 关闭总开关：弹跳/视线归零，场景回到基线（无 gaze/hop 变换）
            engine.handle_input("panel_set_keymouse", {"enabled": False})
            state = engine.view_state()
            self.assertFalse(state["keymouse"]["enabled"])
            self.assertEqual(state["keymouse"]["bounce_offset"], 0.0)
            self.assertEqual((state["keymouse"]["gaze_x"], state["keymouse"]["gaze_y"]), (0.0, 0.0))
            self.assertEqual(engine.scene()["shapes"], baseline_scene["shapes"])
            engine.handle_input("keymouse_key", {"key": "A"})
            engine.handle_input("keymouse_mouse", {"normalized_x": 1.0, "normalized_y": 1.0})
            state = engine.view_state()
            self.assertEqual(state["keymouse"]["bounce_offset"], 0.0)
            self.assertEqual(state["keymouse"]["gaze_x"], 0.0)

            # 配置持久化：重启后保留开关/隐私设置，但运行态不包含旧键名/旧坐标
            engine.flush()
            reloaded = _PetEngine(1920, 1080, root, clock=lambda: clock[0])
            rstate = reloaded.view_state()
            self.assertFalse(rstate["keymouse"]["enabled"])
            self.assertTrue(rstate["keymouse"]["privacy_mode"])
            self.assertEqual(rstate["keymouse"]["last_key"], "")
            self.assertEqual(rstate["keymouse"]["bounce_offset"], 0.0)
            self.assertEqual((rstate["keymouse"]["gaze_x"], rstate["keymouse"]["gaze_y"]), (0.0, 0.0))

    def test_engine_storage_default_has_keymouse_section(self):
        save = default_pet_save()
        self.assertEqual(save["keymouse"], {"enabled": False, "privacy_mode": True})


class KeyBoardNameTests(unittest.TestCase):
    def test_virtual_key_name_mapping(self):
        from ui.keymouse_listener import key_name_from_vk

        self.assertEqual(key_name_from_vk(0x41), "A")
        self.assertEqual(key_name_from_vk(0x5A), "Z")
        self.assertEqual(key_name_from_vk(0x30), "0")
        self.assertEqual(key_name_from_vk(0x20), "空格")
        self.assertEqual(key_name_from_vk(0x0D), "回车")
        self.assertEqual(key_name_from_vk(0x70), "F1")
        self.assertEqual(key_name_from_vk(0x87), "F24")
        self.assertEqual(key_name_from_vk(0x60), "数字0")
        self.assertEqual(key_name_from_vk(99999), "按键")
        self.assertEqual(key_name_from_vk("bad"), "按键")

    def test_source_uses_win32_low_level_hooks_and_no_third_party_deps(self):
        from ui import keymouse_listener as listener_module

        source = Path(ROOT / "ui" / "keymouse_listener.py").read_text(encoding="utf-8")
        self.assertIn("WH_KEYBOARD_LL", source)
        self.assertIn("WH_MOUSE_LL", source)
        self.assertIn("SetWindowsHookExW", source)
        self.assertIn("CallNextHookEx", source)
        self.assertEqual(listener_module.WH_KEYBOARD_LL, 13)
        self.assertEqual(listener_module.WH_MOUSE_LL, 14)
        self.assertEqual(listener_module.Win32LowLevelBackend().name, "win32-low-level-hook")
        for forbidden in ("pynput", "keyboard", "mouse", "Clack", "clack"):
            # 仅检查 import/第三方模块名；说明文字里的“键盘/鼠标”中文不算
            self.assertNotIn("import " + forbidden, source)
        requirements = (Path(ROOT) / "requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("pynput", requirements)
        self.assertNotIn("keyboard", requirements)


class FakeBackend:
    name = "fake-backend"

    def __init__(self, available=True, start_result=True):
        self.available = available
        self.start_result = start_result
        self.started = 0
        self.stopped = 0
        self.on_key = None
        self.on_mouse = None
        self.last_error = ""

    def start(self, on_key, on_mouse):
        self.started += 1
        if not self.start_result:
            self.last_error = "cannot install"
            return False
        self.on_key = on_key
        self.on_mouse = on_mouse
        return True

    def stop(self):
        self.stopped += 1

    def emit_key(self, name):
        self.on_key(name)

    def emit_mouse(self, x, y):
        self.on_mouse(x, y)


class KeyMouseListenerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_listener_start_emits_signals_and_stop(self):
        from ui.keymouse_listener import KeyMouseListener

        backend = FakeBackend()
        listener = KeyMouseListener(backend=backend)
        keys, points = [], []
        listener.key_pressed.connect(lambda name: keys.append(name))
        listener.mouse_moved.connect(lambda x, y: points.append((x, y)))
        self.assertTrue(listener.available)
        self.assertFalse(listener.running)
        self.assertTrue(listener.start())
        self.assertTrue(listener.running)
        self.assertEqual(backend.started, 1)
        backend.emit_key("A")
        backend.emit_key("回车")
        backend.emit_mouse(120, 340)
        self.app.processEvents()
        self.assertEqual(keys, ["A", "回车"])
        self.assertEqual(points, [(120, 340)])
        # 已在运行时不重复安装钩子
        self.assertTrue(listener.start())
        self.assertEqual(backend.started, 1)
        listener.stop()
        self.assertFalse(listener.running)
        self.assertEqual(backend.stopped, 1)
        # 再次开启会重新调用后端
        self.assertTrue(listener.start())
        self.assertEqual(backend.started, 2)

    def test_listener_unavailable_or_start_failure_is_safe(self):
        from ui.keymouse_listener import KeyMouseListener

        unavailable = FakeBackend(available=False)
        listener = KeyMouseListener(backend=unavailable)
        self.assertFalse(listener.available)
        self.assertFalse(listener.start())
        self.assertFalse(listener.running)
        self.assertEqual(unavailable.started, 0)

        broken = FakeBackend(start_result=False)
        listener2 = KeyMouseListener(backend=broken)
        self.assertFalse(listener2.start())
        self.assertFalse(listener2.running)
        self.assertIn("cannot install", listener2.last_error)
        listener2.stop()
        self.assertEqual(broken.stopped, 1)

    def test_default_listener_on_current_platform_is_constructed_but_not_started(self):
        from ui.keymouse_listener import KeyMouseListener

        listener = KeyMouseListener()
        self.assertFalse(listener.running)
        # 不调用 start()，避免测试期间安装真实全局钩子。
        listener.stop()


if __name__ == "__main__":
    unittest.main()
