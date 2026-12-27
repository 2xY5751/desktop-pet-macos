# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""按键字块雨：显示键盘时，把真实敲下的按键变成字块，从立绘周围向桌面掉落。

纯逻辑模块（不依赖 Qt、不碰窗口、不写盘、不联网）：
- ``ui.main`` 在键鼠事件里调用 ``KeyRain.spawn(key_name, width, height)``；
- 每帧用 ``KeyRain.tick(dt, width, height)`` 推进重力下落、旋转与寿命；
- ``ui.pet_view.PetView`` 只负责把 ``KeyRain.drops`` 画成圆角键帽字块。

隐私约定：隐私模式由调用方把键名换成中性符号（例如“•”），本模块只接收
“要显示的 label”，不读取输入法、剪贴板或任何文本内容，也不落盘。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

# 基准画布 200px 下的运动参数；实际按控件短边 / 200 的 unit 等比缩放。
REFERENCE_SIZE: float = 200.0
GRAVITY: float = 420.0                 # px/s²（单位：基准像素）
INITIAL_VX_RANGE: tuple[float, float] = (-22.0, 22.0)
INITIAL_VY_RANGE: tuple[float, float] = (-46.0, -6.0)   # 先轻轻向上弹一下，再落下
LIFETIME_RANGE: tuple[float, float] = (1.05, 1.55)      # 秒
SPIN_RANGE: tuple[float, float] = (-80.0, 80.0)         # 度/秒
BASE_TILT_RANGE: tuple[float, float] = (-14.0, 14.0)    # 初始倾角
MAX_DROPS: int = 64
MAX_LABEL_CHARS: int = 8
# 圆角键帽底色（浅色粉彩；文字用深色，见 ui.pet_view）
KEYCAP_COLORS: tuple[str, ...] = (
    "#FFB3C1", "#FFD166", "#8EE3C8", "#8FD3FF", "#CDB4FF", "#FFB38A",
)


@dataclass(frozen=True)
class KeyDrop:
    """一个正在下落的按键字块（冻结数据；每帧 tick 生成新对象）。"""

    label: str
    x: float
    y: float
    vx: float
    vy: float
    age: float
    ttl: float
    size: float          # 字号（设备像素，已按控件尺寸缩放）
    angle: float         # 当前旋转角（度，顺时针为正）
    spin: float          # 角速度（度/秒）
    color: str           # 键帽底色 "#RRGGBB"
    unit: float          # 本字块生成时的缩放单位（短边/200）


def normalize_key_label(key_name) -> str:
    """把监听器给的按键显示名整理成字块 label；非法/空输入返回 "?"。"""
    if key_name is None:
        return "?"
    try:
        text = str(key_name)
    except Exception:
        return "?"
    text = " ".join(text.split())  # 折叠换行/制表符/多余空格，避免多行字块
    if not text:
        return "?"
    if len(text) > MAX_LABEL_CHARS:
        text = text[:MAX_LABEL_CHARS]
    return text


def _positive_size(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if number != number or number in (float("inf"), float("-inf")) or number <= 1.0:
        return 0.0
    return number


class KeyRain:
    """按键字块雨的纯逻辑容器（rng 可注入用于确定性测试）。"""

    def __init__(self, rng=None, *, max_drops: int = MAX_DROPS):
        self._rng = rng if rng is not None else random.Random()
        try:
            limit = max(1, int(max_drops))
        except (TypeError, ValueError, OverflowError):
            limit = MAX_DROPS
        self._max_drops = limit
        self._drops: list[KeyDrop] = []

    # ---------------- 查询 ----------------
    def __len__(self) -> int:
        return len(self._drops)

    @property
    def drops(self) -> tuple[KeyDrop, ...]:
        """当前字块快照（只读 tuple；与上一帧不同的新对象，供视图比较重绘）。"""
        return tuple(self._drops)

    def clear(self) -> None:
        self._drops.clear()

    # ---------------- 生成 ----------------
    def spawn(self, key_name, width, height) -> KeyDrop | None:
        """在立绘周围（椭圆环上）生成一个对应按键的字块；非法尺寸返回 None。"""
        w = _positive_size(width)
        h = _positive_size(height)
        if w <= 0.0 or h <= 0.0:
            return None
        label = normalize_key_label(key_name)
        unit = max(0.35, min(w, h) / REFERENCE_SIZE)
        if len(label) <= 1:
            size = 16.0 * unit
        elif len(label) == 2:
            size = 13.0 * unit
        else:
            size = 10.5 * unit

        rng = self._rng
        # 绕躯干的一圈椭圆：从身体左右/上下周围冒出来，再被重力拉下去。
        theta = rng.uniform(0.0, 2.0 * math.pi)
        k = rng.uniform(0.82, 1.12)
        x = w * 0.5 + math.cos(theta) * w * 0.33 * k
        y = h * 0.52 + math.sin(theta) * h * 0.22 * k
        margin = size * 0.9
        x = max(margin, min(w - margin, x))
        y = max(margin, min(h - margin, y))

        drop = KeyDrop(
            label=label,
            x=x,
            y=y,
            vx=rng.uniform(*INITIAL_VX_RANGE) * unit,
            vy=rng.uniform(*INITIAL_VY_RANGE) * unit,
            age=0.0,
            ttl=rng.uniform(*LIFETIME_RANGE),
            size=size,
            angle=rng.uniform(*BASE_TILT_RANGE),
            spin=rng.uniform(*SPIN_RANGE),
            color=KEYCAP_COLORS[rng.randrange(len(KEYCAP_COLORS))],
            unit=unit,
        )
        self._drops.append(drop)
        while len(self._drops) > self._max_drops:
            self._drops.pop(0)  # 超过上限丢最旧的，避免猛敲时无限堆积
        return drop

    # ---------------- 每帧推进 ----------------
    def tick(self, dt, width, height) -> None:
        """推进一帧：重力加速、位移、旋转，过期/掉出下边界的字块移除。"""
        if not self._drops:
            return
        try:
            step = float(dt)
        except (TypeError, ValueError, OverflowError):
            return
        if step != step or step <= 0.0 or step == float("inf"):
            return
        step = min(step, 10.0)  # 卡顿后的超大 dt 不让字块瞬移出宇宙；照样按寿命过期
        w = _positive_size(width) or REFERENCE_SIZE
        h = _positive_size(height) or REFERENCE_SIZE
        alive: list[KeyDrop] = []
        for drop in self._drops:
            age = drop.age + step
            if age >= drop.ttl:
                continue
            vy = drop.vy + GRAVITY * drop.unit * step
            x = drop.x + drop.vx * step
            y = drop.y + vy * step
            if y - drop.size > h + 8.0:  # 已完全掉出底边
                continue
            if x < -drop.size * 3.0 or x > w + drop.size * 3.0:
                continue
            alive.append(
                replace(
                    drop,
                    x=x,
                    y=y,
                    vy=vy,
                    age=age,
                    angle=drop.angle + drop.spin * step,
                )
            )
        self._drops = alive


__all__ = [
    "REFERENCE_SIZE",
    "GRAVITY",
    "INITIAL_VX_RANGE",
    "INITIAL_VY_RANGE",
    "LIFETIME_RANGE",
    "SPIN_RANGE",
    "BASE_TILT_RANGE",
    "MAX_DROPS",
    "MAX_LABEL_CHARS",
    "KEYCAP_COLORS",
    "KeyDrop",
    "normalize_key_label",
    "KeyRain",
]
