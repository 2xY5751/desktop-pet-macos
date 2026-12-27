# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""右键功能菜单：切换皮肤（动态）、显示/隐藏宠物、关于、退出。"""
from PySide6.QtWidgets import QMenu


class ContextMenuBuilder:
    def __init__(self, get_skin_list, set_skin, on_toggle, on_about, on_quit,
                 on_zoom_in=None, on_zoom_out=None, on_zoom_reset=None,
                 on_panel=None, on_set_form=None, get_form_info=None,
                 on_guide=None):
        self._get_skin_list = get_skin_list  # () -> list[str]
        self._set_skin = set_skin            # (str) -> bool
        self._on_toggle = on_toggle
        self._on_about = on_about
        self._on_quit = on_quit
        self._on_zoom_in = on_zoom_in
        self._on_zoom_out = on_zoom_out
        self._on_zoom_reset = on_zoom_reset
        self._on_panel = on_panel            # 打开控制面板（可选）
        self._on_set_form = on_set_form      # (form_key) -> None
        self._get_form_info = get_form_info  # () -> (current_form, [(key, label), ...])
        self._on_guide = on_guide            # 打开玩法引导（可选）

    def build(self, parent) -> QMenu:
        menu = QMenu(parent)

        # 切换皮肤：动态读取核心层返回的皮肤列表，不硬编码
        skin_menu = menu.addMenu("切换皮肤")
        skins = self._get_skin_list() or []
        for name in skins:
            skin_menu.addAction(name, lambda checked=False, n=name: self._set_skin(n))
        if not skins:
            act = skin_menu.addAction("（暂无可用皮肤）")
            act.setEnabled(False)

        # 切换形态：白狼 / 人形态 / Q版，当前形态打勾并禁用
        if self._on_set_form and self._get_form_info:
            current_form, forms = self._get_form_info()
            form_menu = menu.addMenu("切换形态")
            for key, label in forms:
                act = form_menu.addAction(label)
                act.setCheckable(True)
                act.setChecked(key == current_form)
                if key == current_form:
                    act.setEnabled(False)
                act.triggered.connect(
                    lambda checked=False, k=key: self._on_set_form(k)
                )

        # 调节大小（ui 显示功能，与 core 无关）
        if self._on_zoom_in or self._on_zoom_out or self._on_zoom_reset:
            size_menu = menu.addMenu("调节大小")
            if self._on_zoom_in:
                size_menu.addAction("放大", lambda checked=False: self._on_zoom_in())
            if self._on_zoom_out:
                size_menu.addAction("缩小", lambda checked=False: self._on_zoom_out())
            if self._on_zoom_reset:
                size_menu.addAction("重置大小", lambda checked=False: self._on_zoom_reset())

        menu.addAction("显示/隐藏宠物", self._on_toggle)
        if self._on_panel:
            menu.addAction("控制面板", lambda checked=False: self._on_panel())
        if self._on_guide:
            menu.addAction("玩法引导", lambda checked=False: self._on_guide())
        menu.addAction("关于", self._on_about)
        menu.addSeparator()
        menu.addAction("退出程序", self._on_quit)
        return menu
