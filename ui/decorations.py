# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""纯代码头饰 / 配饰：不依赖额外 PNG 素材，用 QPainter 在立绘归一化坐标上现画。

PetView 先把 painter 变换到「当前立绘矩形 = 0..1 × 0..1」的单位坐标，再调用
``paint_decorations(painter, anchor, headwear, accessory, seconds)``。
``anchor`` 是当前帧“头顶”的归一化坐标，由 ``detect_head_anchor`` 从立绘的
alpha 轮廓自动探测：坐、睡、趴、飞…各帧的头部位置不同时，装饰也会跟着头走。

绘制只用 QPainter 几何图形（椭圆、路径、多边形、渐变），不读写磁盘、不联网。
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

HEADWEAR_NAMES: tuple[str, ...] = ("bow", "flower", "crown", "halo")
ACCESSORY_NAMES: tuple[str, ...] = ("stars",)


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _color(value, alpha: int = 255) -> QColor:
    color = QColor(value)
    if not color.isValid():
        color = QColor("#F4C95A")
    try:
        color.setAlpha(max(0, min(255, int(alpha))))
    except (TypeError, ValueError):
        pass
    return color


def _pen(value, width: float, alpha: int = 255) -> QPen:
    pen = QPen(_color(value, alpha), float(width))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _finite(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def _safe_anchor(anchor):
    try:
        ax, ay = float(anchor[0]), float(anchor[1])
    except (TypeError, ValueError, IndexError, OverflowError):
        return (0.5, 0.06)
    if not (math.isfinite(ax) and math.isfinite(ay)):
        return (0.5, 0.06)
    return (max(0.0, min(1.0, ax)), max(0.0, min(1.0, ay)))


def detect_head_anchor(image) -> tuple[float, float]:
    """从立绘 alpha 轮廓探测“头顶中心”的归一化坐标（u, v）。

    - 先找第一条 alpha >= 40 的行作为 top；
    - 取顶部 h*8% 的窄带，算其中不透明像素的 x 重心作为 head_u。
    读不到透明图/空图时回退 (0.5, 0.06)，绝不抛异常。
    """
    if not isinstance(image, QImage) or image.isNull():
        return (0.5, 0.06)
    try:
        img = image.convertToFormat(QImage.Format.Format_RGBA8888)
        if img.width() <= 0 or img.height() <= 0:
            return (0.5, 0.06)
        if max(img.width(), img.height()) > 128:
            img = img.scaled(
                128,
                128,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
        w, h = img.width(), img.height()
        threshold = 40
        top = None
        for y in range(h):
            for x in range(w):
                if img.pixelColor(x, y).alpha() >= threshold:
                    top = y
                    break
            if top is not None:
                break
        if top is None:
            return (0.5, 0.06)
        band_end = min(h, top + max(1, int(round(h * 0.08))))
        total = 0
        weighted = 0.0
        for y in range(top, band_end):
            for x in range(w):
                if img.pixelColor(x, y).alpha() >= threshold:
                    total += 1
                    weighted += x
        u = (weighted / total / w) if total else 0.5
        return (max(0.0, min(1.0, u)), top / float(h))
    except Exception:
        return (0.5, 0.06)


# ---------------------------------------------------------------------------
# 头饰
# ---------------------------------------------------------------------------
def _draw_crown(p: QPainter, ax: float, ay: float, t: float) -> None:
    """小皇冠：金色三尖冠 + 底座三颗宝石，微微左右晃。"""
    base_y = min(0.97, ay + 0.046)
    h = min(0.058, max(0.022, base_y - 0.016))
    w = 0.158
    p.save()
    try:
        p.translate(ax, base_y)
        p.rotate(math.sin(t * 1.5) * 1.8)
        points = [
            (-w / 2.0, 0.0),
            (-w / 2.0, -h * 0.72),
            (-w * 0.30, -h),
            (-w * 0.12, -h * 0.42),
            (0.0, -h * 1.08),
            (w * 0.12, -h * 0.42),
            (w * 0.30, -h),
            (w / 2.0, -h * 0.72),
            (w / 2.0, 0.0),
        ]
        polygon = QPolygonF([QPointF(x, y) for x, y in points])
        p.setBrush(_color("#F7CB52"))
        p.setPen(_pen("#A77715", 0.009))
        p.drawPolygon(polygon)

        # 底座金边
        p.setBrush(_color("#E8B33F"))
        p.setPen(_pen("#A77715", 0.008))
        p.drawRoundedRect(QRectF(-w / 2.0, -h * 0.34, w, h * 0.36), 0.012, 0.012)

        # 三颗小宝石
        gems = (
            (-w * 0.25, -h * 0.16, 0.012, "#FF6B8B"),
            (0.0, -h * 0.16, 0.014, "#7FD8FF"),
            (w * 0.25, -h * 0.16, 0.012, "#B58CFF"),
        )
        for gx, gy, gr, gcolor in gems:
            p.setBrush(_color(gcolor))
            p.setPen(_pen("#FFFFFF", 0.004, 210))
            p.drawEllipse(QRectF(gx - gr, gy - gr, gr * 2.0, gr * 2.0))

        # 冠尖小亮点
        for tx, ty in ((-w * 0.30, -h), (0.0, -h * 1.08), (w * 0.30, -h)):
            p.setBrush(_color("#FFF3C4", 225))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(tx - 0.008, ty - 0.008, 0.016, 0.016))
    finally:
        p.restore()


def _draw_bow(p: QPainter, ax: float, ay: float, t: float) -> None:
    """蝴蝶结：别在耳侧，双环 + 下垂飘带，随动作轻晃。"""
    cx = min(0.93, ax + 0.115)
    cy = min(0.93, ay + 0.085)
    p.save()
    try:
        p.translate(cx, cy)
        p.rotate(-14.0 + math.sin(t * 2.0) * 3.0)

        # 飘带（先画，压在环下面）
        p.setBrush(_color("#FF8FAF"))
        p.setPen(_pen("#C9547A", 0.008))
        tail_l = QPainterPath()
        tail_l.moveTo(-0.006, 0.006)
        tail_l.lineTo(-0.038, 0.060)
        tail_l.lineTo(-0.014, 0.048)
        tail_l.lineTo(-0.002, 0.022)
        tail_l.closeSubpath()
        p.drawPath(tail_l)
        tail_r = QPainterPath()
        tail_r.moveTo(0.006, 0.006)
        tail_r.lineTo(0.038, 0.060)
        tail_r.lineTo(0.014, 0.048)
        tail_r.lineTo(0.002, 0.022)
        tail_r.closeSubpath()
        p.drawPath(tail_r)

        # 两个环
        for sign in (-1.0, 1.0):
            p.save()
            p.translate(sign * 0.036, 0.0)
            p.rotate(sign * 18.0)
            p.setBrush(_color("#FFA6C1"))
            p.setPen(_pen("#C9547A", 0.008))
            p.drawEllipse(QRectF(-0.038, -0.026, 0.076, 0.052))
            p.setBrush(_color("#FFC9DA", 200))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(-0.022, -0.013, 0.044, 0.026))
            p.restore()

        # 中心结
        p.setBrush(_color("#FF7EA3"))
        p.setPen(_pen("#C9547A", 0.008))
        p.drawEllipse(QRectF(-0.017, -0.017, 0.034, 0.034))
        p.setBrush(_color("#FFD3E0", 220))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(-0.008, -0.009, 0.012, 0.012))
    finally:
        p.restore()


