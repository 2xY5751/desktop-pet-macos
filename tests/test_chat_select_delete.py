# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""选中一条或多条聊天记录后单独删除的回归测试。"""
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

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import pet_interface  # noqa: E402
from core.storage import load_pet_save  # noqa: E402
from tests._support import isolated_pet_data  # noqa: E402
from ui import core_adapter  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui.confirm_dialog import ConfirmDialog  # noqa: E402
from ui.control_panel import ControlPanel  # noqa: E402


class SelectedDeleteCoreTests(unittest.TestCase):
    def test_delete_only_chosen_messages_and_their_speech(self):
        with isolated_pet_data() as data:
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "保留前面的问题"})
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "要删掉的秘密甲"})
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "保留后面的问题"})
            before = copy.deepcopy(pet_interface.pet_get_view_state())
            messages = before["dialogue"]["messages"]
            chosen = next(i for i, m in enumerate(messages) if "要删掉的秘密甲" in m["text"])
            self.assertEqual(messages[chosen]["role"], "user")
            self.assertEqual(messages[chosen + 1]["role"], "pet")
            removed_user = messages[chosen]
            removed_pet = messages[chosen + 1]
            indices = [chosen, chosen + 1]
            expected_messages = [m for i, m in enumerate(messages) if i not in indices]
            speech_before = list(before["records"]["speech"])
            expected_speech = [
                s for s in speech_before
                if not (s.get("text") == removed_pet["text"] and s.get("time") == removed_pet["time"])
            ]
            self.assertEqual(len(expected_speech), len(speech_before) - 1)
            preserved = {k: copy.deepcopy(before[k]) for k in (
                "intimacy", "intimacy_stats", "life", "growth", "rules", "shop",
                "inventory", "economy", "purchases", "appearance",
            )}
            mood = copy.deepcopy(before["records"]["mood"])
            trajectory = copy.deepcopy(before["records"]["trajectory"])

            pet_interface.pet_input(
                iface.EVENT_PANEL_DELETE_CHAT_MESSAGES,
                {iface.PARAM_INDICES: indices},
            )
            after = pet_interface.pet_get_view_state()
            self.assertEqual(after["dialogue"]["messages"], expected_messages)
            self.assertEqual(after["records"]["speech"], expected_speech)
            texts = [m["text"] for m in after["dialogue"]["messages"]]
            self.assertIn("保留前面的问题", texts)
            self.assertIn("保留后面的问题", texts)
            self.assertNotIn("要删掉的秘密甲", texts)
            self.assertEqual(after["records"]["mood"], mood)
            self.assertEqual(after["records"]["trajectory"], trajectory)
            self.assertEqual(after["response"]["last_user_text"], "")
            self.assertEqual(after["response"]["last_reply"], "")
            for key, value in preserved.items():
                with self.subTest(preserved=key):
                    self.assertEqual(after[key], value)

            saved = load_pet_save(data / "pet_save.json")
            self.assertEqual(saved["dialogue"]["messages"], expected_messages)
            raw = (data / "pet_save.json").read_text(encoding="utf-8")
            self.assertNotIn(removed_user["text"], raw)

    def test_invalid_or_out_of_range_indices_do_nothing(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "不动这条"})
            before = copy.deepcopy(pet_interface.pet_get_view_state())
            pet_interface.pet_input(
                iface.EVENT_PANEL_DELETE_CHAT_MESSAGES,
                {iface.PARAM_INDICES: [-1, 99, "bad", True, None]},
            )
            after = pet_interface.pet_get_view_state()
            self.assertEqual(after["dialogue"], before["dialogue"])
            self.assertEqual(after["records"]["speech"], before["records"]["speech"])

    def test_history_can_continue_after_partial_delete(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "第一条"})
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "第二条"})
            pet_interface.pet_input(
                iface.EVENT_PANEL_DELETE_CHAT_MESSAGES,
                {iface.PARAM_INDICES: [1, 2]},
            )
            pet_interface.pet_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "删除后的新消息"})
            messages = pet_interface.pet_get_view_state()["dialogue"]["messages"]
            self.assertEqual(messages[0]["text"], "第一条")
            self.assertEqual(messages[-2]["text"], "删除后的新消息")
            self.assertEqual(messages[-1]["role"], "pet")


class SelectedDeletePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _panel(self):
        events = []
        state = copy.deepcopy(ControlPanel.DEFAULT_UI_STATE)
        state["dialogue"] = {"messages": [
            {"role": "user", "text": "第一条", "time": 1},
            {"role": "pet", "text": "回复一", "time": 2},
            {"role": "user", "text": "第二条", "time": 3},
            {"role": "pet", "text": "回复二", "time": 4},
            {"role": "user", "text": "第三条", "time": 5},
            {"role": "pet", "text": "回复三", "time": 6},
        ]}
        state["records"] = {
            "mood": [], "trajectory": [],
            "speech": [
                {"time": 2, "text": "回复一"},
                {"time": 4, "text": "回复二"},
                {"time": 6, "text": "回复三"},
            ],
        }

        def pet_input(event_type, param):
            events.append((event_type, param))
            if event_type == iface.EVENT_PANEL_DELETE_CHAT_MESSAGES:
                chosen = set(param.get(iface.PARAM_INDICES, []))
                before = state["dialogue"]["messages"]
                removed = [m for i, m in enumerate(before) if i in chosen]
                state["dialogue"]["messages"] = [m for i, m in enumerate(before) if i not in chosen]
                removed_texts = {m["text"] for m in removed if m["role"] == "pet"}
                state["records"]["speech"] = [
                    s for s in state["records"]["speech"] if s.get("text") not in removed_texts
                ]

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

    def test_select_mode_reveals_checkboxes_and_counts_selection(self):
        panel, _state, _events = self._panel()
        self.assertEqual(len(panel._chat_rows), 6)
        self.assertEqual(len(panel._chat_entry_checkboxes), 6)
        self.assertTrue(all(not box.isVisible() for box in panel._chat_entry_checkboxes))
        self.assertFalse(panel._delete_selected_chat_button.isVisible())
        self.assertEqual(panel._select_chat_button.text(), "选择删除")
        self.assertTrue(panel._clear_chat_button.isEnabled())

        panel._select_chat_button.click()
        self.app.processEvents()
        self.assertTrue(panel._chat_select_mode)
        self.assertTrue(all(box.isVisible() for box in panel._chat_entry_checkboxes))
        self.assertTrue(panel._delete_selected_chat_button.isVisible())
        self.assertFalse(panel._delete_selected_chat_button.isEnabled())
        self.assertEqual(panel._delete_selected_chat_button.text(), "删除所选")
        self.assertEqual(panel._select_chat_button.text(), "取消选择")
        self.assertFalse(panel._clear_chat_button.isEnabled())

        boxes = panel._chat_entry_checkboxes
        boxes[1].click()
        boxes[3].click()
        self.app.processEvents()
        self.assertEqual(panel._chat_selected_indices, {1, 3})
        self.assertEqual(boxes[1].text(), "✓")
        self.assertTrue(panel._delete_selected_chat_button.isEnabled())
        self.assertEqual(panel._delete_selected_chat_button.text(), "删除所选（2）")
        boxes[1].click()
        self.assertEqual(panel._chat_selected_indices, {3})
        self.assertEqual(boxes[1].text(), "")
        self.assertEqual(panel._delete_selected_chat_button.text(), "删除所选（1）")

        panel._select_chat_button.click()
        self.app.processEvents()
        self.assertFalse(panel._chat_select_mode)
        self.assertEqual(panel._chat_selected_indices, set())
        self.assertTrue(all(not box.isVisible() for box in boxes))
        self.assertFalse(panel._delete_selected_chat_button.isVisible())
        self.assertTrue(panel._clear_chat_button.isEnabled())
        panel.close()

    def test_delete_selected_confirm_cancel_then_delete_exactly_chosen(self):
        panel, state, events = self._panel()
        panel._select_chat_button.click()
        panel._chat_entry_checkboxes[1].click()
        panel._chat_entry_checkboxes[2].click()
        self.assertEqual(panel._chat_selected_indices, {1, 2})
        with mock.patch.object(ConfirmDialog, "ask", return_value=False) as ask:
            panel._delete_selected_chat_button.click()
            self.app.processEvents()
        self.assertEqual(events, [])
        self.assertEqual(panel._chat_selected_indices, {1, 2})
        self.assertTrue(panel._chat_select_mode)
        kwargs = ask.call_args.kwargs
        self.assertEqual(kwargs["title"], "删除所选聊天记录？")
        self.assertIn("2 条", kwargs["message"])
        self.assertEqual(kwargs["confirm_text"], "删除 2 条")
        self.assertIn("其余聊天记录不受影响", kwargs["detail"])

        with mock.patch.object(ConfirmDialog, "ask", return_value=True):
            panel._delete_selected_chat_button.click()
            self.app.processEvents()
        self.assertEqual(
            events[-1],
            (iface.EVENT_PANEL_DELETE_CHAT_MESSAGES, {iface.PARAM_INDICES: [1, 2]}),
        )
        remaining = [m["text"] for m in state["dialogue"]["messages"]]
        self.assertEqual(remaining, ["第一条", "回复二", "第三条", "回复三"])
        self.assertEqual([r["text"] for r in state["records"]["speech"]], ["回复二", "回复三"])
        self.assertEqual(len(panel._chat_rows), 4)
        self.assertEqual([m["text"] for m in panel._dialogue_payload],
                         ["第一条", "回复二", "第三条", "回复三"])
        self.assertFalse(panel._chat_select_mode)
        self.assertEqual(panel._chat_selected_indices, set())
        self.assertFalse(panel._delete_selected_chat_button.isVisible())
        self.assertTrue(panel._clear_chat_button.isEnabled())
        self.assertEqual(panel._select_chat_button.text(), "选择删除")
        panel.close()

    def test_one_click_clear_entry_is_still_present(self):
        panel, _state, _events = self._panel()
        self.assertEqual(panel._clear_chat_button.text(), "清空聊天记录")
        self.assertTrue(panel._clear_chat_button.isEnabled())
        panel.close()


class SelectedDeleteMainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_main_dispatch_selected_delete_drops_llm_context(self):
        from ui.main import PetApp

        with isolated_pet_data():
            pet = PetApp()
            try:
                pet.frame_timer.stop()
                pet.sprite_animator.stop()
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "保留第一条"})
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: "删掉第二条"})
                before = core_adapter.pet_get_ui_state()["dialogue"]["messages"]
                chosen = next(i for i, m in enumerate(before) if m["text"] == "删掉第二条")
                pet._llm_history[:] = [["user", "旧问题"], ["assistant", "旧回答"]]
                old_generation = pet._llm_generation
                pet._speak_pending = 9.0
                pet._tts_text = "旧回答"
                pet.dispatch_input(
                    iface.EVENT_PANEL_DELETE_CHAT_MESSAGES, {iface.PARAM_INDICES: [chosen]}
                )
                after = core_adapter.pet_get_ui_state()["dialogue"]["messages"]
                self.assertEqual(after, before[:chosen] + before[chosen + 1:])
                self.assertNotIn("删掉第二条", [m["text"] for m in after])
                self.assertEqual(pet._llm_history, [])
                self.assertEqual(pet._llm_generation, old_generation + 1)
                self.assertEqual(pet._speak_pending, 0.0)
                self.assertEqual(pet._tts_text, "")
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
