# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""主窗口：无边框、透明、置顶；角色立绘容器 + 拖拽 + 鼠标事件转发 + 右键菜单。

本版删除 AI 流式气泡逻辑；新增悬停坐标转发（用于脸部回望）与窗口几何变化信号
（用于 settings.json 保存窗口尺寸/位置）。
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QWidget

from ui import event_bridge as eb
from ui import interface as iface
from ui.labels import APP_NAME

PET_SIZE = 200
BUBBLE_AREA_H = 70
DRAG_THRESHOLD = 5
MIN_SIZE = 80
MAX_SIZE = 600


class PetWindow(QWidget):
    size_changed = Signal(int, int)
    geometry_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        if sys.platform == "darwin":
            # Qt.Tool 在 macOS 默认随应用失去前台而隐藏；桌宠必须切到别的应用后仍在桌面。
            always_show = getattr(Qt, "WA_MacAlwaysShowToolWindow", None)
            if always_show is not None:
                self.setAttribute(always_show, True)
        self.setMouseTracking(True)

        self._view = None
        self._bubble = None
        self._bubble_h = BUBBLE_AREA_H
        self._resize_anim = None

        self._press_global = None
        self._press_window_pos = None
        self._dragging = False

        self._forward_input = None
        self._build_menu = None
        self._on_close_to_tray = None
        self._on_quit = None

    # ---------------- 装配 ----------------
    def set_children(self, view, bubble):
        self._view = view
        self._bubble = bubble
        view.setParent(self)
        bubble.setParent(self)
        w = view.width()
        h = view.height()
        self._bubble_h = self._bubble_height_for(h)
        self.setFixedSize(w, h + self._bubble_h)
        self._view.setGeometry(0, self._bubble_h, w, h)
        self._bubble.set_scale_for_pet_width(w)
        view.installEventFilter(self)
        bubble.installEventFilter(self)
        view.setMouseTracking(True)

    def set_forward_input(self, fn):
        self._forward_input = fn

    def set_menu_builder(self, fn):
        self._build_menu = fn

    def set_on_close_to_tray(self, fn):
        self._on_close_to_tray = fn

    def set_on_quit(self, fn):
        self._on_quit = fn

    # ---------------- 定位 ----------------
    def center_bottom(self):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.left() + (area.width() - self.width()) // 2,
                  area.bottom() - self.height())

    def place_at(self, x, y):
        """放到指定位置并夹取到可见屏幕内。"""
        try:
            self.move(int(x), int(y))
        except (TypeError, ValueError):
            self.center_bottom()
            return
        self._move_clamped(self.pos())

    def move_by(self, dx, dy):
        self._move_clamped(self.pos() + QPoint(int(dx), int(dy)))

    def _move_clamped(self, pos):
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x = max(area.left(), min(pos.x(), area.right() - self.width() + 1))
        y = max(area.top(), min(pos.y(), area.bottom() - self.height() + 1))
        self.move(x, y)

    def moveEvent(self, event):  # noqa: N802
        super().moveEvent(event)
        self.geometry_changed.emit()

    # ---------------- 每帧刷新 ----------------
    def apply_frame(self, frame: dict, sprite=None):
        """更新本帧的气泡与角色立绘；``sprite`` 为 SpriteStore 返回的 QPixmap（或 None）。"""
        if self._view is None:
            return
        self._view.set_sprite(sprite)
        show_bubble = bool(frame.get(iface.KEY_SHOW_BUBBLE))
        bubble_text = frame.get(iface.KEY_BUBBLE_TEXT) or ""
        if show_bubble and bubble_text:
            self._bubble.show_text(bubble_text)
            self._reposition_bubble()
        else:
            self._bubble.hide_text()

    def _reposition_bubble(self):
        b = self._bubble
        if b is None or self._view is None:
            return
        x = (self._view.width() - b.width()) // 2
        y = max(0, self._bubble_h - b.height())
        b.move(x, y)

    # ---------------- 自由调节大小 ----------------
    def _bubble_height_for(self, h):
        return max(40, min(90, int(h * 0.35)))

    def _clamp_size(self, w, h):
        return (max(MIN_SIZE, min(int(w), MAX_SIZE)), max(MIN_SIZE, min(int(h), MAX_SIZE)))

    def current_pet_size(self):
        if self._view is None:
            return (PET_SIZE, PET_SIZE)
        return (self._view.width(), self._view.height())

    def _apply_size(self, w, h):
        w, h = self._clamp_size(w, h)
        if (w, h) == (self._view.width(), self._view.height()):
            return
        old_bottom = self.y() + self.height()
        self._bubble_h = self._bubble_height_for(h)
        self._view.setFixedSize(w, h)
        self._view.setGeometry(0, self._bubble_h, w, h)
        self._bubble.set_scale_for_pet_width(w)
        self.setFixedSize(w, h + self._bubble_h)
        self.move(self.x(), old_bottom - self.height())
        self._move_clamped(self.pos())
        self._reposition_bubble()
        self.update()

    def set_pet_size(self, w, h, animate=False):
        if self._view is None:
            return
        target = self._clamp_size(w, h)
        if not animate:
            self._apply_size(*target)
            self.size_changed.emit(*self.current_pet_size())
            return
        start = self.current_pet_size()
        if start == target:
            return
        if self._resize_anim is not None:
            self._resize_anim.stop()
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(160)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(
            lambda v, s=start, t=target: self._apply_size(
                int(s[0] + (t[0] - s[0]) * v),
                int(s[1] + (t[1] - s[1]) * v),
            )
        )
        anim.finished.connect(self._on_resize_finished)
        anim.start(QVariantAnimation.DeleteWhenStopped)
        self._resize_anim = anim

    def _on_resize_finished(self):
        self._resize_anim = None
        self.size_changed.emit(*self.current_pet_size())

    def scale_pet(self, factor):
        w, h = self.current_pet_size()
        self.set_pet_size(int(w * factor), int(h * factor), animate=True)

    def reset_pet_size(self):
        self.set_pet_size(PET_SIZE, PET_SIZE, animate=True)

    def _handle_wheel(self, e):
        delta = e.angleDelta().y()
        if delta > 0:
            self.scale_pet(1.1)
        elif delta < 0:
            self.scale_pet(0.9)

    def wheelEvent(self, e):  # noqa: N802
        self._handle_wheel(e)
        e.accept()

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Wheel:
            self._handle_wheel(event)
            return True
        if obj is self._view and event.type() == QEvent.Type.MouseMove:
            # 鼠标移动（悬停）坐标转发给 core，用于“停在脸上→回望”。
            if event.buttons() == Qt.NoButton and self._forward_input:
                pos = event.position()
                param = eb.make_scene_param(pos, self._view.width(), self._view.height())
                self._forward_input(iface.EVENT_HOVER_MOVE, param)
            return False
        return super().eventFilter(obj, event)

    # ---------------- 鼠标事件 ----------------
    def _scene_param(self, event):
        """把窗口内坐标换算为基准画布坐标（扣除顶部气泡区）。"""
        if self._view is None:
            return {iface.PARAM_X: 0.0, iface.PARAM_Y: 0.0}
        pos = event.position()
        local = QPointF(pos.x(), pos.y())
        if event.position().y() >= self._bubble_h:
            local = QPointF(pos.x(), pos.y() - self._bubble_h)
        return eb.make_scene_param(local, self._view.width(), self._view.height())

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton:
            self._press_global = e.globalPosition().toPoint()
            self._press_window_pos = self.pos()
            self._dragging = False

    def mouseMoveEvent(self, e):  # noqa: N802
        if not (e.buttons() & Qt.LeftButton) or self._press_global is None:
            return
        delta = e.globalPosition().toPoint() - self._press_global
        if not self._dragging and delta.manhattanLength() >= DRAG_THRESHOLD:
            self._dragging = True
            if self._forward_input:
                self._forward_input(eb.DRAG_START, eb.make_param(self._press_global))
        if self._dragging:
            self._move_clamped(self._press_window_pos + delta)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton:
            return
        if self._dragging:
            if self._forward_input:
                self._forward_input(eb.DRAG_END, eb.make_param(e.globalPosition().toPoint()))
                # 拖拽后同步窗口锚点给 core：记录行动轨迹，并保持核心运行态位置一致。
                self._forward_input(
                    iface.EVENT_WINDOW_POSITION,
                    {iface.PARAM_X: int(self.x()), iface.PARAM_Y: int(self.y())},
                )
        else:
            if self._forward_input:
                self._forward_input(eb.CLICK_LEFT, self._scene_param(e))
        self._press_global = None
        self._dragging = False

    def contextMenuEvent(self, e):  # noqa: N802
        if self._forward_input:
            self._forward_input(eb.CLICK_RIGHT, self._scene_param(e))
        if self._build_menu:
            menu = self._build_menu(self)
            if menu is not None:
                menu.exec(e.globalPos())
        e.accept()

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton and self._forward_input:
            self._forward_input(eb.DOUBLE_CLICK, self._scene_param(e))

    def _cursor_scene_param(self):
        if self._view is None:
            return {iface.PARAM_X: 0.0, iface.PARAM_Y: 0.0}
        pos = self._view.mapFromGlobal(QCursor.pos())
        return eb.make_scene_param(QPointF(pos.x(), pos.y()), self._view.width(), self._view.height())

    def enterEvent(self, e):  # noqa: N802
        if self._forward_input:
            self._forward_input(eb.HOVER_ENTER, self._cursor_scene_param())

    def leaveEvent(self, e):  # noqa: N802
        if self._forward_input:
            self._forward_input(eb.HOVER_LEAVE, {})

    # ---------------- 关闭 = 最小化到托盘 ----------------
    def closeEvent(self, e):  # noqa: N802
        if self._on_close_to_tray is not None:
            self._on_close_to_tray()
            e.ignore()
        else:
            e.accept()
