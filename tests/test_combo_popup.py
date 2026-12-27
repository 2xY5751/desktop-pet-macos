# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""Bugfix 回归：QComboBox 下拉项文字可见、hover/选中高亮规则、选择生效。"""
from __future__ import annotations

import copy
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from tests._support import isolated_pet_data  # noqa: E402
from PySide6.QtGui import QPalette  # noqa: E402
from PySide6.QtWidgets import QAbstractItemView, QApplication  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui.control_panel import PANEL_STYLE, ControlPanel  # noqa: E402
from ui.labels import SKIN_LABELS  # noqa: E402
from ui.main import PetApp  # noqa: E402


def _flat_style(text: str) -> str:
    return " ".join(text.split())


class ComboStyleRuleTests(unittest.TestCase):
    def test_panel_style_contains_popup_view_palette_and_item_rules(self):
        flat = _flat_style(PANEL_STYLE)
        expected_rules = (
            "QComboBox QAbstractItemView { background-color: #FFFFFF; color: #3A3658; "
            "border: 1px solid #E4E0F4; border-radius: 8px; padding: 4px; outline: none; "
            "selection-background-color: #E9E6FC; selection-color: #3A3658; }",
            "QComboBox QAbstractItemView::item { min-height: 26px; padding: 4px 8px; "
            "border-radius: 6px; color: #3A3658; }",
            "QComboBox QAbstractItemView::item:hover { background-color: #F2F0FE; color: #3A3658; }",
            "QComboBox QAbstractItemView::item:selected { background-color: #E9E6FC; color: #3A3658; }",
        )
        for rule in expected_rules:
            with self.subTest(rule=rule[:48]):
                self.assertIn(rule, flat)
        # 选中/hover 均是深紫字 + 浅色高亮底，不再是白底白字
        self.assertIn("selection-color: #3A3658", flat)
        self.assertIn("item:selected { background-color: #E9E6FC;", flat)
        self.assertIn("item:hover { background-color: #F2F0FE;", flat)
        self.assertNotIn("QComboBox QAbstractItemView { background-color: #FFFFFF; color: #FFFFFF", flat)


class ComboPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_panel(self, skins=("default", "pink", "blue", "green")):
        events = []
        skin_calls = []
        state = copy.deepcopy(ControlPanel.DEFAULT_UI_STATE)
        state["keymouse"]["show_keyboard"] = False

        def fake_input(event_type, param):
            events.append((event_type, param))
            if event_type == iface.EVENT_PANEL_SET_INTENSITY:
                state["intensity"] = param[iface.PARAM_LEVEL]

        def fake_set_skin(name):
            skin_calls.append(name)
            if name in skins:
                state["appearance"]["skin"] = name
                state["appearance"]["label"] = SKIN_LABELS.get(name, name)
                return True
            return False

        panel = ControlPanel(
            pet_input=fake_input,
            get_skin_list=lambda: list(skins),
            set_skin=fake_set_skin,
            get_ui_state=lambda: copy.deepcopy(state),
            get_pet_size=lambda: (200, 200),
        )
        panel.show()
        panel._tabs.setCurrentIndex(3)
        self.app.processEvents()
        return panel, state, events, skin_calls

    def test_both_combos_have_expected_item_counts_and_nonempty_text(self):
        panel, _state, _events, _skin_calls = self._make_panel()
        # 互动强度：固定三档，文字与 itemData 均完整
        intensity = panel._intensity_combo
        self.assertEqual(intensity.count(), 3)
        self.assertEqual([intensity.itemText(i) for i in range(intensity.count())],
                         ["安静", "适中", "高频"])
        self.assertEqual([intensity.itemData(i) for i in range(intensity.count())],
                         [iface.INTENSITY_QUIET, iface.INTENSITY_MEDIUM, iface.INTENSITY_HIGH])
        self.assertEqual(intensity.currentData(), iface.INTENSITY_MEDIUM)
        self.assertEqual(intensity.currentText(), "适中")
        # 皮肤：所有可用皮肤逐一有文字，不出现空白项
        skin = panel._skin_combo
        self.assertEqual(skin.count(), 4)
        self.assertEqual([skin.itemData(i) for i in range(skin.count())],
                         ["default", "pink", "blue", "green"])
        for index in range(skin.count()):
            self.assertTrue(skin.itemText(index).strip(), index)
            self.assertEqual(skin.itemText(index), SKIN_LABELS[skin.itemData(index)])
        self.assertEqual(skin.currentData(), "default")
        for combo in (intensity, skin):
            self.assertTrue(combo.isEnabled())
            for index in range(combo.count()):
                self.assertTrue(combo.itemText(index).strip(), (combo.objectName(), index))
        panel.close()

    def test_popup_views_show_all_items_with_readable_palette_and_highlight(self):
        panel, _state, _events, _skin_calls = self._make_panel()
        for name, combo in (("intensity", panel._intensity_combo), ("skin", panel._skin_combo)):
            with self.subTest(combo=name):
                combo.showPopup()
                self.app.processEvents()
                try:
                    view = combo.view()
                    self.assertIsInstance(view, QAbstractItemView)
                    self.assertTrue(view.isVisible())
                    self.assertEqual(view.model().rowCount(), combo.count())
                    model_texts = [view.model().index(row, 0).data() for row in range(combo.count())]
                    self.assertEqual(model_texts, [combo.itemText(i) for i in range(combo.count())])
                    self.assertTrue(all(isinstance(text, str) and text.strip() for text in model_texts))
                    # 每一项都有实际可布局的矩形，能显示全部选项
                    for row in range(combo.count()):
                        index = view.model().index(row, 0)
                        rect = view.visualRect(index)
                        self.assertGreater(rect.width(), 0)
                        self.assertGreater(rect.height(), 0)
                    palette = view.palette()
                    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                        self.assertEqual(palette.color(group, QPalette.ColorRole.Text).name(), "#3a3658")
                        self.assertEqual(palette.color(group, QPalette.ColorRole.Base).name(), "#ffffff")
                        self.assertEqual(palette.color(group, QPalette.ColorRole.Highlight).name(), "#e9e6fc")
                        self.assertEqual(
                            palette.color(group, QPalette.ColorRole.HighlightedText).name(), "#3a3658"
                        )
                    # 当前选中行被选中（高亮有可作用的选中态）
                    self.assertIn(combo.currentIndex(),
                                  [idx.row() for idx in view.selectionModel().selectedIndexes()])
                    self.assertEqual(view.currentIndex().row(), combo.currentIndex())
                finally:
                    combo.hidePopup()
                    self.app.processEvents()
        panel.close()

    def test_intensity_combo_selection_emits_and_takes_effect(self):
        panel, state, events, _skin_calls = self._make_panel()
        combo = panel._intensity_combo
        combo.showPopup()
        self.app.processEvents()
        try:
            high_index = combo.findData(iface.INTENSITY_HIGH)
            self.assertGreaterEqual(high_index, 0)
            combo.setCurrentIndex(high_index)
            self.app.processEvents()
            self.assertEqual(combo.currentText(), "高频")
            self.assertEqual(combo.currentData(), iface.INTENSITY_HIGH)
            self.assertEqual(state["intensity"], iface.INTENSITY_HIGH)
            self.assertEqual(events[-1], (iface.EVENT_PANEL_SET_INTENSITY,
                                          {iface.PARAM_LEVEL: iface.INTENSITY_HIGH}))
            # 选中另外一项也生效
            quiet_index = combo.findData(iface.INTENSITY_QUIET)
            combo.setCurrentIndex(quiet_index)
            self.app.processEvents()
            self.assertEqual(combo.currentText(), "安静")
            self.assertEqual(state["intensity"], iface.INTENSITY_QUIET)
            self.assertEqual(events[-1], (iface.EVENT_PANEL_SET_INTENSITY,
                                          {iface.PARAM_LEVEL: iface.INTENSITY_QUIET}))
            # 刷新状态后面板仍显示所选档位
            combo.setCurrentIndex(high_index)
            panel._refresh_ui_state()
            self.assertEqual(panel._intensity_combo.currentData(), iface.INTENSITY_HIGH)
            self.assertEqual(panel._intensity_combo.currentText(), "高频")
        finally:
            combo.hidePopup()
            self.app.processEvents()
        panel.close()

    def test_skin_combo_selection_calls_set_skin_and_updates_current(self):
        panel, state, events, skin_calls = self._make_panel()
        combo = panel._skin_combo
        combo.showPopup()
        self.app.processEvents()
        try:
            index = combo.findData("pink")
            self.assertGreaterEqual(index, 0)
            combo.setCurrentIndex(index)
            self.app.processEvents()
            self.assertEqual(skin_calls[-1], "pink")
            self.assertEqual(state["appearance"]["skin"], "pink")
            self.assertEqual(combo.currentText(), "粉色")
            self.assertEqual(combo.currentData(), "pink")
            self.assertEqual(panel._last_skin, "pink")
            # 选中另一款免费配色也正确回调
            index = combo.findData("green")
            self.assertGreaterEqual(index, 0)
            combo.setCurrentIndex(index)
            self.app.processEvents()
            self.assertEqual(skin_calls[-1], "green")
            self.assertEqual(state["appearance"]["skin"], "green")
            self.assertEqual(combo.currentText(), "绿色")
            self.assertEqual(combo.currentData(), "green")
        finally:
            combo.hidePopup()
            self.app.processEvents()
        panel.close()

    def test_failed_skin_selection_rolls_back_to_previous_option(self):
        panel, state, _events, skin_calls = self._make_panel(skins=("default", "pink"))
        combo = panel._skin_combo
        # 直接在 combo 中放一个 set_skin 会拒绝的选项，模拟失败回滚路径
        combo.blockSignals(True)
        combo.addItem("未解锁", "locked_skin")
        combo.blockSignals(False)
        index = combo.findData("locked_skin")
        combo.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(skin_calls[-1], "locked_skin")
        self.assertEqual(state["appearance"]["skin"], "default")
        # 失败后 _refresh_skins 恢复可用列表与当前值
        self.assertEqual(combo.currentData(), "default")
        self.assertEqual(combo.currentText(), "默认")
        panel.close()


class RealAppComboTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_real_pet_app_combo_selections_take_effect(self):
        from ui import core_adapter

        with isolated_pet_data():
            pet = PetApp()
            self.app.processEvents()
            panel = pet.panel
            # 互动强度下拉：选中高频 → core 状态与设备设置都更新
            intensity = panel._intensity_combo
            intensity.showPopup()
            self.app.processEvents()
            intensity.setCurrentIndex(intensity.findData(iface.INTENSITY_HIGH))
            self.app.processEvents()
            self.assertEqual(intensity.currentText(), "高频")
            self.assertEqual(core_adapter.pet_get_ui_state()["intensity"], iface.INTENSITY_HIGH)
            # 皮肤下拉：PNG 立绘不随旧配色变化，界面只保留一个默认皮肤。
            skin = panel._skin_combo
            self.assertEqual(skin.count(), 1)
            self.assertEqual(skin.currentData(), "default")
            self.assertEqual(skin.currentText(), "默认")
            state = core_adapter.pet_get_ui_state()
            self.assertEqual(state["appearance"]["skin"], "default")
            pet._on_frame(0.0)
            # PetView 始终只显示当前形态的 PNG 立绘。
            self.assertIsNotNone(pet.view.sprite())
            self.assertFalse(pet.view.sprite().isNull())
            self.assertEqual(
                pet.view.sprite().cacheKey(),
                pet.sprite_store.get(pet._sprite_form, "normal").cacheKey(),
            )
            # 展开皮肤弹层，确认视图调色板为深字浅底
            skin.showPopup()
            self.app.processEvents()
            palette = skin.view().palette()
            self.assertEqual(palette.color(QPalette.ColorRole.Text).name(), "#3a3658")
            self.assertEqual(palette.color(QPalette.ColorRole.Base).name(), "#ffffff")
            skin.hidePopup()
            pet.frame_timer.stop()
            pet.quit()


if __name__ == "__main__":
    unittest.main()
