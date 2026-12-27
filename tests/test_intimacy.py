# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""亲密度系统：每条增长/下降规则、区间切换、计时、解锁与持久化。"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from tests._support import ROOT  # noqa: F401
from core.intimacy import (
    DAY_SECONDS,
    IntimacySystem,
    day_ordinal,
)
from core.rules import RuleBook
from core.storage import (
    default_pet_save,
    load_pet_save,
    save_pet_save,
)

BASE = int(datetime(2025, 1, 15, 12, 0, 0).timestamp())
DAY = DAY_SECONDS


def make_system(current=0.0, *, last_use=BASE, last_active=None, stats=None,
                max_ever=None, unlocked=None):
    save = default_pet_save()
    save["intimacy"] = {
        "current": float(current),
        "max_ever": float(current if max_ever is None else max_ever),
    }
    if stats:
        save["intimacy_stats"].update(stats)
    save["intimacy_stats"]["last_use_time"] = last_use
    if last_active is None:
        last_active = day_ordinal(last_use)
    save["intimacy_stats"]["last_active_day"] = last_active
    if unlocked:
        save["rules"]["unlocked"] = list(unlocked)
    book = RuleBook(save)
    system = IntimacySystem(save, book)
    system.normalize()
    return save, system, book


class GrowthRuleTests(unittest.TestCase):
    def test_rule1_dialogue_100_below_50_and_reset(self):
        save, system, book = make_system(
            20.0, stats={"dialogue_count_lt50": 99}
        )
        triggered = system.record_dialogue(BASE, "今天天气不错")
        self.assertEqual(system.current, 21.0)
        self.assertEqual(save["intimacy_stats"]["dialogue_count_lt50"], 0)
        self.assertIn("growth_dialogue_100", book.unlocked_ids())
        self.assertIn("growth_dialogue_100", triggered)

    def test_rule1_100_dialogues_only_once_then_reaccumulates(self):
        save, system, _book = make_system(20.0)
        for _ in range(100):
            system.record_dialogue(BASE, "你好")
        self.assertEqual(system.current, 21.0)
        self.assertEqual(save["intimacy_stats"]["dialogue_count_lt50"], 0)
        system.record_dialogue(BASE, "再来")
        self.assertEqual(save["intimacy_stats"]["dialogue_count_lt50"], 1)
        self.assertEqual(system.current, 21.0)

    def test_rule1_stops_at_50(self):
        save, system, _book = make_system(
            49.5, stats={"dialogue_count_lt50": 99}
        )
        system.record_dialogue(BASE, "你好")
        self.assertEqual(system.current, 50.5)
        self.assertEqual(save["intimacy_stats"]["dialogue_count_lt50"], 0)
        before = system.current
        system.record_dialogue(BASE, "再说一句")
        self.assertEqual(system.current, before)
        self.assertEqual(save["intimacy_stats"]["dialogue_count_lt50"], 0)

    def test_rule2_interaction_100_below_60_and_daily_cap(self):
        save, system, book = make_system(
            55.0, stats={"interaction_count_lt60": 99}
        )
        system.record_interaction(BASE)
        self.assertEqual(system.current, 56.0)
        self.assertEqual(save["intimacy_stats"]["interaction_count_lt60"], 0)
        self.assertIn("growth_interaction_100", book.unlocked_ids())

        # 同一天再累计 100 次：计数会涨，但不再加亲密度（每日上限）
        system.record_interaction(BASE)
        for _ in range(99):
            system.record_interaction(BASE)
        self.assertEqual(save["intimacy_stats"]["interaction_count_lt60"], 100)
        self.assertEqual(system.current, 56.0)

        # 次日第一下就兑现（继续使用累积计数）
        system.record_interaction(BASE + DAY)
        self.assertEqual(system.current, 57.0)

    def test_rule2_59_5_to_60_5_band_switch(self):
        save, system, _book = make_system(
            59.5, stats={"interaction_count_lt60": 99}
        )
        system.record_interaction(BASE)
        self.assertEqual(system.current, 60.5)
        before = system.current
        for _ in range(100):
            system.record_interaction(BASE)
        self.assertEqual(system.current, before)
        self.assertEqual(save["intimacy_stats"]["interaction_count_lt60"], 0)

    def test_rule3_active_10_days_and_reset(self):
        save, system, book = make_system(65.0, last_active=0)
        for index in range(10):
            system.record_interaction(BASE + index * DAY)
        self.assertEqual(system.current, 66.0)
        self.assertEqual(save["intimacy_stats"]["active_streak_days"], 10)
        self.assertIn("growth_active_10", book.unlocked_ids())
        # 断签：跳过一天后，连续活跃与周期进度清零重计
        system.record_interaction(BASE + 11 * DAY)
        self.assertEqual(save["intimacy_stats"]["active_streak_days"], 1)
        self.assertEqual(system.current, 66.0)

    def test_rule3_every_10_days(self):
        save, system, _book = make_system(70.0, last_active=0)
        for index in range(20):
            system.record_interaction(BASE + index * DAY)
        self.assertEqual(system.current, 72.0)

    def test_rule4_10000_interactions_between_80_and_90(self):
        save, system, book = make_system(
            85.0, stats={"high_interaction_count": 9999}
        )
        system.record_interaction(BASE)
        self.assertEqual(system.current, 86.0)
        self.assertEqual(save["intimacy_stats"]["high_interaction_count"], 0)
        self.assertIn("growth_interaction_10000", book.unlocked_ids())

    def test_rule4_resets_high_counter_on_band_exit(self):
        save, system, _book = make_system(
            89.5, stats={"high_interaction_count": 9999}
        )
        system.record_interaction(BASE)
        self.assertEqual(system.current, 90.5)
        self.assertEqual(save["intimacy_stats"]["high_interaction_count"], 0)

    def test_rule5_30_consecutive_active_days(self):
        save, system, book = make_system(95.0, last_active=0)
        for index in range(30):
            system.record_interaction(BASE + index * DAY)
        self.assertEqual(system.current, 96.0)
        self.assertIn("growth_active_30", book.unlocked_ids())
        self.assertEqual(save["intimacy_stats"]["high_cycle_days"], 0)

    def test_rule5_profanity_resets_cycle(self):
        save, system, _book = make_system(
            95.0,
            last_active=day_ordinal(BASE) - 1,
            stats={"high_cycle_days": 5},
        )
        system.record_dialogue(BASE, "滚开")
        self.assertEqual(system.current, 94.5)
        self.assertEqual(save["intimacy_stats"]["high_cycle_days"], 0)

    def test_rule5_profanity_on_day_30_blocks_grant(self):
        save, system, book = make_system(
            95.0,
            last_active=day_ordinal(BASE) - 1,
            stats={"high_cycle_days": 29},
        )
        system.record_dialogue(BASE, "滚开")
        self.assertEqual(system.current, 94.5)
        self.assertEqual(save["intimacy_stats"]["high_cycle_days"], 0)
        self.assertNotIn("growth_active_30", book.unlocked_ids())

    def test_rule5_7_day_inactivity_resets_cycle(self):
        save, system, _book = make_system(
            95.0,
            last_active=day_ordinal(BASE),
            stats={"high_cycle_days": 10},
        )
        system.settle(BASE + 7 * DAY)
        self.assertEqual(save["intimacy_stats"]["high_cycle_days"], 0)
        self.assertEqual(system.current, 94.0)

    def test_cap_at_100(self):
        save, system, _book = make_system(
            99.5,
            last_active=day_ordinal(BASE) - 1,
            stats={"high_cycle_days": 29},
        )
        system.record_interaction(BASE)
        self.assertEqual(system.current, 100.0)

    def test_profanity_counts_as_dialogue_and_deducts_half(self):
        save, system, book = make_system(
            20.0, stats={"dialogue_count_lt50": 99}
        )
        system.record_dialogue(BASE, "滚开")
        # 第 100 句仍计入并 +1，然后脏话 -0.5
        self.assertEqual(system.current, 20.5)
        self.assertEqual(save["intimacy_stats"]["dialogue_count_lt50"], 0)
        self.assertIn("growth_dialogue_100", book.unlocked_ids())
        self.assertIn("decline_profanity", book.unlocked_ids())

    def test_half_point_from_zero_clamps(self):
        save, system, book = make_system(0.5)
        system.record_dialogue(BASE, "笨蛋")
        self.assertEqual(system.current, 0.0)
        self.assertIn("decline_profanity", book.unlocked_ids())


