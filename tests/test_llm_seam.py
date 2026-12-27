# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""core 侧的对话接缝：panel_talk 允许界面层直接给出回复文本（本地模型用）。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from core.pet_interface import _PetEngine  # noqa: E402


class ReplySeamTests(unittest.TestCase):
    def _engine(self, tmp):
        clock = [1_700_000_000]
        return _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])

    def test_reply_param_is_used_verbatim(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            engine.handle_input("panel_talk", {"text": "今天好累", "reply": "那就早点睡。"})
            state = engine.view_state()
            messages = state["dialogue"]["messages"]
            self.assertEqual([m["role"] for m in messages], ["user", "pet"])
            self.assertEqual(messages[0]["text"], "今天好累")
            self.assertEqual(messages[1]["text"], "那就早点睡。")
            self.assertEqual(engine._bubble_text, "那就早点睡。")
            # 存档、互动计数等流程仍按原路径走
            self.assertEqual(state["response"]["turn_count"], 1)
            self.assertEqual(state["intimacy_stats"]["dialogue_total"], 1)

    def test_empty_reply_falls_back_to_local_brain(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            engine.handle_input("panel_talk", {"text": "今天好累", "reply": "   "})
            reply = engine.view_state()["dialogue"]["messages"][1]["text"]
            self.assertTrue(reply.strip())
            self.assertNotEqual(reply, "   ")

    def test_non_string_reply_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            engine.handle_input("panel_talk", {"text": "你好", "reply": 12345})
            reply = engine.view_state()["dialogue"]["messages"][1]["text"]
            self.assertTrue(reply.strip())

    def test_plain_talk_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            engine.handle_input("panel_talk", {"text": "你好"})
            messages = engine.view_state()["dialogue"]["messages"]
            self.assertEqual(len(messages), 2)
            self.assertTrue(messages[1]["text"].strip())


if __name__ == "__main__":
    unittest.main()
