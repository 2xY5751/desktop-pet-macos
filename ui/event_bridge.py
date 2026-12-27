# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""事件转发辅助：把 Qt 坐标组装成 core 约定的 param 字典。

事件类型常量与 param 字段名来自 ui.interface（契约唯一事实来源）。
"""
from __future__ import annotations

from ui import interface as iface

CLICK_LEFT = iface.EVENT_CLICK_LEFT
CLICK_RIGHT = iface.EVENT_CLICK_RIGHT
DRAG_START = iface.EVENT_DRAG_START
DRAG_END = iface.EVENT_DRAG_END
DOUBLE_CLICK = iface.EVENT_DOUBLE_CLICK
HOVER_ENTER = iface.EVENT_HOVER_ENTER
HOVER_LEAVE = iface.EVENT_HOVER_LEAVE
HOVER_MOVE = iface.EVENT_HOVER_MOVE


def make_param(pos, **extra):
    """把 QPoint/QPointF 组装成全局/窗口坐标字典。"""
    param = {iface.PARAM_X: int(pos.x()), iface.PARAM_Y: int(pos.y())}
    param.update(extra)
    return param


def make_scene_param(pos, view_width, view_height):
    """把宠物显示区内的像素坐标归一化到 200×200 基准画布坐标。

    这样窗口缩放后，core 的脸部判定区与点击方向语义不变。
    """
    try:
        width = float(view_width)
        height = float(view_height)
        x = float(pos.x())
        y = float(pos.y())
    except (TypeError, ValueError, AttributeError):
        return {iface.PARAM_X: 0.0, iface.PARAM_Y: 0.0}
    if width <= 0 or height <= 0:
        return {iface.PARAM_X: 0.0, iface.PARAM_Y: 0.0}
    return {
        iface.PARAM_X: round(x * iface.BASE_SCENE_WIDTH / width, 2),
        iface.PARAM_Y: round(y * iface.BASE_SCENE_HEIGHT / height, 2),
    }
