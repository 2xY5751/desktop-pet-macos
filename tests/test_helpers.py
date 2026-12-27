# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""UI 辅助模块与本地短语的最小离线自测。"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"

from tests._support import ROOT  # noqa: E402,F401
from core import phrases  # noqa: E402
from core.appearance import build_scene  # noqa: E402


class HelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_local_phrases(self):
        text = phrases.random_phrase()
        self.assertIsInstance(text, str)
        self.assertIn(text, phrases.PHRASES)

    def test_scene_param_normalization(self):
        from PySide6.QtCore import QPointF
        from ui.event_bridge import make_scene_param

        param = make_scene_param(QPointF(100, 50), 400, 100)
        self.assertEqual(param, {"x": 50.0, "y": 100.0})
        bad = make_scene_param(QPointF(1, 1), 0, 0)
        self.assertEqual(bad, {"x": 0.0, "y": 0.0})

    def test_icon_factory_draws_runtime_icon(self):
        from ui.icon_factory import make_icon_from_scene

        icon = make_icon_from_scene(build_scene())
        self.assertFalse(icon.isNull())

    def test_context_menu_and_tray_menus(self):
        from ui.context_menu import ContextMenuBuilder
        from ui.icon_factory import make_icon_from_scene
        from ui.tray import TrayIcon

        calls = []
        menu = ContextMenuBuilder(
            lambda: ["default", "pink"],
            lambda name: True,
            lambda: calls.append("toggle"),
            lambda: calls.append("about"),
            lambda: calls.append("quit"),
            on_panel=lambda: calls.append("panel"),
        ).build(None)
        texts = [action.text() for action in menu.actions()]
        self.assertIn("切换皮肤", texts)
        self.assertIn("控制面板", texts)
        self.assertIn("退出程序", texts)
        next(action for action in menu.actions() if action.text() == "控制面板").trigger()
        self.assertIn("panel", calls)

        tray = TrayIcon(make_icon_from_scene(build_scene()), lambda: None,
                        lambda: None, lambda: None, on_panel=lambda: calls.append("tray_panel"))
        tray_texts = [action.text() for action in tray._menu.actions()]
        self.assertIn("控制面板", tray_texts)
        self.assertIn("退出程序", tray_texts)
        next(action for action in tray._menu.actions() if action.text() == "控制面板").trigger()
        self.assertIn("tray_panel", calls)

    def test_input_activity_disabled_is_safe(self):
        from ui.input_activity import InputActivityProbe

        events = []
        probe = InputActivityProbe(lambda event, param: events.append((event, param)), enabled=False)
        self.assertFalse(probe.available)
        probe.start()
        probe._tick()
        probe.stop()
        self.assertEqual(events, [])

    def test_frame_timer_start_stop(self):
        from PySide6.QtTest import QTest
        from ui.frame_timer import FrameTimer

        deltas = []
        timer = FrameTimer(lambda dt: deltas.append(dt))
        timer.start()
        QTest.qWait(80)
        timer.stop()
        self.assertTrue(deltas)
        self.assertTrue(all(dt >= 0 for dt in deltas))


if __name__ == "__main__":
    unittest.main()
