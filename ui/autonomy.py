# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""桌宠自主行为状态机（纯逻辑）。

本模块不创建 QPixmap，也不移动窗口：它只维护状态、计时、权重、漫游目标点，
并在每次 ``tick`` 返回当前应显示的素材 key 与本帧整数像素位移。窗口夹取/落地
由 ``ui.main`` 通过 ``PetWindow.move_by`` 完成。

七个状态：idle / roam / sit / sleep / groom / type / fall。
- 状态时长每帧按 dt 推进，每次进入新状态重新随机（sleep 按昼夜区分，roam 由目标
  距离与恒速折算）；
- 白天/夜晚使用不同基础权重，近期记忆中的状态权重乘以 0.2，但不禁用；
- type 仅 human/chibi 可用，wolf 永不进入；
- 到点、睡醒、打完字按规则回 idle（或 roam 到达后的 idle/sit）。
- roam = 御剑飞行：固定 fly_r/fly_l（按水平行进方向），叠加正弦悬浮起伏；
- fall 不是权重候选，只能由 ``release_after_drag(fall=True)`` / ``begin_fall`` 进入：
  重力下坠到桌面底边（max_y），fall_01 失衡 → fall_02 下坠 → fall_03 坐倒停留后回 idle。
"""
from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# 状态与常量
# ---------------------------------------------------------------------------
STATE_IDLE = "idle"
STATE_ROAM = "roam"
STATE_SIT = "sit"
STATE_SLEEP = "sleep"
STATE_GROOM = "groom"
STATE_TYPE = "type"
STATE_FALL = "fall"
STATES: tuple[str, ...] = (
    STATE_IDLE, STATE_ROAM, STATE_SIT, STATE_SLEEP, STATE_GROOM, STATE_TYPE, STATE_FALL,
)

FORM_HUMAN = "human"
FORM_CHIBI = "chibi"
# 白狼（生物形态）已下线，素材移除后不再作为可选形态。
FORMS: tuple[str, ...] = (FORM_HUMAN, FORM_CHIBI)
TYPE_FORMS: tuple[str, ...] = (FORM_HUMAN, FORM_CHIBI)

NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6

# 白天不包含 idle（idle 由漫游到达/被打断/睡醒/打完字进入）；夜晚含 idle。
DAY_WEIGHTS: dict[str, float] = {
    STATE_ROAM: 35.0,
    STATE_SIT: 25.0,
    STATE_GROOM: 20.0,
    STATE_SLEEP: 10.0,
    STATE_TYPE: 10.0,
}
DAY_STATE_ORDER: tuple[str, ...] = (
    STATE_ROAM, STATE_SIT, STATE_GROOM, STATE_SLEEP, STATE_TYPE,
)
NIGHT_WEIGHTS: dict[str, float] = {
    STATE_SLEEP: 60.0,
    STATE_SIT: 20.0,
    STATE_IDLE: 10.0,
    STATE_ROAM: 5.0,
    STATE_GROOM: 5.0,
}
NIGHT_STATE_ORDER: tuple[str, ...] = (
    STATE_SLEEP, STATE_SIT, STATE_IDLE, STATE_ROAM, STATE_GROOM,
)
RECENT_MEMORY_SIZE: int = 3
REPEAT_PENALTY: float = 0.2

# ---------------------------------------------------------------------------
# 行为模式（面板下拉 / 语音指令切换；只改权重表，不动 core 的任何接口）
# ---------------------------------------------------------------------------
MODE_AUTO = "auto"      # 自动：沿用白天/夜晚基础权重（原有行为）
MODE_IDLE = "idle"      # 待机：原地待着，不漫游、不自主打字
MODE_PATROL = "patrol"  # 巡逻：以漫游为主，来回走
BEHAVIOR_MODES: tuple[str, ...] = (MODE_AUTO, MODE_IDLE, MODE_PATROL)
MODE_LABELS: dict[str, str] = {
    MODE_AUTO: "自动",
    MODE_IDLE: "待机",
    MODE_PATROL: "巡逻",
}
# 空表表示“沿用基础权重”；非空表直接替换权重，表里没列的状态不会被抽中。
MODE_WEIGHTS: dict[str, dict[str, float]] = {
    MODE_AUTO: {},
    MODE_IDLE: {
        STATE_IDLE: 55.0,
        STATE_SIT: 25.0,
        STATE_SLEEP: 12.0,
        STATE_GROOM: 8.0,
    },
    MODE_PATROL: {
        STATE_ROAM: 80.0,
        STATE_IDLE: 12.0,
        STATE_SIT: 6.0,
        STATE_GROOM: 2.0,
    },
}


def normalize_mode(mode) -> str:
    """把外部传入的模式名归一化；未知值回落到自动，绝不抛异常。"""
    if not isinstance(mode, str):
        return MODE_AUTO
    value = mode.strip().lower()
    return value if value in BEHAVIOR_MODES else MODE_AUTO

DURATION_RANGES: dict[str, tuple[float, float]] = {
    STATE_IDLE: (6.0, 15.0),
    STATE_SIT: (10.0, 25.0),
    STATE_GROOM: (3.0, 8.0),
    STATE_TYPE: (8.0, 20.0),
}
SLEEP_DAY_RANGE: tuple[float, float] = (20.0, 60.0)
SLEEP_NIGHT_RANGE: tuple[float, float] = (60.0, 180.0)
ROAM_SPEED_RANGE: tuple[float, float] = (40.0, 60.0)
ROAM_TIME_RANGE: tuple[float, float] = (3.0, 12.0)
# 御剑滑翔：漫游固定 fly 帧，身体沿路径平移并叠加正弦悬浮起伏。
HOVER_BOB_AMPLITUDE: float = 6.0
HOVER_BOB_PERIOD: float = 1.8   # 2026-12-26 二轮放慢：1.2 → 1.8s，悬浮更从容
# 松手坠落：受重力下坠到桌面最下方（地面 = 可用区底边减宠物高度）。
FALL_GRAVITY: float = 1000.0    # 2026-12-26 二轮放慢：1500 → 1000，下坠更缓和
FALL_TILT_SECONDS: float = 0.25  # 首帧失衡时长（原 0.18）
FALL_GROUND_HOLD: float = 0.90   # 坐倒帧停留时长后回 idle（原 0.55）
# 放慢动作切换节奏，给 150ms cross-fade 留出完成时间，避免快速连续过渡导致发闪。
TYPE_KEY_INTERVAL: float = 0.45  # 原 0.28：自主打字换手帧放慢
TYPE_SEQUENCE: tuple[str, ...] = ("type_rest", "type_r", "type_rest", "type_l")

IDLE_FIDGET_INTERVAL: tuple[float, float] = (3.5, 7.0)
IDLE_FIDGET_HOLD: tuple[float, float] = (1.8, 3.0)        # 原 (1.2, 2.4)：小动作停久一点
SIT_ACCENT_INTERVAL: tuple[float, float] = (3.5, 7.0)
SIT_ACCENT_HOLD: tuple[float, float] = (2.0, 3.2)         # 原 (1.4, 2.6)
GROOM_SWITCH_INTERVAL: tuple[float, float] = (2.6, 4.2)   # 原 (1.8, 3.2)：打理换姿势放慢

# 睡觉/醒来的哈欠节奏整体放慢（2026-12-26 二轮）。
SLEEP_YAWN_SECONDS: float = 1.2          # 原 0.8
SLEEP_LIE_IN_SECONDS: float = 1.5        # 原 1.0
SLEEP_WAKE_LIE_SECONDS: float = 1.0      # 原 0.7
SLEEP_WAKE_YAWN_SECONDS: float = 0.8     # 原 0.4
SLEEP_YAWN_FRAME_SECONDS: float = 0.6    # 入睡哈欠每帧停留（原硬编码 0.4）
SLEEP_WAKE_YAWN_FRAME_SECONDS: float = 0.4  # 醒来哈欠每帧停留（原硬编码 0.2，贴 150ms 淡出太闪）

# 各形态可用的小动作素材（均为现有 assets）。
IDLE_ACCENTS: dict[str, tuple[str, ...]] = {
    FORM_HUMAN: ("hairfix", "chinrest", "perch"),
    FORM_CHIBI: ("hairfix", "chinrest", "perch"),
}
SIT_ACCENTS: dict[str, tuple[str, ...]] = {
    FORM_HUMAN: ("chinrest", "hairfix"),
    FORM_CHIBI: ("chinrest", "hairfix"),
}
GROOM_KEYS: dict[str, tuple[str, ...]] = {
    FORM_HUMAN: ("stretch", "hairfix"),
    FORM_CHIBI: ("stretch", "hairfix"),
}


@dataclass(frozen=True)
class AutonomyOutput:
    """一次 tick 的输出：当前状态、当前素材 key、本帧整数像素位移。"""

    state: str
    key: str
    dx: int = 0
    dy: int = 0


def is_night(hour) -> bool:
    try:
        value = int(hour) % 24
    except (TypeError, ValueError, OverflowError):
        return False
    return value >= NIGHT_START_HOUR or value < NIGHT_END_HOUR


def duration_range(state: str, hour=12) -> tuple[float, float]:
    """返回状态时长范围（roam 返回折算时间 3~12s，实际按距离/速度）。"""
    if state == STATE_SLEEP:
        return SLEEP_NIGHT_RANGE if is_night(hour) else SLEEP_DAY_RANGE
    if state == STATE_ROAM:
        return ROAM_TIME_RANGE
    return DURATION_RANGES.get(state, (6.0, 15.0))


def base_weights(form: str, hour=12, mode=MODE_AUTO) -> dict[str, float]:
    """给定形态、小时与行为模式的原始候选权重（未乘近期记忆惩罚）。"""
    mode = normalize_mode(mode)
    overlay = MODE_WEIGHTS.get(mode) or {}
    if overlay:
        # 模式表直接替换权重：表里没有的状态权重为 0，不会自行进入。
        weights = {state: float(weight) for state, weight in overlay.items() if state in STATES}
    else:
        night = is_night(hour)
        weights = dict(NIGHT_WEIGHTS if night else DAY_WEIGHTS)
    if form not in TYPE_FORMS:
        weights.pop(STATE_TYPE, None)
    order = NIGHT_STATE_ORDER if is_night(hour) else DAY_STATE_ORDER
    ordered = {state: weights[state] for state in order if state in weights}
    for state, weight in weights.items():
        ordered.setdefault(state, weight)
    return ordered


def effective_weights(form: str, hour, recent=(), mode=MODE_AUTO) -> dict[str, float]:
    """基础权重 × 近期记忆惩罚（出现过的状态 ×0.2，不绝对禁止）。"""
    weights = base_weights(form, hour, mode)
    seen = set(recent or ())
    for state in weights:
        if state in seen:
            weights[state] *= REPEAT_PENALTY
    return weights


class Autonomy:
    """七状态自主行为状态机；rng 可注入随机种子用于确定性测试。"""

    def __init__(self, rng=None, hour: int = 12, mode: str = MODE_AUTO):
        self._rng = rng if rng is not None else random.Random()
        self._hour = int(hour)
        self._form = FORM_HUMAN
        self._memory: deque = deque(maxlen=RECENT_MEMORY_SIZE)
        # 行为模式：自动 / 待机 / 巡逻（面板下拉与语音指令都可切）。
        self._mode = normalize_mode(mode)

        # 屏幕可用区（left, top, width, height）与窗口尺寸。
        self._area: tuple[int, int, int, int] = (0, 0, 1920, 1080)
        self._window_size: tuple[int, int] = (200, 200)
        self._min_x, self._max_x = 0.0, 1720.0
        self._min_y, self._max_y = 0.0, 880.0
        self._bounds_dirty = True

        # 当前逻辑位置（浮点，主窗口为它的四舍五入整数）。
        self._x = 0.0
        self._y = 0.0

        self.state = ""
        self.duration = 0.0
        self.remaining = 0.0
        self._state_elapsed = 0.0
        self._key = "normal"

        # 状态内部计时/动作。
        self._accent_wait = 0.0
        self._accent_hold = 0.0
        self._groom_pool: tuple[str, ...] = ()
        self._groom_index = 0
        self._groom_timer = 0.0
        self._type_timer = 0.0

        # 漫游。
        self._target_x: int | None = None
        self._target_y: int | None = None
        self._roam_speed = 0.0
        self._roam_total = 0.0
        self._roam_elapsed = 0.0
        self._bob_y = 0.0

        # 坠落。
        self._fall_vy = 0.0
        self._fall_hold = 0.0

        self._enter_state(STATE_IDLE, form=FORM_HUMAN, hour=self._hour, record=True)

    # ------------------------------------------------------------------
    # 查询属性
    # ------------------------------------------------------------------
    @property
    def key(self) -> str:
        return self._key

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def recent_states(self) -> tuple[str, ...]:
        return tuple(self._memory)

    @property
    def memory(self) -> tuple[str, ...]:
        return tuple(self._memory)

    @property
    def position(self) -> tuple[float, float]:
        return (self._x, self._y)

    @property
    def bob_offset(self) -> int:
        """纯视觉悬浮偏移（不写进逻辑坐标），仅用于定位窗口。"""
        return int(round(self._bob_y))

    @property
    def target(self) -> tuple[int, int] | None:
        if self._target_x is None or self._target_y is None:
            return None
        return (self._target_x, self._target_y)

    @property
    def speed(self) -> float:
        return self._roam_speed

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        self._refresh_bounds()
        return (self._min_x, self._min_y, self._max_x, self._max_y)

    # ------------------------------------------------------------------
    # 环境/位置
    # ------------------------------------------------------------------
    def configure_environment(self, left, top, width, height, window_width, window_height) -> None:
        """设置屏幕可用区（已排除任务栏）与窗口尺寸，用于计算目标点边界。"""
        try:
            self._area = (int(left), int(top), int(width), int(height))
            self._window_size = (max(1, int(window_width)), max(1, int(window_height)))
        except (TypeError, ValueError, OverflowError):
            return
        self._bounds_dirty = True
        self._refresh_bounds()
        self._x = min(max(self._x, self._min_x), self._max_x)
        self._y = min(max(self._y, self._min_y), self._max_y)
        if self.state == STATE_ROAM and self.target is not None:
            tx, ty = self.target
            if not self._inside_bounds(tx, ty):
                # 环境变化把旧目标挤出边界时重新选点（同速重新折算）。
                self._start_roam(move=True)

    def sync_position(self, x, y) -> None:
        """外部移动（拖拽/重置位置/启动）后同步逻辑位置。"""
        try:
            self._x = float(x)
            self._y = float(y)
        except (TypeError, ValueError, OverflowError):
            return
        self._refresh_bounds()
        self._x = min(max(self._x, self._min_x), self._max_x)
        self._y = min(max(self._y, self._min_y), self._max_y)

    def _refresh_bounds(self) -> None:
        if not self._bounds_dirty:
            return
        left, top, width, height = self._area
        ww, wh = self._window_size
        self._min_x = float(left)
        self._min_y = float(top)
        self._max_x = float(left + max(0, width - ww))
        self._max_y = float(top + max(0, height - wh))
        self._bounds_dirty = False

    def _inside_bounds(self, x, y) -> bool:
        return self._min_x <= x <= self._max_x and self._min_y <= y <= self._max_y

    # ------------------------------------------------------------------
    # 状态切换
    # ------------------------------------------------------------------
    def weights(self, form=None, hour=None) -> dict[str, float]:
        """当前（含近期记忆惩罚与行为模式）的可选状态权重。"""
        return effective_weights(
            self._form if form is None else form,
            self._hour if hour is None else hour,
            self._memory,
            self._mode,
        )

    def set_mode(self, mode, *, form=None, hour=None) -> AutonomyOutput:
        """切换行为模式；当前状态被新模式排除时立即回 idle，不移动窗口。"""
        target = normalize_mode(mode)
        form = self._form if form is None else form
        hour = self._hour if hour is None else hour
        if target == self._mode:
            return AutonomyOutput(self.state, self._key, 0, 0)
        self._mode = target
        allowed = MODE_WEIGHTS.get(target) or {}
        if allowed and self.state not in allowed and self.state != STATE_FALL:
            self._enter_state(STATE_IDLE, form=form, hour=hour, record=True)
        return AutonomyOutput(self.state, self._key, 0, 0)

    def choose_next_state(self, form=None, hour=None) -> str:
        """按权重随机选下一个候选状态；近期状态 ×0.2 但不禁用。"""
        weights = self.weights(form, hour)
        total = sum(weights.values())
        if not weights or total <= 0:
            return STATE_IDLE
        threshold = self._rng.random() * total
        cumulative = 0.0
        last = STATE_IDLE
        for state, weight in weights.items():
            last = state
            cumulative += weight
            if threshold < cumulative:
                return state
        return last

    def _after_state_end(self, form: str, hour: int) -> str:
        """状态自然结束后的去路。"""
        if self.state in (STATE_SLEEP, STATE_TYPE):
            return STATE_IDLE
        if self.state == STATE_ROAM:
            return self._rng.choice((STATE_IDLE, STATE_SIT))
        return self.choose_next_state(form, hour)

    def _sample_duration(self, state: str, hour) -> float:
        low, high = duration_range(state, hour)
        return self._rng.uniform(low, high)

    def _enter_state(self, state: str, *, form: str, hour: int, record: bool = True) -> None:
        if state not in STATES:
            state = STATE_IDLE
        if state == STATE_TYPE and form not in TYPE_FORMS:
            state = STATE_IDLE
        # 行为模式守卫：待机模式不会进 roam/type，巡逻模式不会进 sleep/type。
        allowed = MODE_WEIGHTS.get(getattr(self, "_mode", MODE_AUTO)) or {}
        if allowed and state not in allowed and state != STATE_FALL:
            state = STATE_IDLE
        self._form = form if form in FORMS else FORM_HUMAN
        self._hour = int(hour)
        self.state = state
        self._state_elapsed = 0.0
        self._accent_wait = 0.0
        self._accent_hold = 0.0
        self._groom_timer = 0.0
        self._type_timer = 0.0
        self._target_x = None
        self._target_y = None
        self._roam_speed = 0.0
        self._roam_total = 0.0
        self._roam_elapsed = 0.0
        self._bob_y = 0.0
        if record and self._memory.maxlen:
            self._memory.append(state)

        if state == STATE_IDLE:
            self.duration = self._rng.uniform(*DURATION_RANGES[STATE_IDLE])
            self._key = "normal"
            self._accent_wait = self._rng.uniform(*IDLE_FIDGET_INTERVAL)
        elif state == STATE_SIT:
            self.duration = self._rng.uniform(*DURATION_RANGES[STATE_SIT])
            self._key = "sit"
            self._accent_wait = self._rng.uniform(*SIT_ACCENT_INTERVAL)
        elif state == STATE_SLEEP:
            self.duration = self._sample_duration(STATE_SLEEP, hour)
            self._key = "yawn_01"
        elif state == STATE_GROOM:
            self.duration = self._rng.uniform(*DURATION_RANGES[STATE_GROOM])
            self._groom_pool = tuple(GROOM_KEYS.get(self._form, GROOM_KEYS[FORM_HUMAN]))
            self._groom_index = 0
            self._key = self._groom_pool[0] if self._groom_pool else "normal"
            self._groom_timer = self._rng.uniform(*GROOM_SWITCH_INTERVAL)
        elif state == STATE_TYPE:
            self.duration = self._rng.uniform(*DURATION_RANGES[STATE_TYPE])
            self._type_timer = TYPE_KEY_INTERVAL
            self._key = TYPE_SEQUENCE[0]
        elif state == STATE_ROAM:
            self._start_roam(move=False)
            return
        self.remaining = max(0.0, self.duration)

    def reset(self, hour=None, form=None, *, clear_memory: bool = False) -> AutonomyOutput:
        """回到 idle（切形态/启动对齐等）；可清除近期记忆。"""
        if hour is None:
            hour = self._hour
        if form is None:
            form = self._form
        if clear_memory:
            self._memory.clear()
        self._enter_state(STATE_IDLE, form=form, hour=hour, record=True)
        return AutonomyOutput(self.state, self._key, 0, 0)

    def interrupt(self, hour=None, form=None) -> AutonomyOutput:
        """用户单击/双击/对话/拖拽打断：立即回 idle，重新随机 idle 时长。"""
        return self.reset(hour=hour, form=form)

    # ------------------------------------------------------------------
    # 漫游
    # ------------------------------------------------------------------
    def _start_roam(self, *, move: bool) -> None:
        self._refresh_bounds()
        form = self._form
        self.duration = 0.0
        self.remaining = 0.0
        speed = self._rng.uniform(*ROAM_SPEED_RANGE)
        wanted_time = self._rng.uniform(*ROAM_TIME_RANGE)
        target = self._pick_target(speed * wanted_time)
        if target is None or math.hypot(target[0] - self._x, target[1] - self._y) < 1.0:
            # 没有可用移动空间：退化为原地 idle，避免原地小碎步。
            self._enter_state(STATE_IDLE, form=form, hour=self._hour, record=False)
            return
        self.state = STATE_ROAM
        self._roam_speed = float(speed)
        self._target_x, self._target_y = int(target[0]), int(target[1])
        self._roam_total = math.hypot(self._target_x - self._x, self._target_y - self._y)
        self.duration = self._roam_total / self._roam_speed
        self.remaining = self.duration
        self._state_elapsed = 0.0
        self._roam_elapsed = 0.0
        self._bob_y = 0.0
        self._key = "fly_r"

    def _pick_target(self, wanted_distance: float):
        """在可用区内选一个距当前位置 sufficiently far 的随机目标点。"""
        self._refresh_bounds()
        x, y = self._x, self._y
        wanted = max(1.0, float(wanted_distance))
        # 随机方向；目标距离与期望时长/速度一致时直接采用。
        for _ in range(96):
            angle = self._rng.uniform(0.0, 2.0 * math.pi)
            tx = x + math.cos(angle) * wanted
            ty = y + math.sin(angle) * wanted
            if self._inside_bounds(tx, ty):
                return (int(round(tx)), int(round(ty)))
        # 兜底：沿 16 个方向找能走得最远的一条，截断到边界内（仍保证不瞬移）。
        best_dist = -1.0
        best = None
        for i in range(16):
            angle = 2.0 * math.pi * i / 16.0
            dx, dy = math.cos(angle), math.sin(angle)
            candidates = []
            if dx > 1e-9:
                candidates.append((self._max_x - x) / dx)
            elif dx < -1e-9:
                candidates.append((self._min_x - x) / dx)
            if dy > 1e-9:
                candidates.append((self._max_y - y) / dy)
            elif dy < -1e-9:
                candidates.append((self._min_y - y) / dy)
            reach = max(0.0, min(candidates)) if candidates else 0.0
            dist = min(wanted, reach * 0.98)
            if dist > best_dist:
                best_dist = dist
                best = (x + dx * dist, y + dy * dist)
        if best_dist < 1.0:
            return None
        return (int(round(best[0])), int(round(best[1])))

    def _advance_roam(self, dt: float, form: str, hour: int) -> tuple[int, int, bool]:
        tx, ty = int(self._target_x), int(self._target_y)
        old_ix, old_iy = int(round(self._x)), int(round(self._y))
        dx_total, dy_total = tx - self._x, ty - self._y
        remaining_dist = math.hypot(dx_total, dy_total)
        if remaining_dist <= 1e-6 or self._roam_speed <= 0.0:
            self._x, self._y = float(tx), float(ty)
            arrived = True
        else:
            step = self._roam_speed * dt
            if step >= remaining_dist:
                self._x, self._y = float(tx), float(ty)
                arrived = True
            else:
                self._x += dx_total * (step / remaining_dist)
                self._y += dy_total * (step / remaining_dist)
                arrived = False
        new_ix, new_iy = int(round(self._x)), int(round(self._y))
        self._state_elapsed += dt
        self.remaining = max(0.0, self.duration - self._state_elapsed)

        # 御剑滑翔：按行进方向取左/右飞帧，叠加正弦悬浮起伏。
        self._roam_elapsed += dt
        new_bob = math.sin(2.0 * math.pi * self._roam_elapsed / HOVER_BOB_PERIOD) * HOVER_BOB_AMPLITUDE
        bob_delta = round(new_bob) - round(self._bob_y)
        self._bob_y = new_bob
        self._key = "fly_r" if dx_total >= 0 else "fly_l"
        return new_ix - old_ix, (new_iy - old_iy) + bob_delta, arrived

    # ------------------------------------------------------------------
    # 松手坠落 / 踩剑
    # ------------------------------------------------------------------
    def release_after_drag(self, fall: bool, form: str, hour: int) -> AutonomyOutput:
        """拖拽松开后的去路：摔落桌面底部，或踩上飞剑继续漫游。"""
        if fall:
            self.begin_fall(form=form, hour=hour)
        else:
            self._enter_state(STATE_ROAM, form=form, hour=hour, record=True)
        return AutonomyOutput(self.state, self._key, 0, 0)

    def begin_fall(self, *, form: str, hour: int) -> None:
        self._refresh_bounds()
        self._form = form if form in FORMS else FORM_HUMAN
        self._hour = int(hour)
        self.state = STATE_FALL
        self._state_elapsed = 0.0
        self.duration = 0.0
        self.remaining = 0.0
        self._target_x = None
        self._target_y = None
        self._fall_vy = 0.0
        self._fall_hold = FALL_GROUND_HOLD
        self._key = "fall_01"
        # 已经贴着桌面：不必再坠，直接回 idle。
        if self._y >= self._max_y - 1e-6:
            self._enter_state(STATE_IDLE, form=self._form, hour=self._hour, record=True)

    def _advance_fall(self, dt: float) -> tuple[int, int, bool]:
        old_ix, old_iy = int(round(self._x)), int(round(self._y))
        self._fall_vy += FALL_GRAVITY * dt
        self._y = min(self._max_y, self._y + self._fall_vy * dt)
        ground = self._y >= self._max_y - 1e-6
        self._state_elapsed += dt

        if ground:
            self._key = "fall_03"
            self._fall_hold -= dt
            arrived = self._fall_hold <= 0.0
        else:
            self._key = "fall_01" if self._state_elapsed < FALL_TILT_SECONDS else "fall_02"
            arrived = False

        new_ix, new_iy = int(round(self._x)), int(round(self._y))
        return new_ix - old_ix, new_iy - old_iy, arrived

    # ------------------------------------------------------------------
    # 每帧推进
    # ------------------------------------------------------------------
    def tick(self, delta_time, form=None, hour=None) -> AutonomyOutput:
        """推进一帧，返回 (state, key, dx, dy)；纯逻辑、不移动真实窗口。"""
        dt = self._safe_dt(delta_time)
        if form is None:
            form = self._form
        if form not in FORMS:
            form = FORM_HUMAN
        if hour is None:
            hour = self._hour
        self._form = form
        self._hour = int(hour)

        if self.state == STATE_ROAM:
            dx, dy, arrived = self._advance_roam(dt, self._form, self._hour)
            if arrived:
                next_state = self._rng.choice((STATE_IDLE, STATE_SIT))
                self._enter_state(next_state, form=self._form, hour=self._hour, record=True)
                return AutonomyOutput(self.state, self._key, dx, dy)
            return AutonomyOutput(self.state, self._key, dx, dy)

        if self.state == STATE_FALL:
            dx, dy, arrived = self._advance_fall(dt)
            if arrived:
                self._enter_state(STATE_IDLE, form=self._form, hour=self._hour, record=True)
            return AutonomyOutput(self.state, self._key, dx, dy)

        self._state_elapsed += dt
        self.remaining = max(0.0, self.duration - self._state_elapsed)
        self._update_pose(dt)
        if self.remaining <= 0.0:
            next_state = self._after_state_end(self._form, self._hour)
            self._enter_state(next_state, form=self._form, hour=self._hour, record=True)
        return AutonomyOutput(self.state, self._key, 0, 0)

    def _update_pose(self, dt: float) -> None:
        if self.state == STATE_IDLE:
            self._update_accent(dt, self._key, IDLE_ACCENTS, IDLE_FIDGET_INTERVAL, IDLE_FIDGET_HOLD, "normal")
        elif self.state == STATE_SIT:
            self._update_accent(dt, self._key, SIT_ACCENTS, SIT_ACCENT_INTERVAL, SIT_ACCENT_HOLD, "sit")
        elif self.state == STATE_GROOM:
            self._groom_timer -= dt
            if self._groom_timer <= 0.0 and len(self._groom_pool) > 1:
                self._groom_index = (self._groom_index + 1) % len(self._groom_pool)
                self._key = self._groom_pool[self._groom_index]
                self._groom_timer = self._rng.uniform(*GROOM_SWITCH_INTERVAL)
        elif self.state == STATE_TYPE:
            if form_supports_type(self._form):
                index = int(max(0.0, self._state_elapsed) / TYPE_KEY_INTERVAL) % len(TYPE_SEQUENCE)
                self._key = TYPE_SEQUENCE[index]
            else:
                self._key = "normal"
        elif self.state == STATE_SLEEP:
            self._key = self._sleep_key(self._state_elapsed)

    def _update_accent(self, dt, base_key, accent_table, wait_range, hold_range, default_key) -> None:
        pool = accent_table.get(self._form, ())
        if not pool:
            self._key = default_key
            return
        if self._accent_hold > 0.0:
            self._accent_hold = max(0.0, self._accent_hold - dt)
            if self._accent_hold <= 0.0:
                self._key = default_key
                self._accent_wait = self._rng.uniform(*wait_range)
        elif self._accent_wait > 0.0:
            self._accent_wait -= dt
            if self._accent_wait <= 0.0:
                self._key = self._rng.choice(pool)
                self._accent_hold = self._rng.uniform(*hold_range)
        else:
            self._key = default_key

    def _sleep_key(self, elapsed: float) -> str:
        duration = self.duration
        yawn_end = min(SLEEP_YAWN_SECONDS, duration * 0.15)
        lie_end = min(yawn_end + SLEEP_LIE_IN_SECONDS, duration * 0.35)
        wake_yawn_start = duration - SLEEP_WAKE_YAWN_SECONDS
        wake_lie_start = wake_yawn_start - SLEEP_WAKE_LIE_SECONDS
        if elapsed < yawn_end:
            frame = max(0.01, SLEEP_YAWN_FRAME_SECONDS)
            return "yawn_01" if int(elapsed / frame) % 2 == 0 else "yawn_02"
        if elapsed < lie_end:
            return "lie"
        if elapsed < wake_lie_start:
            return "sleep"
        if elapsed < wake_yawn_start:
            return "lie"
        frame = max(0.01, SLEEP_WAKE_YAWN_FRAME_SECONDS)
        return "yawn_01" if int(elapsed / frame) % 2 == 0 else "yawn_02"

    @staticmethod
    def _safe_dt(value) -> float:
        try:
            dt = float(value)
        except (TypeError, ValueError, OverflowError):
            return 0.0
        if dt != dt or dt <= 0.0 or dt == float("inf"):
            return 0.0
        return dt


def form_supports_type(form: str) -> bool:
    return form in TYPE_FORMS


__all__ = [
    "STATE_IDLE", "STATE_ROAM", "STATE_SIT", "STATE_SLEEP", "STATE_GROOM", "STATE_TYPE",
    "STATE_FALL",
    "STATES", "FORM_HUMAN", "FORM_CHIBI", "FORMS", "TYPE_FORMS",
    "DAY_WEIGHTS", "NIGHT_WEIGHTS", "DAY_STATE_ORDER", "NIGHT_STATE_ORDER",
    "RECENT_MEMORY_SIZE", "REPEAT_PENALTY", "DURATION_RANGES",
    "SLEEP_DAY_RANGE", "SLEEP_NIGHT_RANGE", "ROAM_SPEED_RANGE", "ROAM_TIME_RANGE",
    "HOVER_BOB_AMPLITUDE", "HOVER_BOB_PERIOD", "TYPE_KEY_INTERVAL", "TYPE_SEQUENCE",
    "FALL_GRAVITY", "FALL_TILT_SECONDS", "FALL_GROUND_HOLD",
    "IDLE_ACCENTS", "SIT_ACCENTS", "GROOM_KEYS", "AutonomyOutput", "Autonomy",
    "is_night", "duration_range", "base_weights", "effective_weights", "form_supports_type",
    "MODE_AUTO", "MODE_IDLE", "MODE_PATROL", "BEHAVIOR_MODES", "MODE_LABELS", "MODE_WEIGHTS",
    "normalize_mode",
]
