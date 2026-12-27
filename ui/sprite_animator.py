# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""角色动作帧播放器：内部 QTimer 每 ``ANIMATION_INTERVAL_MS``（默认 320ms）推进当前动作的关键帧。

本模块只负责“怎么播”，不再决定“做什么”：
- 动作选择（情境/记忆/主动行为）由 ui.behavior.BehaviorBrain 决定，通过 ``request`` 传入 clip 名；
- 多帧动作（jump/fall/wag/shake/yawn）按顺序播放，单帧动作按其停留 tick 保持；
- 当 base key 变化（进入更高优先级的生命/情绪状态）时立即中断当前动作；
- 拖拽期间由调用方改用 held 单帧立绘并按鼠标速度旋转，本模块只打断旧动作并回退腾空帧
  DRAG_KEY（旧的 struggle 三帧挣扎已废弃）。
- 走路方案已废弃：本模块不再有 walk clip，漫游的 fly_r/fly_l 由 ui.autonomy 直接输出。
本模块不创建 QPixmap、不读写窗口几何，切帧只换 pixmap，底边中心不移动。
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, QTimer

from ui.sprite_assets import DEFAULT_FORM

# 点击反应等一次性动作的每帧时长（毫秒）。必须明显大于 pet_view.CROSSFADE_SECONDS（150ms）：
# 每帧切换都会触发 150ms 交叉溶解。130ms/帧时上一帧还没淡完就切下一帧（忽闪）；
# 220ms/帧反馈仍偏快，所以 2026-12-26 再放慢到 320ms/帧（留出约 170ms 完全淡完后的停留）。
ANIMATION_INTERVAL_MS = 320
ANIMATION_INTERVAL_RANGE_MS = (300, 400)


@dataclass(frozen=True)
class AnimationClip:
    """一组按顺序循环的关键帧 key，播放 ``cycles`` 轮后结束。

    ``loop=True`` 时不结束，播完回到首帧持续循环（用于打字等需要持续播放的姿态）。
    """

    name: str
    frames: tuple[str, ...]
    cycles: int = 1
    weight: float = 1.0
    loop: bool = False

    def __post_init__(self):
        if not self.frames or self.cycles <= 0:
            raise ValueError("AnimationClip 需要非空 frames 和正数 cycles")

    @property
    def total_ticks(self) -> int:
        return len(self.frames) * self.cycles

    def frame_at(self, tick_index: int) -> str:
        return self.frames[tick_index % len(self.frames)]


def _clips_for_people() -> dict[str, AnimationClip]:
    """人形态与 Q 版共用同一套 key（素材目录/前缀由 SpriteStore 区分）。"""
    # 时长按 320ms/帧排定（2026-12-26 二轮放慢，整体再慢约 45%）：
    # jump≈1.28s、fall≈0.96s、yawn≈2.56s；单帧姿态约 2.24–2.88s。
    return {
        "jump": AnimationClip("jump", ("jump_01", "jump_02", "jump_03", "jump_04"), 1, 1.0),
        "fall": AnimationClip("fall", ("fall_01", "fall_02", "fall_03"), 1, 1.0),
        # 哈欠：小张口 → 大张口停 4 拍（≈1.28s）→ 收口停 3 拍（≈0.96s），一轮 8 拍≈2.56s。
        # 旧版 130ms/帧时只有 0.52s，“一闪而过”；这里用重复帧真正“停住”而不是继续闪。
        "yawn": AnimationClip(
            "yawn",
            (
                "yawn_01", "yawn_02", "yawn_02", "yawn_02",
                "yawn_02", "yawn_01", "yawn_01", "yawn_01",
            ),
            1,
            2.0,
        ),
        "sit": AnimationClip("sit", ("sit",), 9, 1.5),
        "chinrest": AnimationClip("chinrest", ("chinrest",), 8, 1.5),
        "hairfix": AnimationClip("hairfix", ("hairfix",), 8, 1.5),
        "stretch": AnimationClip("stretch", ("stretch",), 8, 1.5),
        "tiptoe": AnimationClip("tiptoe", ("tiptoe",), 7, 1.5),
        "perch": AnimationClip("perch", ("perch",), 9, 1.5),
    }


