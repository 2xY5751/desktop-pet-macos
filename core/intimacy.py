# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""亲密度系统：浮点存储（0.5 步进）、增长/下降规则、区间计数与解锁。

所有时间规则都只依赖真实时间戳差值，可在程序关闭期间由下次打开结算；
测试可传入任意虚拟时间戳（now）来验证区间切换、每日上限、周期清零等。
"""
from __future__ import annotations

from datetime import datetime

from .profanity import contains_profanity
from .rules import RuleBook

INTIMACY_MIN = 0.0
INTIMACY_MAX = 100.0

DAY_SECONDS = 86400
WEEK_DAYS = 7
MONTH_DAYS = 30

DIALOGUE_STEP = 100
INTERACTION_STEP = 100
ACTIVE_STREAK_STEP = 10
HIGH_INTERACTION_STEP = 10000
HIGH_CYCLE_DAYS = 30

WEEK_PENALTY = 1.0
MONTH_PENALTY = 10.0
PROFANITY_PENALTY = 0.5

BAND_LOW = "low"          # 0 <= x < 50
BAND_MID = "mid"          # 50 <= x < 60
BAND_MEDIUM = "medium"    # 60 <= x < 80
BAND_HIGH = "high"        # 80 <= x < 90
BAND_TOP = "top"          # 90 <= x < 100
BAND_MAX = "max"          # x >= 100


def default_intimacy_stats() -> dict:
    return {
        "dialogue_total": 0,
        "interaction_total": 0,
        "dialogue_count_lt50": 0,
        "interaction_count_lt60": 0,
        "interaction_growth_day": 0,
        "high_interaction_count": 0,
        "high_cycle_days": 0,
        "active_streak_days": 0,
        "inactive_days": 0,
        "inactive_weeks_applied": 0,
        "inactive_30_applied": False,
        "last_use_time": 0,
        "last_active_day": 0,
    }


def quantize_intimacy(value) -> float:
    """把亲密度规范到 [0,100] 的 0.5 步进浮点数。"""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = 0.0
    if number != number:  # NaN
        number = 0.0
    number = max(INTIMACY_MIN, min(INTIMACY_MAX, number))
    return round(number * 2.0) / 2.0


def day_ordinal(timestamp: int) -> int:
    """Unix 时间戳对应的本地自然日序号（用于“自然日/连续活跃”判断）。"""
    try:
        ts = float(timestamp)
    except (TypeError, ValueError, OverflowError):
        return 0
    try:
        return datetime.fromtimestamp(ts).date().toordinal()
    except (OverflowError, OSError, ValueError):
        return 0


def band_of(value) -> str:
    number = quantize_intimacy(value)
    if number < 50:
        return BAND_LOW
    if number < 60:
        return BAND_MID
    if number < 80:
        return BAND_MEDIUM
    if number < 90:
        return BAND_HIGH
    if number < 100:
        return BAND_TOP
    return BAND_MAX


def _as_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


class IntimacySystem:
    """操作 pet_save 中的 intimacy / intimacy_stats / rules。"""

    def __init__(self, save: dict, rule_book: RuleBook | None = None):
        if not isinstance(save, dict):
            raise TypeError("save 必须是字典")
        intimacy = save.get("intimacy")
        stats = save.get("intimacy_stats")
        if not isinstance(intimacy, dict):
            intimacy = {"current": 0.0, "max_ever": 0.0}
            save["intimacy"] = intimacy
        if not isinstance(stats, dict):
            stats = default_intimacy_stats()
            save["intimacy_stats"] = stats
        self._save = save
        self._intimacy = intimacy
        self._stats = stats
        self._rules = rule_book or RuleBook(save)
        self._last_zero_time: int | None = None

    # ---------------- 读取 ----------------
    @property
    def current(self) -> float:
        return quantize_intimacy(self._intimacy.get("current", 0.0))

    @property
    def max_ever(self) -> float:
        return quantize_intimacy(self._intimacy.get("max_ever", 0.0))

    @property
    def band(self) -> str:
        return band_of(self.current)

    @property
    def last_zero_time(self) -> int | None:
        """最近一次 settle 时亲密度跨到 0 的历史时刻（供生命系统衔接）。"""
        return self._last_zero_time

    def stats_snapshot(self) -> dict:
        return {
            key: self._stats.get(key)
            for key in default_intimacy_stats()
        }

    # ---------------- 容错 ----------------
    def normalize(self, now: int | None = None) -> "IntimacySystem":
        intimacy = self._intimacy
        current = quantize_intimacy(intimacy.get("current", 0.0))
        max_ever = quantize_intimacy(intimacy.get("max_ever", 0.0))
        if max_ever < current:
            max_ever = current
        intimacy["current"] = current
        intimacy["max_ever"] = max_ever

        defaults = default_intimacy_stats()
        stats = self._stats
        for key, value in defaults.items():
            if key not in stats:
                stats[key] = value
        int_fields = (
            "dialogue_total", "interaction_total", "dialogue_count_lt50",
            "interaction_count_lt60", "interaction_growth_day",
            "high_interaction_count", "high_cycle_days", "active_streak_days",
            "inactive_days", "inactive_weeks_applied", "last_use_time",
            "last_active_day",
        )
        for key in int_fields:
            stats[key] = max(0, _as_int(stats.get(key), 0))
        stats["inactive_30_applied"] = bool(stats.get("inactive_30_applied", False))

        # 区间专属计数器只在该区间内有效。
        band = self.band
        if band != BAND_HIGH:
            stats["high_interaction_count"] = 0
        if band != BAND_TOP:
            stats["high_cycle_days"] = 0

        if now is not None:
            now = int(now)
            today = day_ordinal(now)
            last_use = _as_int(stats.get("last_use_time"), 0)
            if last_use <= 0 or last_use > now:
                stats["last_use_time"] = now
                stats["inactive_days"] = 0
                stats["inactive_weeks_applied"] = 0
                stats["inactive_30_applied"] = False
            if _as_int(stats.get("last_active_day"), 0) > today:
                stats["last_active_day"] = 0
                stats["active_streak_days"] = 0
                stats["high_cycle_days"] = 0
        return self

    # ---------------- 时间结算 ----------------
    def settle(self, now: int) -> list[str]:
        """按现实时间结算未使用惩罚；返回本次新解锁的规则 ID。

        说明：last_zero_time 会在亲密度从正数跨到 0 时被设置为发生时刻
        （7 天/30 天事件的时间戳），生命系统可据此从该时刻开始结算健康。
        """
        now = int(now)
        self._last_zero_time = None
        triggered: list[str] = []
        stats = self._stats
        last_use = _as_int(stats.get("last_use_time"), 0)
        if last_use <= 0 or last_use > now:
            stats["last_use_time"] = now
            stats["inactive_days"] = 0
            stats["inactive_weeks_applied"] = 0
            stats["inactive_30_applied"] = False
            self._reset_streaks_for_gap(now)
            return triggered

        self._reset_streaks_for_gap(now)

        elapsed = now - last_use
        days = int(elapsed // DAY_SECONDS)
        stats["inactive_days"] = max(0, days)

        applied_weeks = _as_int(stats.get("inactive_weeks_applied"), 0)
        total_weeks = days // WEEK_DAYS
        events: list[tuple[int, str, int]] = []
        for week in range(applied_weeks + 1, total_weeks + 1):
            events.append((week * WEEK_DAYS, "week", week))
        if days >= MONTH_DAYS and not bool(stats.get("inactive_30_applied", False)):
            events.append((MONTH_DAYS, "month", 0))
        events.sort(key=lambda item: item[0])

        for day_offset, kind, week_index in events:
            event_time = last_use + day_offset * DAY_SECONDS
            before = self.current
            if kind == "week":
                stats["inactive_weeks_applied"] = week_index
                self._apply_delta(-WEEK_PENALTY)
                self._unlock("decline_unused_7", triggered)
            else:
                stats["inactive_30_applied"] = True
                self._apply_delta(-MONTH_PENALTY)
                self._unlock("decline_unused_30", triggered)
            if before > 0.0 and self.current <= 0.0 and self._last_zero_time is None:
                self._last_zero_time = int(event_time)
        return triggered

    # ---------------- 事件记录 ----------------
    def record_dialogue(self, now: int, text: str) -> list[str]:
        """一条有效对话（非空文本；脏话仍计入句数并触发扣分）。"""
        now = int(now)
        triggered = self.settle(now)
        self._mark_use(now)
        profane = contains_profanity(text)
        self._process_active_day(now, triggered, negative=profane)

        self._stats["dialogue_total"] += 1

        if self.band == BAND_LOW:
            self._stats["dialogue_count_lt50"] += 1
            if self._stats["dialogue_count_lt50"] >= DIALOGUE_STEP:
                self._stats["dialogue_count_lt50"] -= DIALOGUE_STEP
                self._apply_delta(1.0)
                self._unlock("growth_dialogue_100", triggered)

        if profane:
            band_before = self.band
            self._apply_delta(-PROFANITY_PENALTY)
            if band_before == BAND_TOP:
                self._stats["high_cycle_days"] = 0
            self._unlock("decline_profanity", triggered)
        return triggered

    def record_interaction(self, now: int) -> list[str]:
        """一次有效互动（点击/双击/拖拽结束等）。"""
        now = int(now)
        triggered = self.settle(now)
        self._mark_use(now)
        self._process_active_day(now, triggered)

        self._stats["interaction_total"] += 1
        band = self.band
        today = day_ordinal(now)
        if band in (BAND_LOW, BAND_MID):
            self._stats["interaction_count_lt60"] += 1
            if (
                self._stats["interaction_count_lt60"] >= INTERACTION_STEP
                and _as_int(self._stats.get("interaction_growth_day"), 0) != today
            ):
                self._stats["interaction_count_lt60"] -= INTERACTION_STEP
                self._stats["interaction_growth_day"] = today
                self._apply_delta(1.0)
                self._unlock("growth_interaction_100", triggered)
        elif band == BAND_HIGH:
            self._stats["high_interaction_count"] += 1
            if self._stats["high_interaction_count"] >= HIGH_INTERACTION_STEP:
                self._stats["high_interaction_count"] -= HIGH_INTERACTION_STEP
                self._apply_delta(1.0)
                self._unlock("growth_interaction_10000", triggered)
        return triggered

    # ---------------- 内部 ----------------
    def _mark_use(self, now: int) -> None:
        self._stats["last_use_time"] = now
        self._stats["inactive_days"] = 0
        self._stats["inactive_weeks_applied"] = 0
        self._stats["inactive_30_applied"] = False

    def _reset_streaks_for_gap(self, now: int) -> None:
        today = day_ordinal(now)
        last_active = _as_int(self._stats.get("last_active_day"), 0)
        if last_active and today > last_active + 1:
            self._stats["active_streak_days"] = 0
            self._stats["high_cycle_days"] = 0

    def _process_active_day(
        self, now: int, triggered: list[str], negative: bool = False
    ) -> None:
        today = day_ordinal(now)
        last_active = _as_int(self._stats.get("last_active_day"), 0)
        if today <= last_active:
            return
        if last_active and today > last_active + 1:
            self._stats["active_streak_days"] = 0
            self._stats["high_cycle_days"] = 0

        self._stats["last_active_day"] = today
        self._stats["active_streak_days"] += 1
        band = self.band
        if band == BAND_MEDIUM and self._stats["active_streak_days"] % ACTIVE_STREAK_STEP == 0:
            # 每连续活跃满 10 天 +1（第 10/20/30... 天各触发一次）。
            self._apply_delta(1.0)
            self._unlock("growth_active_10", triggered)
        elif band == BAND_TOP:
            if negative:
                # 当天首个事件是负面内容：本周期作废，当天不计入新周期。
                self._stats["high_cycle_days"] = 0
            else:
                self._stats["high_cycle_days"] += 1
                if self._stats["high_cycle_days"] >= HIGH_CYCLE_DAYS:
                    self._stats["high_cycle_days"] -= HIGH_CYCLE_DAYS
                    self._apply_delta(1.0)
                    self._unlock("growth_active_30", triggered)

    def _apply_delta(self, delta: float) -> bool:
        old = self.current
        old_band = band_of(old)
        new = quantize_intimacy(old + delta)
        if new == old:
            return False
        self._intimacy["current"] = new
        if new > self.max_ever:
            self._intimacy["max_ever"] = new
        new_band = band_of(new)
        if new_band != old_band:
            self._on_band_change(old_band, new_band)
        return True

    def _on_band_change(self, old_band: str, new_band: str) -> None:
        stats = self._stats
        if old_band == BAND_HIGH or new_band == BAND_HIGH:
            stats["high_interaction_count"] = 0
        if old_band == BAND_TOP or new_band == BAND_TOP:
            stats["high_cycle_days"] = 0

    def _unlock(self, rule_id: str, triggered: list[str]) -> None:
        if self._rules.unlock(rule_id):
            triggered.append(rule_id)


if __name__ == "__main__":
    print("intimacy module: see tests/test_intimacy.py")
