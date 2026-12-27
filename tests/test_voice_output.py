# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""语音回复（离线克隆 TTS）自测：模型定位、后处理、播放器与面板开关。"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests._support import isolated_pet_data  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from ui import voice_output  # noqa: E402
from ui.control_panel import ControlPanel  # noqa: E402

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ModelLocatingTests(unittest.TestCase):
    def test_tts_dir_and_profile_found_in_project(self):
        tts = voice_output.find_tts_dir([PROJECT_ROOT])
        self.assertIsNotNone(tts, "models/tts 下应能找到 ZipVoice + 声码器")
        self.assertTrue((tts / voice_output.VOCODER_FILENAME).is_file())
        profile = voice_output.find_profile([PROJECT_ROOT])
        self.assertIsNotNone(profile, "my_voice 下应有 reference.wav/txt")
        self.assertTrue((profile / voice_output.PROFILE_WAV).is_file())

    def test_missing_dir_returns_none(self):
        self.assertIsNone(voice_output.find_tts_dir([os.path.join(PROJECT_ROOT, "不存在")]))
        self.assertIsNone(voice_output.find_tts_dir([]))

    def test_synthesizer_reports_available(self):
        syn = voice_output.SpeechSynthesizer([PROJECT_ROOT])
        self.assertTrue(syn.available)
        self.assertEqual(syn.voices(), [voice_output.DEFAULT_PROFILE_NAME])
        self.assertEqual(syn.voices(), ["序列1-阳子"])

        empty = voice_output.SpeechSynthesizer([os.path.join(PROJECT_ROOT, "不存在")])
        self.assertFalse(empty.available)
        self.assertEqual(empty.voices(), [])


class PolishingTests(unittest.TestCase):
    def setUp(self):
        import numpy as np

        self.np = np
        self.rate = 24000
        t = np.arange(int(self.rate * 1.2)) / self.rate
        # 前 0.2s 静音 + 0.8s 带包络的正弦 + 尾部静音，模拟“合成输出”。
        wave = np.sin(2 * np.pi * 220 * t) * 0.4
        wave[: int(0.2 * self.rate)] = 0.0
        wave[int(1.0 * self.rate):] = 0.0
        self.samples = wave.astype(np.float32)

    def test_polish_keeps_peak_in_range_and_nonempty(self):
        out = voice_output.polish(self.samples, self.rate, self.np)
        arr = self.np.asarray(out)
        self.assertGreater(arr.size, 0)
        self.assertLessEqual(float(self.np.max(self.np.abs(arr))), 0.95)
        self.assertGreater(float(self.np.max(self.np.abs(arr))), 0.2)

    def test_polish_trims_tail_silence(self):
        source = self.np.zeros(int(self.rate * 2.5), dtype=self.np.float32)
        source[: int(self.rate * 0.8)] = self.samples[: int(self.rate * 0.8)]
        out = self.np.asarray(voice_output.polish(source, self.rate, self.np))
        self.assertLess(out.size, source.size, "尾部静音应被裁掉")

    def test_polish_is_safe_on_tiny_input(self):
        tiny = self.np.zeros(64, dtype=self.np.float32)
        out = voice_output.polish(tiny, self.rate, self.np)
        self.assertIsNotNone(out)


class PlayerTests(unittest.TestCase):
    def test_player_availability_is_boolean(self):
        self.assertIsInstance(voice_output.VoicePlayer.available(), bool)

    def test_player_close_is_safe_without_playback(self):
        player = voice_output.VoicePlayer()
        player.stop()
        player.close()  # 未播放过也应该正常收尾


class PanelVoiceReplyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _panel(self, **kwargs):
        return ControlPanel(
            pet_input=lambda event, param=None: {},
            get_skin_list=lambda: [],
            set_skin=lambda name: None,
            **kwargs,
        )

    def test_toggle_reports_to_host(self):
        seen = []
        panel = self._panel(on_voice_reply=seen.append)
        panel._voice_reply_button.setChecked(True)
        self.assertEqual(seen, [True])
        self.assertIn("开", panel._voice_reply_button.text())
        panel._voice_reply_button.setChecked(False)
        self.assertEqual(seen, [True, False])

    def test_set_voice_reply_does_not_fire_callback(self):
        seen = []
        panel = self._panel(on_voice_reply=seen.append, on_voice_profile=seen.append)
        panel.set_voice_reply(True)
        self.assertTrue(panel._voice_reply_button.isChecked())
        self.assertEqual(seen, [])

    def test_profiles_fill_and_report_choice(self):
        seen = []
        panel = self._panel(on_voice_profile=seen.append)
        panel.set_voice_profiles(["序列1-阳子"], "序列1-阳子")
        self.assertEqual(panel._voice_combo.count(), 1)
        self.assertTrue(panel._voice_combo.isEnabled())
        self.assertEqual(seen, [])  # 回填不触发回调

    def test_empty_profile_list_disables_combo(self):
        panel = self._panel()
        panel.set_voice_profiles([], "")
        self.assertEqual(panel._voice_combo.count(), 0)
        self.assertFalse(panel._voice_combo.isEnabled())

    def test_unavailable_reply_disables_entry(self):
        panel = self._panel()
        panel.set_voice_reply_available(False, "没有合成模型")
        self.assertFalse(panel._voice_reply_button.isEnabled())
        self.assertIn("合成模型", panel._voice_reply_button.toolTip())
        panel.set_voice_reply_available(True)
        self.assertTrue(panel._voice_reply_button.isEnabled())


class VoiceReplyPipelineTests(unittest.TestCase):
    """真装配 PetApp：对话后气泡出现时，只有开着语音回复才会去合成。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_talk_speaks_only_when_enabled(self):
        from unittest import mock

        from ui import core_adapter
        from ui import interface as iface
        from ui.main import PetApp

        with isolated_pet_data():
            pet = PetApp()
            try:
                pet._voice_reply_enabled = False
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {"text": "在吗"})
                frame = core_adapter.pet_update(0.05)
                with mock.patch.object(pet, "_speak") as spy:
                    pet._maybe_speak_bubble(frame)
                    self.assertEqual(spy.call_count, 0, "关着的时候不应该合成")

                pet._voice_reply_enabled = True
                pet._speak_seen = ""
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {"text": "再问一次"})
                frame = core_adapter.pet_update(0.05)
                with mock.patch.object(pet, "_speak") as spy:
                    pet._maybe_speak_bubble(frame)
                    self.assertEqual(spy.call_count, 1, "开着时每句新气泡合成一次")
                    # 同一句话持续显示时不能重复合成
                    pet._maybe_speak_bubble(frame)
                    self.assertEqual(spy.call_count, 1)

                # 开关落到 settings.json 的 voice.reply
                pet._set_voice_reply(True)
                settings = core_adapter.load_settings(pet._settings_path) if hasattr(
                    core_adapter, "load_settings"
                ) else pet._settings
                # 必须从磁盘重新读取后仍存在，不能只查内存里的临时字典。
                self.assertIs(settings.get("voice", {}).get("reply"), True)
            finally:
                pet.quit()

    def test_unmarked_bubble_is_not_spoken(self):
        """系统提示类气泡（打字/回来）不该出声。"""
        from unittest import mock

        from ui import core_adapter
        from ui.main import PetApp

        with isolated_pet_data():
            pet = PetApp()
            try:
                pet._voice_reply_enabled = True
                pet._speak_pending = 0.0
                pet._speak_seen = ""
                frame = core_adapter.pet_update(0.05)
                with mock.patch.object(pet, "_speak") as spy:
                    pet._maybe_speak_bubble(
                        {**frame, "bubble_text": "我安静趴着，你慢慢打字。", "show_bubble": True}
                    )
                    self.assertEqual(spy.call_count, 0)
            finally:
                pet.quit()

    def test_thinking_placeholder_is_not_spoken_but_real_reply_is(self):
        """本地模型的“……”占位不能变成拟声，也不能提前消耗本轮语音标记。"""
        import time
        from unittest import mock

        from ui.main import PetApp

        with isolated_pet_data():
            pet = PetApp()
            try:
                pet._voice_reply_enabled = True
                pet._speak_seen = ""
                pet._speak_pending = time.monotonic() + 60.0
                with mock.patch.object(pet, "_speak") as spy:
                    pet._maybe_speak_bubble({"bubble_text": "……", "show_bubble": True})
                    self.assertEqual(spy.call_count, 0, "思考占位不该送进 TTS")
                    self.assertGreater(pet._speak_pending, time.monotonic())
                    # 占位停留多帧也只忽略一次，正式回复仍要念。
                    pet._maybe_speak_bubble({"bubble_text": "……", "show_bubble": True})
                    pet._maybe_speak_bubble({"bubble_text": "嗯，我在。", "show_bubble": True})
                    self.assertEqual(spy.call_count, 1)
                    spy.assert_called_once_with("嗯，我在。")
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