class DeclineRuleTests(unittest.TestCase):
    def test_weekly_decay_by_complete_weeks(self):
        save, system, book = make_system(50.0)
        system.settle(BASE + 6 * DAY)
        self.assertEqual(system.current, 50.0)
        system.settle(BASE + 7 * DAY)
        self.assertEqual(system.current, 49.0)
        system.settle(BASE + 14 * DAY)
        self.assertEqual(system.current, 48.0)
        self.assertIn("decline_unused_7", book.unlocked_ids())
        self.assertEqual(save["intimacy_stats"]["inactive_weeks_applied"], 2)

    def test_30_day_extra_once_per_inactive_period(self):
        save, system, book = make_system(50.0)
        system.settle(BASE + 30 * DAY)
        # 4 个完整周 -4，再额外 -10
        self.assertEqual(system.current, 36.0)
        self.assertIn("decline_unused_30", book.unlocked_ids())
        system.settle(BASE + 60 * DAY)
        # 再过 4 个完整周 -4，30 天额外 -10 不再重复
        self.assertEqual(system.current, 32.0)
        # 重新活跃后，下一次连续 30 天会重新触发
        system.record_interaction(BASE + 60 * DAY)
        system.settle(BASE + 90 * DAY)
        # 4 周 -4，再额外 -10
        self.assertEqual(system.current, 18.0)
        self.assertEqual(save["intimacy_stats"]["inactive_weeks_applied"], 4)

    def test_zero_crossing_time_is_event_time(self):
        save, system, _book = make_system(10.0)
        system.settle(BASE + 30 * DAY)
        self.assertEqual(system.current, 0.0)
        self.assertEqual(system.last_zero_time, BASE + 30 * DAY)

    def test_zero_crossing_time_at_first_week(self):
        save, system, _book = make_system(1.0)
        system.settle(BASE + 30 * DAY)
        self.assertEqual(system.current, 0.0)
        self.assertEqual(system.last_zero_time, BASE + 7 * DAY)

    def test_clamp_at_zero(self):
        save, system, _book = make_system(3.0)
        system.settle(BASE + 30 * DAY)
        self.assertEqual(system.current, 0.0)


class PersistenceTests(unittest.TestCase):
    def test_unlock_list_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pet_save.json"
            save, system, book = make_system(
                20.0, stats={"dialogue_count_lt50": 99}
            )
            system.record_dialogue(BASE, "你好")
            self.assertTrue(book.is_unlocked("growth_dialogue_100"))
            self.assertTrue(save_pet_save(path, save))
            loaded = load_pet_save(path)
            self.assertIn("growth_dialogue_100", loaded["rules"]["unlocked"])
            self.assertEqual(loaded["save_version"], 3)
            self.assertEqual(loaded["intimacy"]["current"], 21.0)

    def test_old_save_over_100_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pet_save.json"
            text = (
                '{"save_version": 1, "intimacy": {"current": 208, "max_ever": 208},'
                ' "life": {"last_check_time": %d}}' % BASE
            )
            path.write_text(text, encoding="utf-8")
            loaded = load_pet_save(path)
            self.assertEqual(loaded["save_version"], 3)
            self.assertEqual(loaded["intimacy"], {"current": 100.0, "max_ever": 100.0})
            self.assertEqual(loaded["intimacy_stats"]["last_use_time"], BASE)


if __name__ == "__main__":
    unittest.main()
