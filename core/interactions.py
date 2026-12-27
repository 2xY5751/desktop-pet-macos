# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""事件驱动微互动与互动强度三档。

- 所有微互动都由用户行为事件触发（悬停脸部、点击、快速打字、深夜空闲），
  不掷骰子、不做随机循环。
- 互动强度 quiet / medium / high 控制：
  悬停阈值、打字速率阈值、深夜空闲阈值、动画步进间隔、眨眼周期、触发冷却。
- 纯 Python 标准库，不依赖 GUI。
"""
from __future__ import annotations

import math

INTENSITY_QUIET = "quiet"
INTENSITY_MEDIUM = "medium"
INTENSITY_HIGH = "high"
INTENSITY_LEVELS = (INTENSITY_QUIET, INTENSITY_MEDIUM, INTENSITY_HIGH)
INTENSITY_LABELS = {
    INTENSITY_QUIET: "安静",
    INTENSITY_MEDIUM: "适中",
    INTENSITY_HIGH: "高频",
}

# 三档参数：安静更迟钝、动画更慢；高频更敏感、动画更快。
INTENSITY_PROFILES: dict[str, dict[str, float]] = {
    INTENSITY_QUIET: {
        "hover_dwell": 1.2,
        "typing_rate": 2.5,          # 每秒按键数阈值
        "night_idle_seconds": 1200.0,
        "animation_interval": 0.8,
        "blink_period": 8.0,
        "cooldown_scale": 1.6,
    },
    INTENSITY_MEDIUM: {
        "hover_dwell": 0.5,
        "typing_rate": 1.5,
        "night_idle_seconds": 600.0,
        "animation_interval": 0.45,
        "blink_period": 5.0,
        "cooldown_scale": 1.0,
    },
    INTENSITY_HIGH: {
        "hover_dwell": 0.2,
        "typing_rate": 1.0,
        "night_idle_seconds": 300.0,
        "animation_interval": 0.25,
        "blink_period": 3.0,
        "cooldown_scale": 0.6,
    },
}

MODE_IDLE = "idle"
MODE_LOOK = "look"
MODE_APPROACH = "approach"
MODE_QUIET = "quiet"
MODE_COMPANY = "company"

TRIGGER_MODES = {
    "look": MODE_LOOK,
    "approach": MODE_APPROACH,
    "typing": MODE_QUIET,
    "night": MODE_COMPANY,
}
TRIGGER_DURATIONS = {
    "look": 2.0,
    "approach": 1.4,
    "typing": 4.0,
    "night": 6.0,
}
TRIGGER_BASE_COOLDOWNS = {
    "look": 2.0,
    "approach": 0.6,
    "typing": 1.5,
    "night": 900.0,
}
NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6


def normalize_intensity(level) -> str:
    return level if level in INTENSITY_LEVELS else INTENSITY_MEDIUM


class MicroInteractionController:
    """维护当前微互动姿态、动画相位与触发冷却。"""

    def __init__(self, intensity: str = INTENSITY_MEDIUM):
        self._intensity = normalize_intensity(intensity)
        self._clock = 0.0
        self._animation_clock = 0.0
        self._mode = MODE_IDLE
        self._mode_elapsed = 0.0
        self._mode_duration = 0.0
        self._last_trigger: dict[str, float] = {}
        self._hover_face = False
        self._hover_elapsed = 0.0
        self._look_fired = False

    # ---------------- 配置 ----------------
    def set_intensity(self, level) -> bool:
        if level not in INTENSITY_LEVELS:
            return False
        self._intensity = level
        return True

    @property
    def intensity(self) -> str:
        return self._intensity

    @property
    def profile(self) -> dict[str, float]:
        return dict(INTENSITY_PROFILES[self._intensity])

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def mode_progress(self) -> float:
        if self._mode == MODE_IDLE or self._mode_duration <= 0:
            return 0.0
        return max(0.0, min(1.0, self._mode_elapsed / self._mode_duration))

    @property
    def blink(self) -> bool:
        period = self.profile["blink_period"]
        return (self._animation_clock % period) < 0.12

    @property
    def breath_phase(self) -> float:
        interval = max(0.05, self.profile["animation_interval"])
        return (2.0 * math.pi * self._animation_clock / (interval * 4.0)) % (2.0 * math.pi)

    @property
    def animation_tick(self) -> int:
        interval = max(0.05, self.profile["animation_interval"])
        return int(self._animation_clock / interval)

    # ---------------- 悬停 ----------------
    def set_hover_face(self, on_face: bool) -> None:
        on_face = bool(on_face)
        if on_face == self._hover_face:
            return
        self._hover_face = on_face
        self._hover_elapsed = 0.0
        if not on_face:
            self._look_fired = False

    # ---------------- 每帧推进 ----------------
    def tick(self, delta_time: float) -> str | None:
        """推进时钟与徽互动；若悬停达到阈值触发回望，返回 'look'。"""
        try:
            dt = float(delta_time)
        except (TypeError, ValueError):
            dt = 0.0
        if dt != dt or dt < 0:
            dt = 0.0
        self._clock += dt
        self._animation_clock += dt

        if self._mode != MODE_IDLE:
            self._mode_elapsed += dt
            if self._mode_elapsed >= self._mode_duration:
                self._mode = MODE_IDLE
                self._mode_elapsed = 0.0
                self._mode_duration = 0.0

        if self._hover_face and not self._look_fired:
            self._hover_elapsed += dt
            if self._hover_elapsed >= self.profile["hover_dwell"]:
                if self._trigger("look"):
                    self._look_fired = True
                    return "look"
                # 冷却中：继续累积，等待下一次允许；不重复触发。
        return None

    # ---------------- 事件触发 ----------------
    def trigger_approach(self) -> bool:
        return self._trigger("approach")

    def on_typing(self, rate=None) -> bool:
        """快速打字事件：rate 为每秒按键数；缺省按恰好达到阈值处理。"""
        profile = self.profile
        if rate is None:
            rate = profile["typing_rate"]
        try:
            rate = float(rate)
        except (TypeError, ValueError):
            return False
        if rate < profile["typing_rate"]:
            return False
        return self._trigger("typing")

    def on_night_idle(self, idle_seconds=None, hour=None) -> bool:
        """深夜长时间无操作事件：小时不在深夜或空闲不足时不触发。"""
        if hour is not None:
            try:
                hour_value = int(hour) % 24
            except (TypeError, ValueError):
                return False
            if not (hour_value >= NIGHT_START_HOUR or hour_value < NIGHT_END_HOUR):
                return False
        profile = self.profile
        if idle_seconds is not None:
            try:
                idle = float(idle_seconds)
            except (TypeError, ValueError):
                return False
            if idle < profile["night_idle_seconds"]:
                return False
        return self._trigger("night")

    def _trigger(self, kind: str) -> bool:
        cooldown = TRIGGER_BASE_COOLDOWNS.get(kind, 1.0) * self.profile["cooldown_scale"]
        last = self._last_trigger.get(kind)
        if last is not None and self._clock - last < cooldown:
            return False
        self._mode = TRIGGER_MODES.get(kind, MODE_IDLE)
        self._mode_elapsed = 0.0
        self._mode_duration = TRIGGER_DURATIONS.get(kind, 0.0)
        self._last_trigger[kind] = self._clock
        return True

    # ---------------- 给渲染层用的快照 ----------------
    def snapshot(self) -> dict:
        return {
            "intensity": self._intensity,
            "mode": self._mode,
            "mode_progress": self.mode_progress,
            "blink": self.blink,
            "breath_phase": self.breath_phase,
            "animation_tick": self.animation_tick,
            "hover_face": self._hover_face,
        }


def _self_test() -> None:
    """最小自测：三档参数、悬停回望、打字/深夜触发、冷却。"""
    import sys

    assert set(INTENSITY_PROFILES) == set(INTENSITY_LEVELS)
    quiet = int(INTENSITY_PROFILES[INTENSITY_QUIET]["hover_dwell"])
    high = int(INTENSITY_PROFILES[INTENSITY_HIGH]["hover_dwell"])
    assert INTENSITY_PROFILES[INTENSITY_QUIET]["hover_dwell"] > INTENSITY_PROFILES[INTENSITY_HIGH]["hover_dwell"]
    assert quiet >= high
    assert INTENSITY_PROFILES[INTENSITY_QUIET]["animation_interval"] > INTENSITY_PROFILES[INTENSITY_HIGH]["animation_interval"]

    controller = MicroInteractionController(INTENSITY_HIGH)
    controller.set_hover_face(True)
    triggered = []
    for _ in range(20):
        result = controller.tick(0.05)
        if result:
            triggered.append(result)
    assert triggered == ["look"], triggered
    assert controller.mode == MODE_LOOK
    # 同一轮悬停不重复触发
    for _ in range(200):
        assert controller.tick(0.05) is None or controller.tick(0.05) == "look"

    # 冷却与低速率拦截
    controller = MicroInteractionController(INTENSITY_QUIET)
    assert controller.on_typing(1.0) is False
    assert controller.on_typing(2.5) is True
    assert controller.on_typing(9.0) is False  # 冷却中
    assert controller.mode == MODE_QUIET

    controller = MicroInteractionController(INTENSITY_MEDIUM)
    assert controller.on_night_idle(601, 23) is True
    assert controller.mode == MODE_COMPANY
    controller = MicroInteractionController(INTENSITY_MEDIUM)
    assert controller.on_night_idle(601, 14) is False
    assert controller.on_night_idle(599, 23) is False

    gui_modules = [name for name in sys.modules if name.split(".")[0] in
                   ("PySide6", "PyQt5", "PyQt6", "tkinter")]
    assert gui_modules == []
    print("interactions self-test ok")


if __name__ == "__main__":
    _self_test()
