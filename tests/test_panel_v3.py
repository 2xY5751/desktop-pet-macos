# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""v3 面板交互细节：多行聊天键盘行为、左右气泡、完整档案上限、规则轻提示。"""
from __future__ import annotations

import copy
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from tests._support import ROOT  # noqa: F401
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from core.rules import RULES
from ui import interface as iface
from ui.control_panel import ChatInput, ControlPanel


class PanelInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _panel(self):
        events = []
        state = copy.deepcopy(ControlPanel.DEFAULT_UI_STATE)
        state["rules"] = [{"id": rule["id"], "text": "", "unlocked": False} for rule in RULES]
        panel = ControlPanel(
            pet_input=lambda event_type, param: events.append((event_type, param)),
            get_skin_list=lambda: ["default", "pink"],
            set_skin=lambda name: name in ("default", "pink"),
            get_ui_state=lambda: copy.deepcopy(state),
            get_pet_size=lambda: (200, 200),
        )
        panel.show()
        self.app.processEvents()
        return panel, state, events

    def test_chat_enter_sends_and_ctrl_enter_inserts_newline(self):
        panel, _state, events = self._panel()
        self.assertIsInstance(panel._chat_input, ChatInput)
        chat = panel._chat_input
        chat.setFocus()
        self.app.processEvents()
        QTest.keyClicks(chat, "hello")
        self.assertEqual(chat.toPlainText(), "hello")
        QTest.keyClick(chat, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(chat.toPlainText(), "")
        self.assertEqual(events[-1], (iface.EVENT_PANEL_TALK, {"text": "hello"}))

        sent = len(events)
        chat.setPlainText("第一行")
        cursor = chat.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        chat.setTextCursor(cursor)
        QTest.keyClick(chat, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
        self.app.processEvents()
        self.assertEqual(len(events), sent, "Ctrl+Enter 不应发送")
        self.assertEqual(chat.toPlainText(), "第一行\n")
        chat.insertPlainText("第二行")
        panel._local_send_button.click()
        self.app.processEvents()
        self.assertEqual(events[-1], (iface.EVENT_PANEL_TALK, {"text": "第一行\n第二行"}))
        self.assertEqual(chat.toPlainText(), "")

        # 空输入不发送
        chat.setPlainText("  \n  ")
        sent = len(events)
        panel._submit_local()
        self.assertEqual(len(events), sent)
        panel.close()

    def test_chat_history_rebuilds_user_right_and_pet_left_bubbles(self):
        panel, state, _events = self._panel()
        state["dialogue"] = {"messages": [
            {"role": "user", "text": "你好呀", "time": 1},
            {"role": "pet", "text": "你好，我在呢。", "time": 2},
            {"role": "user", "text": "今天天气不错", "time": 3},
            {"role": "pet", "text": "适合一起散散步。", "time": 4},
        ]}
        panel._refresh_ui_state()
        self.app.processEvents()
        self.assertEqual(len(panel._chat_rows), 4)
        labels = [row.findChild(QLabel) for row in panel._chat_rows]
        self.assertEqual([label.objectName() for label in labels],
                         ["UserBubble", "PetBubble", "UserBubble", "PetBubble"])
        self.assertEqual([label.text() for label in labels], [
            "你好呀", "你好，我在呢。", "今天天气不错", "适合一起散散步。",
        ])
        # 用户气泡：左侧是 stretch、气泡靠右；宠物气泡相反。
        user_layout = panel._chat_rows[0].layout()
        pet_layout = panel._chat_rows[1].layout()
        self.assertIsNone(user_layout.itemAt(0).widget())
        self.assertIsInstance(user_layout.itemAt(1).widget(), QLabel)
        self.assertIsInstance(pet_layout.itemAt(0).widget(), QLabel)
        self.assertIsNone(pet_layout.itemAt(1).widget())
        # HTML 不会被当成富文本执行
        state["dialogue"] = {"messages": [{"role": "user", "text": "<b>不是粗体</b>", "time": 1}]}
        panel._refresh_ui_state()
        label = panel._chat_rows[0].findChild(QLabel)
        self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
        self.assertIn("<b>", label.text())
        panel.close()

    def test_profile_dialog_limits_three_record_types_to_50(self):
        panel, state, _events = self._panel()
        state["records"] = {
            "mood": [{"time": 1000 + i, "emotion": "happy"} for i in range(65)],
            "speech": [{"time": 2000 + i, "text": "说过的话 %d" % i} for i in range(65)],
            "trajectory": [{"time": 3000 + i, "x": 10 + i, "y": 20 + i} for i in range(65)],
        }
        panel._refresh_ui_state()
        panel._profile_button.click()
        self.app.processEvents()
        dialog = panel._profile_dialog
        self.assertTrue(dialog.isVisible())
        self.assertEqual(panel._mood_list.count(), 50)
        self.assertEqual(panel._speech_list.count(), 50)
        self.assertEqual(dialog._mood_header[1].text(), "50 / 50")
        self.assertEqual(dialog._speech_header[1].text(), "50 / 50")
        self.assertEqual(dialog._trajectory_header[1].text(), "50 / 50")
        self.assertEqual(panel._trajectory_list.count(), 3)
        first = panel._trajectory_list.item(0).text()
        # 每条 = 时间 + 坐标
        self.assertIn("(10, 20)", first)
        self.assertRegex(first, r"\d{2}-\d{2} \d{2}:\d{2}")
        self.assertEqual(panel._trajectory_toggle.text(), "……")
        panel._trajectory_toggle.click()
        self.assertEqual(panel._trajectory_list.count(), 50)
        self.assertEqual(panel._trajectory_toggle.text(), "收起")
        self.assertIn("(59, 69)", panel._trajectory_list.item(49).text())
        dialog.close()
        panel.close()

    def test_rule_unlock_permanent_highlight_toast_and_tab_counter(self):
        panel, state, _events = self._panel()
        panel._tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertTrue(panel._rule_toast.isHidden())
        self.assertEqual(panel._tabs.tabText(2), "饲养规则（已解锁 0/15）")
        # 首次触发：永久解锁、完整文案、轻提示高亮
        target = "decline_profanity"
        rule_cfg = next(rule for rule in RULES if rule["id"] == target)
        for rule in state["rules"]:
            if rule["id"] == target:
                rule["unlocked"] = True
                rule["text"] = rule_cfg["text"]
        panel._refresh_ui_state()
        self.app.processEvents()
        self.assertEqual(panel._tabs.tabText(2), "饲养规则（已解锁 1/15）")
        self.assertFalse(panel._rule_toast.isHidden())
        self.assertEqual(panel._rule_labels[target].property("rule_state"), "new")
        self.assertIn(rule_cfg["text"], panel._rule_labels[target].text())
        self.assertIn(target, panel._highlight_rule_ids)
        # 其他规则仍然只显示灰色“？？？”
        locked = [label for rule_id, label in panel._rule_labels.items() if rule_id != target]
        self.assertEqual({label.text() for label in locked}, {"？？？"})
        # 超时清除高亮/提示，但解锁文案永久保留
        panel._clear_rule_highlights()
        self.assertTrue(panel._rule_toast.isHidden())
        self.assertEqual(panel._rule_labels[target].property("rule_state"), "unlocked")
        self.assertIn(rule_cfg["text"], panel._rule_labels[target].text())
        self.assertEqual(panel._tabs.tabText(2), "饲养规则（已解锁 1/15）")
        # 再次刷新不重复触发“新解锁”提示
        panel._refresh_ui_state()
        self.assertTrue(panel._rule_toast.isHidden())
        self.assertEqual(panel._rule_labels[target].property("rule_state"), "unlocked")
        panel.close()


if __name__ == "__main__":
    unittest.main()
