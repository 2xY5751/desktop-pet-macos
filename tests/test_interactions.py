# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""事件驱动微互动、强度三档与安全基地。"""
from __future__ import annotations

import unittest
import time

from tests._support import isolated_pet_data
from core import pet_interface
from core.intimacy import day_ordinal
from core.interactions import (
    INTENSITY_HIGH,
    INTENSITY_MEDIUM,
    INTENSITY_QUIET,
    INTENSITY_PROFILES,
    MODE_APPROACH,
    MODE_COMPANY,
    MODE_IDLE,
    MODE_LOOK,
    MODE_QUIET,
    MicroInteractionController,
)
from core.storage import default_pet_save, save_pet_save


class ControllerTests(unittest.TestCase):
    def test_intensity_controls_animation_and_sensitivity(self):
        quiet = INTENSITY_PROFILES[INTENSITY_QUIET]
        high = INTENSITY_PROFILES[INTENSITY_HIGH]
        self.assertGreater(quiet["hover_dwell"], high["hover_dwell"])
        self.assertGreater(quiet["typing_rate"], high["typing_rate"])
        self.assertGreater(quiet["night_idle_seconds"], high["night_idle_seconds"])
        self.assertGreater(quiet["animation_interval"], high["animation_interval"])
        self.assertGreater(quiet["blink_period"], high["blink_period"])
        self.assertGreater(quiet["cooldown_scale"], high["cooldown_scale"])

    def test_hover_dwell_depends_on_intensity(self):
        high = MicroInteractionController(INTENSITY_HIGH)
        high.set_hover_face(True)
        triggered = [high.tick(0.05) for _ in range(10)]
        self.assertIn("look", triggered)
        self.assertEqual(high.mode, MODE_LOOK)

        quiet = MicroInteractionController(INTENSITY_QUIET)
        quiet.set_hover_face(True)
        for _ in range(10):  # 0.5s < 1.2s
            self.assertIsNone(quiet.tick(0.05))
        self.assertEqual(quiet.mode, MODE_IDLE)
        for _ in range(20):
            quiet.tick(0.05)
        self.assertEqual(quiet.mode, MODE_LOOK)

    def test_hover_look_only_once_per_hover(self):
        controller = MicroInteractionController(INTENSITY_HIGH)
        controller.set_hover_face(True)
        triggers = []
        for _ in range(200):
            result = controller.tick(0.05)
            if result:
                triggers.append(result)
        self.assertEqual(triggers, ["look"])
        self.assertEqual(controller.mode, MODE_IDLE)

    def test_typing_threshold_and_cooldown(self):
        controller = MicroInteractionController(INTENSITY_QUIET)
        self.assertFalse(controller.on_typing(1.0))
        self.assertTrue(controller.on_typing(2.5))
        self.assertEqual(controller.mode, MODE_QUIET)
        self.assertFalse(controller.on_typing(9.0))  # 冷却中
        controller = MicroInteractionController(INTENSITY_HIGH)
        self.assertTrue(controller.on_typing(1.0))

    def test_night_idle_threshold_and_hour(self):
        controller = MicroInteractionController(INTENSITY_MEDIUM)
        self.assertFalse(controller.on_night_idle(599, 23))
        self.assertTrue(controller.on_night_idle(600, 23))
        self.assertEqual(controller.mode, MODE_COMPANY)
        controller = MicroInteractionController(INTENSITY_MEDIUM)
        self.assertFalse(controller.on_night_idle(1000, 14))
        self.assertFalse(controller.on_night_idle(300, 2))

    def test_snapshot_has_animation_fields(self):
        controller = MicroInteractionController(INTENSITY_MEDIUM)
        controller.tick(0.5)
        snapshot = controller.snapshot()
        self.assertEqual(snapshot["intensity"], INTENSITY_MEDIUM)
        self.assertEqual(snapshot["mode"], MODE_IDLE)
        self.assertIn("blink", snapshot)
        self.assertIn("breath_phase", snapshot)
        self.assertIn("animation_tick", snapshot)
        self.assertIn("mode_progress", snapshot)


