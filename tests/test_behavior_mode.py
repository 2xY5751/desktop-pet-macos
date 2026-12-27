# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""行为模式（自动 / 待机 / 巡逻）：权重表、状态机守卫、语音指令、面板下拉。"""
from __future__ import annotations

import copy
import os
import random
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from tests._support import ROOT  # noqa: F401
from PySide6.QtWidgets import QApplication
from core.rules import RULES
from ui import autonomy as A
from ui import voice_command
from ui.control_panel import ControlPanel


class ModeWeightsTests(unittest.TestCase):
    def test_normalize_mode(self):
        self.assertEqual(A.normalize_mode("IDLE"), A.MODE_IDLE)
        self.assertEqual(A.normalize_mode(" patrol "), A.MODE_PATROL)
        self.assertEqual(A.normalize_mode("bogus"), A.MODE_AUTO)
        self.assertEqual(A.normalize_mode(None), A.MODE_AUTO)
        self.assertEqual(A.normalize_mode(3), A.MODE_AUTO)

    def test_auto_mode_keeps_day_weights(self):
        weights = A.base_weights(A.FORM_HUMAN, 12)
        self.assertEqual(weights, A.base_weights(A.FORM_HUMAN, 12, A.MODE_AUTO))
        self.assertNotIn(A.STATE_IDLE, weights)
        self.assertIn(A.STATE_ROAM, weights)

    def test_idle_mode_excludes_roam_and_type(self):
        for hour in (10, 2):  # 白天与深夜都应听模式表
            weights = A.base_weights(A.FORM_HUMAN, hour, A.MODE_IDLE)
            self.assertNotIn(A.STATE_ROAM, weights)
            self.assertNotIn(A.STATE_TYPE, weights)
            self.assertIn(A.STATE_IDLE, weights)
            self.assertIn(A.STATE_SIT, weights)

    def test_patrol_mode_favors_roam(self):
        weights = A.base_weights(A.FORM_HUMAN, 12, A.MODE_PATROL)
        self.assertNotIn(A.STATE_SLEEP, weights)
        self.assertNotIn(A.STATE_TYPE, weights)
        self.assertIn(A.STATE_ROAM, weights)
        self.assertEqual(max(weights, key=weights.get), A.STATE_ROAM)

    def test_effective_weights_respects_mode(self):
        weights = A.effective_weights(A.FORM_HUMAN, 12, (), A.MODE_IDLE)
        self.assertNotIn(A.STATE_ROAM, weights)


class ModeStateMachineTests(unittest.TestCase):
    def _run(self, mode, seconds=300.0, step=0.1, seed=7):
        brain = A.Autonomy(rng=random.Random(seed), hour=12, mode=mode)
        brain.configure_environment(0, 0, 1920, 1040, 223, 223)
        brain.sync_position(900, 700)
        seen = set()
        for _ in range(int(seconds / step)):
            out = brain.tick(step, form=A.FORM_HUMAN, hour=12)
            seen.add(out.state)
        return brain, seen

    def test_idle_mode_never_roams_or_types(self):
        brain, seen = self._run(A.MODE_IDLE)
        self.assertEqual(brain.mode, A.MODE_IDLE)
        self.assertNotIn(A.STATE_ROAM, seen)
        self.assertNotIn(A.STATE_TYPE, seen)

    def test_patrol_mode_walks(self):
        brain, seen = self._run(A.MODE_PATROL)
        self.assertIn(A.STATE_ROAM, seen)
        self.assertNotIn(A.STATE_SLEEP, seen)

    def test_set_mode_leaves_roam_immediately(self):
        brain = A.Autonomy(rng=random.Random(3), hour=12, mode=A.MODE_PATROL)
        brain.configure_environment(0, 0, 1920, 1040, 223, 223)
        brain.sync_position(900, 700)
        brain.release_after_drag(False, A.FORM_HUMAN, 12)
        self.assertEqual(brain.state, A.STATE_ROAM)
        out = brain.set_mode(A.MODE_IDLE)
        self.assertEqual(out.state, A.STATE_IDLE)
        self.assertIsNone(brain.target)

    def test_set_mode_ignores_unknown(self):
        brain = A.Autonomy(rng=random.Random(3), hour=12)
        brain.set_mode(A.MODE_PATROL)
        brain.set_mode("nonsense")
        self.assertEqual(brain.mode, A.MODE_AUTO)

    def test_drag_release_cannot_roam_in_idle_mode(self):
        brain = A.Autonomy(rng=random.Random(3), hour=12, mode=A.MODE_IDLE)
        brain.configure_environment(0, 0, 1920, 1040, 223, 223)
        brain.sync_position(900, 700)
        out = brain.release_after_drag(False, A.FORM_HUMAN, 12)
        self.assertEqual(out.state, A.STATE_IDLE)


class VoiceModeCommandTests(unittest.TestCase):
    def test_mode_words(self):
        cases = {
            "待机": "idle",
            "进入待机模式": "idle",
            "安静待着": "idle",
            "巡逻": "patrol",
            "去巡逻吧": "patrol",
            "到处走走": "patrol",
            "恢复自动": "auto",
            "自动模式": "auto",
            "自由活动": "auto",
        }
        for text, expected in cases.items():
            cmd = voice_command.parse_command(text)
            self.assertEqual(cmd["action"], "mode", text)
            self.assertEqual(cmd["mode"], expected, text)

    def test_position_wins_over_mode_word(self):
        cmd = voice_command.parse_command("去左边待着")
        self.assertEqual(cmd["action"], "move")
        self.assertEqual(cmd["anchor"], "left")

    def test_stop_words_unchanged(self):
        for text in ("别动", "站住别动", "别乱跑", "老实待着"):
            self.assertEqual(voice_command.parse_command(text)["action"], "stop", text)

    def test_replies_present(self):
        for mode in voice_command.MODE_NAMES:
            reply = voice_command.command_reply({"action": "mode", "mode": mode})
            self.assertTrue(reply, mode)


class PanelModeComboTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _panel(self):
        picked = []
        state = copy.deepcopy(ControlPanel.DEFAULT_UI_STATE)
        state["rules"] = [{"id": rule["id"], "text": "", "unlocked": False} for rule in RULES]
        panel = ControlPanel(
            pet_input=lambda event_type, param: None,
            get_skin_list=lambda: ["default"],
            set_skin=lambda name: name == "default",
            get_ui_state=lambda: copy.deepcopy(state),
            get_pet_size=lambda: (223, 223),
            on_behavior_mode=picked.append,
        )
        return panel, picked

    def test_combo_has_three_modes(self):
        panel, _picked = self._panel()
        combo = panel._mode_combo
        self.assertEqual(combo.count(), 3)
        self.assertEqual([combo.itemData(i) for i in range(3)], list(A.BEHAVIOR_MODES))
        self.assertEqual([combo.itemText(i) for i in range(3)], ["自动", "待机", "巡逻"])

    def test_selecting_mode_calls_back_once(self):
        panel, picked = self._panel()
        panel._mode_combo.setCurrentIndex(panel._mode_combo.findData(A.MODE_PATROL))
        self.assertEqual(picked, [A.MODE_PATROL])

    def test_sync_does_not_replay_callback(self):
        panel, picked = self._panel()
        panel.sync_behavior_mode(A.MODE_IDLE)
        self.assertEqual(picked, [])
        self.assertEqual(panel._mode_combo.currentData(), A.MODE_IDLE)
        panel.sync_behavior_mode("bogus")
        self.assertEqual(panel._mode_combo.currentData(), A.MODE_AUTO)


if __name__ == "__main__":
    unittest.main()
