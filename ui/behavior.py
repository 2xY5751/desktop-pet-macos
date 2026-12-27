# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""行为决策大脑：把“固定反射”升级为看情境、有记忆、能主动的行为选择。

本模块只做纯逻辑决策（输出 clip 名），不创建 QPixmap、不碰窗口几何：
- 反应决策：按亲密度档位、事件（单击/双击）、时间段，从候选动作里加权选择，
  并用近期记忆对刚做过的动作降权，避免每次都跳同一动作。
- 主动行为：空闲超过阈值后，根据亲密度/时间自主选择“自己玩 / 凑近求关注 / 休息”。

具体帧序列的播放与计时由 ui.sprite_animator.SpriteAnimator 负责；本模块只给 clip 名。
"""
from __future__ import annotations

import random
from collections import deque

# 亲密度档位 -> 反应基调（冷淡 / 友好 / 兴奋）。
COLD_BANDS = frozenset(("low", "mid"))
WARM_BANDS = frozenset(("medium",))
HOT_BANDS = frozenset(("high", "top", "max"))

# 反应基调 -> 各形态候选 clip（全部为 FORM_CLIPS 中真实存在的动作）。
REACTION_CANDIDATES: dict[str, dict[str, tuple[str, ...]]] = {
    "cold": {
        "human": ("sit", "tiptoe", "hairfix"),
        "chibi": ("sit", "tiptoe", "hairfix"),
    },
    "warm": {
        "human": ("jump", "hairfix", "stretch", "chinrest"),
        "chibi": ("jump", "hairfix", "stretch", "chinrest"),
    },
    "hot": {
        "human": ("jump", "stretch", "tiptoe", "fall", "chinrest"),
        "chibi": ("jump", "stretch", "tiptoe", "fall", "chinrest"),
    },
}

# 主动行为 -> 各形态候选 clip。
PROACTIVE_CANDIDATES: dict[str, dict[str, tuple[str, ...]]] = {
    "play": {  # 自己玩
        "human": ("stretch", "hairfix", "chinrest"),
        "chibi": ("stretch", "hairfix", "chinrest"),
    },
    "seek": {  # 凑近求关注
        "human": ("tiptoe", "chinrest", "sit"),
        "chibi": ("tiptoe", "chinrest", "sit"),
    },
    "rest": {  # 深夜休息
        "human": ("yawn", "sit", "perch"),
        "chibi": ("yawn", "sit", "perch"),
    },
}

NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6

# 近期记忆里出现过的动作，权重乘以此系数（降低重复概率，但不绝对禁止）。
RECENT_PENALTY = 0.2
# 深夜打哈欠的额外权重。
NIGHT_YAWN_WEIGHT = 2.2
# 主动行为触发阈值（秒）：亲密度越低越不粘人，阈值越长。
_PROACTIVE_THRESHOLD = {
    "low": 45.0, "mid": 40.0, "medium": 30.0,
    "high": 22.0, "top": 18.0, "max": 15.0,
}
_DEFAULT_THRESHOLD = 35.0


def is_night(hour) -> bool:
    try:
        value = int(hour) % 24
    except (TypeError, ValueError):
        return False
    return value >= NIGHT_START_HOUR or value < NIGHT_END_HOUR


def _reaction_category(band: str) -> str:
    if band in COLD_BANDS:
        return "cold"
    if band in HOT_BANDS:
        return "hot"
    if band in WARM_BANDS:
        return "warm"
    return "cold"


def _weighted_choice(options, weights, rng) -> str:
    total = sum(weights)
    if total <= 0.0:
        return options[rng.randrange(len(options))]
    return rng.choices(options, weights=weights, k=1)[0]


class BehaviorBrain:
    """维护近期记忆与空闲计时，并输出当前应播放的 clip 名。"""

    def __init__(self, rng=None, memory_size: int = 4):
        self._rng = rng if rng is not None else random.Random()
        self._recent: deque = deque(maxlen=max(1, int(memory_size)))
        self._seconds_since_interaction = 0.0

    @property
    def seconds_since_interaction(self) -> float:
        return self._seconds_since_interaction

    @property
    def recent(self) -> tuple:
        return tuple(self._recent)

    def note_interaction(self) -> None:
        """用户产生有效互动时重置空闲计时。"""
        self._seconds_since_interaction = 0.0

    def tick(self, delta_time) -> None:
        try:
            dt = float(delta_time)
        except (TypeError, ValueError):
            dt = 0.0
        if dt == dt and dt > 0:
            self._seconds_since_interaction += dt

    def remember(self, key) -> None:
        if isinstance(key, str) and key and key != "normal":
            self._recent.append(key)

    def _weights(self, options, hour) -> list[float]:
        night = is_night(hour)
        weights = []
        for opt in options:
            weight = NIGHT_YAWN_WEIGHT if night and opt == "yawn" else 1.0
            if opt in self._recent:
                weight *= RECENT_PENALTY
            weights.append(weight)
        return weights

    # ---------------- 反应（用户主动触发） ----------------
    def decide_reaction(self, event_type, form, band, hour) -> str:
        """单击/双击等事件下，返回一个看情境且尽量不重复的 clip 名。"""
        category = _reaction_category(band)
        if event_type == "double_click":
            category = "hot"  # 双击一律按兴奋处理
        options = list(REACTION_CANDIDATES[category][form])
        if is_night(hour) and "yawn" not in options:
            options.append("yawn")
        key = _weighted_choice(options, self._weights(options, hour), self._rng)
        self.remember(key)
        return key

    # ---------------- 主动行为（空闲时） ----------------
    def maybe_proactive(self, form, band, hour) -> str | None:
        """空闲达到阈值时返回一个主动 clip；未到阈值返回 None。

        注意：当前主循环只接了 decide_reaction，本方法尚未被派发；
        空闲主动动作（含 perch）实际由 autonomy 的 IDLE_ACCENTS 驱动。
        保留此池与方法以备后续接入，勿在未接线时假设其会触发。
        """
        threshold = _PROACTIVE_THRESHOLD.get(band, _DEFAULT_THRESHOLD)
        if self._seconds_since_interaction < threshold:
            return None
        if is_night(hour):
            kind = "rest"
        else:
            kind = self._rng.choice(("play", "seek"))
        options = list(PROACTIVE_CANDIDATES[kind][form])
        key = _weighted_choice(options, self._weights(options, hour), self._rng)
        self.remember(key)
        # 重置空闲计时，避免动作刚结束又立刻触发下一个。
        self._seconds_since_interaction = 0.0
        return key


__all__ = [
    "REACTION_CANDIDATES",
    "PROACTIVE_CANDIDATES",
    "RECENT_PENALTY",
    "BehaviorBrain",
    "is_night",
]
