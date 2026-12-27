# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""自主行为接入 PetApp 的集成测试：用户输入不再触发打字帧、状态机驱动画面/位移、打断与边界。"""
from __future__ import annotations

import os
import math
import random
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests._support import isolated_pet_data  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui import core_adapter  # noqa: E402
from ui import autonomy as A  # noqa: E402
from ui.main import CLICK_EXPRESSION_SECONDS, PetApp  # noqa: E402
from ui.sprite_animator import TYPING_TAP_HOLD_SECONDS  # noqa: E402


class AutonomyUiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_pet(self, form="human"):
        pet = PetApp()
        self.app.processEvents()
        # 关掉真实定时器，只用手动帧推进，测试完全确定。
        pet.frame_timer.stop()
        pet.sprite_animator.stop()
        if form != pet._sprite_form:
            self.assertTrue(pet.set_form(form))
        pet._on_frame(0.0)
        return pet

    @staticmethod
    def _view_is(pet, key):
        # 位置分区可能把打字帧换成朝左/朝右变体，断言基础帧时一并认可对应变体。
        variants = (key, f"{key}_l", f"{key}_r")
        shown = pet.view.sprite().cacheKey()
        return any(
            shown == pet.sprite_store.get(pet._sprite_form, v).cacheKey()
            for v in variants
            if pet.sprite_store.get(pet._sprite_form, v) is not None
        )

    @classmethod
    def _view_shows(cls, pet, key):
        """显示的是 key 的素材；该新键尚未验收落库时，按约束应回退显示 normal。"""
        if pet.sprite_store.get(pet._sprite_form, key) is not None:
            return cls._view_is(pet, key)
        return cls._view_is(pet, "normal")

    def test_store_is_display_sized_and_lru_bounded_in_app(self):
        with isolated_pet_data():
            pet = PetApp()
            self.app.processEvents()
            pet.frame_timer.stop()
            pet.sprite_animator.stop()
            try:
                self.assertLessEqual(pet.sprite_store.cache_limit, 16)
                self.assertEqual(
                    pet.sprite_store.display_size,
                    max(pet.view.width(), pet.view.height()),
                )
                shown = pet.view.sprite()
                self.assertIsNotNone(shown)
                self.assertLessEqual(max(shown.width(), shown.height()), pet.sprite_store.display_size)
                self.assertLessEqual(len(pet.sprite_store.cache_keys()), pet.sprite_store.cache_limit)
                pet.window.set_pet_size(120, 120)
                self.app.processEvents()
                self.assertEqual(pet.sprite_store.display_size, 120)
                pet._on_frame(0.0)
                self.assertEqual(pet.view.sprite().width(), 120)
                self.assertLessEqual(len(pet.sprite_store.cache_keys()), pet.sprite_store.cache_limit)
            finally:
                pet.quit()

    def test_keymouse_sync_follows_real_keys_and_mouse_for_human_and_chibi(self):
        with isolated_pet_data():
            for form in ("human", "chibi"):
                with self.subTest(form=form):
                    pet = self._make_pet(form)
                    try:
                        # 开启同步前故意让自主状态机处于自打字：开启同步必须立即中断自主。
                        pet.autonomy._enter_state("type", form=form, hour=12, record=False)
                        pet._on_frame(0.0)
                        self.assertTrue(self._view_is(pet, "type_rest"))
                        pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE, {
                            "enabled": True, "privacy_mode": False, "show_keyboard": True,
                        })
                        self.assertTrue(pet._sync_active)
                        self.assertEqual(pet.autonomy.state, "idle")
                        pet._on_frame(0.0)
                        self.assertEqual(pet.autonomy.state, "idle")  # 同步期间自主不推进
                        self.assertTrue(self._view_is(pet, "type_rest"))
                        self.assertIsNone(pet.view.keyboard_scene())

                        # 按下 A（屏幕左半区）→ 画面左手（角色右手）type_r。
                        pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "A"})
                        pet._on_frame(0.0)
                        self.assertEqual(pet.typing_motion.frame_key(), "type_r")
                        self.assertTrue(self._view_is(pet, "type_r"))
                        self.assertIn("A", core_adapter.pet_get_ui_state()["keymouse"]["last_key"])
                        pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY_UP, {"key": "A"})
                        # 2026-12-26 三轮：抬手帧最低驻留/换手节拍 0.20→0.32s（连打也不会快速翻手）。
                        pet._on_frame(TYPING_TAP_HOLD_SECONDS - 0.04)
                        self.assertTrue(self._view_is(pet, "type_r"))
                        self.assertTrue(pet.typing_motion.tap_active)
                        pet._on_frame(0.05)
                        self.assertTrue(self._view_is(pet, "type_rest"))

                        # 按下 L（右半区）→ type_l，松开后回静止。
                        pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "L"})
                        pet._on_frame(0.0)
                        self.assertTrue(self._view_is(pet, "type_l"))
                        pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY_UP, {"key": "L"})
                        pet._on_frame(TYPING_TAP_HOLD_SECONDS + 0.01)
                        self.assertTrue(self._view_is(pet, "type_rest"))

                        # 鼠标移动 → mouse 待命帧；位置改变不再让立绘平移晃动（crossfade 先跑完）。
                        pet.dispatch_input(iface.EVENT_KEYMOUSE_MOUSE, {
                            "x": 20, "y": 20, "screen_width": 1920, "screen_height": 1080,
                        })
                        pet._on_frame(0.0)
                        self.assertEqual(pet.typing_motion.frame_key(), "mouse")
                        self.assertTrue(self._view_is(pet, "mouse"))
                        pet.view.tick_crossfade(1.0)
                        # 前面按键生成的掉落字块仍在飘：先清掉，本断言只比较立绘是否被鼠标位置改变。
                        pet.key_rain.clear()
                        pet.view.set_key_drops(())
                        left_image = pet.view.grab().toImage()
                        pet.dispatch_input(iface.EVENT_KEYMOUSE_MOUSE, {
                            "x": 1900, "y": 1040, "screen_width": 1920, "screen_height": 1080,
                        })
                        pet._on_frame(0.05)
                        self.assertEqual(pet.typing_motion.frame_key(), "mouse")
                        self.assertEqual(pet.view.grab().toImage(), left_image)
                        # 鼠标停止约 0.6s 回 type_rest。
                        pet._on_frame(0.60)
                        self.assertTrue(self._view_is(pet, "type_rest"))

                        # 关闭同步：恢复自主 idle(normal)，此时用户按键不再触发 type 帧。
                        pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE, {"enabled": False})
                        self.assertFalse(pet._sync_active)
                        pet._on_frame(0.0)
                        self.assertEqual(pet.autonomy.state, "idle")
                        self.assertTrue(self._view_is(pet, "normal"))
                        before = pet.view.sprite().cacheKey()
                        pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "A"})
                        pet._on_frame(0.01)
                        self.assertEqual(pet.autonomy.key, "normal")
                        self.assertEqual(pet.view.sprite().cacheKey(), before)
                        self.assertTrue(self._view_is(pet, "normal"))
                    finally:
                        pet.quit()

    def test_autonomy_type_state_drives_type_rest_r_rest_l_keys(self):
        with isolated_pet_data():
            pet = self._make_pet("human")
            try:
                pet.autonomy._enter_state("type", form="human", hour=12, record=False)
                pet._on_frame(0.0)
                self.assertEqual(pet.autonomy.state, "type")
                self.assertTrue(self._view_is(pet, "type_rest"))
                expected = ["type_r", "type_rest", "type_l", "type_rest"]
                for i, key in enumerate(expected, 1):
                    pet._on_frame(A.TYPE_KEY_INTERVAL)
                    self.assertEqual(pet.autonomy.state, "type")
                    self.assertTrue(self._view_is(pet, key), (i, pet.autonomy.key))
            finally:
                pet.quit()

    def test_roam_state_moves_window_smoothly_within_bounds_and_fly_frames(self):
        with isolated_pet_data():
            pet = self._make_pet("human")
            try:
                area = pet.app.primaryScreen().availableGeometry()
                pet.autonomy.configure_environment(
                    area.x(), area.y(), area.width(), area.height(),
                    pet.window.width(), pet.window.height(),
                )
                pet.window.place_at(area.x() + 120, area.y() + 80)
                pet.autonomy.sync_position(pet.window.x(), pet.window.y())
                pet.autonomy._rng = random.Random(3)
                start = (pet.window.x(), pet.window.y())
                pet.autonomy._enter_state("roam", form="human", hour=12, record=False)
                target = pet.autonomy.target
                self.assertIsNotNone(target)
                minx, miny, maxx, maxy = pet.autonomy.bounds
                seen_keys = set()
                positions = [start]
                moved_total = 0
                for _ in range(500):
                    before = (pet.window.x(), pet.window.y())
                    pet._on_frame(0.05)
                    now = (pet.window.x(), pet.window.y())
                    self.assertGreaterEqual(now[0], minx)
                    self.assertLessEqual(now[0], maxx)
                    self.assertGreaterEqual(now[1], miny)
                    self.assertLessEqual(now[1], maxy)
                    step = math.hypot(now[0] - before[0], now[1] - before[1])
                    # 0.05s * 60px/s = 3px，加上逐轴舍入误差仍不应超过 5px。
                    self.assertLessEqual(step, 5.0)
                    moved_total += step
                    positions.append(now)
                    if pet.autonomy.state == "roam":
                        seen_keys.add(pet.autonomy.key)
                    else:
                        break
                self.assertIn(pet.autonomy.state, ("idle", "sit"))
                self.assertGreater(moved_total, 50)
                # 逻辑坐标应到达目标；窗口可带 ≤ amplitude 的纯视觉悬浮偏移。
                self.assertEqual(tuple(round(v) for v in pet.autonomy.position), target)
                wx, wy = pet.window.x(), pet.window.y()
                self.assertEqual(wx, target[0])
                self.assertLessEqual(abs(wy - target[1]), A.HOVER_BOB_AMPLITUDE)
                # 御剑飞行：固定 fly_r / fly_l（按目标水平方向），不再有 walk 帧。
                expected_key = "fly_r" if target[0] >= start[0] else "fly_l"
                self.assertEqual(seen_keys, {expected_key})
                self.assertTrue(seen_keys <= {"fly_r", "fly_l"})
                self.assertGreater(len(set(positions)), 5)
            finally:
                pet.quit()

    def test_click_double_dialog_drag_interrupt_then_resume_idle(self):
        with isolated_pet_data():
            pet = self._make_pet("human")
            try:
                # 进入自主 type；单击立即打断，但只换 happy 情绪表情 + 气泡，不播动作 clip。
                pet.autonomy._enter_state("type", form="human", hour=12, record=False)
                pet._on_frame(0.0)
                self.assertTrue(self._view_is(pet, "type_rest"))
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertIsNone(pet._pending_reaction)
                pet._on_frame(0.0)
                self.assertFalse(pet._reaction_active)
                self.assertIsNone(pet.sprite_animator.active_clip_name)
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertTrue(self._view_is(pet, "happy"))
                self.assertIn("我在呢", pet.window._bubble._label.text())
                # 表情倒计时结束 → 回 idle 普通立绘，自主循环可继续。
                pet._on_frame(CLICK_EXPRESSION_SECONDS + 0.01)
                self.assertEqual(pet._click_expression_remaining, 0.0)
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertEqual(pet.autonomy.key, "normal")
                self.assertTrue(self._view_is(pet, "normal"))

                # 双击同样只换表情/气泡，不再播“兴奋”动作。
                pet.autonomy._enter_state("groom", form="human", hour=12, record=False)
                pet._on_frame(0.0)
                pet.dispatch_input(iface.EVENT_DOUBLE_CLICK, {"x": 100, "y": 100})
                self.assertEqual(pet.autonomy.state, "idle")
                pet._on_frame(0.0)
                self.assertFalse(pet._reaction_active)
                self.assertIsNone(pet.sprite_animator.active_clip_name)
                self.assertTrue(self._view_is(pet, "happy"))
                self.assertIn("两下", pet.window._bubble._label.text())

                # 对话打断当前自主状态回 idle，但气泡/回复仍由 core 正常产生。
                pet.autonomy._enter_state("sleep", form="human", hour=12, record=False)
                pet._on_frame(0.0)
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {"text": "你好呀"})
                self.assertEqual(pet.autonomy.state, "idle")
                pet._on_frame(0.0)
                state = core_adapter.pet_get_ui_state()
                self.assertEqual(state["dialogue"]["messages"][-1]["role"], "pet")
                self.assertEqual(pet.autonomy.state, "idle")

                # 拖拽：立即切单帧「被揪住后颈」（不溶解、不再循环挣扎）；松手用 random 控制 50% 分支。
                pet.autonomy._enter_state("roam", form="human", hour=12, record=False)
                pet._on_frame(0.0)
                pet.dispatch_input(iface.EVENT_DRAG_START, {})
                self.assertTrue(pet._dragging)
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertIsNone(pet.sprite_animator.active_clip_name)
                pet._on_frame(0.0)
                self.assertTrue(self._view_shows(pet, "held"))
                self.assertFalse(pet.view.is_crossfading())  # 拖拽立即切换
                pet.window.move_by(37, 19)
                new_pos = (pet.window.x(), pet.window.y())
                with mock.patch("ui.main.random.random", return_value=0.9):
                    pet.dispatch_input(iface.EVENT_DRAG_END, {})
                self.assertFalse(pet._dragging)
                self.assertIsNone(pet.sprite_animator.active_clip_name)
                # random 0.9 → 不摔：直接踩剑进入 roam 飞走。
                self.assertEqual(pet.autonomy.state, "roam")
                self.assertIn(pet.autonomy.key, ("fly_r", "fly_l"))
                pet._on_frame(0.0)
                self.assertEqual(pet.autonomy.state, "roam")
                self.assertIn(pet.autonomy.key, ("fly_r", "fly_l"))
                self.assertTrue(self._view_shows(pet, pet.autonomy.key))
                self.assertEqual(
                    (int(round(pet.autonomy.position[0])), int(round(pet.autonomy.position[1]))),
                    new_pos,
                )
            finally:
                pet.quit()

    def test_drag_release_can_fall_to_desktop_bottom_then_sit_up(self):
        with isolated_pet_data():
            pet = self._make_pet("human")
            try:
                area = pet.app.primaryScreen().availableGeometry()
                pet.autonomy.configure_environment(
                    area.x(), area.y(), area.width(), area.height(),
                    pet.window.width(), pet.window.height(),
                )
                pet.window.place_at(area.x() + 120, area.y() + 80)
                pet.autonomy.sync_position(pet.window.x(), pet.window.y())
                max_y = pet.autonomy.bounds[3]
                self.assertLess(pet.window.y(), max_y)

                pet.dispatch_input(iface.EVENT_DRAG_START, {})
                pet._on_frame(0.0)
                self.assertTrue(self._view_shows(pet, "held"))
                pet.window.move_by(10, 5)
                # random 0.0 → 走摔落分支。
                with mock.patch("ui.main.random.random", return_value=0.0):
                    pet.dispatch_input(iface.EVENT_DRAG_END, {})
                self.assertFalse(pet._dragging)
                self.assertEqual(pet.autonomy.state, "fall")
                self.assertEqual(pet.autonomy.key, "fall_01")

                keys_seen = set()
                ys = []
                for _ in range(600):
                    pet._on_frame(0.02)
                    if pet.autonomy.state != "fall":
                        break
                    keys_seen.add(pet.autonomy.key)
                    ys.append(pet.window.y())
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertEqual(pet.autonomy.key, "normal")
                self.assertEqual(ys, sorted(ys))  # 只下坠、不回升
                self.assertGreater(ys[-1], ys[0])
                self.assertEqual(pet.window.y(), max_y)  # 桌面可用区底边（任务栏之上）
                self.assertEqual(int(round(pet.autonomy.position[1])), pet.window.y())
                # 失衡 fall_01 → 下坠 fall_02 → 坐倒 fall_03（2 秒内应全部出现）。
                self.assertTrue({"fall_01", "fall_02", "fall_03"} <= keys_seen, keys_seen)
                # 落地后：松手时 core 给的 shy（2.5s）若还没过期会显示害羞表情，
                # 过期后回到普通待机。两者都是情绪表情层的预期行为。
                self.assertTrue(
                    self._view_is(pet, "normal") or self._view_is(pet, "shy")
                )
            finally:
                pet.quit()

    def test_perch_edge_places_window_on_titlebar_once_per_entry(self):
        from ui.windows import AppWindow

        with isolated_pet_data():
            pet = self._make_pet("human")
            try:
                area = pet.app.primaryScreen().availableGeometry()
                fake = AppWindow(
                    hwnd=424242,
                    title="假应用窗口",
                    left=area.x() + 60,
                    top=area.y() + area.height() // 2 + 50,
                    right=area.x() + 660,
                    bottom=area.y() + area.height() // 2 + 250,
                )
                expected = fake.perch_target(pet.window.width(), pet.window.height())
                with mock.patch(
                    "ui.main.win_env.list_app_windows", return_value=[fake]
                ) as lister:
                    pet.autonomy._enter_state("idle", form="human", hour=12, record=False)
                    pet.autonomy._key = "perch"
                    pet.autonomy._accent_hold = 10.0
                    pet._on_frame(0.0)
                    # 进入 perch 的上升沿：按真实窗口几何定位（底边贴标题栏顶边、水平居中）。
                    self.assertEqual((pet.window.x(), pet.window.y()), expected)
                    self.assertEqual(lister.call_count, 1)
                    excluded = set(lister.call_args.args[0])
                    self.assertIn(int(pet.window.winId()), excluded)  # 排除自身宠物窗口
                    self.assertIn(int(pet.panel.winId()), excluded)    # 排除控制面板
                    # 同一段 perch 持续帧：不重复枚举/定位（只在上升沿触发）。
                    pet._on_frame(0.0)
                    self.assertEqual(lister.call_count, 1)
                    # 退出 perch 后再次进入 → 重新枚举并重选窗口。
                    pet.autonomy._accent_hold = 0.0
                    pet.autonomy._key = "normal"
                    pet._on_frame(0.0)
                    self.assertEqual(pet.autonomy.key, "normal")
                    pet.autonomy._key = "perch"
                    pet.autonomy._accent_hold = 10.0
                    pet._on_frame(0.0)
                    self.assertEqual(lister.call_count, 2)
            finally:
                pet.quit()

    def test_retired_wolf_form_cannot_be_selected(self):
        """白狼形态已下线：素材删除后不再登记形态，切过去会被拒绝而不是显示空白。"""
        with isolated_pet_data():
            pet = self._make_pet("human")
            try:
                self.assertFalse(pet.set_form("wolf"))
                self.assertEqual(pet._sprite_form, "human")
                self.assertNotIn("wolf", [k for k, _ in pet._get_form_info()[1]])
            finally:
                pet.quit()

    def test_non_healthy_status_has_priority_over_autonomy(self):
        with isolated_pet_data():
            pet = self._make_pet("human")
            try:
                pet.autonomy._enter_state("roam", form="human", hour=12, record=False)
                fake = {"life": {"status": iface.STATUS_DYING}}
                with mock.patch.object(core_adapter, "pet_get_ui_state", return_value=fake):
                    pet._on_frame(0.0)
                self.assertTrue(self._view_is(pet, "sad"))
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertIsNone(pet.autonomy.target)
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
