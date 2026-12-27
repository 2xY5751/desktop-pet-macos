# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""完整档案弹窗：心情记录 / 说过的话 / 行动轨迹（每条=时间+坐标）。

- 行动轨迹默认只展示最近 3 条，点击“……”展开全部；“收起”回到折叠状态；
- 三类记录都最多展示 50 条（core 落盘时也已截断）；未解锁/脏数据安全跳过；
- 非模态弹窗，方便用户对照主面板继续互动。
"""
from __future__ import annotations

import copy
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

from ui.labels import APP_NAME, EMOTION_LABELS

MAX_PROFILE_RECORDS = 50

PROFILE_STYLE = """
QDialog#ProfileDialog { background-color: #F3F2FA; }
QFrame#ProfileCard {
    background-color: #FFFFFF;
    border: 1px solid #E7E3F5;
    border-radius: 16px;
}
QLabel#ProfileTitle { color: #302D4D; font-size: 20px; font-weight: 700; }
QLabel#ProfileSection { color: #68638A; font-size: 13px; font-weight: 600; }
QLabel#ProfileMuted { color: #9692AC; font-size: 11px; }
QListWidget {
    background-color: #FBFAFF;
    border: 1px solid #E8E5F5;
    border-radius: 10px;
    color: #3A3658;
    padding: 4px;
    outline: none;
}
QPushButton {
    background-color: transparent;
    border: none;
    color: #7A72D8;
    font-size: 16px;
    font-weight: 600;
    padding: 0px 5px;
}
QPushButton:hover { color: #655DC4; }
"""


class ProfileDialog(QDialog):
    TRAJECTORY_PREVIEW = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ProfileDialog")
        self.setWindowTitle("完整档案 - " + APP_NAME)
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setStyleSheet(PROFILE_STYLE)
        self.resize(660, 680)
        self.setMinimumSize(560, 560)

        self._records: dict = {"mood": [], "speech": [], "trajectory": []}
        self._trajectory_entries: list[dict] = []
        self._trajectory_expanded = False

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 18)
        root.setSpacing(12)

        title_row = QHBoxLayout()
        title = QLabel("完整档案")
        title.setObjectName("ProfileTitle")
        title_row.addWidget(title)
        title_row.addStretch(1)
        self._summary_label = QLabel("记录会陪着你慢慢积累")
        self._summary_label.setObjectName("ProfileMuted")
        title_row.addWidget(self._summary_label)
        root.addLayout(title_row)

        card = QFrame()
        card.setObjectName("ProfileCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(8)

        self._mood_header = self._add_section_header(layout, "心情记录")
        self._mood_list = self._make_list(min_height=110, max_height=150)
        layout.addWidget(self._mood_list, 1)

        self._speech_header = self._add_section_header(layout, "说过的话")
        self._speech_list = self._make_list(min_height=130, max_height=210)
        layout.addWidget(self._speech_list, 2)

        self._trajectory_header = self._add_section_header(layout, "行动轨迹")
        self._trajectory_list = self._make_list(min_height=84, max_height=240)
        layout.addWidget(self._trajectory_list, 1)

        actions = QHBoxLayout()
        self._trajectory_toggle = QPushButton("……")
        self._trajectory_toggle.setObjectName("EllipsisButton")
        self._trajectory_toggle.setToolTip("展开/收起行动轨迹")
        self._trajectory_toggle.clicked.connect(self._toggle_trajectory)
        self._trajectory_toggle.setVisible(False)
        actions.addWidget(self._trajectory_toggle)
        self._trajectory_hint = QLabel("")
        self._trajectory_hint.setObjectName("ProfileMuted")
        actions.addWidget(self._trajectory_hint)
        actions.addStretch(1)
        layout.addLayout(actions)

        root.addWidget(card, 1)
        self.set_data(self._records)

    @staticmethod
    def _add_section_header(layout, text):
        row = QHBoxLayout()
        label = QLabel(text)
        label.setObjectName("ProfileSection")
        row.addWidget(label)
        row.addStretch(1)
        count = QLabel("0 / 50")
        count.setObjectName("ProfileMuted")
        row.addWidget(count)
        layout.addLayout(row)
        return label, count

    @staticmethod
    def _make_list(min_height, max_height):
        widget = QListWidget()
        widget.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        widget.setWordWrap(True)
        widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        widget.setMinimumHeight(min_height)
        widget.setMaximumHeight(max_height)
        return widget

    @staticmethod
    def _format_time(timestamp) -> str:
        try:
            return time.strftime("%m-%d %H:%M", time.localtime(int(timestamp)))
        except (TypeError, ValueError, OverflowError, OSError):
            return "--"

    # ---------------- 数据 ----------------
    def set_data(self, records) -> None:
        source = records if isinstance(records, dict) else {}
        self._records = {
            "mood": copy.deepcopy(source.get("mood")) if isinstance(source.get("mood"), list) else [],
            "speech": copy.deepcopy(source.get("speech")) if isinstance(source.get("speech"), list) else [],
            "trajectory": copy.deepcopy(source.get("trajectory")) if isinstance(source.get("trajectory"), list) else [],
        }
        mood = [entry for entry in self._records["mood"] if isinstance(entry, dict)][:MAX_PROFILE_RECORDS]
        speech = [entry for entry in self._records["speech"] if isinstance(entry, dict)][:MAX_PROFILE_RECORDS]
        trajectory = [entry for entry in self._records["trajectory"] if isinstance(entry, dict)][:MAX_PROFILE_RECORDS]
        self._trajectory_entries = trajectory
        if self._trajectory_expanded and len(trajectory) <= self.TRAJECTORY_PREVIEW:
            self._trajectory_expanded = False

        self._mood_list.clear()
        for entry in mood:
            emotion = str(entry.get("emotion") or "")
            label = EMOTION_LABELS.get(emotion, emotion or "未知")
            self._mood_list.addItem("%s  %s" % (self._format_time(entry.get("time")), label))
        self._speech_list.clear()
        for entry in speech:
            text = entry.get("text")
            if isinstance(text, str) and text.strip():
                self._speech_list.addItem("%s  %s" % (self._format_time(entry.get("time")), text))
        self._mood_header[1].setText("%d / %d" % (self._mood_list.count(), MAX_PROFILE_RECORDS))
        self._speech_header[1].setText("%d / %d" % (self._speech_list.count(), MAX_PROFILE_RECORDS))
        self._trajectory_header[1].setText("%d / %d" % (len(trajectory), MAX_PROFILE_RECORDS))
        self._render_trajectory()

    def _render_trajectory(self) -> None:
        entries = self._trajectory_entries
        shown = entries if self._trajectory_expanded else entries[: self.TRAJECTORY_PREVIEW]
        self._trajectory_list.clear()
        for entry in shown:
            try:
                x = int(entry.get("x", 0))
                y = int(entry.get("y", 0))
            except (TypeError, ValueError, OverflowError):
                continue
            self._trajectory_list.addItem(
                "%s  (%d, %d)" % (self._format_time(entry.get("time")), x, y)
            )
        has_more = len(entries) > self.TRAJECTORY_PREVIEW
        self._trajectory_toggle.setVisible(has_more or self._trajectory_expanded)
        self._trajectory_toggle.setText("收起" if self._trajectory_expanded else "……")
        if not entries:
            self._trajectory_hint.setText("还没有行动轨迹")
        elif has_more:
            self._trajectory_hint.setText("共 %d 条，点击左侧按钮展开全部" % len(entries))
        else:
            self._trajectory_hint.setText("共 %d 条" % len(entries))

    def _toggle_trajectory(self) -> None:
        self._trajectory_expanded = not self._trajectory_expanded
        self._render_trajectory()

    def reset_fold(self) -> None:
        self._trajectory_expanded = False
        self._render_trajectory()
