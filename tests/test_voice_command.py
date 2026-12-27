# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""语音指令解析回归：方位、相对位移、过来、别动、其余当聊天。"""
from __future__ import annotations

import unittest

from ui.voice_command import (
    command_reply,
    normalize,
    parse_command,
    resolve_anchor,
)


class NormalizeTests(unittest.TestCase):
    def test_strips_punctuation_and_spaces(self):
        self.assertEqual(normalize(" 去，屏幕 右上角！ "), "去屏幕右上角")
        self.assertEqual(normalize("Ｆ２"), "F2")

    def test_non_string_is_empty(self):
        self.assertEqual(normalize(None), "")
        self.assertEqual(normalize(123), "")


class ParseMoveTests(unittest.TestCase):
    def test_corners(self):
        cases = {
            "去屏幕右上角": "top_right",
            "右上角": "top_right",
            "你能不能去左下角待着": "bottom_left",
            "挪到右下": "bottom_right",
            "左上角待着": "top_left",
        }
        for text, anchor in cases.items():
            with self.subTest(text=text):
                cmd = parse_command(text)
                self.assertEqual(cmd["action"], "move")
                self.assertEqual(cmd["anchor"], anchor)

    def test_sides_and_center(self):
        cases = {
            "去上面": "top",
            "屏幕上边待着": "top",
            "到底下": "bottom",
            "左边": "left",
            "请去右边": "right",
            "中间": "center",
            "站到屏幕中央": "center",
        }
        for text, anchor in cases.items():
            with self.subTest(text=text):
                cmd = parse_command(text)
                self.assertEqual(cmd["action"], "move")
                self.assertEqual(cmd["anchor"], anchor)


class ParseRelativeTests(unittest.TestCase):
    def test_relative_steps(self):
        cases = {
            "往左一点": (-1, 0),
            "再往右挪挪": (1, 0),
            "往上一点": (0, -1),
            "往下挪一点": (0, 1),
        }
        for text, (dx, dy) in cases.items():
            with self.subTest(text=text):
                cmd = parse_command(text)
                self.assertEqual(cmd["action"], "move_rel")
                self.assertEqual((cmd["dx"], cmd["dy"]), (dx, dy))


class ParseComeStopTests(unittest.TestCase):
    def test_come(self):
        for text in ("过来", "回来吧", "到我这儿来", "回原位"):
            with self.subTest(text=text):
                self.assertEqual(parse_command(text)["action"], "come")

    def test_stop(self):
        for text in ("别动", "站住别动", "停下", "别乱跑", "老实待着"):
            with self.subTest(text=text):
                self.assertEqual(parse_command(text)["action"], "stop")


class ParseTalkFallbackTests(unittest.TestCase):
    def test_chat_sentences_stay_chat(self):
        for text in (
            "我今天好累", "你好呀", "为什么你在右边", "你在干什么",
            "我今天想去吃火锅", "陪我说说话", "", None,
        ):
            with self.subTest(text=text):
                cmd = parse_command(text)
                self.assertEqual(cmd["action"], "talk")

    def test_empty_text(self):
        self.assertEqual(parse_command("")["text"], "")