def _draw_flower(p: QPainter, ax: float, ay: float, t: float) -> None:
    """小白花：五片花瓣 + 黄蕊 + 一片绿叶，别在另一侧发间。"""
    cx = max(0.06, ax - 0.115)
    cy = min(0.93, ay + 0.085)
    p.save()
    try:
        p.translate(cx, cy)
        p.rotate(math.sin(t * 1.7) * 4.0)

        # 绿叶
        p.save()
        p.translate(0.034, 0.030)
        p.rotate(38.0)
        p.setBrush(_color("#8FCF8A"))
        p.setPen(_pen("#4C8B46", 0.007))
        p.drawEllipse(QRectF(-0.028, -0.011, 0.056, 0.022))
        p.restore()

        # 花瓣
        p.setBrush(_color("#FFF6FA"))
        p.setPen(_pen("#D8A7BC", 0.007))
        for i in range(5):
            p.save()
            p.rotate(i * 72.0 + math.sin(t * 1.2) * 2.0)
            p.drawEllipse(QRectF(-0.018, -0.056, 0.036, 0.054))
            p.restore()

        # 花蕊
        p.setBrush(_color("#FFE27A"))
        p.setPen(_pen("#C99A2E", 0.006))
        p.drawEllipse(QRectF(-0.017, -0.017, 0.034, 0.034))
        p.setBrush(_color("#FFF7D0", 220))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(-0.008, -0.010, 0.010, 0.010))
    finally:
        p.restore()


