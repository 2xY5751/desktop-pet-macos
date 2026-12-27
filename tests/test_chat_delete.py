# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
# -*- coding: utf-8 -*-
"""聊天面板直接清空本机聊天记录的回归测试。"""
from __future__ import annotations

import copy
import json
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"
os.environ["PET_DISABLE_LOCAL_MODEL"] = "1"

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core import pet_interface  # noqa: E402
from core.storage import load_pet_save  # noqa: E402
from tests._support import isolated_pet_data  # noqa: E402
from ui import core_adapter  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui.confirm_dialog import ConfirmDialog  # noqa: E402
from ui.control_panel import ControlPanel  # noqa: E402


class ClearChatCoreTests(unittest.TestCase):
    def test_clear_removes_chat_and_context_but_preserves_progress(self):
        secret = "只有本地才知道的清空标记甲乙丙"
        with isolated_pet_data() as data:
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: secret})
            before = copy.deepcopy(pet_interface.pet_get_view_state())
            self.assertTrue(any(secret in m["text"] for m in before["dialogue"]["messages"]))
            self.assertTrue(before["records"]["speech"])
            self.assertTrue(before["response"]["last_reply"])
            self.assertTrue(before["response"]["last_user_text"])
            self.assertIn(secret, (data / "pet_save.json").read_text(encoding="utf-8"))

            preserved = {k: copy.deepcopy(before[k]) for k in (
                "intimacy", "intimacy_stats", "life", "growth", "rules",
                "shop", "inventory", "economy", "purchases", "appearance",
            )}
            mood = copy.deepcopy(before["records"]["mood"])
            trajectory = copy.deepcopy(before["records"]["trajectory"])

            pet_interface.pet_input(iface.EVENT_PANEL_CLEAR_CHAT, {})
            after = pet_interface.pet_get_view_state()
            self.assertEqual(after["dialogue"], {"messages": []})
            self.assertEqual(after["records"]["speech"], [])
            self.assertEqual(after["records"]["mood"], mood)
            self.assertEqual(after["records"]["trajectory"], trajectory)
            self.assertEqual(after["response"]["last_user_text"], "")
            self.assertEqual(after["response"]["last_reply"], "")
            self.assertEqual(after["response"]["recent_replies"], [])
            for key, value in preserved.items():
                with self.subTest(preserved=key):
                    self.assertEqual(after[key], value)

            saved = load_pet_save(data / "pet_save.json")
            self.assertEqual(saved["dialogue"], {"messages": []})
            self.assertEqual(saved["records"]["speech"], [])
            raw = (data / "pet_save.json").read_text(encoding="utf-8")
            self.assertNotIn(secret, raw)
            self.assertNotIn(before["response"]["last_reply"], raw)

    def test_history_keeps_working_after_clear(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "第一条"})
            pet_interface.pet_input(iface.EVENT_PANEL_CLEAR_CHAT, {})
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "清空之后的新消息"})
            messages = pet_interface.pet_get_view_state()["dialogue"]["messages"]
            self.assertEqual(messages[0]["role"], "user")
            self.assertEqual(messages[0]["text"], "清空之后的新消息")
            self.assertGreaterEqual(len(messages), 2)


class ClearChatPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _panel(self):
        events = []
        state = copy.deepcopy(ControlPanel.DEFAULT_UI_STATE)
        state["dialogue"] = {"messages": [
            {"role": "user", "text": "要被删掉的用户消息", "time": 1},
            {"role": "pet", "text": "要被删掉的回复", "time": 2},
        ]}
        state["records"] = {
            "mood": [{"time": 1, "emotion": "happy"}],
            "speech": [{"time": 2, "text": "要被删掉的回复"}],
            "trajectory": [],
        }

        def pet_input(event_type, param):
            events.append((event_type, param))
            if event_type == iface.EVENT_PANEL_CLEAR_CHAT:
                state["dialogue"] = {"messages": []}
                state["records"]["speech"] = []

        panel = ControlPanel(
            pet_input=pet_input,
            get_skin_list=lambda: ["default"],
            set_skin=lambda name: True,
            get_ui_state=lambda: copy.deepcopy(state),
            get_pet_size=lambda: (200, 200),
        )
        panel.show()
        self.app.processEvents()
        return panel, state, events

    def test_button_requires_confirmation_and_no_keeps_history(self):
        panel, _state, events = self._panel()
        self.assertEqual(len(panel._chat_rows), 2)
        self.assertTrue(panel._clear_chat_button.isEnabled())
        with mock.patch.object(ConfirmDialog, "ask", return_value=False) as ask:
            panel._clear_chat_button.click()
            self.app.processEvents()
        self.assertEqual(events, [])
        self.assertEqual(len(panel._chat_rows), 2)
        ask.assert_called_once()
        kwargs = ask.call_args.kwargs
        self.assertEqual(kwargs["title"], "清空聊天记录？")
        self.assertEqual(kwargs["confirm_text"], "清空记录")
        self.assertEqual(kwargs["cancel_text"], "取消")
        self.assertIn("不能恢复", kwargs["detail"])
        self.assertIn("亲密度、规则、灵石、道具与外观不受影响", kwargs["detail"])
        panel.close()

    def test_confirm_deletes_panel_bubbles_and_profile_speech(self):
        panel, state, events = self._panel()
        self.assertEqual(panel._profile_dialog._speech_list.count(), 1)
        with mock.patch.object(ConfirmDialog, "ask", return_value=True):
            panel._clear_chat_button.click()
            self.app.processEvents()
        self.assertEqual(events[-1], (iface.EVENT_PANEL_CLEAR_CHAT, {}))
        self.assertEqual(state["dialogue"], {"messages": []})
        self.assertEqual(panel._chat_rows, [])
        self.assertEqual(panel._dialogue_payload, [])
        self.assertFalse(panel._clear_chat_button.isEnabled())
        self.assertEqual(panel._profile_dialog._speech_list.count(), 0)
        self.assertEqual(state["records"]["mood"], [{"time": 1, "emotion": "happy"}])
        # 清空后还能继续输入和发送。
        self.assertTrue(panel._chat_input.isEnabled())
        self.assertTrue(panel._local_send_button.isEnabled())
        panel.close()

    def test_confirm_dialog_uses_themed_chinese_buttons(self):
        dialog = ConfirmDialog(
            None,
            title="清空聊天记录？",
            message="将删除本机保存的聊天记录。",
            detail="此操作不能恢复。",
            confirm_text="清空记录",
            cancel_text="取消",
        )
        self.assertTrue(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertEqual(dialog._confirm_button.text(), "清空记录")
        self.assertEqual(dialog._cancel_button.text(), "取消")
        self.assertFalse(hasattr(dialog, "_close_button"))
        self.assertTrue(dialog._cancel_button.isDefault())
        self.assertFalse(dialog._confirm_button.autoDefault())
        results = []
        dialog.finished.connect(results.append)
        dialog.show()
        self.app.processEvents()
        self.assertTrue(dialog.isVisible())
        # 默认安全：按 Esc 只取消。
        dialog.reject()
        self.app.processEvents()
        self.assertEqual(results, [0])
        # 点中文危险操作按钮才会确认。
        dialog2 = ConfirmDialog(
            None, title="清空聊天记录？", message="将删除本机保存的聊天记录。", confirm_text="清空记录",
        )
        results2 = []
        dialog2.finished.connect(results2.append)
        dialog2.show()
        self.app.processEvents()
        dialog2._confirm_button.click()
        self.app.processEvents()
        self.assertEqual(results2, [1])


class ClearChatMainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_main_dispatch_drops_inflight_reply_and_tts_state(self):
        from ui.main import PetApp

        with isolated_pet_data():
            pet = PetApp()
            try:
                pet.frame_timer.stop()
                pet.sprite_animator.stop()
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "主程序清空测试"})
                self.assertTrue(pet._llm_history or core_adapter.pet_get_ui_state()["dialogue"]["messages"])
                pet._llm_history[:] = [["user", "旧问题"], ["assistant", "旧回答"]]
                old_generation = pet._llm_generation
                pet._speak_pending = 10.0
                pet._tts_text = "旧回答"
                pet._speak_seen = "旧回答"
                pet._bubble_hold_text = "旧回答"
                pet._bubble_hold_until = 10.0
                pet.dispatch_input(iface.EVENT_PANEL_CLEAR_CHAT, {})
                state = core_adapter.pet_get_ui_state()
                self.assertEqual(state["dialogue"], {"messages": []})
                self.assertEqual(state["records"]["speech"], [])
                self.assertEqual(pet._llm_history, [])
                self.assertEqual(pet._llm_generation, old_generation + 1)
                self.assertEqual(pet._speak_pending, 0.0)
                self.assertEqual(pet._tts_text, "")
                self.assertEqual(pet._speak_seen, "")
                self.assertEqual(pet._bubble_hold_text, "")
                self.assertEqual(pet._bubble_hold_until, 0.0)
                # 模拟旧任务在清空之后才返回：代次不匹配，不能写回已删除的对话。
                pet._on_llm_reply("旧问题", "旧回答", old_generation)
                self.assertEqual(core_adapter.pet_get_ui_state()["dialogue"], {"messages": []})
                self.assertEqual(pet._llm_history, [])
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
