# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""帧播放器测试：clip 帧素材、request/play 播放、base 变化中断、拖拽与形态切换。"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from ui.sprite_animator import (  # noqa: E402
    ANIMATION_INTERVAL_MS,
    ANIMATION_INTERVAL_RANGE_MS,
    DRAG_KEY,
    FORM_CLIPS,
    SpriteAnimator,
    TYPING_FRAME_KEYS,
    TYPING_LEFT_KEY,
    TYPING_MOUSE_HOLD_SECONDS,
    TYPING_MOUSE_KEY,
    TYPING_REST_KEY,
    TYPING_RIGHT_KEY,
    TYPING_TAP_HOLD_SECONDS,
    TypingMotion,
    hand_for_key,
)
from ui.sprite_assets import (  # noqa: E402
    FALL_KEYS,
    FLY_KEYS,
    FORM_SPECS,
    NEW_AUTONOMY_KEYS,
    PERCH_KEYS,
    SpriteStore,
)
from tests._support import ROOT  # noqa: E402


def _make_app():
    return QApplication.instance() or QApplication([])


def _frame_in_assets(form, key):
    folder, prefix = FORM_SPECS[form]
    return (ROOT / "assets" / folder / f"{prefix}_{key}.png").is_file()


def _frame_in_staging(form, key):
    """本轮待落库的新键：human/chibi 暂存区里的 <序号>_<key>_cut.png 或 <key>_cut.png。"""
    if key not in NEW_AUTONOMY_KEYS:
        return False
    stage = {"human": "redesign_human", "chibi": "redesign_q"}.get(form)
    if stage is None:
        return False
    frames = ROOT / "_work" / stage / "frames"
    names = {path.name for path in frames.glob("*_cut.png")}
    return f"{key}_cut.png" in names or any(name.endswith(f"_{key}_cut.png") for name in names)


class SpriteAnimatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    def _anim(self, **kwargs):
        return SpriteAnimator(**kwargs)

    def test_timer_configuration_and_lifecycle(self):
        self.assertGreaterEqual(ANIMATION_INTERVAL_MS, ANIMATION_INTERVAL_RANGE_MS[0])
        self.assertLessEqual(ANIMATION_INTERVAL_MS, ANIMATION_INTERVAL_RANGE_MS[1])
        anim = self._anim()
        self.assertEqual(anim.interval_ms, ANIMATION_INTERVAL_MS)
        self.assertEqual(anim._timer.interval(), ANIMATION_INTERVAL_MS)
        self.assertFalse(anim.is_running())
        anim.start()
        self.assertTrue(anim.is_running())
        anim.start()  # 重复 start 不报错
        self.assertTrue(anim.is_running())
        anim.stop()
        self.assertFalse(anim.is_running())

    def test_frame_interval_lasts_longer_than_crossfade(self):
        # 回归：帧间隔曾为 130ms，短于 150ms 交叉溶解 → 上一帧没淡完就切下一帧，出现忽闪。
        # 2026-12-26 二轮：220ms 仍嫌快，再加到 320ms（≥ 2×淡出时间，淡完还能停一会）。
        from ui.pet_view import CROSSFADE_SECONDS
        interval_seconds = ANIMATION_INTERVAL_MS / 1000.0
        self.assertGreaterEqual(interval_seconds, CROSSFADE_SECONDS + 0.05)
        self.assertGreaterEqual(interval_seconds, 2.0 * CROSSFADE_SECONDS)
        self.assertGreaterEqual(ANIMATION_INTERVAL_RANGE_MS[0] / 1000.0, CROSSFADE_SECONDS)
        anim = self._anim()
        self.assertGreaterEqual(anim._timer.interval() / 1000.0, 2.0 * CROSSFADE_SECONDS)

    def test_click_reaction_clips_are_not_a_flash(self):
        # 2026-12-26 二轮：所有反应 clip 再放慢约 45%（320ms/帧）。
        interval = ANIMATION_INTERVAL_MS / 1000.0
        for form in ("human", "chibi"):
            clips = FORM_CLIPS[form]
            for name in ("jump", "fall", "yawn"):
                with self.subTest(form=form, clip=name):
                    self.assertGreaterEqual(clips[name].total_ticks * interval, 0.95)
            # 打哈欠不能一闪而过：总时长 2.56s，并在最大张口（yawn_02）停 4 拍。
            yawn = clips["yawn"]
            self.assertGreaterEqual(yawn.total_ticks * interval, 2.4)
            self.assertEqual(yawn.frames.count("yawn_02"), 4)
            self.assertEqual(yawn.frames[0], "yawn_01")
            self.assertEqual(
                yawn.frames,
                (
                    "yawn_01", "yawn_02", "yawn_02", "yawn_02",
                    "yawn_02", "yawn_01", "yawn_01", "yawn_01",
                ),
            )
            # 单帧姿态停留约 2.2–3.0s（上一轮 1.5–2.1s 仍偏快）。
            for name in ("sit", "chinrest", "hairfix", "stretch", "tiptoe", "perch"):
                with self.subTest(form=form, clip=name):
                    self.assertGreaterEqual(clips[name].total_ticks * interval, 2.2)
                    self.assertLessEqual(clips[name].total_ticks * interval, 3.0)

    def test_every_clip_frame_exists_in_assets_or_pending_staging(self):
        """clip 只能引用真实素材：已落库的在 assets；本轮待验收的在暂存区 _cut.png。"""
        store = SpriteStore()
        for form, clips in FORM_CLIPS.items():
            for name, clip in clips.items():
                for frame in clip.frames:
                    with self.subTest(form=form, clip=name, frame=frame):
                        if _frame_in_assets(form, frame):
                            pixmap = store.get(form, frame)
                            self.assertIsNotNone(pixmap)
                            self.assertFalse(pixmap.isNull())
                        else:
                            # 新键尚未验收落库：暂存区必须有 _cut.png；运行时缺帧回退 normal 不崩。
                            self.assertTrue(
                                _frame_in_staging(form, frame), (form, name, frame)
                            )
                            self.assertIsNone(store.get(form, frame))
                            fallback = store.get_or_fallback(form, frame)
                            self.assertIsNotNone(fallback)
                            self.assertFalse(fallback.isNull())
                            self.assertEqual(
                                fallback.cacheKey(), store.get(form, "normal").cacheKey()
                            )
                self.assertEqual(clip.total_ticks, len(clip.frames) * clip.cycles)
        # 拖拽回退帧 DRAG_KEY 必须存在于在册形态的素材里。
        for form in ("human", "chibi"):
            pix = store.get(form, DRAG_KEY)
            self.assertIsNotNone(pix, (form, DRAG_KEY))
            self.assertFalse(pix.isNull())

    def test_request_plays_frames_then_returns_to_base(self):
        anim = self._anim()
        # 无动作时返回 base。
        self.assertEqual(anim.resolve("normal", form="chibi"), "normal")
        self.assertTrue(anim.request("jump", "normal"))
        self.assertEqual(anim.active_clip_name, "jump")
        self.assertEqual(anim.resolve("normal", form="chibi"), "jump_01")
        anim._advance()
        self.assertEqual(anim.resolve("normal", form="chibi"), "jump_02")
        anim._advance()
        self.assertEqual(anim.resolve("normal", form="chibi"), "jump_03")
        anim._advance()
        # 人形态/Q版 jump 已扩为 4 帧（新增 jump_04）。
        self.assertEqual(anim.resolve("normal", form="chibi"), "jump_04")
        anim._advance()  # 四帧播完
        self.assertIsNone(anim.active_clip_name)
        self.assertEqual(anim.resolve("normal", form="chibi"), "normal")
        # 可再次请求。
        self.assertTrue(anim.request("jump", "normal"))
        self.assertEqual(anim.resolve("normal", form="chibi"), "jump_01")

    def test_play_uses_current_base(self):
        anim = self._anim()
        anim.resolve("happy", form="chibi")
        self.assertTrue(anim.play("jump"))
        # play 绑定当前 base=happy，base 不变时不被打断。
        self.assertEqual(anim.resolve("happy", form="chibi"), "jump_01")

    def test_base_change_interrupts_clip(self):
        anim = self._anim()
        anim.request("jump", "normal")
        self.assertEqual(anim.resolve("normal", form="chibi"), "jump_01")
        # base 变为更高优先级状态：立即中断并显示新 base。
        self.assertEqual(anim.resolve("sleep", form="chibi"), "sleep")
        self.assertIsNone(anim.active_clip_name)

    def test_dragging_interrupts_clip_and_returns_drag_fallback(self):
        # 拖拽时不再播任何挣扎帧：打断旧 clip，返回兜底腾空帧；held 单帧由调用方负责。
        for form in ("human", "chibi"):
            anim = self._anim()
            anim.resolve("normal", form=form)
            self.assertTrue(anim.request("jump", "normal"))
            self.assertEqual(anim.resolve("normal", form=form), "jump_01")
            self.assertEqual(
                anim.resolve("normal", form=form, dragging=True), DRAG_KEY
            )
            self.assertIsNone(anim.active_clip_name)
            # 拖拽结束后回到正常 base 逻辑。
            self.assertEqual(anim.resolve("fly_r", form=form), "fly_r")
            self.assertIsNone(anim.active_clip_name)

    def test_struggle_clip_is_gone(self):
        # 旧的 struggle_01~03 三帧挣扎已废弃：clip 表与素材里都不再存在。
        for form in FORM_CLIPS:
            with self.subTest(form=form):
                self.assertNotIn("struggle", FORM_CLIPS[form])
                anim = self._anim()
                anim.resolve("normal", form=form)
                self.assertFalse(anim.request("struggle", "normal"))

    def test_form_switch_and_reset_clear_clip(self):
        anim = self._anim()
        anim.resolve("normal", form="human")
        anim.request("jump", "normal")
        self.assertEqual(anim.resolve("normal", form="human"), "jump_01")
        # 切到另一个形态：旧形态的动作被清掉。
        self.assertEqual(anim.resolve("normal", form="chibi"), "normal")
        self.assertIsNone(anim.active_clip_name)
        # 下线形态按非法值处理，回退默认形态且不抛异常。
        self.assertEqual(anim.resolve("normal", form="wolf"), "normal")
        self.assertEqual(anim.form, "chibi")

        anim.request("jump", "normal")
        anim.reset()
        self.assertIsNone(anim.active_clip_name)

    def test_unknown_clip_and_form_are_safe(self):
        anim = self._anim()
        self.assertFalse(anim.request("no_such_clip", "normal"))
        # 非法形态回退默认，不抛异常。
        self.assertEqual(anim.resolve("happy", form="no_such_form"), "happy")
        self.assertEqual(anim.form, "chibi")

    def test_old_loop_typing_clip_is_gone(self):
        # 旧的固定 130ms 循环 typing clip 已删除，改由事件驱动 TypingMotion 接管。
        for form in FORM_CLIPS:
            with self.subTest(form=form):
                self.assertNotIn("typing", FORM_CLIPS[form])
                anim = self._anim()
                anim.resolve("normal", form=form)
                self.assertFalse(anim.request("typing", "normal"))
                self.assertIsNone(anim.active_clip_name)

    def test_typing_keys_map_to_four_new_frames(self):
        self.assertEqual(
            TYPING_FRAME_KEYS,
            {"rest": "type_rest", "right": "type_r", "left": "type_l", "mouse": "mouse"},
        )
        self.assertEqual(
            (TYPING_REST_KEY, TYPING_RIGHT_KEY, TYPING_LEFT_KEY, TYPING_MOUSE_KEY),
            ("type_rest", "type_r", "type_l", "mouse"),
        )

    def test_walk_clip_removed_and_new_clips_wired(self):
        # 走路方案已废弃：三形态都不再有 walk clip，也不存在 walk_01/walk_02 帧。
        for form in FORM_CLIPS:
            with self.subTest(form=form):
                self.assertNotIn("walk", FORM_CLIPS[form])
        for form in ("human", "chibi"):
            clips = FORM_CLIPS[form]
            self.assertEqual(
                clips["jump"].frames, ("jump_01", "jump_02", "jump_03", "jump_04")
            )
            self.assertEqual(clips["fall"].frames, FALL_KEYS)
            self.assertEqual(clips["perch"].frames, PERCH_KEYS)
            self.assertNotIn("struggle", clips)
        # 白狼已下线，不再出现在 clip 表里。
        self.assertNotIn("wolf", FORM_CLIPS)
        # 漫游 fly 帧由 autonomy 直接输出（不是 clip）；使用的必须是新键。
        self.assertEqual(FLY_KEYS, ("fly_r", "fly_l"))
        self.assertEqual(FALL_KEYS, ("fall_01", "fall_02", "fall_03"))
        self.assertEqual(PERCH_KEYS, ("perch",))
        anim = self._anim()
        anim.resolve("normal", form="human")
        self.assertTrue(anim.request("fall", "normal"))
        self.assertEqual(anim.current_override, "fall_01")
        anim._advance()
        self.assertEqual(anim.current_override, "fall_02")
        anim._advance()
        self.assertEqual(anim.current_override, "fall_03")
        anim._advance()
        self.assertIsNone(anim.active_clip_name)

    def test_clear_clip_keeps_form_and_sync_form(self):
        anim = self._anim()
        # 同步到人形态并启动一个普通多帧动作。
        anim.sync_form("human")
        self.assertEqual(anim.form, "human")
        self.assertTrue(anim.request("jump", "normal"))
        # 空闲静止：clear_clip 只清动作，不把形态打回默认 chibi。
        anim.clear_clip()
        self.assertIsNone(anim.active_clip_name)
        self.assertEqual(anim.form, "human")
        # 因此再次请求时仍能正常启动（回归 reset 导致的形态丢失 bug）。
        self.assertTrue(anim.request("jump", "normal"))
        self.assertEqual(anim.active_clip_name, "jump")
        # sync_form 切到其它形态会清掉旧动作。
        anim.sync_form("chibi")
        self.assertEqual(anim.form, "chibi")
        self.assertIsNone(anim.active_clip_name)
        # 非法形态（含已下线的 wolf）被忽略，不抛异常。
        anim.sync_form("no_such_form")
        anim.sync_form("wolf")
        self.assertEqual(anim.form, "chibi")


