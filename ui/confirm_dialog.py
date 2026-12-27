# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""轻量确认框：与面板一致的浅紫白主题、中文按钮，不跟随系统深色对话框变黑。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

_CARD_QSS = """
QFrame#ConfirmCard {
    background-color: #FBFAFF;
    border: 1px solid #E2DDF3;
    border-radius: 18px;
}
QLabel { background: transparent; }
QLabel#ConfirmBadge {
    background-color: #FCE7E1;
    color: #D96F5D;
    border: 1px solid #F8D1C8;
    border-radius: 23px;
    font-size: 24px;
    font-weight: 800;
}
QLabel#ConfirmTitle { color: #2D294A; font-size: 18px; font-weight: 700; }
QLabel#ConfirmMessage { color: #4C4666; font-size: 13px; }
QLabel#ConfirmDetail {
    color: #716A8A; font-size: 12px; background-color: #F4F1FA;
    border-radius: 10px; padding: 8px 10px;
}
QPushButton#ConfirmCancel {
    background-color: #F0EDF8; color: #5F597C; border: 1px solid #DDD7EE;
    border-radius: 10px; padding: 9px 22px; font-size: 13px; font-weight: 600;
}
QPushButton#ConfirmCancel:hover { background-color: #E8E3F6; }
QPushButton#ConfirmCancel:pressed { background-color: #DDD6F0; }
QPushButton#ConfirmDanger {
    background-color: #E78373; color: #FFFFFF; border: none;
    border-radius: 10px; padding: 9px 22px; font-size: 13px; font-weight: 700;
}
QPushButton#ConfirmDanger:hover { background-color: #D97162; }
QPushButton#ConfirmDanger:pressed { background-color: #C76558; }
"""


class ConfirmDialog(QDialog):
    """自绘圆角确认框；按 Esc / 点 × 均返回取消，Enter 默认也是取消。"""

    def __init__(
        self,
        parent=None,
        *,
        title: str,
        message: str,
        detail: str = "",
        confirm_text: str = "确定",
        cancel_text: str = "取消",
        danger: bool = True,
    ):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle(title)
        self.setStyleSheet(_CARD_QSS)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        # Shadow effect needs transparent margins around the card.
        card = QFrame()
        card.setObjectName("ConfirmCard")
        card.setMinimumWidth(430)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(48, 38, 96, 60))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        content = QVBoxLayout(card)
        content.setContentsMargins(26, 16, 26, 22)
        content.setSpacing(0)

        # 顶行只放居中的提醒图标；不设右上角 ×，关闭/放弃只走底部“取消”或 Esc。
        top = QHBoxLayout()
        top.setSpacing(0)
        top.addStretch(1)
        badge = QLabel("!" if danger else "i")
        badge.setObjectName("ConfirmBadge")
        badge.setFixedSize(46, 46)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(badge)
        top.addStretch(1)
        content.addLayout(top)

        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.setContentsMargins(0, 10, 0, 0)
        title_label = QLabel(title)
        title_label.setObjectName("ConfirmTitle")
        title_label.setWordWrap(True)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        texts.addWidget(title_label)
        texts.addSpacing(7)
        message_label = QLabel(message)
        message_label.setObjectName("ConfirmMessage")
        message_label.setWordWrap(True)
        message_label.setTextFormat(Qt.TextFormat.PlainText)
        message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        texts.addWidget(message_label)
        content.addLayout(texts)

        if detail:
            content.addSpacing(14)
            detail_label = QLabel(detail)
            detail_label.setObjectName("ConfirmDetail")
            detail_label.setWordWrap(True)
            detail_label.setTextFormat(Qt.TextFormat.PlainText)
            detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            content.addWidget(detail_label)

        content.addSpacing(18)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self._cancel_button = QPushButton(cancel_text)
        self._cancel_button.setObjectName("ConfirmCancel")
        self._cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_button.clicked.connect(self.reject)
        self._cancel_button.setDefault(True)
        self._cancel_button.setMinimumHeight(38)
        actions.addWidget(self._cancel_button, 1)
        self._confirm_button = QPushButton(confirm_text)
        self._confirm_button.setObjectName("ConfirmDanger" if danger else "ConfirmPrimary")
        self._confirm_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_button.clicked.connect(self.accept)
        self._confirm_button.setAutoDefault(False)
        self._confirm_button.setMinimumHeight(38)
        actions.addWidget(self._confirm_button, 1)
        content.addLayout(actions)

        self._cancel_button.setFocus()
        self.adjustSize()
        self.setFixedWidth(max(500, self.sizeHint().width()))

    def showEvent(self, event):
        # 每次打开都居中在所属窗口上；父窗口隐藏时交给 Qt 居中到屏幕。
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is not None:
            parent_window = parent.window()
            if parent_window is not None and parent_window.isVisible():
                target = parent_window.frameGeometry().center()
                self.move(target.x() - self.width() // 2, target.y() - self.height() // 2)

    @classmethod
    def ask(cls, parent=None, **kwargs) -> bool:
        """弹出模态确认框；仅点击确认按钮（或代码 accept）返回 True。"""
        dialog = cls(parent, **kwargs)
        return dialog.exec() == QDialog.DialogCode.Accepted


__all__ = ["ConfirmDialog"]
