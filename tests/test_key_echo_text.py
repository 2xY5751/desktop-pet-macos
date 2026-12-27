# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""历史浮动键名能力：纯函数/运行时尚可保留，但 scene 不再输出浮动回显。

键盘已改为常驻键帽标签（见 tests/test_key_labels.py）；本文件验证旧的
`key_echo_shape` 纯函数与 keymouse 回显状态仍可用于后续能力，同时
`build_scene`/引擎场景不会再把浮动 text 挂进 shapes，按键也不走气泡。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import appearance, keyboard_layout as layout  # noqa: E402
from core.keymouse import KEY_ECHO_SECONDS, KeyMouseSync  # noqa: E402

TEXT_FIELDS = {
    "type", "text", "x", "y", "font_size", "color", "bold", "alpha", "align",
}


def text_shapes(scene):
    return [shape for shape in scene["shapes"] if shape.get("type") == "text"]


class DeprecatedEchoHelperTests(unittest.TestCase):
    def test_key_echo_shape_pure_function_still_available(self):
        # 键帽锚点：x=键帽中心，y=键帽上缘
        key = layout.key_by_id("A")
        shape = appearance.key_echo_shape("A", "A", 0.0)
        self.assertEqual(set(shape), TEXT_FIELDS)
        self.assertEqual(shape["type"], "text")
        self.assertEqual(shape["text"], "A")
        self.assertAlmostEqual(shape["x"], key["x"] + key["width"] / 2.0, places=4)
        self.assertAlmostEqual(shape["y"], key["y"], places=4)
        self.assertEqual(shape["bold"], True)
        self.assertEqual(shape["align"], "center")
        # 无键帽 F1：锚定底板顶部中央
        plate = layout.KEYBOARD_BACKPLATE
        f1 = appearance.key_echo_shape("F1", None, 0.0)
        self.assertAlmostEqual(f1["x"], plate["x"] + plate["width"] / 2.0, places=4)
        self.assertAlmostEqual(f1["y"], plate["y"], places=4)
        # 进度：y 单调上浮、alpha 单调渐隐
        samples = [appearance.key_echo_shape("A", "A", p) for p in (0.0, 0.25, 0.5, 0.75, 1.0)]
        self.assertTrue(all(a["y"] > b["y"] for a, b in zip(samples, samples[1:])))
        self.assertTrue(all(a["alpha"] > b["alpha"] for a, b in zip(samples, samples[1:])))
        self.assertEqual(samples[0]["alpha"], 1.0)
        self.assertEqual(samples[-1]["alpha"], 0.0)
        self.assertIsNone(appearance.key_echo_shape("", "A", 0.2))
        self.assertIsNone(appearance.key_echo_shape(None, "A", 0.2))

    def test_build_scene_never_attaches_floating_echo_text(self):
        base = appearance.build_scene(show_keyboard=True)
        base_texts = text_shapes(base)
        self.assertEqual(len(base_texts), len(layout.KEY_IDS))
        self.assertEqual([shape["text"] for shape in base_texts],
                         [key["label"] for key in layout.key_definitions()])
        # 即使调用方仍传入旧 key_echo 参数/嵌套快照，场景也不会出现额外浮动图元
        variants = [
            appearance.build_scene(
                show_keyboard=True, key_echo_label="A", key_echo_key_id="A",
                key_echo_progress=0.2,
            ),
            appearance.build_scene(
                show_keyboard=True, key_echo_label="F1", key_echo_key_id=None,
                key_echo_progress=0.0,
            ),
            appearance.build_scene(
                show_keyboard=True,
                key_echo={"label": "空格", "key_id": "SPACE", "progress": 0.5},
            ),
        ]
        for variant in variants:
            self.assertEqual(variant["shapes"], base["shapes"])
        # 旧 key_echo_shape 仍能单独生成图元，但 build_scene 不会追加它
        legacy = appearance.key_echo_shape("A", "A", 0.2)
        self.assertIsNotNone(legacy)
        self.assertNotIn(legacy, base["shapes"])

    def test_build_scene_scene_has_no_text_when_keyboard_hidden_or_privacy(self):
        self.assertEqual(text_shapes(appearance.build_scene(show_keyboard=False)), [])
        self.assertEqual(text_shapes(appearance.build_scene(
            show_keyboard=True, privacy_mode=True,
        )), [])
        self.assertEqual(text_shapes(appearance.build_scene(
            show_keyboard=True, show_key_labels=False,
        )), [])
        # 即使同时传旧浮动键名参数，隐藏/隐私仍无 text
        self.assertEqual(text_shapes(appearance.build_scene(
            show_keyboard=False, key_echo_label="A", key_echo_key_id="A",
        )), [])
        self.assertEqual(text_shapes(appearance.build_scene(
            show_keyboard=True, privacy_mode=True,
            key_echo_label="A", key_echo_key_id="A",
        )), [])


