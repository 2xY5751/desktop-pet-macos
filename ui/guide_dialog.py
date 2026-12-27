# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""玩法引导：首次启动展示一次，也可从面板 / 右键菜单 / 托盘随时重开。

界面使用原生 QLabel 卡片，不用 QTextBrowser 渲染 HTML：正文颜色/字号可控，
不会因系统主题变成白底白字，也能紧凑排成两列、避免大片留白。
"""
from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# 每条都是直接展示的纯文本；__VOICE_HOTKEY__ 会替换成当前设置的语音热键。
GUIDE_SECTIONS: tuple[dict[str, Any], ...] = (
    {
        "title": "陪她玩",
        "accent": "#7A72D8",
        "bullets": (
            "单击 / 双击：换表情，说一句短反应。",
            "按住拖动：拎到新位置，松手后飞走或坐下。",
            "滚轮或右键「调节大小」：放大、缩小。",
        ),
    },
    {
        "title": "和她说话",
        "accent": "#5B8FD8",
        "bullets": (
            "「对话」页输入文字，Enter 发送，Ctrl+Enter 换行。",
            "按住 __VOICE_HOTKEY__（全局热键）或「按住说话（__VOICE_HOTKEY__）」按钮，松开自动识别。",
            "「语音回复」会用离线音色念出回复；右上角可勾选删除某几条，或一键清空历史。",
        ),
    },
    {
        "title": "让她照做",
        "accent": "#D58A5A",
        "bullets": (
            "位置：去右上角 / 左上角 / 左下角 / 右下角 / 中间，或「往左一点」「过来」。",
            "行为：别动 / 站住；待机 / 巡逻 / 自动。",
            "大小：放大一点 / 变小一点 / 恢复大小 / 放到最大 / 缩到最小。",
        ),
    },
    {
        "title": "给她换装",
        "accent": "#C56AA8",
        "bullets": (
            "「道具商店」用灵石买装饰；装饰为 Q版专用，人形态不显示。",
            "点「装备」戴上，点「卸下」取下；卸下后装饰仍属于你。",
            "「外观显示」切换人形态 / Q版，调缩放、互动强度与行为模式。",
        ),
    },
    {
        "title": "她会自己生活",
        "accent": "#4FA38C",
        "bullets": (
            "自动模式会飞行、坐下、打理、打字、睡觉；待机留在原地，巡逻以飞行为主。",
            "互动强度越高，越容易回应鼠标停在脸上、快速打字和深夜陪伴。",
            "开启「键鼠同步」后，你敲键盘、移鼠标时她会跟着做动作。",
        ),
    },
    {
        "title": "随时再看",
        "accent": "#8B7BC8",
        "bullets": (
            "点「对话」页右上角的「玩法引导」，或右键 / 托盘菜单里的同名入口。",
            "更完整的说明在安装目录的「使用说明.txt」。",
        ),
    },
)


def _normalize_hotkey(voice_hotkey: str) -> str:
    return str(voice_hotkey or "").strip().upper() or "F8"


def guide_sections(voice_hotkey: str = "F8") -> list[dict[str, Any]]:
    """返回替换好当前语音热键的卡片数据（不改动模块常量）。"""
    hotkey = _normalize_hotkey(voice_hotkey)
    return [
        {
            "title": section["title"],
            "accent": section["accent"],
            "bullets": [b.replace("__VOICE_HOTKEY__", hotkey) for b in section["bullets"]],
        }
        for section in GUIDE_SECTIONS
    ]


def guide_plain_text(voice_hotkey: str = "F8") -> str:
    """整页的纯文本版本，供搜索、复制与测试使用。"""
    lines: list[str] = []
    for section in guide_sections(voice_hotkey):
        lines.append(section["title"])
        lines.extend("• " + bullet for bullet in section["bullets"])
    return "\n".join(lines)


def guide_html(voice_hotkey: str = "F8") -> str:
    """兼容旧接口：生成同样内容的简单 HTML（对话框本身已不再用 HTML 渲染）。"""
    parts = ["<h2>玩法引导</h2>"]
    for section in guide_sections(voice_hotkey):
        parts.append("<h3>%s</h3>" % html.escape(section["title"]))
        for bullet in section["bullets"]:
            parts.append("<p>• %s</p>" % html.escape(bullet))
    return "\n".join(parts)


class GuideDialog(QDialog):
    """非模态玩法引导窗口；关闭后由宿主记录「已看过」。"""

    def __init__(self, parent=None, voice_hotkey: str = "F8"):
        super().__init__(parent)
        self._hotkey = _normalize_hotkey(voice_hotkey)
        self._section_cards: list[QFrame] = []
        self.setWindowTitle("玩法引导 · 虚生桌宠")
        self.setModal(False)
        self.setMinimumSize(700, 580)
        # 650 高刚好让最后一行卡片收在底部按钮上方，不留下多余的空白。
        self.resize(820, 650)
        self.setStyleSheet(
            "QDialog { background-color: #F4F1FA; }"
            "QLabel { background: transparent; }"
            "QLabel#GuideEyebrow { color: #E8E3FF; font-size: 12px; font-weight: 600; }"
            "QLabel#GuideTitle { color: #FFFFFF; font-size: 25px; font-weight: 700; }"
            "QLabel#GuideSub { color: #F0ECFF; font-size: 13px; }"
            "QLabel#GuidePill { color: #FFFFFF; background-color: rgba(255, 255, 255, 42);"
            " border-radius: 12px; padding: 5px 12px; font-size: 12px; font-weight: 600; }"
            "QLabel#GuideHint { color: #7A7393; font-size: 12px; }"
            "QPushButton#GuideOk { background-color: #6F66D2; color: #FFFFFF; border: none;"
            " border-radius: 11px; padding: 10px 26px; font-size: 13px; font-weight: 700; }"
            "QPushButton#GuideOk:hover { background-color: #5D54C3; }"
            "QPushButton#GuideOk:pressed { background-color: #5148B1; }"
            "QScrollArea#GuideScroll { background: transparent; border: none; }"
            "QScrollBar:vertical { width: 8px; background: transparent; margin: 2px 0; }"
            "QScrollBar::handle:vertical { background: #CEC8E6; border-radius: 4px; min-height: 28px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 16)
        outer.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("GuideHero")
        hero.setStyleSheet(
            "QFrame#GuideHero { border-radius: 18px; background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #6F66D2, stop:1 #A28DE8); }"
        )
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(24, 16, 22, 18)
        hero_row.setSpacing(12)
        hero_text = QVBoxLayout()
        hero_text.setSpacing(3)
        eyebrow = QLabel("初次见面 · 1 分钟读完")
        eyebrow.setObjectName("GuideEyebrow")
        hero_text.addWidget(eyebrow)
        title = QLabel("玩法引导")
        title.setObjectName("GuideTitle")
        hero_text.addWidget(title)
        subtitle = QLabel("月言能做什么、怎么和她相处，看这一页就够了。")
        subtitle.setObjectName("GuideSub")
        hero_text.addWidget(subtitle)
        hero_row.addLayout(hero_text, 1)
        pill = QLabel("6 个小贴士")
        pill.setObjectName("GuidePill")
        pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_row.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)
        outer.addWidget(hero)

        self._content = QScrollArea()
        self._content.setObjectName("GuideScroll")
        self._content.setWidgetResizable(True)
        self._content.setFrameShape(QFrame.Shape.NoFrame)
        self._content.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._content.viewport().setStyleSheet("background: transparent;")
        container = QWidget()
        container.setObjectName("GuideGrid")
        container.setStyleSheet("QWidget#GuideGrid { background: transparent; }")
        # QLabel 自动换行时 sizeHint 会虚高，默认会把滚动内容撑到 740 多像素，
        # 在底部留下大块空白并误显示滚动条。忽略这个虚高值，按实际视口高度排版；
        # 窗口被缩小时滚动条仍会按真实需要出现。
        container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 2, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for index, section in enumerate(guide_sections(self._hotkey)):
            card = self._build_card(index, section)
            self._section_cards.append(card)
            grid.addWidget(card, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._content.setWidget(container)
        outer.addWidget(self._content, 1)

        footer = QHBoxLayout()
        footer.setSpacing(12)
        hint = QLabel("首次启动自动展示一次 · 关闭后也能从面板或右键菜单重开")
        hint.setObjectName("GuideHint")
        hint.setWordWrap(True)
        footer.addWidget(hint, 1)
        self._ok_button = QPushButton("知道了，开始玩")
        self._ok_button.setObjectName("GuideOk")
        self._ok_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ok_button.setDefault(True)
        self._ok_button.clicked.connect(self.accept)
        footer.addWidget(self._ok_button, 0, Qt.AlignmentFlag.AlignRight)
        outer.addLayout(footer)

        self._plain_text = guide_plain_text(self._hotkey)

    def _build_card(self, index: int, section: dict[str, Any]):
        card = QFrame()
        card.setObjectName("GuideCard")
        card.setStyleSheet(
            "QFrame#GuideCard { background-color: #FFFFFF; border: 1px solid #E4DFF4; border-radius: 15px; }"
        )
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(15, 12, 15, 13)
        layout.setSpacing(7)
        header = QHBoxLayout()
        header.setSpacing(8)
        badge = QLabel("%02d" % (index + 1))
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            "QLabel { background-color: %s; color: #FFFFFF; border-radius: 9px;"
            " padding: 2px 6px; font-size: 11px; font-weight: 700; }" % section["accent"]
        )
        header.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        title = QLabel(section["title"])
        title.setStyleSheet("QLabel { color: #302D4D; font-size: 15px; font-weight: 700; }")
        header.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        layout.addLayout(header)
        for bullet in section["bullets"]:
            item = QLabel("•  " + bullet)
            item.setWordWrap(True)
            item.setTextFormat(Qt.TextFormat.PlainText)
            item.setStyleSheet("QLabel { color: #494461; font-size: 13px; }")
            item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            item.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            layout.addWidget(item)
        return card

    def content_text(self) -> str:
        """页面中可见正文的纯文本（测试/可访问性使用）。"""
        return self._plain_text


__all__ = [
    "GUIDE_SECTIONS",
    "guide_sections",
    "guide_plain_text",
    "guide_html",
    "GuideDialog",
]
