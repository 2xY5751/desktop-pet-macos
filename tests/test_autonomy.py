# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""自主行为状态机测试：七状态、时长、权重/记忆、御剑飞行边界/悬浮、坠落、type 裁剪、打断。"""
from __future__ import annotations

import math
import random
import unittest

from tests._support import ROOT  # noqa: F401
from ui import autonomy as A
from ui.autonomy import Autonomy, AutonomyOutput


def make(seed=1, hour=12):
    a = Autonomy(rng=random.Random(seed), hour=hour)
    a.configure_environment(0, 0, 1920, 1040, 300, 400)
    a.sync_position(500, 300)
    return a


class AutonomyWeightAndDurationTests(unittest.TestCase):
    def test_seven_states_exist(self):
        self.assertEqual(
            A.STATES,
            ("idle", "roam", "sit", "sleep", "groom", "type", "fall"),
        )
        self.assertEqual(A.TYPE_FORMS, ("human", "chibi"))
        # fall 不是自主权重候选：只能由松手摔落/begin_fall 进入，不会被随机选中。
        for form in A.FORMS:
            self.assertNotIn("fall", A.base_weights(form, 12))
            self.assertNotIn("fall", A.base_weights(form, 23))
            self.assertNotIn("fall", A.DAY_STATE_ORDER)
            self.assertNotIn("fall", A.NIGHT_STATE_ORDER)

    def test_day_and_night_base_weights_exact(self):
        day = A.base_weights("human", 12)
        self.assertEqual(day, {"roam": 35.0, "sit": 25.0, "groom": 20.0, "sleep": 10.0, "type": 10.0})
        night = A.base_weights("human", 23)
        self.assertEqual(night, {"sleep": 60.0, "sit": 20.0, "idle": 10.0, "roam": 5.0, "groom": 5.0})
        self.assertNotIn("type", night)
        # 白狼已下线：非法形态回退默认权重且不含 type，不抛异常。
        self.assertNotIn("type", A.base_weights("wolf", 12))
        self.assertEqual(A.base_weights("chibi", 12), day)

    def test_recent_memory_multiplies_by_0_2_but_never_disables(self):
        weights = A.effective_weights("human", 12, ("roam", "sit"))
        self.assertAlmostEqual(weights["roam"], 35.0 * 0.2)
        self.assertAlmostEqual(weights["sit"], 25.0 * 0.2)
        self.assertAlmostEqual(weights["groom"], 20.0)
        self.assertAlmostEqual(weights["sleep"], 10.0)
        self.assertAlmostEqual(weights["type"], 10.0)
        # 重复出现在记忆里也只按出现状态打一次 0.2，仍 >0，不是禁止。
        twice = A.effective_weights("human", 12, ("roam", "roam", "roam"))
        self.assertAlmostEqual(twice["roam"], 35.0 * 0.2)
        self.assertGreater(twice["roam"], 0.0)
        # 夜晚 idle 也在权重中
        self.assertIn("idle", A.effective_weights("human", 23, ("idle",)))
        self.assertAlmostEqual(A.effective_weights("human", 23, ("idle",))["idle"], 2.0)

    def test_choose_next_state_respects_form_and_night(self):
        a = make(seed=99)
        for _ in range(200):
            self.assertNotEqual(a.choose_next_state("human", 23), "type")
        a2 = make(seed=5)
        picks = [a2.choose_next_state("human", 12) for _ in range(300)]
        self.assertTrue(set(picks) <= {"roam", "sit", "groom", "sleep", "type"})
        # 正常基础权重下每个候选都应有机会被选中（不是禁用/只剩一个）。
        self.assertGreaterEqual(len(set(picks)), 4)

    def test_state_duration_ranges_random(self):
        a = make(seed=3)
        seen = {"idle": set(), "sit": set(), "groom": set(), "type": set(), "sleep_day": set(), "sleep_night": set()}
        for _ in range(40):
            seen["idle"].add(round(a._sample_duration("idle", 12), 4))
            seen["sit"].add(round(a._sample_duration("sit", 12), 4))
            seen["groom"].add(round(a._sample_duration("groom", 12), 4))
            seen["type"].add(round(a._sample_duration("type", 12), 4))
            seen["sleep_day"].add(round(a._sample_duration("sleep", 12), 4))
            seen["sleep_night"].add(round(a._sample_duration("sleep", 23), 4))
        for key, values in seen.items():
            self.assertGreater(len(values), 10, key + " 时长应随机不要写死")
        for v in seen["idle"]:
            self.assertTrue(6.0 <= v <= 15.0)
        for v in seen["sit"]:
            self.assertTrue(10.0 <= v <= 25.0)
        for v in seen["groom"]:
            self.assertTrue(3.0 <= v <= 8.0)
        for v in seen["type"]:
            self.assertTrue(8.0 <= v <= 20.0)
        for v in seen["sleep_day"]:
            self.assertTrue(20.0 <= v <= 60.0)
        for v in seen["sleep_night"]:
            self.assertTrue(60.0 <= v <= 180.0)
        self.assertEqual(A.duration_range("sleep", 12), (20.0, 60.0))
        self.assertEqual(A.duration_range("sleep", 23), (60.0, 180.0))
        self.assertEqual(A.duration_range("roam", 12), (3.0, 12.0))

    def test_night_boundaries(self):
        for h in (22, 23, 0, 1, 5):
            self.assertTrue(A.is_night(h), h)
        for h in (6, 12, 18, 21):
            self.assertFalse(A.is_night(h), h)

    def test_action_cadence_is_slow_enough_for_crossfade(self):
        # 150ms cross-fade 必须能在下一次切帧前完成，避免连续透明过渡造成发闪。
        # 走路 cadence 已随走路方案废弃；漫游是固定 fly 帧 + 正弦悬浮起伏（不是切帧动画）。
        from ui.pet_view import CROSSFADE_SECONDS
        # 2026-12-26 二轮：自主动作的换帧/换姿势节奏也整体放慢（原 TYPE 0.28 / GROOM 1.8 / HOLD 1.2–1.4）。
        self.assertGreaterEqual(A.TYPE_KEY_INTERVAL, 2.0 * CROSSFADE_SECONDS)
        self.assertGreaterEqual(A.TYPE_KEY_INTERVAL, 0.4)
        self.assertGreater(A.HOVER_BOB_AMPLITUDE, 0.0)
        self.assertGreaterEqual(A.HOVER_BOB_PERIOD, 1.5)
        self.assertGreaterEqual(A.GROOM_SWITCH_INTERVAL[0], 2.0)
        self.assertGreaterEqual(A.IDLE_FIDGET_HOLD[0], 1.5)
        self.assertGreaterEqual(A.SIT_ACCENT_HOLD[0], 1.8)