def _clips_for_human() -> dict[str, AnimationClip]:
    """人形态的普通动作；打字/鼠标四帧由事件驱动的 ``TypingMotion`` 负责。"""
    return dict(_clips_for_people())


# form -> {clip 名: 帧定义}。只引用真实存在的素材，不虚构缺失帧。
# 白狼（生物形态）已下线，其素材已移除，不再登记 clip。
FORM_CLIPS: dict[str, dict[str, AnimationClip]] = {
    "human": _clips_for_human(),
    "chibi": _clips_for_people(),
}

# 拖拽回退帧：调用方没有给出「被揪后颈」单帧立绘（held）时显示的腾空帧。
# human/chibi 均有 jump_02，缺失素材时 SpriteStore 仍会回退 normal。
DRAG_KEY = "jump_02"

# ---------------------------------------------------------------------------
# 人形态键盘/鼠标四帧：固定身体、只动双手。pose 与素材 key 的映射集中在这里。
# type_r = 画面左侧的手（角色右手）抬起；type_l = 画面右侧的手（角色左手）抬起。
# ---------------------------------------------------------------------------
TYPING_REST_KEY = "type_rest"
TYPING_RIGHT_KEY = "type_r"
TYPING_LEFT_KEY = "type_l"
TYPING_MOUSE_KEY = "mouse"
TYPING_FRAME_KEYS: dict[str, str] = {
    "rest": TYPING_REST_KEY,
    "right": TYPING_RIGHT_KEY,
    "left": TYPING_LEFT_KEY,
    "mouse": TYPING_MOUSE_KEY,
}
# 每次击键驱动抬手帧；该帧同时是「换手节拍」的最短驻留：至少 0.32s 才允许换成
# 另一只手（> 150ms 交叉溶解，淡入后有足够停留）。节拍内再多的连打只排队下一拍
# 的手势，因此实际按键再快也最多约 3 次/秒，不会一指一键地快速翻手。
# 2026-12-26：0.08s → 0.20s → 0.32s。
TYPING_TAP_HOLD_SECONDS: float = 0.32
# 鼠标移动/点击后保持“手搭鼠标”待命帧的时间，停止活动后回静止帧。
TYPING_MOUSE_HOLD_SECONDS: float = 0.6


def hand_for_key(key_name) -> str:
    """按主键区键帽中心所在半区分派到画面左右手。

    屏幕左半区 → 角色右手（``right`` → type_r）；屏幕右半区 → 角色左手
    （``left`` → type_l）。没有对应键帽的键返回 ""，由调用方按拍左右交替。
    """
    if not isinstance(key_name, str) or not key_name.strip():
        return ""
    try:
        from core import keyboard_layout

        key_id = keyboard_layout.key_id_for_label(key_name.strip())
        if not key_id:
            return ""
        key = keyboard_layout.key_by_id(key_id)
        if not key:
            return ""
        bounds = keyboard_layout.keyboard_bounds()
        mid_x = (float(bounds["min_x"]) + float(bounds["max_x"])) / 2.0
        key_center = float(key["x"]) + float(key["width"]) / 2.0
        return "right" if key_center < mid_x else "left"
    except Exception:
        return ""


