# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""生命/死亡/假死/复活/真实时间结算规则。"""
from __future__ import annotations

import time
import unittest
from datetime import datetime

from tests._support import isolated_pet_data
from core import pet_interface
from core.life import (
    DECAY_PERIOD_SECONDS,
    RECOVER_PERIOD_SECONDS,
    STATUS_DYING,
    STATUS_FAKEDEAD,
    STATUS_GRAVE,
    STATUS_HEALTHY,
    LifeSystem,
)
from core.storage import default_pet_save, save_pet_save

NOW = 1_700_000_000
DAY = DECAY_PERIOD_SECONDS
HOUR = RECOVER_PERIOD_SECONDS


def dying_save(health=100, days_ago=0, current=0, max_ever=10):
    save = default_pet_save()
    save["intimacy"] = {"current": current, "max_ever": max_ever}
    save["life"].update({
        "health": health,
        "health_max": 100,
        "status": STATUS_DYING,
        "last_check_time": NOW - days_ago * DAY,
    })
    return save


class LifeRuleTests(unittest.TestCase):
    def test_initial_values(self):
        save = default_pet_save()
        save["life"]["last_check_time"] = NOW
        life = LifeSystem(save)
        life.normalize(NOW)
        life.settle(NOW)
        self.assertEqual((life.health(), life.health_max()), (100, 100))
        self.assertEqual(life.revive_coins(), 5)
        self.assertEqual(life.revive_count(), 0)
        self.assertEqual(life.status(), STATUS_HEALTHY)

    def test_new_pet_with_zero_intimacy_does_not_decay(self):
        save = default_pet_save()
        save["life"]["last_check_time"] = NOW - 100 * DAY
        life = LifeSystem(save)
        life.normalize(NOW)
        life.settle(NOW)
        self.assertEqual(life.status(), STATUS_HEALTHY)
        self.assertEqual(life.health(), 100)

    def test_negative_talk_on_never_attached_pet_stays_healthy(self):
        save = default_pet_save()
        save["life"]["last_check_time"] = NOW
        life = LifeSystem(save)
        save["intimacy"]["current"] = 0
        save["intimacy"]["max_ever"] = 0
        life.after_intimacy_change(NOW)
        self.assertEqual(life.status(), STATUS_HEALTHY)
        life.settle(NOW + 100 * DAY)
        self.assertEqual(life.status(), STATUS_HEALTHY)
        self.assertEqual(life.health(), 100)

    def test_zero_intimacy_decays_one_per_day(self):
        save = dying_save(health=100, days_ago=3)
        life = LifeSystem(save)
        life.settle(NOW)
        self.assertEqual(life.health(), 97)
        self.assertEqual(life.status(), STATUS_DYING)

    def test_health_stops_at_one_and_fakedead(self):
        save = dying_save(health=3, days_ago=5)
        life = LifeSystem(save)
        life.settle(NOW)
        self.assertEqual(life.health(), 1)
        self.assertEqual(life.status(), STATUS_FAKEDEAD)
        life.settle(NOW + 100 * DAY)
        self.assertEqual(life.health(), 1)
        self.assertEqual(life.status(), STATUS_FAKEDEAD)

    def test_partial_day_is_preserved(self):
        save = dying_save(health=10, days_ago=0)
        save["life"]["last_check_time"] = NOW
        life = LifeSystem(save)
        life.settle(NOW + int(1.5 * DAY))
        self.assertEqual(life.health(), 9)
        self.assertEqual(save["life"]["last_check_time"], NOW + DAY)
        life.settle(NOW + 2 * DAY)
        self.assertEqual(life.health(), 8)

    def test_positive_intimacy_stops_decay_immediately(self):
        save = dying_save(health=50, days_ago=5)
        save["intimacy"]["current"] = 1
        save["life"]["status"] = STATUS_HEALTHY
        save["life"]["last_check_time"] = NOW
        life = LifeSystem(save)
        life.settle(NOW)
        self.assertEqual(life.health(), 50)
        self.assertEqual(life.status(), STATUS_HEALTHY)
        # 即使后来亲密度归零，也只在归零后按天结算
        save["intimacy"]["current"] = 0
        life.after_intimacy_change(NOW)
        self.assertEqual(life.status(), STATUS_DYING)
        life.settle(NOW + 10 * DAY)
        self.assertEqual(life.health(), 40)

    def test_intimacy_restored_stops_decay(self):
        save = dying_save(health=50, days_ago=5)
        life = LifeSystem(save)
        life.settle(NOW)  # 45
        self.assertEqual(life.health(), 45)
        save["intimacy"]["current"] = 1
        life.after_intimacy_change(NOW)
        self.assertEqual(life.status(), STATUS_HEALTHY)
        # 健康没满就按小时恢复：30 天足够回到上限
        life.settle(NOW + 30 * DAY)
        self.assertEqual(life.health(), 100)

    def test_revive_numbers_and_recovery(self):
        save = default_pet_save()
        save["intimacy"] = {"current": 0, "max_ever": 20}
        save["life"].update({
            "health": 1, "health_max": 100, "status": STATUS_FAKEDEAD,
            "last_check_time": NOW, "revive_coins": 3,
        })
        life = LifeSystem(save)
        self.assertTrue(life.revive(NOW))
        self.assertEqual(life.health_max(), 80)
        self.assertEqual(life.health(), 40)
        self.assertEqual(save["intimacy"]["current"], 20)
        self.assertEqual(life.revive_coins(), 2)
        self.assertEqual(life.revive_count(), 1)
        self.assertEqual(life.status(), STATUS_HEALTHY)
        life.settle(NOW + 10 * HOUR)
        self.assertEqual(life.health(), 50)
        life.settle(NOW + 100 * HOUR)
        self.assertEqual(life.health(), 80)

    def test_partial_hour_is_preserved(self):
        save = default_pet_save()
        save["intimacy"] = {"current": 5, "max_ever": 5}
        save["life"].update({
            "health": 40, "health_max": 80, "revive_coins": 1,
            "revive_count": 1, "status": STATUS_HEALTHY, "last_check_time": NOW,
        })
        life = LifeSystem(save)
        life.settle(NOW + int(1.5 * HOUR))
        self.assertEqual(life.health(), 41)
        self.assertEqual(save["life"]["last_check_time"], NOW + HOUR)
        life.settle(NOW + 2 * HOUR)
        self.assertEqual(life.health(), 42)

    def test_five_revives_sequence_to_grave(self):
        save = default_pet_save()
        save["intimacy"] = {"current": 10, "max_ever": 10}
        life = LifeSystem(save)
        for index, expected_max in enumerate((80, 60, 40, 20, 0)):
            save["life"].update({
                "health": 1, "health_max": 100 if index == 0 else save["life"]["health_max"],
                "status": STATUS_FAKEDEAD, "revive_coins": 1,
            })
            self.assertTrue(life.revive(NOW + index))
            self.assertEqual(life.health_max(), expected_max)
            if expected_max:
                self.assertEqual(life.health(), expected_max // 2)
                self.assertEqual(life.status(), STATUS_HEALTHY)
            else:
                self.assertEqual(life.health(), 0)
                self.assertEqual(life.status(), STATUS_GRAVE)
        self.assertEqual(life.revive_count(), 5)
        self.assertFalse(life.revive(NOW + 10))

    def test_revive_requires_coin_and_fakedead(self):
        save = default_pet_save()
        save["life"].update({"health": 1, "status": STATUS_FAKEDEAD, "revive_coins": 0})
        life = LifeSystem(save)
        self.assertFalse(life.revive(NOW))
        save["life"]["revive_coins"] = 1
        save["life"]["status"] = STATUS_HEALTHY
        self.assertFalse(life.revive(NOW))

    def test_add_coins_is_explicit_hook(self):
        save = default_pet_save()
        life = LifeSystem(save)
        self.assertEqual(life.add_revive_coins(2), 7)
        # 负数被忽略：不会削减已经持有的复活币
        self.assertEqual(life.add_revive_coins(-9), 7)


class LateNightTests(unittest.TestCase):
    """熬夜规则：0:00~5:59 仍在活动，当天健康 -1，最低 20。"""

    @staticmethod
    def _at_hour(hour: int) -> int:
        moment = datetime(2026, 12, 26, hour, 30, 0)
        return int(moment.timestamp())

    def test_late_night_costs_one_health_per_day(self):
        save = default_pet_save()
        save["intimacy"] = {"current": 50, "max_ever": 50}
        start = self._at_hour(2)
        save["life"]["last_check_time"] = start
        life = LifeSystem(save)
        life.settle(start)
        self.assertEqual(life.health(), 99)
        day_mark = save["life"]["last_late_night_day"]
        self.assertGreater(day_mark, 0)
        # 同一天再结算不重复扣（一小时后按小时恢复回上限）
        life.settle(start + HOUR)
        self.assertEqual(life.health(), 100)
        self.assertEqual(save["life"]["last_late_night_day"], day_mark)
        # 第二天凌晨满血再扣一次
        life.settle(start + DAY)
        self.assertEqual(life.health(), 99)
        self.assertGreater(save["life"]["last_late_night_day"], day_mark)

    def test_daytime_is_free(self):
        save = default_pet_save()
        save["intimacy"] = {"current": 50, "max_ever": 50}
        start = self._at_hour(15)
        save["life"]["last_check_time"] = start
        life = LifeSystem(save)
        life.settle(start)
        self.assertEqual(life.health(), 100)

    def test_late_night_never_below_floor(self):
        save = default_pet_save()
        save["intimacy"] = {"current": 50, "max_ever": 50}
        start = self._at_hour(1)
        save["life"].update({"health": 20, "last_check_time": start})
        life = LifeSystem(save)
        life.settle(start)
        self.assertEqual(life.health(), 20)

    def test_dying_pet_is_not_double_penalized(self):
        save = dying_save(health=50, days_ago=0)
        save["life"]["last_check_time"] = self._at_hour(3)
        night = self._at_hour(3)
        life = LifeSystem(save)
        save["life"]["last_check_time"] = night
        life.settle(night)
        # dying 只按天掉 1，不叠加熬夜扣血
        self.assertEqual(life.health(), 50)
        self.assertEqual(save["life"].get("last_late_night_day", 0), 0)


class LifePersistenceTests(unittest.TestCase):
    def test_offline_decay_on_open(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["intimacy"] = {"current": 0, "max_ever": 5}
            save["life"].update({
                "health": 100, "health_max": 100, "status": STATUS_DYING,
                "last_check_time": now - 3 * DAY,
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["life"]["health"], 97)
            self.assertEqual(state["life"]["status"], STATUS_DYING)

    def test_offline_recovery_on_open(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["intimacy"] = {"current": 5, "max_ever": 5}
            save["life"].update({
                "health": 40, "health_max": 80, "revive_coins": 2,
                "revive_count": 1, "status": STATUS_HEALTHY,
                "last_check_time": now - 10 * HOUR,
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["life"]["health"], 50)
            self.assertEqual(state["life"]["status"], STATUS_HEALTHY)

    def test_offline_fakedead_does_not_worsen(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["intimacy"] = {"current": 0, "max_ever": 5}
            save["life"].update({
                "health": 1, "health_max": 100, "status": STATUS_FAKEDEAD,
                "last_check_time": now - 999 * DAY,
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["life"]["health"], 1)
            self.assertEqual(state["life"]["status"], STATUS_FAKEDEAD)

    def test_new_pet_healthy_at_zero_intimacy(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"], {"current": 30.0, "max_ever": 30.0})
            self.assertEqual(state["life"]["status"], STATUS_HEALTHY)
            self.assertEqual(state["life"]["health"], 100)


if __name__ == "__main__":
    unittest.main()