class AutonomyStateTests(unittest.TestCase):
    def test_initial_state_is_idle_with_random_duration(self):
        a = make(seed=2)
        self.assertEqual(a.state, "idle")
        self.assertEqual(a.key, "normal")
        self.assertTrue(6.0 <= a.duration <= 15.0)
        self.assertEqual(a.memory[-1], "idle")

    def test_idle_occasionally_plays_small_accent_then_back_to_normal(self):
        # human/chibi 的空闲小动作池新增 perch（趴栏触发源）；白狼已下线，不在池子表里。
        self.assertEqual(A.IDLE_ACCENTS["human"], ("hairfix", "chinrest", "perch"))
        self.assertEqual(A.IDLE_ACCENTS["chibi"], ("hairfix", "chinrest", "perch"))
        self.assertNotIn("wolf", A.IDLE_ACCENTS)
        for form in ("human", "chibi"):
            seen = set()
            for seed in range(30):
                a = make(seed=seed)
                a._enter_state("idle", form=form, hour=12, record=False)
                a._rng = random.Random(seed)
                a._key = "normal"
                a._accent_hold = 0.0
                a._accent_wait = 0.05
                a.tick(0.06)
                self.assertEqual(a.state, "idle")
                self.assertIn(a.key, A.IDLE_ACCENTS[form], form)
                seen.add(a.key)
                a.tick(3.0)
                self.assertEqual(a.key, "normal")
                self.assertEqual(a.state, "idle")
            self.assertEqual(seen, set(A.IDLE_ACCENTS[form]))

    def test_sit_interleaves_form_specific_accent_then_returns_sit(self):
        cases = {"human": ("chinrest", "hairfix"), "chibi": ("chinrest", "hairfix")}
        for form, allowed in cases.items():
            a = make(seed=7)
            a._enter_state("sit", form=form, hour=12, record=False)
            self.assertEqual(a.key, "sit")
            self.assertTrue(10.0 <= a.duration <= 25.0)
            a._accent_wait = 0.1
            a.tick(0.11)
            self.assertIn(a.key, allowed)
            a.tick(A.SIT_ACCENT_HOLD[1] + 0.1)
            self.assertEqual(a.key, "sit")

    def test_groom_uses_existing_form_specific_assets(self):
        self.assertEqual(A.GROOM_KEYS["human"], ("stretch", "hairfix"))
        self.assertEqual(A.GROOM_KEYS["chibi"], ("stretch", "hairfix"))
        # 白狼（生物形态）已下线：素材移除后不再校验其打理帧。
        for form, pool in (("human", ("stretch", "hairfix")), ("chibi", ("stretch", "hairfix"))):
            a = make(seed=8)
            a._enter_state("groom", form=form, hour=12, record=False)
            self.assertTrue(3.0 <= a.duration <= 8.0)
            self.assertIn(a.key, pool)
            a._groom_timer = 0.01
            a.tick(0.02)
            self.assertIn(a.key, pool)
            self.assertNotEqual(a.key, pool[0])
            folder = {"human": "人形态", "chibi": "Q版"}[form]
            for key in pool:
                self.assertTrue((ROOT / "assets" / folder / f"{folder}_{key}.png").is_file(), key)

    def test_sleep_sequence_yawn_lie_sleep_and_night_duration(self):
        a = make(seed=6, hour=12)
        a._enter_state("sleep", form="human", hour=12, record=False)
        self.assertTrue(20.0 <= a.duration <= 60.0)
        d = a.duration
        self.assertIn(a._sleep_key(0.05), ("yawn_01", "yawn_02"))
        self.assertIn(a._sleep_key(0.5), ("yawn_01", "yawn_02"))
        # 入睡哈欠 yawning 之后进入 lie（SLEEP_YAWN_SECONDS 已放慢到 1.2s）。
        self.assertEqual(a._sleep_key(A.SLEEP_YAWN_SECONDS + 0.01), "lie")
        self.assertEqual(a._sleep_key(min(5.0, d * 0.5)), "sleep")
        # 醒来前先 lie，再 yawn：取 lie 阶段正中（依常量而不是旧硬编码时刻）。
        lie_mid = d - A.SLEEP_WAKE_YAWN_SECONDS - A.SLEEP_WAKE_LIE_SECONDS / 2.0
        self.assertEqual(a._sleep_key(lie_mid), "lie")
        self.assertIn(a._sleep_key(d - 0.1), ("yawn_01", "yawn_02"))
        # 醒来哈欠的换帧节奏已放慢（原硬编码 0.2s，贴 150ms 淡出太闪）。
        self.assertGreaterEqual(A.SLEEP_WAKE_YAWN_FRAME_SECONDS, 0.3)
        self.assertGreaterEqual(A.SLEEP_YAWN_FRAME_SECONDS, 0.5)
        self.assertGreater(d, 5.0)
        n = make(seed=6, hour=23)
        n._enter_state("sleep", form="human", hour=23, record=False)
        self.assertTrue(60.0 <= n.duration <= 180.0)
        n._enter_state("sleep", form="human", hour=5, record=False)
        self.assertTrue(60.0 <= n.duration <= 180.0)

    def test_type_only_human_and_chibi_and_cycles_keys(self):
        for form in ("human", "chibi"):
            a = make(seed=10)
            a._enter_state("type", form=form, hour=12, record=False)
            self.assertEqual(a.state, "type")
            self.assertTrue(8.0 <= a.duration <= 20.0)
            seen = []
            for i in range(12):
                a.tick(A.TYPE_KEY_INTERVAL)
                if a.key not in seen:
                    seen.append(a.key)
            self.assertEqual(set(seen), {"type_rest", "type_r", "type_l"})
        # 已下线形态即使被强行要求 type 也回 idle。
        w = make(seed=11)
        w._enter_state("type", form="wolf", hour=12, record=False)
        self.assertEqual(w.state, "idle")

    def test_state_end_chain_and_fresh_duration_each_time(self):
        a = make(seed=12)
        # 把 idle 时长设为很小，连续走若干次自然切换，确认每次计时都重新随机。
        durs = []
        for _ in range(20):
            a._enter_state("idle", form="human", hour=12, record=False)
            durs.append(a.duration)
            a.duration = 0.05
            a._state_elapsed = 0.0
            a.remaining = 0.05
            a.tick(0.06)
        self.assertGreater(len(set(durs)), 5)
        # 每次结束后进入合法下一状态；type/sleep 后必回 idle。
        a._enter_state("type", form="human", hour=12, record=False)
        a.duration = 0.05; a.remaining = 0.05; a._state_elapsed = 0.0
        a.tick(0.06)
        self.assertEqual(a.state, "idle")

    def test_memory_keeps_last_three_states(self):
        a = make(seed=13)
        self.assertLessEqual(len(a.memory), 3)
        for state in ("sit", "groom", "sleep", "type"):
            a._enter_state(state, form="human", hour=12, record=True)
        self.assertEqual(len(a.memory), 3)
        self.assertEqual(a.memory, ("groom", "sleep", "type"))