class TypingMotion:
    """键鼠同步模式下人形态/Q版的打字、鼠标四帧状态机（纯逻辑，由 PetApp 调用）。

    - 无按键、无鼠标活动：rest → type_rest
    - 键盘按下：按按下键位的左右分区 → type_r / type_l；无键位信息/隐私模式按拍交替；
      每次抬手至少驻留 TYPING_TAP_HOLD_SECONDS（0.32s）。驻留期间再按的新键只会
      排队「下一拍用哪只手」，到点才换手，所以连打再快也最多约 3 次/秒；
      松开/停止击键、当前拍结束后回 rest。
    - 鼠标移动：mouse → mouse（待命）；鼠标活动停止（保持 0.6s）后回 rest。
    - 鼠标左键按下/松开：只维持或结束“鼠标活动”，保持/释放 mouse 待命帧；
      不压暗、不下沉、不闪烁（用户要求点击时不忽闪）。
    - 键盘与鼠标同时活动：mouse 帧优先。
    """

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._held_keys: set[str] = set()
        self._tap_hand = ""
        self._last_tap_hand = ""
        self._tap_remaining = 0.0
        self._pending_hand = ""
        self._mouse_hold = 0.0
        self._mouse_is_down = False

    # ---------------- 查询 ----------------
    @property
    def mouse_pressed(self) -> bool:
        """鼠标左键当前是否按下（运行态标记，不落盘，不驱动视觉闪烁）。"""
        return self._mouse_is_down

    @property
    def mouse_active(self) -> bool:
        return self._mouse_is_down or self._mouse_hold > 0.0

    @property
    def tap_active(self) -> bool:
        return self._tap_remaining > 0.0 or bool(self._held_keys)

    @property
    def tap_hand(self) -> str:
        return self._tap_hand

    @property
    def tap_remaining(self) -> float:
        return self._tap_remaining

    def pose(self) -> str:
        """当前应显示的姿态：rest / right / left / mouse。"""
        if self.mouse_active:
            return "mouse"
        if self.tap_active:
            return self._tap_hand or "right"
        return "rest"

    def frame_key(self) -> str:
        return TYPING_FRAME_KEYS[self.pose()]

    # ---------------- 事件入口 ----------------
    def on_key_press(self, key_name=None, *, use_zone: bool = True) -> None:
        key = str(key_name) if key_name is not None else ""
        if key:
            if key in self._held_keys:
                return  # 长按自动重复不重复触发；松开后才算下一次击键
            self._held_keys.add(key)
        hand = hand_for_key(key) if use_zone else ""
        if hand not in ("left", "right"):
            hand = "left" if self._last_tap_hand == "right" else "right"
        if self._tap_remaining > 0.0:
            # 当前这一拍还没走完：连打不会打断/加快节拍，抬手帧能完整停满最短驻留。
            # 拍内只要出现过「换另一只手」的请求就记下来，到节拍边界再切；同侧键
            # 不会清掉已排队的另一只手，这样左右交替打字能呈现稳定的轮流抬手。
            if hand != self._tap_hand:
                self._pending_hand = hand
            return
        self._start_tap(hand)

    def _start_tap(self, hand: str) -> None:
        """开始新的一拍：抬起指定手并重置最短驻留/换手间隔。"""
        self._tap_hand = hand
        self._last_tap_hand = hand
        self._pending_hand = ""
        self._tap_remaining = TYPING_TAP_HOLD_SECONDS

    def on_key_up(self, key_name=None) -> None:
        key = str(key_name) if key_name is not None else ""
        if key:
            self._held_keys.discard(key)

    def on_mouse_move(self, *_args) -> None:
        self._mouse_hold = TYPING_MOUSE_HOLD_SECONDS

    def on_mouse_button(self, down: bool) -> None:
        down = bool(down)
        self._mouse_is_down = down
        if down:
            self._mouse_hold = TYPING_MOUSE_HOLD_SECONDS

    def tick(self, delta_time) -> None:
        try:
            dt = max(0.0, float(delta_time))
        except (TypeError, ValueError, OverflowError):
            dt = 0.0
        if self._tap_remaining > 0.0:
            leftover = dt - self._tap_remaining
            if leftover < 0.0:
                self._tap_remaining = -leftover
            else:
                # 这一拍到点：有排队的手势就切到它并开始下一拍；没有就回 rest。
                self._tap_remaining = 0.0
                if self._pending_hand:
                    self._start_tap(self._pending_hand)
                    self._tap_remaining = max(0.0, self._tap_remaining - leftover)
        if self._mouse_hold > 0.0:
            self._mouse_hold = max(0.0, self._mouse_hold - dt)


