# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本地对话气泡：自动换行、按文字自适应宽高、到时自动隐藏。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QLabel, QWidget


class Bubble(QWidget):
    DEFAULT_DURATION_MS = 3000
    BASE_FONT_PX = 13
    BASE_WIDTH_RATIO = 0.9

    def __init__(self, parent=None, max_width=180, duration_ms=DEFAULT_DURATION_MS):
        super().__init__(parent)
        self._duration_ms = duration_ms
        self._max_width = max_width
        self._font_px = self.BASE_FONT_PX
        self.setAttribute(Qt.WA_TranslucentBackground)

        self._label = QLabel(self)
        self._label.setWordWrap(True)
        self._label.setAlignment(Qt.AlignCenter)
        self._apply_style()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide_text)
        self.hide()

    # ---------------- 随宠物尺寸自适应 ----------------
    def set_scale_for_pet_width(self, pet_w):
        self._max_width = max(60, int(pet_w * self.BASE_WIDTH_RATIO))
        self.set_font_px(int(round(self.BASE_FONT_PX * pet_w / 200)))

    def set_max_width(self, w):
        self._max_width = max(60, int(w))

    def set_font_px(self, px):
        self._font_px = max(9, min(int(px), 30))
        self._apply_style()

    def _apply_style(self):
        font = self._label.font()
        font.setPixelSize(self._font_px)
        self._label.setFont(font)
        radius = self._font_px // 2 + 4
        vpad = max(2, self._font_px // 2)
        hpad = max(4, self._font_px)
        self._label.setStyleSheet(
            "QLabel {"
            " background-color: rgba(255,255,255,232);"
            " color: #333333;"
            " border: 1px solid #cccccc;"
            " border-radius: %dpx;"
            " padding: %dpx %dpx;"
            "}" % (radius, vpad, hpad)
        )

    # ---------------- 显示 / 隐藏 ----------------
    def _layout(self, text):
        self._label.setText(text)
        font = self._label.font()
        fm = QFontMetrics(font)
        vpad = max(2, self._font_px // 2)
        hpad = max(4, self._font_px)
        text_max_w = max(20, self._max_width - 2 * hpad - 2)
        rect = fm.boundingRect(0, 0, text_max_w, 100000, Qt.TextWordWrap, text)
        w = max(24, min(rect.width() + 2 * hpad + 2, self._max_width))
        h = max(self._font_px + 2 * vpad + 2, rect.height() + 2 * vpad + 2)
        self._label.setGeometry(0, 0, w, h)
        self.resize(w, h)
        return w, h

    def show_text(self, text):
        text = "" if text is None else str(text)
        if not text:
            self.hide_text()
            return
        self._layout(text)
        self.show()
        self.raise_()
        self._timer.start(self._duration_ms)

    def hide_text(self):
        self._timer.stop()
        self.hide()


def _self_test() -> None:
    """最小自测（offscreen）：气泡显示、自动隐藏、空文本隐藏。"""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    bubble = Bubble(duration_ms=50)
    bubble.show_text("本地气泡")
    app.processEvents()
    assert bubble.isVisible() and bubble._timer.isActive()
    QTest.qWait(80)
    assert not bubble.isVisible()
    bubble.show_text("")
    assert not bubble.isVisible()
    print("bubble self-test ok")


if __name__ == "__main__":
    _self_test()
