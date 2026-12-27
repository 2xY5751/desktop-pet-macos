# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""行为大脑测试：情境基调、双击、记忆防重复、主动行为阈值与深夜休息。"""
from __future__ import annotations

import random
import unittest

from ui.behavior import (
    PROACTIVE_CANDIDATES,
    REACTION_CANDIDATES,
    BehaviorBrain,
    is_night,
)
from ui.sprite_animator import FORM_CLIPS


class IsNightTests(unittest.TestCase):
    def test_night_hours(self):
        self.assertTrue(is_night(23))
        self.assertTrue(is_night(2))
        self.assertFalse(is_night(14))
        self.assertFalse(is_night("bad"))


class ReactionTests(unittest.TestCase):
    def test_all_candidates_are_real_clips(self):
        for category, forms in REACTION_CANDIDATES.items():
            for form, keys in forms.items():
                for key in keys:
                    self.assertIn(key, FORM_CLIPS[form], (category, form, key))
        for kind, forms in PROACTIVE_CANDIDATES.items():
            for form, keys in forms.items():
                for key in keys:
                    self.assertIn(key, FORM_CLIPS[form], (kind, form, key))

    def test_band_selects_reaction_tone(self):
        cases = [
            ("low", "cold"), ("mid", "cold"), ("medium", "warm"),
            ("high", "hot"), ("top", "hot"), ("max", "hot"),
        ]
        for band, category in cases:
            with self.subTest(band=band):
                brain = BehaviorBrain(random.Random(0))
                key = brain.decide_reaction("click_left", "human", band, 12)
                self.assertIn(key, REACTION_CANDIDATES[category]["human"])

    def test_double_click_always_hot(self):
        brain = BehaviorBrain(random.Random(0))
        key = brain.decide_reaction("double_click", "human", "low", 12)
        self.assertIn(key, REACTION_CANDIDATES["hot"]["human"])

    def test_night_can_pick_yawn(self):
        brain = BehaviorBrain(random.Random(3))
        seen = {
            brain.decide_reaction("click_left", "chibi", "low", 23)
            for _ in range(25)
        }
        self.assertIn("yawn", seen)

    def test_recent_memory_lowers_repeat_weight(self):
        brain = BehaviorBrain()
        brain.remember("sit")
        weights = brain._weights(["sit", "tiptoe"], 12)
        self.assertLess(weights[0], weights[1])

    def test_repeated_reactions_vary(self):
        brain = BehaviorBrain(random.Random(7))
        seen = {
            brain.decide_reaction("click_left", "chibi", "top", 12)
            for _ in range(30)
        }
        self.assertGreater(len(seen), 1)


class ProactiveTests(unittest.TestCase):
    def test_proactive_only_after_threshold(self):
        brain = BehaviorBrain(random.Random(0))
        brain.tick(10.0)
        self.assertIsNone(brain.maybe_proactive("chibi", "low", 12))
        brain.tick(40.0)  # 累计 50s > low 阈值 45s
        key = brain.maybe_proactive("chibi", "low", 12)
        pool = (PROACTIVE_CANDIDATES["play"]["chibi"]
                + PROACTIVE_CANDIDATES["seek"]["chibi"])
        self.assertIn(key, pool)
        self.assertEqual(brain.seconds_since_interaction, 0.0)

    def test_night_proactive_is_rest(self):
        brain = BehaviorBrain(random.Random(0))
        brain.tick(50.0)
        key = brain.maybe_proactive("human", "low", 23)
        self.assertIn(key, PROACTIVE_CANDIDATES["rest"]["human"])

    def test_note_interaction_resets_timer(self):
        brain = BehaviorBrain()
        brain.tick(30.0)
        brain.note_interaction()
        self.assertEqual(brain.seconds_since_interaction, 0.0)


if __name__ == "__main__":
    unittest.main()