def _draw_halo(p: QPainter, ax: float, ay: float, t: float) -> None:
    """月晕光环：一圈暖金柔光，半径与亮度轻轻呼吸。"""
    cy = ay + 0.036
    rx = 0.112 + 0.005 * math.sin(t * 1.7)
    ry = 0.029 + 0.002 * math.sin(t * 1.7)
    p.save()
    try:
        p.setBrush(Qt.BrushStyle.NoBrush)
        # 外圈柔和光晕
        p.setPen(_pen("#FFDF8A", 0.036, 70))
        p.drawEllipse(QRectF(ax - rx, cy - ry, rx * 2.0, ry * 2.0))
        p.setPen(_pen("#F2C14E", 0.015, 245))
        p.drawEllipse(QRectF(ax - rx, cy - ry, rx * 2.0, ry * 2.0))
        p.setPen(_pen("#FFF4C7", 0.005, 220))
        p.drawEllipse(QRectF(ax - rx * 0.985, cy - ry * 0.985, rx * 1.97, ry * 1.97))

        # 光环上的几点柔光
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(6):
            theta = math.pi * 2.0 * i / 6.0 + t * 0.7
            gx = ax + math.cos(theta) * rx
            gy = cy + math.sin(theta) * ry
            pulse = 0.006 + 0.003 * math.sin(t * 3.0 + i * 1.1)
            p.setBrush(_color("#FFF8D8", 235))
            p.drawEllipse(QRectF(gx - pulse, gy - pulse, pulse * 2.0, pulse * 2.0))
    finally:
        p.restore()


# ---------------------------------------------------------------------------
# 配饰
# ---------------------------------------------------------------------------
def _star_polygon(cx: float, cy: float, r: float) -> QPolygonF:
    pts = []
    for i in range(8):
        angle = -math.pi / 2.0 + math.pi * i / 4.0
        radius = r if i % 2 == 0 else r * 0.36
        pts.append(QPointF(cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    return QPolygonF(pts)


def _draw_stars(p: QPainter, ax: float, ay: float, t: float) -> None:
    """星屑：四颗绕在身体周围、一闪一闪的小星星。"""
    specs = (
        (-0.20, 0.23, 0.038, "#F7CB52", 0.0),
        (0.255, 0.32, 0.031, "#8FD3FF", 1.3),
        (-0.13, 0.57, 0.028, "#CDB4FF", 2.1),
        (0.20, 0.61, 0.024, "#FFB3C1", 0.7),
    )
    p.save()
    try:
        for dx, dy, r, color, phase in specs:
            cx = max(0.04, min(0.96, ax + dx + math.sin(t * 0.8 + phase) * 0.012))
            cy = max(0.04, min(0.96, ay + dy + math.sin(t * 1.3 + phase) * 0.016))
            rr = r * (0.72 + 0.28 * math.sin(t * 3.0 + phase))
            if rr < 0.006:
                rr = 0.006
            # 光晕
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_color(color, 45))
            p.drawEllipse(QRectF(cx - rr * 1.9, cy - rr * 1.9, rr * 3.8, rr * 3.8))
            # 星形
            p.setBrush(_color(color, 240))
            p.setPen(_pen("#FFFFFF", 0.004, 210))
            p.drawPolygon(_star_polygon(cx, cy, rr))
    finally:
        p.restore()


_DRAWERS = {
    "bow": _draw_bow,
    "flower": _draw_flower,
    "crown": _draw_crown,
    "halo": _draw_halo,
    "stars": _draw_stars,
}


def paint_decorations(
    painter: QPainter,
    anchor,
    headwear="none",
    accessory="none",
    seconds: float = 0.0,
) -> None:
    """在单位坐标（立绘矩形 0..1）里画头饰 + 配饰；未知名字/异常数据一律忽略不崩。

    当前只在 Q版 立绘上启用（人形态暂时不显示装饰，由 ui.main 传入 none）。
    """
    if not isinstance(painter, QPainter) or not painter.isActive():
        return
    ax, ay = _safe_anchor(anchor)
    t = _finite(seconds, 0.0)
    names = []
    if isinstance(headwear, str) and headwear in HEADWEAR_NAMES:
        names.append(headwear)
    if isinstance(accessory, str) and accessory in ACCESSORY_NAMES:
        names.append(accessory)
    if not names:
        return
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for name in names:
            drawer = _DRAWERS.get(name)
            if drawer is None:
                continue
            try:
                painter.save()
                try:
                    drawer(painter, ax, ay, t)
                finally:
                    painter.restore()
            except Exception:
                continue
    finally:
        painter.restore()


__all__ = [
    "HEADWEAR_NAMES",
    "ACCESSORY_NAMES",
    "detect_head_anchor",
    "paint_decorations",
]
