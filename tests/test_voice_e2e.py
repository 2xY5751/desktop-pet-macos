# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""语音操控端到端（offscreen）：识别文本 → 解析 → 窗口飞到指定位置 / 停下 / 聊天。

不依赖麦克风与模型：直接把“识别结果”喂给主程序的回调，验证后续链路。
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"
os.environ["PET_DISABLE_LOCAL_MODEL"] = "1"

from tests._support import isolated_pet_data  # noqa: E402
from ui import voice_command  # noqa: E402


class VoiceApplyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _make_pet(self):
        stack = isolated_pet_data()
        stack.__enter__()
        self.addCleanup(lambda: stack.__exit__(None, None, None))
        from ui.main import PetApp

        pet = PetApp()
        self.addCleanup(pet.quit)
        return pet

    def _wait(self, ms):
        from PySide6.QtTest import QTest

        QTest.qWait(int(ms))

    def test_move_to_corner(self):
        pet = self._make_pet()
        area = pet._current_screen_area()
        pet._on_voice_text("去屏幕右上角", pet._voice_req)
        self._wait(1000)
        target = voice_command.resolve_anchor(
            "top_right", area, (pet.window.width(), pet.window.height())
        )
        self.assertIsNotNone(target)
        self.assertLessEqual(abs(pet.window.x() - target[0]), 4)
        self.assertLessEqual(abs(pet.window.y() - target[1]), 4)
        self.assertFalse(pet._voice_moving)

    def test_relative_step(self):
        pet = self._make_pet()
        before = (pet.window.x(), pet.window.y())
        pet._on_voice_text("往左一点", pet._voice_req)
        self._wait(700)
        self.assertLess(pet.window.x(), before[0] + 1)
        self.assertFalse(pet._voice_moving)

    def test_stop_pauses_autonomy(self):
        pet = self._make_pet()
        pet._on_voice_text("别动", pet._voice_req)
        self._wait(100)
        self.assertGreater(pet._voice_pause_until, 0.0)
        position = (pet.window.x(), pet.window.y())
        self._wait(800)
        self.assertEqual((pet.window.x(), pet.window.y()), position)

    def test_talk_goes_through_chat(self):
        pet = self._make_pet()
        seen = []
        original = pet.dispatch_input

        def spy(event_type, param):
            seen.append((event_type, param))
            return original(event_type, param)

        pet.dispatch_input = spy
        pet._on_voice_text("你好呀", pet._voice_req)
        self._wait(100)
        from ui import interface as iface

        self.assertTrue(
            any(event == iface.EVENT_PANEL_TALK for event, _ in seen),
            "聊天文本应走 EVENT_PANEL_TALK",
        )

    def test_stale_result_is_ignored(self):
        pet = self._make_pet()
        before = (pet.window.x(), pet.window.y())
        pet._voice_req += 1  # 模拟又开了一轮录音
        pet._on_voice_text("去屏幕右上角", pet._voice_req - 1)
        self._wait(300)
        self.assertEqual((pet.window.x(), pet.window.y()), before)

    def test_empty_result_keeps_running(self):
        pet = self._make_pet()
        pet._on_voice_text("", pet._voice_req)
        self._wait(100)
        self.assertTrue(pet.window.isVisible())

    def test_voice_switches_behavior_mode(self):
        from ui import autonomy as A

        pet = self._make_pet()
        self.assertEqual(pet.autonomy.mode, A.MODE_AUTO)

        pet._on_voice_text("待机", pet._voice_req)
        self._wait(100)
        self.assertEqual(pet.autonomy.mode, A.MODE_IDLE)
        self.assertEqual(pet.panel._mode_combo.currentData(), A.MODE_IDLE)
        self.assertEqual(pet._settings.get("behavior", {}).get("mode"), A.MODE_IDLE)

        pet._on_voice_text("到处走走", pet._voice_req)
        self._wait(100)
        self.assertEqual(pet.autonomy.mode, A.MODE_PATROL)
        self.assertEqual(pet.panel._mode_combo.currentData(), A.MODE_PATROL)

        pet._on_voice_text("恢复自动", pet._voice_req)
        self._wait(100)
        self.assertEqual(pet.autonomy.mode, A.MODE_AUTO)

    def test_voice_zoom_in_out_reset_and_limits(self):
        pet = self._make_pet()
        pet.window.set_pet_size(200, 200)

        pet._on_voice_text("放大一点", pet._voice_req)
        self._wait(350)
        self.assertEqual(pet.window.current_pet_size(), (240, 240))

        pet._on_voice_text("你能变小一点吗", pet._voice_req)
        self._wait(350)
        self.assertEqual(pet.window.current_pet_size(), (192, 192))

        pet._on_voice_text("恢复原来的大小", pet._voice_req)
        self._wait(350)
        self.assertEqual(pet.window.current_pet_size(), (200, 200))

        pet._on_voice_text("放到最大", pet._voice_req)
        self._wait(350)
        self.assertEqual(pet.window.current_pet_size(), (600, 600))
        # 已经到上限时再喊放大也不能超出范围。
        pet._on_voice_text("再大一点", pet._voice_req)
        self._wait(300)
        self.assertEqual(pet.window.current_pet_size(), (600, 600))

        pet._on_voice_text("缩到最小", pet._voice_req)
        self._wait(350)
        self.assertEqual(pet.window.current_pet_size(), (80, 80))

    def test_typed_zoom_command_executes_and_is_stored_as_a_reply(self):
        from ui import core_adapter
        from ui import interface as iface

        pet = self._make_pet()
        pet.window.set_pet_size(200, 200)
        pet.dispatch_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "你可以变大一点吗"})
        self._wait(350)
        self.assertEqual(pet.window.current_pet_size(), (240, 240))
        messages = core_adapter.pet_get_ui_state()["dialogue"]["messages"]
        self.assertEqual(messages[-1]["role"], "pet")
        self.assertIn("大", messages[-1]["text"])
        self._wait(700)
        saved = core_adapter.load_settings(pet._settings_path)
        self.assertEqual(saved["window"]["width"], 240)
        self.assertEqual(saved["window"]["height"], 240)


if __name__ == "__main__":
    unittest.main()