class AutonomyRoamTests(unittest.TestCase):
    def _roam(self, seed=1, area=(0, 0, 1920, 1040), win=(300, 400), pos=(500, 300)):
        a = Autonomy(rng=random.Random(seed), hour=12)
        a.configure_environment(*area, *win)
        a.sync_position(*pos)
        a._enter_state("roam", form="human", hour=12, record=False)
        return a

    def test_roam_has_far_target_within_available_area_and_reasonable_speed(self):
        for seed in range(12):
            a = self._roam(seed)
            self.assertEqual(a.state, "roam")
            tx, ty = a.target
            minx, miny, maxx, maxy = a.bounds
            self.assertTrue(minx <= tx <= maxx and miny <= ty <= maxy, (seed, tx, ty, a.bounds))
            dist = math.hypot(tx - 500, ty - 300)
            self.assertGreater(dist, 100.0)  # 保持距离，不是原地小碎步
            self.assertTrue(40.0 <= a.speed <= 60.0)
            self.assertTrue(3.0 <= a.duration <= 12.0, (seed, a.duration, a.speed, dist))

    def test_roam_moves_smoothly_constant_speed_and_stops_at_target(self):
        a = self._roam(seed=2)
        start = a.position
        tx, ty = a.target
        speed = a.speed
        dt = 0.1
        total_dx = total_dy = 0
        max_step = 0.0
        keys_seen = set()
        steps = 0
        while a.state == "roam" and steps < 400:
            before = a.position
            out = a.tick(dt, form="human", hour=12)
            steps += 1
            total_dx += out.dx; total_dy += out.dy
            if out.state == "roam":
                keys_seen.add(out.key)
            moved = math.hypot(out.dx, out.dy)
            max_step = max(max_step, moved)
            after = a.position
            # 每帧位移 = 路径线性步长 + 悬浮起伏增量；不超过 speed*dt 与起伏最大斜率之和。
            bob_rate = 2.0 * math.pi * A.HOVER_BOB_AMPLITUDE / A.HOVER_BOB_PERIOD
            self.assertLessEqual(moved, speed * dt + bob_rate * dt + 2.0)
            self.assertGreaterEqual(moved, 0)
            self.assertGreaterEqual(math.hypot(after[0] - start[0], after[1] - start[1]),
                                    math.hypot(before[0] - start[0], before[1] - start[1]) - 1e-6)
        self.assertIn(a.state, ("idle", "sit"))
        self.assertEqual((int(round(a.position[0])), int(round(a.position[1]))), (tx, ty))
        # x 轴是纯路径位移；y 轴输出额外含本帧悬浮起伏增量（残余相位滞留在 ±幅度内）。
        self.assertEqual(total_dx, tx - 500)
        self.assertLessEqual(abs(total_dy - (ty - 300)), math.ceil(A.HOVER_BOB_AMPLITUDE))
        expected_key = "fly_r" if tx >= 500 else "fly_l"
        self.assertEqual(keys_seen, {expected_key})
        # 总用时与距离/速度一致（3~12s）；最少帧数不应是 1 帧瞬移。
        total_time = steps * dt
        self.assertAlmostEqual(total_time, math.hypot(tx - 500, ty - 300) / speed, delta=dt + 1e-6)
        self.assertGreaterEqual(steps, 15)

    def test_roam_never_leaves_bounds_on_small_area_or_edges(self):
        cases = [
            ((100, 100, 500, 300), (200, 200), (220, 180)),
            ((0, 0, 1920, 1040), (300, 400), (1620, 640)),
            ((0, 0, 1920, 1040), (300, 400), (0, 0)),
            ((0, 0, 1920, 1040), (300, 400), (810, 320)),
        ]
        for seed in range(10):
            for area, win, pos in cases:
                a = self._roam(seed, area, win, pos)
                minx, miny, maxx, maxy = a.bounds
                tx, ty = a.target
                self.assertTrue(minx <= tx <= maxx and miny <= ty <= maxy)
                for _ in range(500):
                    out = a.tick(0.05, form="human", hour=12)
                    x, y = a.position
                    self.assertGreaterEqual(x, minx - 1e-6)
                    self.assertLessEqual(x, maxx + 1e-6)
                    self.assertGreaterEqual(y, miny - 1e-6)
                    self.assertLessEqual(y, maxy + 1e-6)
                    if a.state != "roam":
                        break
                self.assertIn(a.state, ("idle", "sit"))
                self.assertEqual((int(round(a.position[0])), int(round(a.position[1]))), (tx, ty))

    def test_roam_uses_fly_frames_by_direction_with_hover_bob(self):
        # 御剑飞行：没有走路的两帧 cadence；水平方向决定固定 fly_r / fly_l，
        # 同时每帧 dy 叠加正弦悬浮起伏增量（位置本身沿目标直线推进）。
        directions = set()
        for seed in range(1, 13):
            a = self._roam(seed)
            tx, _ty = a.target
            expected = "fly_r" if tx >= 500 else "fly_l"
            directions.add(expected)
            bob_seen = 0.0
            for _ in range(40):
                before = a.position
                out = a.tick(0.05, form="human", hour=12)
                if out.state != "roam":
                    break
                after = a.position
                self.assertEqual(out.key, expected, seed)
                self.assertIn(out.key, ("fly_r", "fly_l"))
                # 输出 dy 去掉纯路径的整数位移后，剩下的就是本帧悬浮起伏增量。
                linear_dy = int(round(after[1])) - int(round(before[1]))
                bob_delta = out.dy - linear_dy
                self.assertLessEqual(abs(bob_delta), math.ceil(A.HOVER_BOB_AMPLITUDE))
                bob_seen += abs(bob_delta)
            self.assertGreater(bob_seen, 0.0, seed)
        self.assertEqual(directions, {"fly_r", "fly_l"})

    def test_roam_without_room_falls_back_to_idle(self):
        # 可用区恰好等于窗口大小：没有可飞空间，不能原地踏步/瞬移，退化 idle。
        a = Autonomy(rng=random.Random(1), hour=12)
        a.configure_environment(0, 0, 300, 400, 300, 400)
        a.sync_position(0, 0)
        a._enter_state("roam", form="human", hour=12, record=False)
        self.assertEqual(a.state, "idle")
        self.assertEqual(a.key, "normal")
        self.assertIsNone(a.target)