class TypingMotionTests(unittest.TestCase):
    """事件驱动四帧：真实击键左右分区、0.32s 节拍/驻留、连打限速、鼠标待命/点击/优先级。"""

    def test_rest_frame_when_no_keyboard_or_mouse_activity(self):
        motion = TypingMotion()
        self.assertEqual(motion.pose(), "rest")
        self.assertEqual(motion.frame_key(), "type_rest")
        motion.tick(1.0)
        self.assertEqual(motion.frame_key(), "type_rest")
        self.assertFalse(motion.mouse_pressed)

    def test_key_zones_choose_right_or_left_hand_frame(self):
        # 屏幕左半区（A/Q/W...）→ 角色右手 type_r；右半区（L/O/P...）→ 角色左手 type_l。
        self.assertEqual(hand_for_key("A"), "right")
        self.assertEqual(hand_for_key("Q"), "right")
        self.assertEqual(hand_for_key("L"), "left")
        self.assertEqual(hand_for_key("P"), "left")
        self.assertEqual(hand_for_key("Enter"), "left")
        self.assertEqual(hand_for_key("F13"), "")
        motion = TypingMotion()
        motion.on_key_press("A")
        self.assertEqual(motion.frame_key(), "type_r")
        motion.on_key_up("A")
        motion.tick(TYPING_TAP_HOLD_SECONDS + 0.001)
        motion.on_key_press("L")
        self.assertEqual(motion.frame_key(), "type_l")
        motion.on_key_up("L")
        motion.tick(TYPING_TAP_HOLD_SECONDS + 0.001)
        self.assertEqual(motion.frame_key(), "type_rest")

    def test_key_without_zone_alternates_by_keystroke(self):
        motion = TypingMotion()
        motion.on_key_press("F13", use_zone=False)
        self.assertEqual(motion.frame_key(), "type_r")
        motion.on_key_up("F13")
        motion.tick(TYPING_TAP_HOLD_SECONDS + 0.001)
        motion.on_key_press("F14", use_zone=False)
        self.assertEqual(motion.frame_key(), "type_l")
        motion.on_key_up("F14")
        motion.tick(TYPING_TAP_HOLD_SECONDS + 0.001)
        motion.on_key_press("F15", use_zone=False)
        self.assertEqual(motion.frame_key(), "type_r")

    def test_privacy_mode_does_not_map_key_zone_only_alternates(self):
        motion = TypingMotion()
        # 即使拿到的是右半区键 L，隐私模式也不按键位分区映射，只按击键次数交替。
        motion.on_key_press("L", use_zone=False)
        self.assertEqual(motion.frame_key(), "type_r")
        motion.on_key_up("L")
        motion.tick(TYPING_TAP_HOLD_SECONDS + 0.001)
        motion.on_key_press("L", use_zone=False)
        self.assertEqual(motion.frame_key(), "type_l")

    def test_each_keystroke_holds_about_320ms_then_returns_to_rest(self):
        from ui.pet_view import CROSSFADE_SECONDS
        # 2026-12-26 三轮：0.20→0.32s。抬手帧必须长于 150ms 交叉溶解，还要留足停留。
        self.assertAlmostEqual(TYPING_TAP_HOLD_SECONDS, 0.32)
        self.assertGreaterEqual(TYPING_TAP_HOLD_SECONDS, CROSSFADE_SECONDS + 0.15)
        motion = TypingMotion()
        motion.on_key_press("A")
        self.assertEqual(motion.frame_key(), "type_r")
        motion.tick(0.16)
        self.assertEqual(motion.frame_key(), "type_r")
        motion.on_key_up("A")
        motion.tick(0.10)
        self.assertEqual(motion.frame_key(), "type_r")  # 累计 0.26s：刚松开仍保留最低驻留
        motion.tick(0.07)
        self.assertEqual(motion.frame_key(), "type_rest")

    def test_rapid_keystrokes_are_throttled_to_one_hand_switch_per_beat(self):
        motion = TypingMotion()
        motion.on_key_press("A")  # 第一拍：左半区 → 画面右手
        motion.on_key_up("A")
        self.assertEqual(motion.frame_key(), "type_r")

        # 才过 0.08s 又按另一侧：不能立刻翻成 type_l，只排队等这一拍走完。
        motion.tick(0.08)
        motion.on_key_press("L")
        motion.on_key_up("L")
        self.assertEqual(motion.frame_key(), "type_r")
        motion.tick(0.10)
        self.assertEqual(motion.frame_key(), "type_r")

        # 累计满 0.32s：这一拍结束才切到排队的左手，并重新获得完整驻留。
        motion.tick(0.14)
        self.assertEqual(motion.frame_key(), "type_l")

        # 新一拍内连续快敲三下（右、左、右）：当前拍的左手保持不动，只更新排队手势。
        for key in ("A", "L", "A"):
            motion.on_key_press(key)
            motion.on_key_up(key)
            motion.tick(0.05)
            self.assertEqual(motion.frame_key(), "type_l")
        # 到点后切到排队的最后一只右手。
        motion.tick(0.18)
        self.assertEqual(motion.frame_key(), "type_r")

    def test_key_held_longer_stays_raised_until_release_and_repeat_is_ignored(self):
        motion = TypingMotion()
        motion.on_key_press("L")
        self.assertEqual(motion.frame_key(), "type_l")
        motion.tick(0.5)
        self.assertEqual(motion.frame_key(), "type_l")  # 仍按住：保持抬手帧
        motion.on_key_press("L")  # 长按自动重复，不重新触发/不换手
        self.assertEqual(motion.frame_key(), "type_l")
        motion.on_key_up("L")
        self.assertEqual(motion.frame_key(), "type_rest")
        motion.on_key_press("L")  # 松开后的下一次击键才是新的一次
        self.assertEqual(motion.frame_key(), "type_l")

    def test_mouse_move_switches_to_mouse_frame_then_rest_after_idle(self):
        self.assertGreater(TYPING_MOUSE_HOLD_SECONDS, 0.1)
        motion = TypingMotion()
        motion.on_mouse_move()
        self.assertEqual(motion.frame_key(), "mouse")
        motion.tick(TYPING_MOUSE_HOLD_SECONDS - 0.02)
        self.assertEqual(motion.frame_key(), "mouse")
        motion.tick(0.03)
        self.assertEqual(motion.frame_key(), "type_rest")
        # 新的鼠标移动会重新进入待命帧。
        motion.on_mouse_move()
        self.assertEqual(motion.frame_key(), "mouse")

    def test_mouse_left_press_sets_pressed_flag_and_release_clears_immediately(self):
        motion = TypingMotion()
        motion.on_mouse_button(True)
        self.assertEqual(motion.frame_key(), "mouse")
        self.assertTrue(motion.mouse_pressed)
        motion.tick(0.2)
        self.assertTrue(motion.mouse_pressed)  # 左键仍按住
        motion.on_mouse_button(False)
        self.assertFalse(motion.mouse_pressed)  # 松开立即回弹
        self.assertEqual(motion.frame_key(), "mouse")  # 鼠标仍处于待命保持时间
        motion.tick(TYPING_MOUSE_HOLD_SECONDS)
        self.assertEqual(motion.frame_key(), "type_rest")

    def test_mouse_frame_has_priority_when_keyboard_and_mouse_both_active(self):
        motion = TypingMotion()
        motion.on_mouse_move()
        motion.on_key_press("A")
        self.assertEqual(motion.frame_key(), "mouse")
        motion.tick(0.02)
        self.assertEqual(motion.frame_key(), "mouse")
        motion.on_mouse_button(True)
        self.assertEqual(motion.frame_key(), "mouse")
        self.assertTrue(motion.mouse_pressed)
        motion.on_key_up("A")
        motion.on_mouse_button(False)
        motion.tick(TYPING_MOUSE_HOLD_SECONDS + 0.1)
        self.assertEqual(motion.frame_key(), "type_rest")

    def test_reset_clears_everything(self):
        motion = TypingMotion()
        motion.on_mouse_move()
        motion.on_key_press("A")
        motion.on_mouse_button(True)
        motion.reset()
        self.assertEqual(motion.frame_key(), "type_rest")
        self.assertFalse(motion.mouse_pressed)
        self.assertFalse(motion.mouse_active)
        self.assertFalse(motion.tap_active)


if __name__ == "__main__":
    unittest.main()
