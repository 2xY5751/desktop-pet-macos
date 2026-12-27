# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""系统托盘：关闭最小化常驻；托盘菜单控制显示/隐藏/控制面板/退出。"""
from __future__ import annotations

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ui.labels import APP_NAME


class TrayIcon:
    def __init__(self, icon, on_show, on_hide, on_quit, on_panel=None, on_guide=None):
        """icon 必须是 QIcon（由 icon_factory 从 assets/白狼透明底.png 生成的多尺寸图标）。"""
        qt_icon = icon if isinstance(icon, QIcon) else QIcon()
        self._tray = QSystemTrayIcon(qt_icon)
        self._tray.setToolTip(APP_NAME)

        self._menu = QMenu()
        self._menu.addAction("显示宠物", on_show)
        self._menu.addAction("隐藏宠物", on_hide)
        if on_panel is not None:
            self._menu.addAction("控制面板", on_panel)
        if on_guide is not None:
            self._menu.addAction("玩法引导", on_guide)
        self._menu.addSeparator()
        self._menu.addAction("退出程序", on_quit)
        self._tray.setContextMenu(self._menu)

    def show(self):
        self._tray.show()

    def hide(self):
        self._tray.hide()

    def notify(self, title, message):
        self._tray.showMessage(title, message, QSystemTrayIcon.Information, 2000)