class RuntimeEchoStateStillAvailableTests(unittest.TestCase):
    def test_keymouse_echo_fields_follow_press_privacy_release_and_timeout(self):
        sync = KeyMouseSync({})
        self.assertEqual(sync.key_echo_label, "")
        self.assertIsNone(sync.key_echo_key_id)
        self.assertEqual(sync.key_echo_progress, 0.0)
        sync.configure(enabled=True, privacy_mode=False)
        sync.on_key("A")
        self.assertEqual(sync.key_echo_label, "A")
        self.assertEqual(sync.key_echo_key_id, "A")
        self.assertEqual(sync.key_echo_progress, 0.0)
        snapshot = sync.snapshot()
        self.assertEqual(snapshot["key_echo"], {"label": "A", "key_id": "A", "progress": 0.0})
        sync.tick(KEY_ECHO_SECONDS * 0.25)
        self.assertAlmostEqual(sync.key_echo_progress, 0.25, places=2)
        sync.on_key("空格")
        self.assertEqual(sync.key_echo_label, "空格")
        self.assertEqual(sync.key_echo_key_id, "SPACE")
        sync.on_key_up("A")
        self.assertEqual(sync.key_echo_label, "空格", "松开旧键不应清掉仍被按住的最新键回显")
        sync.on_key_up("空格")
        self.assertEqual(sync.key_echo_label, "")
        self.assertIsNone(sync.key_echo_key_id)
        self.assertEqual(sync.key_echo_progress, 0.0)
        sync.on_key("F1")
        self.assertEqual(sync.key_echo_label, "F1")
        self.assertIsNone(sync.key_echo_key_id)
        sync.tick(KEY_ECHO_SECONDS * 0.5)
        self.assertAlmostEqual(sync.key_echo_progress, 0.5, places=2)
        sync.tick(KEY_ECHO_SECONDS * 0.5 + 0.01)
        self.assertEqual(sync.key_echo_label, "")
        self.assertIsNone(sync.key_echo_key_id)

    def test_privacy_mode_keeps_echo_label_empty_and_disables_scene_text(self):
        sync = KeyMouseSync({})
        sync.configure(enabled=True, privacy_mode=True)
        sync.on_key("A")
        snapshot = sync.snapshot()
        self.assertEqual(snapshot["key_echo_label"], "")
        self.assertIsNone(snapshot["key_echo_key_id"])
        self.assertEqual(snapshot["key_echo_progress"], 0.0)
        self.assertEqual(snapshot["key_echo"], {"label": "", "key_id": None, "progress": 0.0})
        scene = appearance.build_scene(
            show_keyboard=True, pressed_keys=snapshot["pressed_keys"],
            overall_press=snapshot["overall_feedback"], privacy_mode=True,
        )
        self.assertEqual(text_shapes(scene), [])
        sync.configure(privacy_mode=False)
        sync.on_key("B")
        self.assertEqual(sync.key_echo_label, "B")
        sync.configure(privacy_mode=True)
        self.assertEqual(sync.key_echo_label, "")
        self.assertIsNone(sync.key_echo_key_id)
        sync.configure(privacy_mode=False)
        sync.configure(enabled=False)
        self.assertEqual(sync.key_echo_label, "")


class EngineEchoStateWithoutFloatingTest(unittest.TestCase):
    def test_engine_updates_runtime_echo_but_scene_only_shows_persistent_labels(self):
        from core.pet_interface import _PetEngine

        with tempfile.TemporaryDirectory() as tmp:
            engine = _PetEngine(1920, 1080, Path(tmp), clock=lambda: 1_700_000_000)
            engine.handle_input("panel_set_keymouse", {"enabled": True, "privacy_mode": False})
            base_scene = engine.scene()
            base_texts = text_shapes(base_scene)
            self.assertEqual(len(base_texts), len(layout.KEY_IDS))
            engine.handle_input("keymouse_key", {"key": "A"})
            state = engine.view_state()["keymouse"]
            # 旧回显状态仍保留供未来能力使用
            self.assertEqual(state["key_echo_label"], "A")
            self.assertEqual(state["key_echo_key_id"], "A")
            self.assertEqual(state["key_echo_progress"], 0.0)
            # 但不生成浮动 text，也不产生头顶气泡：text 集合仍是每个键帽一个常驻标签
            frame = engine.update(0.0)
            self.assertFalse(frame["show_bubble"])
            self.assertEqual(frame["bubble_text"], "")
            texts = text_shapes(engine.scene())
            self.assertEqual(len(texts), len(layout.KEY_IDS))
            self.assertEqual([shape["text"] for shape in texts],
                             [key["label"] for key in layout.key_definitions()])
            # 按下 A 标签随键帽下沉 1.15（常驻文字仍在）
            a_index = layout.KEY_IDS.index("A")
            old_a = base_texts[a_index]
            new_a = texts[a_index]
            for index, (before, after) in enumerate(zip(base_texts, texts)):
                if index != a_index:
                    self.assertEqual(after, before, "按下 A 不应改变其他键帽的常驻文字")
            self.assertEqual(new_a["text"], "A")
            self.assertAlmostEqual(new_a["y"] - old_a["y"], layout.KEY_PRESS_SINK, places=4)
            self.assertEqual(new_a["font_size"], old_a["font_size"])
            # 松开后状态清空、常驻标签仍全部存在
            engine.handle_input("keymouse_key_up", {"key": "A"})
            state = engine.view_state()["keymouse"]
            self.assertEqual(state["key_echo_label"], "")
            self.assertIsNone(state["key_echo_key_id"])
            self.assertEqual(len(text_shapes(engine.scene())), len(layout.KEY_IDS))

    def test_engine_privacy_mode_has_no_text_and_no_bubble(self):
        from core.pet_interface import _PetEngine

        with tempfile.TemporaryDirectory() as tmp:
            engine = _PetEngine(1920, 1080, Path(tmp), clock=lambda: 1_700_000_000)
            engine.handle_input("panel_set_keymouse", {"enabled": True, "privacy_mode": True})
            engine.handle_input("keymouse_key", {"key": "A"})
            frame = engine.update(0.05)
            self.assertFalse(frame["show_bubble"])
            self.assertEqual(frame["bubble_text"], "")
            state = engine.view_state()["keymouse"]
            self.assertEqual(state["key_echo_label"], "")
            self.assertIsNone(state["key_echo_key_id"])
            self.assertEqual(state["last_key"], "")
            self.assertEqual(text_shapes(engine.scene()), [])
            self.assertEqual(engine._save["records"]["speech"], [])


if __name__ == "__main__":
    unittest.main()
