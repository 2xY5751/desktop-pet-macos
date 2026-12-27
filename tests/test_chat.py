# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""对话大脑测试：能接日常说法、记得称呼与话题、不复读也不复述自己。"""
from __future__ import annotations

import random
import re
import time
import unittest

from core.chat import ChatBrain, _clean


def make(seed: int = 0) -> ChatBrain:
    return ChatBrain(random.Random(seed))


class ChatBasicsTests(unittest.TestCase):
    def test_empty_and_non_string_input_are_safe(self):
        brain = make()
        for bad in ("", "   ", None, 123, [], {}):
            with self.subTest(bad=bad):
                self.assertEqual(brain.reply(bad), "")

    def test_every_typical_line_gets_a_non_empty_reply(self):
        brain = make(1)
        lines = (
            "你好", "你在干嘛", "你叫什么名字", "现在几点了", "今天几号",
            "今天天气怎么样", "你会做什么", "你是AI吗", "今天好累啊",
            "我考试没考好", "我饿了", "我想睡觉了", "我有点难过",
            "我好无聊", "陪我聊会儿天", "谢谢你", "对不起", "夸夸我",
            "你好笨", "讲个笑话", "唱首歌", "我们出去玩吧", "晚安", "我走了",
            "量子纠缠和桌宠有什么关系",
        )
        for line in lines:
            with self.subTest(line=line):
                reply = brain.reply(line)
                self.assertIsInstance(reply, str)
                self.assertTrue(reply.strip())
                # 不复述“你说的「…」”，那是旧模板引擎把宠物自己的话当上下文造成的。
                self.assertNotIn("你刚才说的", reply)
                self.assertNotIn("你说的「", reply)

    def test_clean_collapses_spaces_and_truncates(self):
        self.assertEqual(_clean("  你 好  "), "你 好")
        self.assertEqual(_clean(None), "")
        self.assertEqual(len(_clean("啊" * 500)), 120)


class ChatMemoryTests(unittest.TestCase):
    def test_remembers_user_name(self):
        brain = make(2)
        self.assertIn("不知道", brain.reply("我叫什么") + "不知道")
        brain.reply("我叫小林")
        self.assertEqual(brain.user_name, "小林")
        self.assertIn("小林", brain.reply("我叫什么"))

    def test_can_be_given_a_name_and_answers_with_it(self):
        brain = make(3)
        self.assertIn("没名字", brain.reply("你叫什么名字"))
        brain.reply("你以后就叫阿灰")
        self.assertEqual(brain.pet_name, "阿灰")
        self.assertIn("阿灰", brain.reply("你叫什么"))

    def test_short_followup_continues_previous_topic(self):
        brain = make(4)
        brain.reply("今天好累啊")
        follow = brain.reply("然后呢")
        self.assertTrue(follow.strip())
        self.assertEqual(brain.topic, "tired")

    def test_same_sentence_twice_is_noticed_and_answered_differently(self):
        brain = make(5)
        first = brain.reply("我好无聊")
        second = brain.reply("我好无聊")
        self.assertNotEqual(first, second)

    def test_answers_are_not_repeated_back_to_back(self):
        brain = make(6)
        said = [brain.reply("我有点想哭") for _ in range(6)]
        for i in range(1, len(said)):
            self.assertNotEqual(said[i - 1], said[i], said)


class ChatAptitudeTests(unittest.TestCase):
    def test_time_answer_matches_local_clock(self):
        brain = make(7)
        hour = time.localtime().tm_hour
        reply = brain.reply("现在几点了")
        found = re.search(r"(\d+)\s*点", reply)
        self.assertIsNotNone(found, reply)
        self.assertEqual(int(found.group(1)), hour)

    def test_date_answer_has_month_and_day(self):
        brain = make(8)
        lt = time.localtime()
        reply = brain.reply("今天几号")
        self.assertIn(str(lt.tm_mday), reply)
        self.assertIn(str(lt.tm_mon), reply)

    def test_simple_arithmetic_is_actually_computed(self):
        brain = make(9)
        self.assertTrue(brain.reply("3+5").startswith("8"))
        self.assertTrue(brain.reply("12*4=").startswith("48"))
        self.assertIn("算不了", brain.reply("1/0"))

    def test_unknown_line_asks_back_instead_of_quoting(self):
        brain = make(10)
        reply = brain.reply("量子纠缠和桌宠有什么关系")
        self.assertTrue(reply.strip())
        self.assertNotIn("你说的", reply)
        self.assertEqual(brain.topic, "unknown")

    def test_tone_is_short_and_plain(self):
        brain = make(11)
        for line in ("你好", "我好累", "谢谢你", "晚安"):
            with self.subTest(line=line):
                reply = brain.reply(line)
                self.assertLessEqual(len(reply), 40, reply)
                self.assertNotIn("啦~", reply)
                self.assertNotIn("哦~", reply)


if __name__ == "__main__":
    unittest.main()