class AutonomyFallTests(unittest.TestCase):
    """松手摔落：fall 状态边界、帧序 fall_01→02→03→idle、落地夹取与回归 idle。"""

    def _fall(self, seed=1, pos=(500, 300), area=(0, 0, 1920, 1040), win=(300, 400)):
        a = Autonomy(rng=random.Random(seed), hour=12)
        a.configure_environment(*area, *win)
        a.sync_position(*pos)
        return a

    def test_release_after_drag_splits_to_fall_or_roam(self):
        a = self._fall(seed=3)
        out = a.release_after_drag(True, "human", 12)
        self.assertEqual((out.state, a.state, out.key, a.key), ("fall", "fall", "fall_01", "fall_01"))
        self.assertEqual((out.dx, out.dy), (0, 0))
        # fall 不入近期记忆/权重；记录仍只有初始 idle（roam 才记）。
        self.assertNotIn("fall", a.memory)

        b = self._fall(seed=3)
        out = b.release_after_drag(False, "human", 12)
        self.assertEqual(out.state, "roam")
        self.assertEqual(b.state, "roam")
        self.assertIn(out.key, ("fly_r", "fly_l"))
        self.assertEqual(b.key, out.key)
        self.assertIsNotNone(b.target)
        self.assertNotIn("fall", b.memory)

    def test_fall_gravity_frames_and_ground_clamp_to_idle(self):
        a = self._fall(seed=1, pos=(500, 300))
        max_y = a.bounds[3]
        self.assertEqual(max_y, 640.0)
        a.begin_fall(form="human", hour=12)
        self.assertEqual((a.state, a.key), ("fall", "fall_01"))
        self.assertEqual(a.target, None)

        dt = 1.0 / 60.0
        keys_in_order = []
        ys = []
        ground_frames = 0
        steps = 0
        while a.state == "fall" and steps < 600:
            out = a.tick(dt, form="human", hour=12)
            steps += 1
            if out.state == "idle":
                # 落地停留结束的最后一帧：tick 已回 idle，返回新状态的 key。
                self.assertEqual(out.key, "normal")
                break
            self.assertEqual(out.state, "fall")
            self.assertEqual(out.dx, 0)
            self.assertGreaterEqual(out.dy, 0)
            ys.append(a.position[1])
            self.assertLessEqual(a.position[1], max_y + 1e-6)
            if out.key == "fall_03":
                ground_frames += 1
            if not keys_in_order or keys_in_order[-1] != out.key:
                keys_in_order.append(out.key)
        self.assertLess(steps, 600)
        self.assertEqual(a.state, "idle")
        self.assertEqual(a.key, "normal")
        self.assertEqual(a.position[1], max_y)  # 夹到桌面可用区底边
        self.assertEqual(max(ys), max_y)
        self.assertGreater(ys[-1], ys[0])  # 确实在下坠
        # 帧序：失衡 fall_01 → 下坠 fall_02 → 坐倒 fall_03（落地停留后由 tick 回 idle）。
        self.assertEqual(keys_in_order, ["fall_01", "fall_02", "fall_03"])
        # 落地停留约 FALL_GROUND_HOLD（0.55s ≈ 33 帧 @60fps）。
        self.assertGreaterEqual(ground_frames, int(A.FALL_GROUND_HOLD / dt) - 2)
        # 结束后进入普通 idle 时长（不再是 fall 的 stale duration）。
        self.assertGreater(a.duration, 0.0)
        self.assertGreater(a.remaining, 0.0)

    def test_fall_already_on_ground_returns_to_idle_immediately(self):
        a = self._fall(seed=1, pos=(500, 300))
        max_y = a.bounds[3]
        a.sync_position(500, max_y)
        out = a.release_after_drag(True, "human", 12)
        self.assertEqual(out.state, "idle")
        self.assertEqual(a.state, "idle")
        self.assertEqual(a.key, "normal")

    def test_fall_tick_with_zero_or_bad_dt_is_safe(self):
        a = self._fall(seed=1, pos=(500, 300))
        a.begin_fall(form="human", hour=12)
        for bad in (0.0, -1.0, None, "x", float("nan")):
            out = a.tick(bad, form="human", hour=12)
            self.assertEqual(out.state, "fall")
            self.assertEqual(a.position, (500.0, 300.0))
            self.assertEqual(a.key, "fall_01")

    def test_fall_ground_hold_is_bounded_for_large_dt(self):
        a = self._fall(seed=1, pos=(500, 300))
        a.begin_fall(form="human", hour=12)
        # 极大 dt 不能穿出桌面、也不能卡在 fall（重力累计后一次落地并即时结束停留）。
        out = a.tick(1000.0, form="human", hour=12)
        self.assertEqual(out.state, "idle")
        self.assertEqual(a.state, "idle")
        self.assertEqual(a.position[1], a.bounds[3])

    def test_fall_does_not_enter_weights_and_retired_form_still_falls(self):
        # 状态机按形态无关的物理逻辑坠落；已下线形态（wolf）仍不崩，由缺帧回退 normal 兜底。
        a = self._fall(seed=2, pos=(500, 300))
        out = a.release_after_drag(True, "wolf", 12)
        self.assertEqual(out.state, "fall")
        # 非法形态被归一到默认形态，后续 tick 不会拿到 None。
        self.assertIn(a._form, A.FORMS)
        for _ in range(600):
            a.tick(1.0 / 60.0, form=a._form, hour=12)
            if a.state != "fall":
                break
        self.assertEqual(a.state, "idle")