class EngineInteractionTests(unittest.TestCase):
    def test_click_triggers_approach_and_intimacy(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("click_left", {"x": 100, "y": 116})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["interaction_mode"], MODE_APPROACH)
            # 新版：有效互动计入区间计数，不再每次点击直接 +1。
            self.assertEqual(state["intimacy"], {"current": 30.0, "max_ever": 30.0})
            self.assertEqual(state["intimacy_stats"]["interaction_total"], 1)
            self.assertEqual(state["intimacy_stats"]["interaction_count_lt60"], 1)
            self.assertEqual(state["emotion"], "happy")
            frame = pet_interface.pet_update(0.01)
            self.assertTrue(frame["show_bubble"])
            self.assertTrue(frame["bubble_text"])

    def test_hover_face_triggers_look(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_set_intensity", {"level": INTENSITY_HIGH})
            pet_interface.pet_input("hover_enter", {"x": 100, "y": 116})
            for _ in range(10):
                pet_interface.pet_update(0.05)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["interaction_mode"], MODE_LOOK)
            self.assertEqual(state["emotion"], "shy")

    def test_hover_outside_face_does_not_trigger(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_set_intensity", {"level": INTENSITY_HIGH})
            pet_interface.pet_input("hover_enter", {"x": 5, "y": 5})
            for _ in range(50):
                pet_interface.pet_update(0.05)
            self.assertEqual(pet_interface.pet_get_view_state()["interaction_mode"], MODE_IDLE)

    def test_typing_fast_triggers_quiet(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_set_intensity", {"level": INTENSITY_HIGH})
            pet_interface.pet_input("typing_fast", {"rate": 2.0})
            self.assertEqual(pet_interface.pet_get_view_state()["interaction_mode"], MODE_QUIET)

    def test_typing_below_quiet_threshold_ignored(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_set_intensity", {"level": INTENSITY_QUIET})
            pet_interface.pet_input("typing_fast", {"rate": 1.0})
            self.assertEqual(pet_interface.pet_get_view_state()["interaction_mode"], MODE_IDLE)

    def test_night_idle_triggers_company(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_set_intensity", {"level": INTENSITY_HIGH})
            pet_interface.pet_input("night_idle", {"idle_seconds": 400, "hour": 23})
            self.assertEqual(pet_interface.pet_get_view_state()["interaction_mode"], MODE_COMPANY)
            frame = pet_interface.pet_update(0.01)
            self.assertIn("陪", frame["bubble_text"])

    def test_window_return_is_calm_and_has_no_penalty(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            before = pet_interface.pet_get_view_state()
            pet_interface.pet_input("window_return", {})
            after = pet_interface.pet_get_view_state()
            self.assertEqual(before["intimacy"], after["intimacy"])
            for key in ("health", "health_max", "revive_coins", "revive_count", "status"):
                self.assertEqual(before["life"][key], after["life"][key], key)
            self.assertEqual(after["emotion"], "normal")
            frame = pet_interface.pet_update(0.01)
            self.assertTrue(frame["show_bubble"])
            self.assertIn("回来", frame["bubble_text"])
            self.assertNotIn("病", frame["bubble_text"])
            self.assertNotIn("责备", frame["bubble_text"])

    def test_negative_talk_to_zero_then_positive_restores(self):
        now = int(time.time())
        with isolated_pet_data() as data:
            save = default_pet_save()
            save["life"]["last_check_time"] = now
            save["intimacy"] = {"current": 0.5, "max_ever": 0.5}
            save["intimacy_stats"].update({
                "last_use_time": now,
                "last_active_day": day_ordinal(now),
                "interaction_count_lt60": 99,
            })
            save_pet_save(data / "pet_save.json", save)
            pet_interface.pet_init(800, 600)
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"]["current"], 0.5)
            self.assertEqual(state["life"]["status"], "healthy")

            pet_interface.pet_input("panel_talk", {"text": "滚开"})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"]["current"], 0.0)
            self.assertEqual(state["intimacy"]["max_ever"], 0.5)
            self.assertEqual(state["life"]["status"], "dying")

            # 第 100 次有效互动让亲密度回到 1.0，立即停止掉血
            pet_interface.pet_input("click_left", {"x": 100, "y": 116})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"]["current"], 1.0)
            self.assertEqual(state["life"]["status"], "healthy")

    def test_negative_talk_on_never_attached_pet_does_not_enter_dying(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            pet_interface.pet_input("panel_talk", {"text": "滚开"})
            state = pet_interface.pet_get_view_state()
            self.assertEqual(state["intimacy"], {"current": 29.5, "max_ever": 30.0})
            self.assertEqual(state["life"]["status"], "healthy")

    def test_large_frame_delta_does_not_accumulate_inactivity(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            before = pet_interface.pet_get_view_state()
            for _ in range(100):
                pet_interface.pet_update(100000.0)
            after = pet_interface.pet_get_view_state()
            self.assertEqual(before["intimacy"], after["intimacy"])
            for key in ("health", "health_max", "revive_coins", "revive_count", "status"):
                self.assertEqual(before["life"][key], after["life"][key], key)
            self.assertEqual(after["life"]["status"], "healthy")

    def test_runtime_intensity_switch(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            self.assertEqual(pet_interface.pet_get_view_state()["intensity"], INTENSITY_MEDIUM)
            pet_interface.pet_input("panel_set_intensity", {"level": INTENSITY_HIGH})
            self.assertEqual(pet_interface.pet_get_view_state()["intensity"], INTENSITY_HIGH)
            pet_interface.pet_input("panel_set_intensity", {"level": "bad"})
            self.assertEqual(pet_interface.pet_get_view_state()["intensity"], INTENSITY_HIGH)


if __name__ == "__main__":
    unittest.main()
