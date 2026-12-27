# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""情绪表情层：情绪→素材映射、情绪剩余时间门控、对话兜底表情与时长对齐。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import emotion as emotion_mod  # noqa: E402
from core.emotion import EmotionEngine, listening_emotion  # noqa: E402
from ui import main as ui_main  # noqa: E402
from ui import core_adapter  # noqa: E402


class EmotionSpriteKeyTests(unittest.TestCase):
    def test_calm_maps_to_normal(self):
        self.assertEqual(ui_main._emotion_sprite_key("calm"), "normal")

    def test_core_emotion_kept(self):
        for name in ("happy", "angry", "shy", "trust", "anticipation"):
            self.assertEqual(ui_main._emotion_sprite_key(name), name)

    def test_composite_fallback(self):
        self.assertEqual(ui_main._emotion_sprite_key("tender"), "trust")
        self.assertEqual(ui_main._emotion_sprite_key("love"), "shy")
        self.assertEqual(ui_main._emotion_sprite_key("confused"), "surprised")
        self.assertEqual(ui_main._emotion_sprite_key("hurt"), "sad")

    def test_dirty_input(self):
        for bad in (None, 123, "", "  ", "不存在的情绪"):
            self.assertEqual(ui_main._emotion_sprite_key(bad), "normal")

    def test_strip_spaces(self):
        self.assertEqual(ui_main._emotion_sprite_key(" happy "), "happy")


class ResolveSpriteKeyRegressionTests(unittest.TestCase):
    def test_life_status_wins(self):
        self.assertEqual(ui_main._resolve_sprite_key({}, {"life": {"status": "grave"}}), "normal")
        self.assertEqual(ui_main._resolve_sprite_key({}, {"life": {"status": "fakedead"}}), "sleep")
        self.assertEqual(ui_main._resolve_sprite_key({}, {"life": {"status": "dying"}}), "sad")

    def test_quiet_is_lie(self):
        state = {"life": {"status": "healthy"}, "interaction_mode": "quiet"}
        self.assertEqual(ui_main._resolve_sprite_key({}, state), "lie")

    def test_healthy_emotion(self):
        state = {"life": {"status": "healthy"}, "emotion": "happy"}
        self.assertEqual(ui_main._resolve_sprite_key({}, state), "happy")

    def test_missing_emotion_falls_back(self):
        self.assertEqual(ui_main._resolve_sprite_key({}, {"life": {"status": "healthy"}}), "normal")


class EmotionExpressionGateTests(unittest.TestCase):
    """_emotion_expression_key 的纯逻辑门控（不构造 GUI）。"""

    def setUp(self):
        self.app = ui_main.PetApp.__new__(ui_main.PetApp)  # 不跑 __init__，只测方法

    def test_positive_remaining_shows(self):
        state = {"emotion": "shy", "emotion_remaining": 2.5}
        self.assertEqual(self.app._emotion_expression_key(state), "shy")

    def test_zero_remaining_hidden(self):
        # 读档场景：名字是 shy 但 remaining=0，不能显示。
        state = {"emotion": "shy", "emotion_remaining": 0.0}
        self.assertIsNone(self.app._emotion_expression_key(state))

    def test_normal_emotion_hidden(self):
        state = {"emotion": "normal", "emotion_remaining": 4.0}
        self.assertIsNone(self.app._emotion_expression_key(state))

    def test_missing_and_bad_values(self):
        for state in (
            {}, None, {"emotion": "shy"}, {"emotion": "shy", "emotion_remaining": "abc"},
            {"emotion": "shy", "emotion_remaining": float("nan")},
            {"emotion": "shy", "emotion_remaining": -1.0},
        ):
            self.assertIsNone(self.app._emotion_expression_key(state))

    def test_composite_uses_fallback_key(self):
        state = {"emotion": "tender", "emotion_remaining": 6.0}
        self.assertEqual(self.app._emotion_expression_key(state), "trust")


class ListeningEmotionTests(unittest.TestCase):
    def test_question_gets_anticipation(self):
        for text in ("你在干什么？", "你是不是困了", "你回来了吗"):
            self.assertEqual(listening_emotion(text), "anticipation")

    def test_plain_sentence_gets_trust(self):
        self.assertEqual(listening_emotion("今天好累啊"), "trust")

    def test_empty_is_trust(self):
        self.assertEqual(listening_emotion(""), "trust")
        self.assertEqual(listening_emotion(None), "trust")


class EmotionCoreTests(unittest.TestCase):
    def test_remaining_starts_zero(self):
        self.assertEqual(EmotionEngine().remaining(), 0.0)

    def test_restore_keeps_zero_remaining(self):
        engine = EmotionEngine()
        engine.restore("shy")
        self.assertEqual(engine.current(), "shy")
        self.assertEqual(engine.remaining(), 0.0)

    def test_click_sets_instinct_duration(self):
        engine = EmotionEngine()
        engine.on_interaction("click_left")
        self.assertEqual(engine.current(), "happy")
        self.assertAlmostEqual(engine.remaining(), engine.INSTINCT_DURATION)
        engine.tick(3.0)
        self.assertEqual(engine.current(), "normal")
        self.assertEqual(engine.remaining(), 0.0)

    def test_unmatched_text_gives_listening_emotion(self):
        engine = EmotionEngine()
        name, _reply = engine.on_text("今天好累啊")
        self.assertEqual(name, "trust")
        self.assertAlmostEqual(engine.remaining(), emotion_mod.LISTEN_DURATION)

    def test_question_text_gives_anticipation(self):
        engine = EmotionEngine()
        self.assertEqual(engine.on_text("你在干什么？")[0], "anticipation")

    def test_matched_text_keeps_existing_rule(self):
        engine = EmotionEngine()
        self.assertEqual(engine.on_text("滚")[0], "angry")
        self.assertAlmostEqual(engine.remaining(), engine.TEXT_DURATION)

    def test_love_longer(self):
        engine = EmotionEngine()
        self.assertEqual(engine.on_text("我爱你")[0], "love")
        self.assertAlmostEqual(engine.remaining(), engine.LOVE_DURATION)

    def test_extend_stretches_current(self):
        engine = EmotionEngine()
        engine.on_text("滚")
        engine.extend(8.0)
        self.assertAlmostEqual(engine.remaining(), 8.0)

    def test_extend_keeps_longer(self):
        engine = EmotionEngine()
        engine.on_text("滚")
        engine.extend(1.0)
        self.assertAlmostEqual(engine.remaining(), engine.TEXT_DURATION)

    def test_extend_ignores_normal_and_bad(self):
        engine = EmotionEngine()
        self.assertEqual(engine.extend(5.0), 0.0)
        engine.on_text("滚")
        for bad in (None, "x", -3.0, float("nan")):
            self.assertAlmostEqual(engine.extend(bad), engine.TEXT_DURATION)


class ViewStateFieldTests(unittest.TestCase):
    def test_default_view_state_has_emotion_fields(self):
        state = core_adapter.default_ui_state()
        self.assertIn("emotion", state)
        self.assertIn("emotion_remaining", state)
        self.assertIn("emotion_source", state)

    def test_core_default_view_state_has_fields(self):
        from core import pet_interface

        state = pet_interface._default_view_state()
        self.assertEqual(state["emotion_remaining"], 0.0)
        self.assertEqual(state["emotion_source"], "system")


if __name__ == "__main__":
    unittest.main()