class AutonomyInterruptTests(unittest.TestCase):
    def test_interrupt_from_any_state_returns_idle_with_fresh_duration_and_no_target(self):
        a = make(seed=4)
        a._enter_state("roam", form="human", hour=12, record=False)
        self.assertIsNotNone(a.target)
        out = a.interrupt(hour=12, form="human")
        self.assertEqual(out.state, "idle")
        self.assertEqual(a.state, "idle")
        self.assertEqual(a.key, "normal")
        self.assertIsNone(a.target)
        self.assertIsNone(a._target_x)
        self.assertTrue(6.0 <= a.duration <= 15.0)
        self.assertAlmostEqual(a.remaining, a.duration)
        # 打断后不保留旧 state elapsed
        self.assertEqual(a._state_elapsed, 0.0)

    def test_reset_clears_or_keeps_memory_as_requested(self):
        a = make(seed=4)
        a._enter_state("sleep", form="human", hour=12, record=True)
        self.assertIn("sleep", a.memory)
        a.reset(hour=12, form="human", clear_memory=True)
        self.assertEqual(a.memory, ("idle",))
        self.assertEqual(a.state, "idle")

    def test_tick_invalid_dt_is_safe(self):
        a = make(seed=5)
        before = (a.state, a.remaining, a.position)
        for bad in (None, "x", float("nan"), -5.0):
            out = a.tick(bad, form="human", hour=12)
            self.assertIsInstance(out, AutonomyOutput)
            self.assertEqual(a.state, before[0])
            self.assertEqual(a.position, before[2])

    def test_resize_recomputes_bounds_and_keeps_roam_target_inside(self):
        a = self._roam_seed_target()
        a.configure_environment(200, 200, 400, 300, 200, 200)
        minx, miny, maxx, maxy = a.bounds
        tx, ty = a.target
        self.assertTrue(minx <= tx <= maxx and miny <= ty <= maxy)
        for _ in range(400):
            a.tick(0.05, form="human", hour=12)
            x, y = a.position
            self.assertTrue(minx - 1e-6 <= x <= maxx + 1e-6)
            self.assertTrue(miny - 1e-6 <= y <= maxy + 1e-6)
            if a.state != "roam":
                break

    def _roam_seed_target(self):
        a = make(seed=6)
        a._enter_state("roam", form="human", hour=12, record=False)
        return a


if __name__ == "__main__":
    unittest.main()
