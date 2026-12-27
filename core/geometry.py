# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""几何原语：只生成点列与绘图指令，不依赖任何绘图库。

基准画布固定为 200×200 的逻辑坐标。渲染层拿到 ``points`` 后自行按窗口尺寸
缩放，因此本模块不知道、也不需要知道最终显示尺寸。

绘图指令统一为纯数据字典（可 JSON 序列化）::

    {
        "points": [[x, y], ...],
        "fill": "#RRGGBB" / [r, g, b, a] / None,
        "stroke": "#RRGGBB" / [r, g, b, a] / None,
        "stroke_width": 2.0,
        "closed": True,
    }
"""
from __future__ import annotations

import math

BASE_WIDTH: int = 200
BASE_HEIGHT: int = 200


def point(x: float, y: float) -> list[float]:
    """构造一个 [x, y] 点。"""
    return [float(x), float(y)]


def ellipse_points(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    segments: int = 32,
    start_angle: float = 0.0,
) -> list[list[float]]:
    """把椭圆离散成闭合点列（不依赖 Qt 的椭圆绘制）。

    Args:
        cx, cy: 圆心（基准画布坐标）
        rx, ry: 横/纵半径
        segments: 离散段数，至少 3
        start_angle: 起始角（弧度）
    """
    try:
        count = max(3, int(segments))
    except (TypeError, ValueError):
        count = 32
    rx = max(0.0, float(rx))
    ry = max(0.0, float(ry))
    cx = float(cx)
    cy = float(cy)
    step = 2.0 * math.pi / count
    return [
        point(
            cx + rx * math.cos(start_angle + step * index),
            cy + ry * math.sin(start_angle + step * index),
        )
        for index in range(count)
    ]


def arc_points(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    start_angle: float,
    end_angle: float,
    segments: int = 12,
) -> list[list[float]]:
    """把一段开放圆弧离散成点列；角度单位为弧度（y 轴向下）。"""
    try:
        count = max(1, int(segments))
    except (TypeError, ValueError):
        count = 12
    rx = max(0.0, float(rx))
    ry = max(0.0, float(ry))
    cx = float(cx)
    cy = float(cy)
    if count == 1:
        middle = (start_angle + end_angle) / 2.0
        return [point(cx + rx * math.cos(middle), cy + ry * math.sin(middle))]
    return [
        point(
            cx + rx * math.cos(start_angle + (end_angle - start_angle) * index / count),
            cy + ry * math.sin(start_angle + (end_angle - start_angle) * index / count),
        )
        for index in range(count + 1)
    ]


def rounded_rect_points(
    x: float,
    y: float,
    width: float,
    height: float,
    radius: float = 2.0,
    segments: int = 3,
) -> list[list[float]]:
    """把圆角矩形离散成闭合点列（顺时针：右上→右下→左下→左上）。

    仅返回点列，不涉及任何绘图库；半径自动夹到短边的一半，半径 <=0 时退化为普通矩形。
    每个圆角用 ``segments`` 段折线近似，总点数为 ``4 * (segments + 1)``。
    """
    try:
        left = float(x)
        top = float(y)
        w = float(width)
        h = float(height)
        r = float(radius)
    except (TypeError, ValueError, OverflowError):
        return []
    if w <= 0.0 or h <= 0.0 or w != w or h != h or left != left or top != top:
        return []
    try:
        count = max(1, int(segments))
    except (TypeError, ValueError, OverflowError):
        count = 3
    if r != r:
        r = 0.0
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    if r <= 0.0:
        return [
            point(left, top),
            point(left + w, top),
            point(left + w, top + h),
            point(left, top + h),
        ]
    # 四个圆角的圆心与角度区间（画布 y 轴向下，所以 -pi/2 是上方）。
    corners = (
        (left + w - r, top + r, -math.pi / 2.0, 0.0),
        (left + w - r, top + h - r, 0.0, math.pi / 2.0),
        (left + r, top + h - r, math.pi / 2.0, math.pi),
        (left + r, top + r, math.pi, math.pi * 1.5),
    )
    points: list[list[float]] = []
    for cx, cy, start_angle, end_angle in corners:
        for index in range(count + 1):
            angle = start_angle + (end_angle - start_angle) * index / count
            points.append(point(
                cx + r * math.cos(angle),
                cy + r * math.sin(angle),
            ))
    return points


def _normalize_points(points) -> list[list[float]]:
    """把任意点列规范为 [[float, float], ...]；非法点列返回空列表。"""
    if not isinstance(points, (list, tuple)):
        return []
    normalized: list[list[float]] = []
    for item in points:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            normalized.append([float(item[0]), float(item[1])])
        except (TypeError, ValueError):
            continue
    return normalized


def polygon(
    points,
    fill=None,
    stroke=None,
    stroke_width: float = 2.0,
    closed: bool = True,
) -> dict:
    """构造一个闭合多边形/开放折线的绘图指令。"""
    return {
        "points": _normalize_points(points),
        "fill": fill,
        "stroke": stroke,
        "stroke_width": max(0.0, float(stroke_width or 0.0)),
        "closed": bool(closed),
    }


def polyline(points, stroke, stroke_width: float = 2.0) -> dict:
    """构造一条只有描边、没有填充的开放折线。"""
    return polygon(points, fill=None, stroke=stroke, stroke_width=stroke_width, closed=False)


def transform_points(
    points,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    dx: float = 0.0,
    dy: float = 0.0,
    pivot: tuple[float, float] = (0.0, 0.0),
) -> list[list[float]]:
    """以 pivot 为中心缩放/平移点列，返回新点列，不修改入参。"""
    normalized = _normalize_points(points)
    px, py = float(pivot[0]), float(pivot[1])
    sx, sy = float(scale_x), float(scale_y)
    ox, oy = float(dx), float(dy)
    return [
        [px + (x - px) * sx + ox, py + (y - py) * sy + oy]
        for x, y in normalized
    ]


def mirror_points(points, axis_x: float = BASE_WIDTH / 2.0) -> list[list[float]]:
    """沿竖直轴镜像点列（用于对称部件）。"""
    normalized = _normalize_points(points)
    axis = float(axis_x)
    return [[2.0 * axis - x, y] for x, y in normalized]


def _self_test() -> None:
    """最小自测：点列闭合、椭圆离散、变换与绘图指令字段。"""
    import sys

    circle = ellipse_points(100, 100, 10, 10, segments=8)
    assert len(circle) == 8
    assert all(len(item) == 2 for item in circle)

    shape = polygon(circle, fill="#FFFFFF", stroke="#000000", stroke_width=2)
    assert set(shape) == {"points", "fill", "stroke", "stroke_width", "closed"}
    assert shape["closed"] is True
    assert shape["points"] == circle

    moved = transform_points(circle, scale_x=2.0, scale_y=0.5, dx=5, dy=-3, pivot=(100, 100))
    assert moved[0] == [125.0, 97.0]

    line = polyline([[0, 0], [10, 5]], "#000000", 3)
    assert line["fill"] is None and line["closed"] is False

    mirrored = mirror_points([[20, 30]], 100)
    assert mirrored == [[180.0, 30.0]]

    gui_modules = [name for name in sys.modules if name.split(".")[0] in
                   ("PySide6", "PyQt5", "PyQt6", "tkinter")]
    assert gui_modules == []
    print("geometry self-test ok")


if __name__ == "__main__":
    _self_test()