class SpriteAnimator(QObject):
    """帧播放器：外部请求 clip，内部计时器推进，base 变化即中断。"""

    def __init__(self, parent=None, *, interval_ms: int = ANIMATION_INTERVAL_MS):
        super().__init__(parent)
        self._interval_ms = int(interval_ms)

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(self._interval_ms)
        self._timer.timeout.connect(self._advance)

        self._form = DEFAULT_FORM
        self._base_key = "normal"
        self._clip: AnimationClip | None = None
        self._ticks = 0
        self._bound_base: str | None = None

    # ---------------- 查询 ----------------
    @property
    def interval_ms(self) -> int:
        return self._interval_ms

    @property
    def form(self) -> str:
        return self._form

    @property
    def active_clip_name(self) -> str | None:
        return self._clip.name if self._clip is not None else None

    @property
    def current_override(self) -> str | None:
        """当前动作帧 key；没有动作时返回 None（此时显示 base key）。"""
        if self._clip is None:
            return None
        return self._clip.frame_at(self._ticks)

    def is_running(self) -> bool:
        return self._timer.isActive()

    # ---------------- 计时器 ----------------
    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def reset(self) -> None:
        """清空当前动作与计时（不停止计时器）；切换形态/测试时使用。"""
        self._clear()
        self._form = DEFAULT_FORM
        self._base_key = "normal"

    def clear_clip(self) -> None:
        """中断当前动作，但保留形态与 base key（空闲静止时使用，不把形态打回默认）。"""
        self._clear()

    def sync_form(self, form) -> None:
        """同步当前形态；形态真正变化时清掉旧形态遗留的动作。"""
        if form in FORM_CLIPS and form != self._form:
            self._clear()
            self._form = form

    def _clear(self) -> None:
        self._clip = None
        self._ticks = 0
        self._bound_base = None

    # ---------------- 外部请求 ----------------
    def request(self, clip_name, base_key) -> bool:
        """请求播放当前形态的 clip；clip 不存在返回 False，不抛异常。"""
        clip = FORM_CLIPS.get(self._form, {}).get(clip_name)
        if clip is None:
            return False
        self._clip = clip
        self._ticks = 0
        self._bound_base = base_key
        return True

    def play(self, name: str) -> bool:
        """便捷方法：用当前 base key 请求播放。"""
        return self.request(name, self._base_key)

    # ---------------- 每帧入口 ----------------
    def resolve(self, base_key, *, form=None, dragging: bool = False) -> str:
        """同步本帧 base/形态并返回最终应显示的 key；不碰控件几何。"""
        if not isinstance(base_key, str) or not base_key:
            base_key = "normal"
        if not isinstance(form, str) or form not in FORM_CLIPS:
            form = DEFAULT_FORM
        dragging = bool(dragging)

        if form != self._form:
            self._clear()
        self._form = form
        self._base_key = base_key

        # 拖拽：拖拽表现由调用方的 held 单帧＋倾角负责，这里只负责打断旧 clip，
        # 并给出兜底的腾空帧（旧的 struggle 三帧挣扎已废弃，不再播放）。
        if dragging:
            self._clear()
            return DRAG_KEY

        # 播放中：base 变化（更高优先级状态）立即中断，否则返回当前帧。
        if self._clip is not None:
            if base_key != self._bound_base:
                self._clear()
                return base_key
            return self.current_override
        return base_key

    def _advance(self) -> None:
        """内部计时器：推进当前 clip，播完清理；loop clip 回到首帧持续循环。"""
        if self._clip is None:
            return
        self._ticks += 1
        if self._ticks >= self._clip.total_ticks:
            if self._clip.loop:
                self._ticks = 0
            else:
                self._clear()


__all__ = [
    "ANIMATION_INTERVAL_MS",
    "ANIMATION_INTERVAL_RANGE_MS",
    "AnimationClip",
    "FORM_CLIPS",
    "DRAG_KEY",
    "TYPING_REST_KEY",
    "TYPING_RIGHT_KEY",
    "TYPING_LEFT_KEY",
    "TYPING_MOUSE_KEY",
    "TYPING_FRAME_KEYS",
    "TYPING_TAP_HOLD_SECONDS",
    "TYPING_MOUSE_HOLD_SECONDS",
    "hand_for_key",
    "TypingMotion",
    "SpriteAnimator",
]
