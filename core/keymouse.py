# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""键鼠同步联动核心（纯 Python，无 GUI、无网络、无第三方依赖）。

本版只有「头部 + 独立键盘道具」轻量联动（不涉及身体/四肢模型）：
- 键盘：按键产生短暂的整体弹跳/点头脉冲（能量随帧衰减），非隐私模式维护键名回显
  （由 scene 输出为锚定键帽的 text 图元，不走头顶气泡）；同时维护具体按下键位/整体
  反馈，驱动纯代码键盘键帽高亮下沉与松开回弹；
- 鼠标：根据指针相对伙伴锚点的位置计算视线方向（gaze_x / gaze_y）。

隐私约定：
- 只有设置 ``enabled`` / ``privacy_mode`` 会进入存档；键盘显示偏好 ``show_keyboard``
  属于设备本地呈现状态（由 UI 持久化到 settings.json），不进入 save["keymouse"]；
- 按键名、具体键位、指针坐标、弹跳能量均只存在内存（运行时），不写入存档、不上传；
- ``privacy_mode`` 开启时 ``last_key/pressed_keys/key_echo_label`` 恒为空、``key_echo_key_id`` 为 None，不映射具体键位，只保留整体反馈与动作。

完整四肢动作依赖后续身体/肢体参数化模型，本版仅登记为保留动作事件，
``make_reserved_motion_event`` 返回 ``implemented=False`` 的结构化事件，不执行。
"""
from __future__ import annotations

import copy

from . import keyboard_layout

KEYMOUSE_DEFAULTS: dict[str, bool] = {
    "enabled": False,
    "privacy_mode": True,
}

MAX_HOP: float = 6.0
KEY_ENERGY_GAIN: float = 0.55
KEY_ENERGY_MAX: float = 1.0
ENERGY_DECAY_PER_SECOND: float = 2.8
KEY_ECHO_SECONDS: float = 0.9
# 没有收到松开事件时的自动回弹兜底，避免按键状态卡住。
MAX_KEY_HOLD_SECONDS: float = 1.2
# 隐私/无对应键位时的整体键盘反馈时长（之后自然衰减回弹）。
OVERALL_KEY_HOLD_SECONDS: float = 0.35

RESERVED_MOTION_ACTIONS: tuple[dict[str, str], ...] = (
    {
        "id": "limb_alternate_typing",
        "label": "肢体交替敲键",
        "required_feature": "body_limb_rig",
    },
    {
        "id": "limb_grip_pointer",
        "label": "肢体协同握持指针",
        "required_feature": "body_limb_rig",
    },
    {
        "id": "form_handoff",
        "label": "形态切换交接动画",
        "required_feature": "form_transition_rig",
    },
)
RESERVED_ACTION_IDS: tuple[str, ...] = tuple(item["id"] for item in RESERVED_MOTION_ACTIONS)
RESERVED_MOTION_EVENT = "reserved_motion"


def default_keymouse_settings() -> dict[str, bool]:
    return dict(KEYMOUSE_DEFAULTS)


def _as_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    return default


def normalize_keymouse_settings(raw) -> dict[str, bool]:
    source = raw if isinstance(raw, dict) else {}
    return {
        "enabled": _as_bool(source.get("enabled"), KEYMOUSE_DEFAULTS["enabled"]),
        "privacy_mode": _as_bool(source.get("privacy_mode"), KEYMOUSE_DEFAULTS["privacy_mode"]),
    }


def reserved_actions() -> list[dict]:
    """返回预留动作目录的副本。"""
    return [dict(item) for item in RESERVED_MOTION_ACTIONS]


def make_reserved_motion_event(action: str, payload: dict | None = None) -> dict:
    """构造一个“仅预留、未实现”的动作事件，不触发任何实际动作。"""
    if action not in RESERVED_ACTION_IDS:
        raise ValueError("未知的预留动作: %r" % (action,))
    return {
        "event": RESERVED_MOTION_EVENT,
        "action": action,
        "implemented": False,
        "payload": copy.deepcopy(payload) if isinstance(payload, dict) else {},
    }


def _clamp(value, low, high, default=0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number:
        return default
    return max(low, min(high, number))


def compute_gaze(
    pointer_x,
    pointer_y,
    screen_width,
    screen_height,
    pet_x=None,
    pet_y=None,
    pet_width=200,
    pet_height=200,
) -> tuple[float, float]:
    """计算指向光标方向的归一化视线向量（-1..1）。

    ``pet_x/pet_y`` 缺省时以屏幕中心为伙伴位置；数值非法时返回 (0, 0)。
    """
    sw = _clamp(screen_width, 1.0, 1_000_000.0, 0.0)
    sh = _clamp(screen_height, 1.0, 1_000_000.0, 0.0)
    if sw <= 0 or sh <= 0:
        return (0.0, 0.0)
    try:
        px = float(pointer_x)
        py = float(pointer_y)
    except (TypeError, ValueError, OverflowError):
        return (0.0, 0.0)
    if px != px or py != py:
        return (0.0, 0.0)
    if pet_x is None or pet_y is None:
        anchor_x, anchor_y = sw / 2.0, sh / 2.0
    else:
        try:
            anchor_x = float(pet_x) + _clamp(pet_width, 0.0, 5000.0, 200.0) / 2.0
            anchor_y = float(pet_y) + _clamp(pet_height, 0.0, 5000.0, 200.0) / 2.0
        except (TypeError, ValueError, OverflowError):
            anchor_x, anchor_y = sw / 2.0, sh / 2.0
    # 用屏幕四分之一的尺度做灵敏度，让眼睛/头部有清晰但不夸张的朝向变化。
    span_x = max(sw * 0.25, 1.0)
    span_y = max(sh * 0.25, 1.0)
    gaze_x = _clamp((px - anchor_x) / span_x, -1.0, 1.0)
    gaze_y = _clamp((py - anchor_y) / span_y, -1.0, 1.0)
    return (round(gaze_x, 4), round(gaze_y, 4))


_UNSET = object()


class KeyMouseSync:
    """键鼠联动运行时状态机；只把总开关/隐私模式写回设置字典。"""

    def __init__(self, section: dict | None = None, show_keyboard: bool | None = None):
        self._section = section if isinstance(section, dict) else {}
        normalized = normalize_keymouse_settings(self._section)
        self._section.clear()
        self._section.update(normalized)
        self._enabled = normalized["enabled"]
        self._privacy_mode = normalized["privacy_mode"]
        # 键盘显示状态是设备本地的呈现偏好，运行态/设备设置保存，不写进 pet_save 的 keymouse 段。
        # 未显式给出时默认与键鼠同步总开关一致（关闭→隐藏；已开启→显示）。
        self._show_keyboard = bool(show_keyboard) if isinstance(show_keyboard, bool) else self._enabled
        self._energy = 0.0
        self._gaze_x = 0.0
        self._gaze_y = 0.0
        self._last_key = ""
        self._key_echo_remaining = 0.0
        self._key_echo_label = ""
        self._key_echo_anchor: str | None = None
        self._key_count_session = 0
        self._mouse_event_count = 0
        self._pressed_keyboard_keys: set[str] = set()
        self._key_hold_remaining: dict[str, float] = {}
        self._overall_feedback = 0.0
        self._overall_hold_remaining = 0.0

    # ---------------- 查询 ----------------
    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def privacy_mode(self) -> bool:
        return self._privacy_mode

    @property
    def show_keyboard(self) -> bool:
        """是否显示独立键盘道具；关闭总开关时默认随之隐藏。"""
        return self._show_keyboard

    @property
    def pressed_keys(self) -> tuple[str, ...]:
        """当前按住且在键盘布局中有对应键位的 key_id（隐私模式下恒为空）。"""
        if not self._enabled or self._privacy_mode:
            return ()
        return tuple(key_id for key_id in keyboard_layout.KEY_IDS if key_id in self._pressed_keyboard_keys)

    @property
    def overall_feedback(self) -> float:
        """整体键盘反馈强度 0..1（隐私模式/无对应键位时使用，不指向任何具体键）。"""
        if not self._enabled:
            return 0.0
        return round(max(0.0, min(1.0, self._overall_feedback)), 4)

    @property
    def bounce_offset(self) -> float:
        if not self._enabled:
            return 0.0
        return round(self._energy * MAX_HOP, 4)

    @property
    def gaze(self) -> tuple[float, float]:
        if not self._enabled:
            return (0.0, 0.0)
        return (round(self._gaze_x, 4), round(self._gaze_y, 4))

    @property
    def last_key(self) -> str:
        """最近按下的键名；隐私模式或关闭时恒为空字符串。"""
        if not self._enabled or self._privacy_mode:
            return ""
        return self._last_key

    @property
    def key_echo_label(self) -> str:
        """当前浮动键名文本；关闭/隐私/松开/超时后恒为空字符串。"""
        if not self._enabled or self._privacy_mode or self._key_echo_remaining <= 0.0:
            return ""
        return self._key_echo_label

    @property
    def key_echo_key_id(self) -> str | None:
        """浮动键名锚定的键帽 key_id；无对应键帽的键返回 None（底板顶部中央）。"""
        if not self.key_echo_label:
            return None
        return self._key_echo_anchor

    @property
    def key_echo_progress(self) -> float:
        """回显进度 0..1：0=刚按下，1=计时结束（此时 label 已清空）。"""
        if not self._enabled or self._privacy_mode or self._key_echo_remaining <= 0.0:
            return 0.0
        progress = 1.0 - (self._key_echo_remaining / KEY_ECHO_SECONDS)
        return round(max(0.0, min(1.0, progress)), 4)

    def settings(self) -> dict[str, bool]:
        return {"enabled": self._enabled, "privacy_mode": self._privacy_mode}

    def snapshot(self) -> dict:
        """只读运行态快照；不包含任何坐标或隐私模式下的键名。"""
        return {
            "enabled": self._enabled,
            "privacy_mode": self._privacy_mode,
            "show_keyboard": self._show_keyboard,
            "bounce_offset": self.bounce_offset,
            "gaze_x": self.gaze[0],
            "gaze_y": self.gaze[1],
            "last_key": self.last_key,
            "key_echo_label": self.key_echo_label,
            "key_echo_key_id": self.key_echo_key_id,
            "key_echo_progress": self.key_echo_progress,
            "key_echo": {
                "label": self.key_echo_label,
                "key_id": self.key_echo_key_id,
                "progress": self.key_echo_progress,
            },
            "pressed_keys": list(self.pressed_keys),
            "overall_feedback": self.overall_feedback,
            "key_count_session": self._key_count_session,
            "mouse_event_count": self._mouse_event_count,
            "reserved_actions": reserved_actions(),
        }

    # ---------------- 配置 ----------------
    def configure(self, enabled=_UNSET, privacy_mode=_UNSET, show_keyboard=_UNSET) -> dict[str, bool]:
        """设置总开关/隐私模式/键盘显示。

        - enabled/privacy_mode 是跨设备设置，写入 ``save["keymouse"]``（仍只有两个字段）；
        - show_keyboard 是设备本地的场景开关：未显式传入时，总开关切换会默认跟随它
          （开→显示键盘，关→隐藏键盘）；显式传入则本次以显式值为准。
        """
        if enabled is not _UNSET:
            new_enabled = _as_bool(enabled, self._enabled)
            changed = new_enabled != self._enabled
            self._enabled = new_enabled
            if changed and show_keyboard is _UNSET:
                self._show_keyboard = new_enabled
        if privacy_mode is not _UNSET:
            new_privacy = _as_bool(privacy_mode, self._privacy_mode)
            if new_privacy != self._privacy_mode:
                # 切换隐私模式时清掉对应类别的演示键位，避免旧键名/旧高亮残留。
                if new_privacy:
                    self._pressed_keyboard_keys.clear()
                    self._key_hold_remaining.clear()
                    self._key_echo_remaining = 0.0
                    self._key_echo_label = ""
                    self._key_echo_anchor = None
                else:
                    self._overall_feedback = 0.0
                    self._overall_hold_remaining = 0.0
            self._privacy_mode = new_privacy
        if show_keyboard is not _UNSET:
            self._show_keyboard = _as_bool(show_keyboard, self._show_keyboard)
        if not self._enabled:
            self._energy = 0.0
            self._gaze_x = 0.0
            self._gaze_y = 0.0
            self._key_echo_remaining = 0.0
            self._key_echo_label = ""
            self._key_echo_anchor = None
            self._pressed_keyboard_keys.clear()
            self._key_hold_remaining.clear()
            self._overall_feedback = 0.0
            self._overall_hold_remaining = 0.0
        if self._privacy_mode:
            self._last_key = ""
            self._key_echo_remaining = 0.0
            self._key_echo_label = ""
            self._key_echo_anchor = None
        self._section["enabled"] = self._enabled
        self._section["privacy_mode"] = self._privacy_mode
        return self.settings()

    # ---------------- 输入 ----------------
    def on_key(self, key_name, strength=1.0) -> dict:
        """处理一次按下：产生弹跳能量、键盘高亮/下沉与运行时浮动键名回显。"""
        if not self._enabled:
            return {"accepted": False, "display_label": "", "bounce_offset": 0.0}
        gain = _clamp(strength, 0.1, 2.0, 1.0)
        self._energy = min(KEY_ENERGY_MAX, self._energy + KEY_ENERGY_GAIN * gain)
        self._key_count_session += 1
        raw_label = key_name.strip() if isinstance(key_name, str) else ""
        raw_label = raw_label[:24]
        if self._privacy_mode:
            self._last_key = ""
            self._key_echo_remaining = 0.0
            self._key_echo_label = ""
            self._key_echo_anchor = None
            # 隐私模式不保留具体键位映射，只驱动整体键位反馈。
            self._overall_feedback = 1.0
            self._overall_hold_remaining = OVERALL_KEY_HOLD_SECONDS
            return {
                "accepted": True,
                "display_label": "",
                "bounce_offset": self.bounce_offset,
                "privacy_mode": True,
                "pressed_key_id": None,
                "overall_feedback": self.overall_feedback,
            }
        display_label = raw_label or "按键"
        self._last_key = display_label
        self._key_echo_remaining = KEY_ECHO_SECONDS
        key_id = keyboard_layout.key_id_for_label(raw_label) if raw_label else None
        # 浮动键名与键帽共用同一个 key_id；无对应键帽时 anchor=None，由场景锚定到底板顶部中央。
        self._key_echo_label = display_label
        self._key_echo_anchor = key_id
        if key_id:
            self._pressed_keyboard_keys.add(key_id)
            self._key_hold_remaining[key_id] = MAX_KEY_HOLD_SECONDS
        else:
            # 不在主键区的键（F 键等）没有单独键帽，退化为整体轻反馈。
            self._overall_feedback = 1.0
            self._overall_hold_remaining = OVERALL_KEY_HOLD_SECONDS
        return {
            "accepted": True,
            "display_label": display_label,
            "bounce_offset": self.bounce_offset,
            "privacy_mode": False,
            "pressed_key_id": key_id,
            "overall_feedback": self.overall_feedback,
        }

    def on_key_up(self, key_name=None) -> dict:
        """处理一次松开：对应键位立即回弹；隐私模式下回到整体中性状态。"""
        if not self._enabled:
            return {"accepted": False, "released": False}
        if self._privacy_mode:
            had_feedback = self._overall_feedback > 0.0
            self._overall_feedback = 0.0
            self._overall_hold_remaining = 0.0
            return {
                "accepted": True, "released": bool(had_feedback),
                "privacy_mode": True, "released_key_id": None,
            }
        key_id = keyboard_layout.key_id_for_label(key_name) if isinstance(key_name, str) else None
        released = False
        if key_id and key_id in self._pressed_keyboard_keys:
            self._pressed_keyboard_keys.discard(key_id)
            self._key_hold_remaining.pop(key_id, None)
            released = True
        elif self._overall_feedback > 0.0:
            # 无对应键帽的键或隐私反馈：松开后整体反馈立即回弹。
            self._overall_feedback = 0.0
            self._overall_hold_remaining = 0.0
            released = True
        # 松开被回显的那个键：键名立即消失；其他键仍被按住时保留其回显。
        if self._key_echo_remaining > 0.0 and key_id == self._key_echo_anchor:
            self._key_echo_remaining = 0.0
            self._key_echo_label = ""
            self._key_echo_anchor = None
        return {
            "accepted": True, "released": released, "privacy_mode": False,
            "released_key_id": key_id if released and key_id else None,
        }

    def on_mouse(
        self,
        pointer_x=None,
        pointer_y=None,
        *,
        screen_width=1920,
        screen_height=1080,
        pet_x=None,
        pet_y=None,
        pet_width=200,
        pet_height=200,
        normalized_x=None,
        normalized_y=None,
    ) -> dict:
        """处理一次光标位置更新，返回当前视线向量；关闭时忽略。"""
        if not self._enabled:
            return {"accepted": False, "gaze_x": 0.0, "gaze_y": 0.0}
        if normalized_x is not None and normalized_y is not None:
            gx = _clamp(normalized_x, -1.0, 1.0)
            gy = _clamp(normalized_y, -1.0, 1.0)
            gx, gy = round(gx, 4), round(gy, 4)
        else:
            gx, gy = compute_gaze(
                pointer_x, pointer_y, screen_width, screen_height,
                pet_x=pet_x, pet_y=pet_y, pet_width=pet_width, pet_height=pet_height,
            )
        self._gaze_x = gx
        self._gaze_y = gy
        self._mouse_event_count += 1
        return {"accepted": True, "gaze_x": gx, "gaze_y": gy}

    def tick(self, delta_time) -> float:
        """推进弹跳能量衰减（按帧秒数，纯运行时）；返回当前弹跳偏移。"""
        dt = _clamp(delta_time, 0.0, 5.0, 0.0)
        if self._energy > 0.0:
            self._energy = max(0.0, self._energy - ENERGY_DECAY_PER_SECOND * dt)
        if self._key_echo_remaining > 0.0:
            self._key_echo_remaining = max(0.0, self._key_echo_remaining - dt)
            if self._key_echo_remaining <= 0.0:
                self._key_echo_label = ""
                self._key_echo_anchor = None
        if self._pressed_keyboard_keys:
            for key_id in list(self._pressed_keyboard_keys):
                remaining = self._key_hold_remaining.get(key_id, 0.0) - dt
                if remaining <= 0.0:
                    self._pressed_keyboard_keys.discard(key_id)
                    self._key_hold_remaining.pop(key_id, None)
                else:
                    self._key_hold_remaining[key_id] = remaining
        if self._overall_hold_remaining > 0.0:
            self._overall_hold_remaining = max(0.0, self._overall_hold_remaining - dt)
            if self._overall_hold_remaining <= 0.0:
                self._overall_feedback = 0.0
            else:
                self._overall_feedback = min(
                    1.0, self._overall_hold_remaining / OVERALL_KEY_HOLD_SECONDS
                )
        return self.bounce_offset

    def reset_runtime(self) -> None:
        """清空全部仅在内存中的键鼠运行态（不改设置）。"""
        self._energy = 0.0
        self._gaze_x = 0.0
        self._gaze_y = 0.0
        self._last_key = ""
        self._key_echo_remaining = 0.0
        self._key_echo_label = ""
        self._key_echo_anchor = None
        self._pressed_keyboard_keys.clear()
        self._key_hold_remaining.clear()
        self._overall_feedback = 0.0
        self._overall_hold_remaining = 0.0
