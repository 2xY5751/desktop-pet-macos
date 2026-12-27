# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""语音输入底层回归：模型定位、PCM 解析、重采样、结果清洗、面板按钮接线。"""
from __future__ import annotations

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from ui import voice_input  # noqa: E402


class FindModelTests(unittest.TestCase):
    def test_missing_dir_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(voice_input.find_asr_model(tmp))
            self.assertIsNone(voice_input.find_asr_model(None))

    def test_finds_nested_model_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "models", "asr", "demo-model")
            os.makedirs(folder)
            open(os.path.join(folder, "tokens.txt"), "w", encoding="utf-8").close()
            open(os.path.join(folder, "model.int8.onnx"), "wb").close()
            found = voice_input.find_asr_model(tmp)
            self.assertIsNotNone(found)
            self.assertEqual(found.name, "demo-model")

    def test_requires_tokens_and_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "models", "asr", "broken")
            os.makedirs(folder)
            open(os.path.join(folder, "tokens.txt"), "w", encoding="utf-8").close()
            self.assertIsNone(voice_input.find_asr_model(tmp))

    def test_accepts_multiple_bases(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            folder = os.path.join(second, "models", "asr", "m")
            os.makedirs(folder)
            open(os.path.join(folder, "tokens.txt"), "w", encoding="utf-8").close()
            open(os.path.join(folder, "model.onnx"), "wb").close()
            found = voice_input.find_asr_model([first, second])
            self.assertIsNotNone(found)


class PcmTests(unittest.TestCase):
    def test_pcm16_to_float_mono(self):
        import struct

        pcm = struct.pack("<hhh", 0, 16384, -16384)
        samples = voice_input.pcm16_to_float(pcm, 1)
        self.assertEqual(len(samples), 3)
        self.assertAlmostEqual(samples[0], 0.0)
        self.assertAlmostEqual(samples[1], 0.5)
        self.assertAlmostEqual(samples[2], -0.5)

    def test_pcm16_to_float_stereo_takes_left(self):
        import struct

        pcm = struct.pack("<hhhh", 32767, 0, -32768, 0)
        samples = voice_input.pcm16_to_float(pcm, 2)
        self.assertEqual(len(samples), 2)
        self.assertAlmostEqual(samples[0], 32767 / 32768.0)
        self.assertAlmostEqual(samples[1], -1.0)

    def test_empty_pcm(self):
        self.assertEqual(voice_input.pcm16_to_float(b"", 1), [])


class ResampleTests(unittest.TestCase):
    def test_downsample_length(self):
        samples = [0.0] * 48000
        out = voice_input._resample(samples, 48000)
        self.assertEqual(len(out), 16000)

    def test_same_rate_passthrough(self):
        samples = [0.1, 0.2, 0.3]
        self.assertEqual(voice_input._resample(samples, 16000), samples)

    def test_upsample_keeps_edges(self):
        out = voice_input._resample([0.0, 1.0], 8000)
        self.assertEqual(len(out), 4)
        self.assertAlmostEqual(out[0], 0.0)
        self.assertAlmostEqual(out[-1], 1.0)


class CleanTranscriptTests(unittest.TestCase):
    def test_removes_sensevoice_tags(self):
        self.assertEqual(
            voice_input.clean_transcript("<|zh|><|NEUTRAL|><|Speech|>去右上角。"),
            "去右上角",
        )

    def test_strips_punctuation(self):
        self.assertEqual(voice_input.clean_transcript("你好呀，"), "你好呀")

    def test_non_string(self):
        self.assertEqual(voice_input.clean_transcript(None), "")


class PanelVoiceWiringTests(unittest.TestCase):
    """面板按钮 → 宿主回调；无麦克风/模型时禁用但不影响文字输入。"""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _make_panel(self):
        from ui.control_panel import ControlPanel

        events = {"start": 0, "stop": 0}
        panel = ControlPanel(
            pet_input=lambda event_type, param=None: {},
            get_skin_list=lambda: ["default"],
            set_skin=lambda name: True,
            on_voice_start=lambda: events.__setitem__("start", events["start"] + 1),
            on_voice_stop=lambda: events.__setitem__("stop", events["stop"] + 1),
        )
        return panel, events

    def test_button_emits_host_callbacks(self):
        panel, events = self._make_panel()
        panel._voice_button.pressed.emit()
        panel._voice_button.released.emit()
        self.assertEqual(events["start"], 1)
        self.assertEqual(events["stop"], 1)
        self.assertEqual(panel._voice_button.text(), "🎙 按住说话（F8）")
        self.assertIn("F8", panel._voice_button.toolTip())

    def test_status_text_and_availability(self):
        panel, _events = self._make_panel()
        panel.set_voice_status("识别中……")
        self.assertEqual(panel._voice_status.text(), "识别中……")
        panel.set_voice_available(False)
        self.assertFalse(panel._voice_button.isEnabled())
        self.assertTrue(panel._chat_input.isEnabled())
        self.assertEqual(panel._voice_button.text(), "🎙 语音不可用")
        panel.set_voice_available(True)
        self.assertEqual(panel._voice_button.text(), "🎙 按住说话（F8）")

    def test_custom_hotkey_is_shown_on_button(self):
        panel, _events = self._make_panel()
        panel.set_voice_hotkey("f9")
        self.assertEqual(panel._voice_button.text(), "🎙 按住说话（F9）")
        self.assertIn("F9", panel._voice_button.toolTip())
        panel._voice_button.pressed.emit()
        self.assertEqual(panel._voice_button.text(), "🔴 松开结束")
        panel._voice_button.released.emit()
        self.assertEqual(panel._voice_button.text(), "🎙 按住说话（F9）")
        # 已经不可用时切换热键，仍应优先显示不可用提示。
        panel.set_voice_available(False)
        panel.set_voice_hotkey("F10")
        self.assertEqual(panel._voice_button.text(), "🎙 语音不可用")
        panel.set_voice_available(True)
        self.assertEqual(panel._voice_button.text(), "🎙 按住说话（F10）")

    def test_append_user_text_keeps_chat_usable(self):
        panel, _events = self._make_panel()
        panel.append_user_text("去右上角")
        panel.append_user_text("")
        self.assertTrue(panel._chat_input.isEnabled())


if __name__ == "__main__":
    unittest.main()
