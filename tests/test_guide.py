# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""玩法引导与语音热键提示回归。"""
from __future__ import annotations

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests._support import isolated_pet_data  # noqa: E402
from ui import core_adapter  # noqa: E402
from ui.context_menu import ContextMenuBuilder  # noqa: E402
from ui.guide_dialog import GuideDialog, guide_html  # noqa: E402


class GuideContentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_guide_explains_core_abilities_commands_and_hotkey(self):
        html = guide_html("F9")
        for phrase in (
            "陪她玩", "和她说话", "让她照做", "给她换装", "她会自己生活",
            "F9", "放大一点", "恢复大小", "待机", "巡逻", "Q版专用", "卸下",
            "玩法引导",
        ):
            self.assertIn(phrase, html)

    def test_dialog_shows_guide_and_can_accept(self):
        dialog = GuideDialog(None, voice_hotkey="F10")
        self.assertIn("玩法引导", dialog.windowTitle())
        self.assertIn("F10", dialog.content_text())
        self.assertEqual(len(dialog._section_cards), 6)
        self.assertNotIn("QTextBrowser", type(dialog._content).__name__)
        self.assertIn("知道了", dialog._ok_button.text())
        accepted = []
        dialog.finished.connect(accepted.append)
        dialog.show()
        self.app.processEvents()
        self.assertTrue(dialog.isVisible())
        dialog._ok_button.click()
        self.app.processEvents()
        self.assertEqual(accepted, [1])
        self.assertFalse(dialog.isVisible())

    def test_panel_guide_button_calls_host(self):
        from ui.control_panel import ControlPanel

        seen = []
        panel = ControlPanel(
            pet_input=lambda event, param=None: {},
            get_skin_list=lambda: ["default"],
            set_skin=lambda name: True,
            on_guide=lambda: seen.append("guide"),
        )
        panel._guide_button.click()
        self.assertEqual(seen, ["guide"])
        panel.close()

    def test_context_menu_has_working_guide_entry(self):
        seen = []
        builder = ContextMenuBuilder(
            get_skin_list=lambda: ["default"],
            set_skin=lambda name: True,
            on_toggle=lambda: None,
            on_about=lambda: None,
            on_quit=lambda: None,
            on_guide=lambda: seen.append("guide"),
        )
        menu = builder.build(None)
        action = next(a for a in menu.actions() if a.text() == "玩法引导")
        action.trigger()
        self.assertEqual(seen, ["guide"])


class GuideStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_first_run_auto_shows_once_then_persists_seen(self):
        from ui.main import PetApp

        with isolated_pet_data():
            # 离屏测试默认不自动弹；显式强制时首次未读应允许弹出。
            pet = PetApp()
            try:
                pet.frame_timer.stop()
                pet.sprite_animator.stop()
                self.assertFalse(pet._guide_seen)
                self.assertFalse(pet._should_auto_show_guide())
                with mock.patch.dict(os.environ, {"PET_FORCE_GUIDE": "1"}):
                    self.assertTrue(pet._should_auto_show_guide())
                pet.show_guide()
                self.app.processEvents()
                self.assertIsNotNone(pet._guide_dialog)
                self.assertTrue(pet._guide_dialog.isVisible())
                self.assertIn("F8", pet._guide_dialog.content_text())
                pet._guide_dialog.accept()
                self.app.processEvents()
                self.assertTrue(pet._guide_seen)
                saved = core_adapter.load_settings(pet._settings_path)
                self.assertIs(saved["guide"]["seen"], True)
            finally:
                pet.quit()
            # 下次启动读到已看标记，即便强制允许也不会自动弹。
            pet2 = PetApp()
            try:
                pet2.frame_timer.stop()
                pet2.sprite_animator.stop()
                self.assertTrue(pet2._guide_seen)
                with mock.patch.dict(os.environ, {"PET_FORCE_GUIDE": "1"}):
                    self.assertFalse(pet2._should_auto_show_guide())
            finally:
                pet2.quit()

    def test_voice_hotkey_hint_uses_configured_key(self):
        from ui.main import PetApp

        with isolated_pet_data() as data:
            (data / "settings.json").write_text(
                '{"voice": {"hotkey": "F9"}}', encoding="utf-8"
            )
            pet = PetApp()
            try:
                pet.frame_timer.stop()
                pet.sprite_animator.stop()
                pet.panel.set_voice_available(True)
                self.assertEqual(pet.panel._voice_button.text(), "🎙 按住说话（F9）")
                self.assertIn("F9", pet.panel._voice_button.toolTip())
            finally:
                pet.quit()

    def test_run_schedules_first_guide_when_voice_reply_is_off(self):
        """回归：run() 曾在条件分支内重复导入 QTimer，语音回复关闭时启动即崩溃。"""
        from ui.main import PetApp

        with isolated_pet_data():
            pet = PetApp()
            try:
                pet.frame_timer.stop()
                pet.sprite_animator.stop()
                # 用户截图场景：语音回复关、首次启动还没看过引导。
                pet._voice_reply_enabled = False
                pet._guide_seen = False
                fired = []
                # 把回调本身换成记录器，避免 900ms 后弹出引导干扰后续测试。
                pet.show_guide = lambda: fired.append("guide")
                with mock.patch.dict(os.environ, {"PET_FORCE_GUIDE": "1"}):
                    self.assertTrue(pet._should_auto_show_guide())
                    # 用模拟事件循环只验证 run() 的调度代码，避免真实 exec() 的退出竞态。
                    with mock.patch.object(pet.app, "exec", return_value=0):
                        self.assertEqual(pet.run(), 0)
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