class ParseZoomTests(unittest.TestCase):
    def test_zoom_in_phrases(self):
        for text in (
            "放大一点", "变大一点", "再大一点吧", "你能变大一点吗",
            "把自己放大一点", "大一些", "放大试试", "再大点吧", "更大一点",
        ):
            with self.subTest(text=text):
                cmd = parse_command(text)
                self.assertEqual(cmd["action"], "zoom")
                self.assertEqual(cmd["direction"], "in")

    def test_zoom_out_phrases(self):
        for text in (
            "缩小一点", "变小一点", "再小一点吧", "你可以变小一点吗",
            "缩一点", "小一些", "缩小一点", "再小点吧", "更小一点",
        ):
            with self.subTest(text=text):
                cmd = parse_command(text)
                self.assertEqual(cmd["action"], "zoom")
                self.assertEqual(cmd["direction"], "out")

    def test_reset_max_and_min_phrases(self):
        cases = {
            "恢复大小": "reset", "恢复默认大小": "reset", "还原尺寸": "reset",
            "重置大小吧": "reset", "变回原来的大小": "reset",
            "放到最大": "max", "调到最大可以吗": "max", "最大号": "max",
            "缩到最小": "min", "调到最小": "min", "最小号": "min",
        }
        for text, direction in cases.items():
            with self.subTest(text=text):
                cmd = parse_command(text)
                self.assertEqual(cmd["action"], "zoom")
                self.assertEqual(cmd["direction"], direction)

    def test_questions_negations_and_similar_chat_stay_talk(self):
        for text in (
            "为什么不变大", "不要变大", "别缩小", "我不想变大",
            "声音大一点", "可以把音量放大一点吗", "我喜欢大一点的房子",
            "我的胆子大一点了", "大家都在笑", "我今天好累",
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_command(text)["action"], "talk")

    def test_zoom_target_profiles_and_clamps(self):
        from ui.voice_command import (
            ZOOM_DEFAULT, ZOOM_IN_FACTOR, ZOOM_MAX, ZOOM_MIN,
            ZOOM_OUT_FACTOR, zoom_target,
        )

        self.assertEqual((ZOOM_MIN, ZOOM_DEFAULT, ZOOM_MAX), (80, 200, 600))
        self.assertEqual(zoom_target(200, "in"), round(200 * ZOOM_IN_FACTOR))
        self.assertEqual(zoom_target(200, "out"), round(200 * ZOOM_OUT_FACTOR))
        self.assertEqual(zoom_target(250, "reset"), 200)
        self.assertEqual(zoom_target(200, "max"), 600)
        self.assertEqual(zoom_target(200, "min"), 80)
        self.assertEqual(zoom_target(600, "in"), 600)
        self.assertEqual(zoom_target(80, "out"), 80)
        self.assertEqual(zoom_target("bad", "in"), 200)

    def test_zoom_window_limits_match_pet_window(self):
        from ui import pet_window
        from ui.voice_command import ZOOM_DEFAULT, ZOOM_MAX, ZOOM_MIN

        self.assertEqual(ZOOM_MIN, pet_window.MIN_SIZE)
        self.assertEqual(ZOOM_MAX, pet_window.MAX_SIZE)
        self.assertEqual(ZOOM_DEFAULT, pet_window.PET_SIZE)


class ResolveAnchorTests(unittest.TestCase):
    SCREEN = (0, 0, 1920, 1040)
    WINDOW = (200, 270)

    def test_corners(self):
        self.assertEqual(resolve_anchor("top_left", self.SCREEN, self.WINDOW), (0, 0))
        self.assertEqual(resolve_anchor("top_right", self.SCREEN, self.WINDOW), (1720, 0))
        self.assertEqual(resolve_anchor("bottom_left", self.SCREEN, self.WINDOW), (0, 770))
        self.assertEqual(resolve_anchor("bottom_right", self.SCREEN, self.WINDOW), (1720, 770))

    def test_center_and_sides(self):
        self.assertEqual(resolve_anchor("center", self.SCREEN, self.WINDOW), (860, 385))
        self.assertEqual(resolve_anchor("top", self.SCREEN, self.WINDOW), (860, 0))

    def test_secondary_screen_offset(self):
        screen = (1920, 0, 1280, 1024)
        self.assertEqual(resolve_anchor("top_left", screen, self.WINDOW), (1920, 0))

    def test_invalid_input_returns_none(self):
        self.assertIsNone(resolve_anchor("nope", self.SCREEN, self.WINDOW))
        self.assertIsNone(resolve_anchor("top", None, self.WINDOW))
        self.assertIsNone(resolve_anchor("top", (0, 0, 0, 0), self.WINDOW))
        self.assertIsNone(resolve_anchor(None, self.SCREEN, self.WINDOW))


class ReplyTests(unittest.TestCase):
    def test_replies_are_short_and_present(self):
        self.assertIn("右上角", command_reply({"action": "move", "anchor": "top_right"}))
        self.assertIn("左", command_reply({"action": "move_rel", "dx": -1, "dy": 0}))
        self.assertEqual(command_reply({"action": "come"}), "来了。")
        self.assertTrue(command_reply({"action": "stop"}))
        self.assertEqual(command_reply({"action": "talk"}), "")
        self.assertEqual(command_reply(None), "")
        self.assertIn("大", command_reply({"action": "zoom", "direction": "in"}))
        self.assertIn("小", command_reply({"action": "zoom", "direction": "out"}))
        self.assertTrue(command_reply({"action": "zoom", "direction": "reset"}))
        self.assertEqual(command_reply({"action": "zoom", "direction": "bad"}), "")


if __name__ == "__main__":
    unittest.main()
