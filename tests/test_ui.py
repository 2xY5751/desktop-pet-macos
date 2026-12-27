# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""UI 离线自测（offscreen）：v3 布局、四标签页、事件转发与主程序装配。"""
from __future__ import annotations

import copy
import json
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from tests._support import isolated_pet_data  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QPushButton,
    QTabWidget,
)
from core.appearance import build_scene  # noqa: E402
from core import keyboard_layout as layout  # noqa: E402
from core.items import catalog_items  # noqa: E402
from core.rules import RULES  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui import core_adapter  # noqa: E402
from ui.control_panel import ControlPanel, PANEL_STYLE  # noqa: E402
from ui.labels import APP_NAME  # noqa: E402
from ui.main import CLICK_EXPRESSION_SECONDS, PetApp  # noqa: E402
from ui.pet_view import PetView  # noqa: E402
from ui.sprite_animator import TYPING_TAP_HOLD_SECONDS  # noqa: E402


def _widget_texts(panel):
    texts = [label.text() for label in panel.findChildren(QLabel)]
    texts += [button.text() for button in panel.findChildren(QPushButton)]
    texts += [button.toolTip() for button in panel.findChildren(QPushButton)]
    texts += [label.toolTip() for label in panel.findChildren(QLabel)]
    texts += [checkbox.text() for checkbox in panel.findChildren(QCheckBox)]
    for combo in panel.findChildren(QComboBox):
        texts += [combo.itemText(index) for index in range(combo.count())]
    texts += [panel._tabs.tabText(index) for index in range(panel._tabs.count())]
    return texts


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_renderer_draws_png_sprite_and_ignores_legacy_scene(self):
        from ui.sprite_assets import DEFAULT_FORM, SpriteStore

        normal = SpriteStore().get(DEFAULT_FORM, "normal")
        self.assertIsNotNone(normal)
        view = PetView(size=137)
        view.set_sprite(normal)
        pixmap = view.grab()
        self.assertFalse(pixmap.isNull())
        self.assertEqual(view.sprite().cacheKey(), normal.cacheKey())
        # 旧 set_scene 不再驱动角色：传入点列场景后立绘不变、旧场景为空。
        view.set_scene(build_scene(skin="pink", emotion="happy"))
        self.assertEqual(view.sprite().cacheKey(), normal.cacheKey())
        self.assertEqual(view.scene(), {"canvas": {"width": 200, "height": 200}, "shapes": []})
        view2 = PetView(size=61)
        view2.set_sprite(normal)
        self.assertEqual(view2.sprite().cacheKey(), normal.cacheKey())
        self.assertFalse(view2.grab().isNull())
        view.deleteLater()
        view2.deleteLater()

    def test_mirror_flag_toggles_and_renders(self):
        from ui.sprite_assets import DEFAULT_FORM, SpriteStore

        normal = SpriteStore().get(DEFAULT_FORM, "normal")
        view = PetView(size=137)
        view.set_sprite(normal)
        self.assertFalse(view.mirror)
        view.set_mirror(True)
        self.assertTrue(view.mirror)
        self.assertFalse(view.grab().isNull())
        view.set_mirror(False)
        self.assertFalse(view.mirror)
        self.assertFalse(view.grab().isNull())
        view.deleteLater()


class MirrorDecideTests(unittest.TestCase):
    def test_left_third_mirrors_idle_and_shy_but_excludes_fly_and_type(self):
        from ui.main import _should_mirror_frame

        # 屏幕宽 1200，左缘 0；左三分区边界 400。窗口宽 200，中心 200 → 落在左 1/3。
        kw = dict(window_x=100, window_w=200, screen_left=0, screen_width=1200)
        for key in (
            "normal", "happy", "sad", "angry", "fear", "disgust",
            "surprised", "anticipation", "trust", "shy",
            "sit", "hairfix", "chinrest", "tiptoe", "stretch",
        ):
            with self.subTest(key=key):
                self.assertTrue(_should_mirror_frame(key, **kw))
        # 飞行帧、打字帧按方向/正脸保持，不参与位置镜像。
        self.assertFalse(_should_mirror_frame("fly_r", **kw))
        self.assertFalse(_should_mirror_frame("fly_l", **kw))
        self.assertFalse(_should_mirror_frame("type_r", **kw))
        self.assertFalse(_should_mirror_frame("type_l", **kw))
        self.assertFalse(_should_mirror_frame("type_rest", **kw))
        self.assertFalse(_should_mirror_frame("mouse", **kw))

    def test_right_and_center_keep_the_native_left_facing_art(self):
        from ui.main import _should_mirror_frame

        kw = dict(window_w=200, screen_left=0, screen_width=1200)
        # 中间 1/3：中心 600 在 [400, 800) 内，保持原画朝左。
        # 右 1/3：中心 900 >= 800，原画朝左本来就是朝屏幕内，不能翻转成朝外。
        for window_x in (500, 800):
            for key in ("normal", "shy", "sit"):
                with self.subTest(window_x=window_x, key=key):
                    self.assertFalse(_should_mirror_frame(key, window_x=window_x, **kw))

    def test_zero_width_screen_is_safe(self):
        from ui.main import _should_mirror_frame

        self.assertFalse(
            _should_mirror_frame("sit", window_x=800, window_w=200, screen_left=0, screen_width=0)
        )


class FacingKeyTests(unittest.TestCase):
    def test_right_third_uses_left_variant_for_typing(self):
        from ui.main import _resolve_facing_key, _screen_third

        # 窗口宽 200、屏幕宽 1200，中心 900 落在右 1/3。
        third = _screen_third(800, 200, 0, 1200)
        self.assertEqual(third, "right")
        self.assertEqual(_resolve_facing_key("type_rest", third), "type_rest_l")
        self.assertEqual(_resolve_facing_key("type_r", third), "type_r_l")
        self.assertEqual(_resolve_facing_key("type_l", third), "type_l_l")
        self.assertEqual(_resolve_facing_key("mouse", third), "mouse_l")

    def test_left_third_uses_right_variant(self):
        from ui.main import _resolve_facing_key, _screen_third

        third = _screen_third(100, 200, 0, 1200)
        self.assertEqual(third, "left")
        self.assertEqual(_resolve_facing_key("type_rest", third), "type_rest_r")
        self.assertEqual(_resolve_facing_key("mouse", third), "mouse_r")

    def test_center_keeps_original_typing_key(self):
        from ui.main import _resolve_facing_key, _screen_third

        third = _screen_third(500, 200, 0, 1200)
        self.assertEqual(third, "center")
        self.assertEqual(_resolve_facing_key("type_rest", third), "type_rest")
        self.assertEqual(_resolve_facing_key("mouse", third), "mouse")
        # 非打字帧不受影响。
        self.assertEqual(_resolve_facing_key("sit", third), "sit")

    def test_variant_assets_exist_for_both_forms(self):
        from ui.sprite_assets import SpriteStore

        store = SpriteStore()
        variants = (
            "type_rest_l", "type_r_l", "type_l_l", "mouse_l",
            "type_rest_r", "type_r_r", "type_l_r", "mouse_r",
        )
        for form in ("human", "chibi"):
            for key in variants:
                self.assertTrue(store.has(form, key), f"{form}/{key}")


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_panel(self):
        events = []
        state = copy.deepcopy(ControlPanel.DEFAULT_UI_STATE)
        state["rules"] = [
            {"id": rule["id"], "text": "", "unlocked": False} for rule in RULES
        ]

        def fake_input(event_type, param):
            events.append((event_type, param))
            if event_type == iface.EVENT_PANEL_SET_INTENSITY:
                state["intensity"] = param[iface.PARAM_LEVEL]
            elif event_type == iface.EVENT_PANEL_SET_KEYMOUSE:
                if iface.PARAM_ENABLED in param:
                    state["keymouse"]["enabled"] = bool(param[iface.PARAM_ENABLED])
                if iface.PARAM_PRIVACY_MODE in param:
                    state["keymouse"]["privacy_mode"] = bool(param[iface.PARAM_PRIVACY_MODE])
            elif event_type == iface.EVENT_PANEL_ITEM_ACCELERATE:
                pass

        panel = ControlPanel(
            pet_input=fake_input,
            get_skin_list=lambda: ["default", "pink"],
            set_skin=lambda name: name in ("default", "pink"),
            get_ui_state=lambda: copy.deepcopy(state),
            get_pet_size=lambda: (200, 200),
            on_zoom_set=lambda size: events.append(("ui:zoom_set", {"size": int(size)})),
            on_show=lambda: events.append(("ui:show", {})),
            on_hide=lambda: events.append(("ui:hide", {})),
        )
        panel.show()
        self.app.processEvents()
        return panel, state, events

    def test_panel_layout_tabs_and_disclosure(self):
        panel, state, events = self._make_panel()
        self.assertEqual(panel.windowTitle(), APP_NAME)

        titles = [
            label.text() for label in panel.findChildren(QLabel)
            if label.objectName() == "CardTitle"
        ]
        self.assertEqual(titles, list(ControlPanel.CARD_TITLES))
        self.assertEqual(titles, ["宠物档案", "亲密度", "健康"])
        self.assertNotIn("亲密度与健康", titles)
        self.assertEqual(panel.findChildren(QGroupBox), [])
        self.assertEqual(len(panel.findChildren(QTabWidget)), 1)

        tabs = panel._tabs
        self.assertEqual(tabs.count(), 4)
        self.assertEqual(tabs.tabText(0), "对话")
        self.assertEqual(tabs.tabText(1), "道具商店")
        self.assertEqual(tabs.tabText(2), "饲养规则（已解锁 0/15）")
        self.assertEqual(tabs.tabText(3), "外观显示")
        self.assertEqual(tabs.tabText(2), "饲养规则（已解锁 0/15）")
        self.assertEqual([c for c in panel.CARD_TITLES if "健康" in c and "亲密" in c], [])

        # 四个页签整体右移 16px（面板圆角半径），首个页签的左下角才能与面板直边贴合；
        # 页签栏仍完整位于 QTabWidget 内，四个页签一个不少、也不互相重叠。
        tab_bar = tabs.tabBar()
        self.assertEqual(tab_bar.x(), 16)
        self.assertEqual(tab_bar.geometry().left(), 16)
        self.assertLessEqual(tab_bar.geometry().right(), tabs.width() - 1)
        tab_rects = [tab_bar.tabRect(index) for index in range(tabs.count())]
        self.assertEqual(len(tab_rects), 4)
        self.assertEqual(tab_rects[0].left(), 0)
        for earlier, later in zip(tab_rects, tab_rects[1:]):
            self.assertGreater(later.left(), earlier.right())
        self.assertIn("QTabWidget#MainTabs::tab-bar { left: 16px; }", PANEL_STYLE)

        self.assertEqual(panel._intimacy_card.objectName(), "Card")
        self.assertEqual(panel._health_card.objectName(), "Card")
        self.assertIsNot(panel._intimacy_card, panel._health_card)

        # 左列三张卡整体与右侧页签上下对齐：档案卡吸收全部剩余高度，
        # 亲密度/健康保持原高度并随之下移，健康卡底边始终与右侧页签底边齐平。
        for width, height in ((1180, 820), (1180, 900), (1060, 720)):
            with self.subTest(panel_size=(width, height)):
                panel.resize(width, height)
                self.app.processEvents()
                profile_rect = panel._profile_card.geometry()
                intimacy_rect = panel._intimacy_card.geometry()
                health_rect = panel._health_card.geometry()
                tabs_rect = tabs.geometry()
                self.assertEqual(profile_rect.top(), tabs_rect.top())
                self.assertEqual(profile_rect.left(), intimacy_rect.left())
                self.assertEqual(profile_rect.left(), health_rect.left())
                self.assertEqual(profile_rect.width(), 282)
                self.assertEqual(health_rect.bottom(), tabs_rect.bottom())
                self.assertGreater(profile_rect.height(), panel._profile_card.sizeHint().height())
                self.assertEqual(intimacy_rect.height(), panel._intimacy_card.sizeHint().height())
                self.assertEqual(health_rect.height(), panel._health_card.sizeHint().height())
                self.assertEqual(intimacy_rect.top() - profile_rect.bottom(), 13)
                self.assertEqual(health_rect.top() - intimacy_rect.bottom(), 13)
                # 档案卡拉长后，头像、名字、心情与按钮仍完整落在卡片内（未被挤出/裁切）。
                for child in (
                    panel._avatar_frame, panel._name_label, panel._emotion_label, panel._profile_button,
                ):
                    bottom = child.mapTo(panel._profile_card, child.rect().bottomLeft()).y()
                    self.assertLessEqual(bottom, panel._profile_card.height() - 1)
        panel.resize(1180, 820)
        self.app.processEvents()

        # 未触发任何相关状态前：面板、商店、规则、按钮、提示都不出现隐藏词。
        texts = _widget_texts(panel)
        for forbidden in ("复活", "复活币", "假死", "坟墓", "上限"):
            self.assertTrue(all(forbidden not in text for text in texts), forbidden)
            self.assertNotIn(forbidden, tabs.tabText(2))
        self.assertFalse(hasattr(panel, "_free_coin_button"))
        self.assertTrue(panel._revive_button.isHidden())
        self.assertFalse(any("revive_coin" in key[0] for key in panel._shop_action_buttons))
        self.assertEqual(len(panel._rule_labels), len(RULES))
        self.assertEqual(set(label.text() for label in panel._rule_labels.values()), {"？？？"})
        self.assertTrue(panel._rule_toast.isHidden())
        # 即使外部误把整张商品表（含假死入口）传进 UI，未进入对应状态前也不会渲染。
        state["shop"]["catalog"] = catalog_items(status="fakedead", species="cat")
        panel._refresh_ui_state()
        self.app.processEvents()
        self.assertFalse(any("revive_coin" in key[0] for key in panel._shop_action_buttons))
        texts_with_misleading_catalog = _widget_texts(panel)
        for forbidden in ("复活", "复活币", "假死", "坟墓", "上限"):
            self.assertTrue(all(forbidden not in text for text in texts_with_misleading_catalog), forbidden)
        state["shop"]["catalog"] = catalog_items(status="healthy", species="cat")
        panel._refresh_ui_state()
        self.app.processEvents()

        # 记录已迁入“完整档案”弹窗；面板本身不常驻三个列表。
        state["records"] = {
            "mood": [{"time": 100, "emotion": "happy"}],
            "speech": [{"time": 101, "text": "你好"}],
            "trajectory": [{"time": 200 + index, "x": index, "y": -index} for index in range(5)],
        }
        panel._refresh_ui_state()
        panel._profile_button.click()
        self.app.processEvents()
        self.assertTrue(panel._profile_dialog.isVisible())
        self.assertEqual(panel._mood_list.count(), 1)
        self.assertEqual(panel._speech_list.count(), 1)
        self.assertTrue(panel._trajectory_toggle.isVisible())
        self.assertEqual(panel._trajectory_toggle.text(), "……")
        self.assertEqual(panel._trajectory_list.count(), ControlPanel.TRAJECTORY_PREVIEW)
        self.assertIn("(0, 0)", panel._trajectory_list.item(0).text())
        panel._trajectory_toggle.click()
        self.assertEqual(panel._trajectory_list.count(), 5)
        self.assertEqual(panel._trajectory_toggle.text(), "收起")
        panel._trajectory_toggle.click()
        self.assertEqual(panel._trajectory_list.count(), 3)
        self.assertEqual(panel._trajectory_toggle.text(), "……")
        panel._profile_dialog.close()

        # 互动强度仍在“外观显示”页签可切换。
        index = panel._intensity_combo.findData(iface.INTENSITY_HIGH)
        panel._intensity_combo.setCurrentIndex(index)
        self.assertEqual(events[-1], (iface.EVENT_PANEL_SET_INTENSITY,
                                      {iface.PARAM_LEVEL: iface.INTENSITY_HIGH}))

        # 键鼠总开关与隐私模式
        self.assertTrue(panel._keymouse_privacy_check.isChecked())
        self.assertFalse(panel._keymouse_privacy_check.isEnabled())
        panel._keymouse_enabled_check.setChecked(True)
        self.assertIn((iface.EVENT_PANEL_SET_KEYMOUSE, {iface.PARAM_ENABLED: True}), events)
        self.assertTrue(panel._keymouse_privacy_check.isEnabled())
        panel._keymouse_privacy_check.setChecked(False)
        self.assertIn((iface.EVENT_PANEL_SET_KEYMOUSE, {iface.PARAM_PRIVACY_MODE: False}), events)
        self.assertFalse(state["keymouse"]["privacy_mode"])

        # 聊天输入框：多行输入、发送事件、用户消息立即出现。
        self.assertEqual(panel._chat_input.toPlainText(), "")
        panel._chat_input.setPlainText("你好可爱呀")
        panel._submit_local()
        self.assertEqual(events[-1], (iface.EVENT_PANEL_TALK, {"text": "你好可爱呀"}))
        self.assertEqual(panel._chat_input.toPlainText(), "")
        self.assertTrue(any(row.findChildren(QLabel) for row in panel._chat_rows))
        panel.close()

    def test_intimacy_and_health_are_independent_and_rounding(self):
        panel, state, _events = self._make_panel()
        state["intimacy"] = {"current": 12.5, "max_ever": 12.5}
        state["life"].update({"health": 77, "health_max": 100})
        panel._refresh_ui_state()
        self.assertEqual(panel._intimacy_value_label.text(), "13 / 100")
        self.assertEqual(panel._intimacy_bar.value(), 13)
        self.assertEqual(panel._health_value_label.text(), "77 / 100")
        self.assertEqual(panel._health_bar.value(), 77)
        # 只改变健康不影响亲密度显示，反之亦然。
        state["life"]["health"] = 50
        panel._refresh_ui_state()
        self.assertEqual(panel._intimacy_value_label.text(), "13 / 100")
        self.assertEqual(panel._health_value_label.text(), "50 / 100")
        panel.close()

    def test_fakedead_reveals_actions_and_shop_entry(self):
        panel, state, events = self._make_panel()
        state["life"].update({"health": 1, "status": iface.STATUS_FAKEDEAD, "revive_coins": 5})
        for rule in state["rules"]:
            if rule["id"] == "life_fakedead":
                rule["unlocked"] = True
                rule["text"] = next(item["text"] for item in RULES if item["id"] == "life_fakedead")
        panel._refresh_ui_state()
        panel._tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertIn("life_fakedead", panel._highlight_rule_ids)
        self.assertEqual(panel._rule_labels["life_fakedead"].property("rule_state"), "new")
        self.assertIn("假死", panel._rule_labels["life_fakedead"].text())
        self.assertFalse(panel._rule_toast.isHidden())
        self.assertEqual(panel._tabs.tabText(2), "饲养规则（已解锁 1/15）")
        self.assertTrue(panel._revive_button.isVisible())
        panel._revive_button.click()
        self.assertEqual(events[-1], (iface.EVENT_PANEL_REVIVE, {}))

        # 假死时商店也只有装饰：旧的复活币占位入口已随旧商品一起删除，不再出现在货架按钮里。
        state["life"]["revive_coins"] = 0
        state["shop"]["catalog"] = catalog_items(status="fakedead", species="cat")
        panel._refresh_ui_state()
        panel._tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertFalse(panel._revive_button.isVisible())
        self.assertNotIn(("revive_coin_shop", "claim"), panel._shop_action_buttons)
        self.assertFalse(any("revive_coin_shop" == item_id for item_id, _action in panel._shop_action_buttons))
        self.assertIn(("headwear_bow", "buy"), panel._shop_action_buttons)

        # 解锁规则后永久显示完整文案，计时清除高亮但文案保留。
        panel._clear_rule_highlights()
        self.assertEqual(panel._rule_labels["life_fakedead"].property("rule_state"), "unlocked")
        self.assertIn("假死", panel._rule_labels["life_fakedead"].text())
        self.assertTrue(panel._rule_toast.isHidden())
        panel.close()

    def test_panel_forwards_shop_skin_and_profile_events(self):
        panel, state, events = self._make_panel()
        buy_key = ("headwear_bow", "buy")
        self.assertIn(buy_key, panel._shop_action_buttons)
        panel._shop_action_buttons[buy_key].click()
        self.assertEqual(events[-1], (iface.EVENT_PANEL_SHOP_BUY, {"item_id": "headwear_bow"}))
        panel.close()

    def test_owned_decoration_switches_between_equip_and_unequip(self):
        panel, state, events = self._make_panel()
        state["inventory"]["owned"]["headwear_crown"] = 1
        state["shop"]["owned"]["headwear_crown"] = 1
        panel._refresh_ui_state()
        self.app.processEvents()
        equip_key = ("headwear_crown", "use")
        self.assertIn(equip_key, panel._shop_action_buttons)
        self.assertEqual(panel._shop_action_buttons[equip_key].text(), "装备")
        self.assertFalse(panel._shop_action_buttons[equip_key].isHidden())
        panel._shop_action_buttons[equip_key].click()
        self.assertEqual(
            events[-1], (iface.EVENT_PANEL_SHOP_USE, {"item_id": "headwear_crown"})
        )

        # 装备生效后，同一个操作位应变成“卸下”，不是只能一直戴着或换另一件。
        state["inventory"]["equipped"]["headwear"] = "crown"
        state["shop"]["equipped"]["headwear"] = "crown"
        state["appearance"]["headwear"] = "crown"
        panel._refresh_ui_state()
        self.app.processEvents()
        self.assertNotIn(("headwear_crown", "use"), panel._shop_action_buttons)
        unequip_key = ("headwear_crown", "unequip")
        self.assertIn(unequip_key, panel._shop_action_buttons)
        self.assertEqual(panel._shop_action_buttons[unequip_key].text(), "卸下")
        panel._shop_action_buttons[unequip_key].click()
        self.assertEqual(
            events[-1],
            (iface.EVENT_PANEL_SHOP_UNEQUIP, {"item_id": "headwear_crown"}),
        )

        # 卸下后装饰仍属于用户，按钮恢复为“装备”，不需要再次购买。
        state["inventory"]["equipped"]["headwear"] = "none"
        state["shop"]["equipped"]["headwear"] = "none"
        state["appearance"]["headwear"] = "none"
        panel._refresh_ui_state()
        self.app.processEvents()
        self.assertIn(("headwear_crown", "use"), panel._shop_action_buttons)
        self.assertNotIn(("headwear_crown", "unequip"), panel._shop_action_buttons)
        self.assertEqual(state["inventory"]["owned"]["headwear_crown"], 1)
        panel.close()

    def test_panel_has_no_code_generation_or_network_implementation_notes(self):
        panel, _state, _events = self._make_panel()
        texts = _widget_texts(panel)
        for phrase in ("纯代码", "代码绘制", "不联网", "显卡在本机", "离线克隆", "纯离线"):
            with self.subTest(phrase=phrase):
                self.assertTrue(all(phrase not in text for text in texts), phrase)
        for item in catalog_items(status="healthy", species="cat"):
            self.assertNotIn("纯代码", item["description"])
        panel.close()

    def test_decoration_cards_and_equipped_label_are_marked_q_version_only(self):
        from PySide6.QtWidgets import QLabel

        panel, _state, _events = self._make_panel()
        tags = [
            label.text() for label in panel.findChildren(QLabel)
            if label.objectName() == "ShopTag"
        ]
        self.assertEqual(tags.count("Q版专用"), 5)
        self.assertNotIn("通用", tags)
        self.assertIn("（Q版专用）", panel._equipped_label.text())
        panel.close()


class PetAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pet_app_assembles_offscreen(self):
        with isolated_pet_data() as data:
            pet = PetApp()
            self.app.processEvents()
            # 后面的打字节拍断言只用手动 dt 推进，停掉真实定时器避免测试机速度影响节拍。
            pet.frame_timer.stop()
            pet.sprite_animator.stop()
            self.assertTrue(pet.window.isVisible())
            self.assertTrue(pet.panel.isVisible())
            self.assertEqual(pet._sprite_form, "chibi")
            self.assertIsNotNone(pet.view.sprite())
            self.assertFalse(pet.view.sprite().isNull())
            self.assertEqual(
                pet.view.sprite().cacheKey(),
                pet.sprite_store.get("chibi", "normal").cacheKey(),
            )
            # 面板头像同样改画 PNG，与主窗口立绘一致。
            self.assertEqual(
                pet.panel._avatar.sprite().cacheKey(),
                pet.view.sprite().cacheKey(),
            )
            self.assertEqual(pet.app.applicationName(), APP_NAME)
            self.assertEqual(pet.window.windowTitle(), APP_NAME)
            self.assertEqual(pet.panel.windowTitle(), APP_NAME)
            self.assertEqual(pet.tray._tray.toolTip(), APP_NAME)
            self.assertFalse(pet.app.windowIcon().isNull())
            self.assertFalse(pet.window.windowIcon().isNull())
            self.assertFalse(pet.panel.windowIcon().isNull())
            # v3 在两个键鼠开关之外不引入其他复选框（无 AI/联网开关）。
            self.assertEqual(len(pet.panel.findChildren(QCheckBox)), 2)
            self.assertFalse(pet.keymouse_listener.running)

            settings_path = data / "settings.json"
            self.assertTrue(settings_path.exists())
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
            self.assertEqual(set(settings["window"]), {"width", "height", "x", "y"})
            self.assertEqual(settings["save_version"], 3)
            self.assertIn(settings.get("interaction", {}).get("intensity", "medium"),
                          iface.INTENSITY_LEVELS)
            self.assertTrue((data / "pet_save.json").exists())
            pet_save = json.loads((data / "pet_save.json").read_text(encoding="utf-8"))
            self.assertEqual(pet_save["save_version"], 3)
            self.assertTrue(pet_save["records"]["trajectory"])

            # 隐藏后回来：只平静欢迎，不扣亲密度
            pet.hide_pet()
            intimacy_before = pet_interface_state()["intimacy"]
            pet.show_pet()
            self.assertTrue(pet.window.isVisible())
            self.assertEqual(pet_interface_state()["intimacy"], intimacy_before)

            # 开启键鼠同步（本次默认形态是 Q版）：立绘跟着真实按键切 type 帧，
            # 不再绘制代码键帽/键名点列；core 键鼠状态照常更新，键名不进气泡/存档。
            pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE,
                               {"enabled": True, "privacy_mode": False})
            self.assertTrue(pet_interface_state()["keymouse"]["enabled"])
            pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "Z"})
            pet._on_frame(0.01)
            self.assertIn("Z", pet_interface_state()["keymouse"]["last_key"])
            self.assertNotIn("Z", pet.window._bubble._label.text())
            keyboard_scene = core_adapter.pet_get_scene()
            floating = [shape for shape in keyboard_scene["shapes"] if shape.get("type") == "text"]
            self.assertEqual([shape["text"] for shape in floating],
                             [key["label"] for key in layout.key_definitions()])
            self.assertTrue(any(shape["text"] == "Z" for shape in floating))
            self.assertTrue(pet_interface_state()["keymouse"]["key_echo_label"] == "Z")
            # 同步开启：跟随真实按键，Z（左半区）→ 画面左手（角色右手）type_r。
            # 贴左/右缘时由位置选对应朝内变体；断言回退到基础 type_r 帧本身，不绑死分区变体。
            self.assertTrue(pet._sync_active)
            self.assertEqual(pet.autonomy.state, "idle")
            self.assertIsNone(pet.view.keyboard_scene())
            base_pixmap = pet.sprite_store.get("chibi", "type_r")
            self.assertIn(
                pet.view.sprite().cacheKey(),
                {
                    pet.sprite_store.get("chibi", "type_r").cacheKey(),
                    pet.sprite_store.get("chibi", "type_r_l").cacheKey(),
                    pet.sprite_store.get("chibi", "type_r_r").cacheKey(),
                },
            )
            # 即使立即强制落盘，键名也不在存档中。
            pet_interface_flush()
            # 该按键未进入“说过的话”、对话历史或存档文件。
            saved = json.loads((data / "pet_save.json").read_text(encoding="utf-8"))
            self.assertNotIn("Z", json.dumps(saved["records"], ensure_ascii=False))
            self.assertNotIn("Z", json.dumps(saved["dialogue"], ensure_ascii=False))
            self.assertNotIn('"Z"', (data / "pet_save.json").read_text(encoding="utf-8"))
            # 隐私模式下不再显示键名：不产生任何 text 图元，也不走头顶气泡。
            pet.dispatch_input(iface.EVENT_PANEL_SET_KEYMOUSE, {"privacy_mode": True})
            pet.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {"key": "Y"})
            pet._on_frame(0.0)
            pet.app.processEvents()
            self.assertEqual(pet_interface_state()["keymouse"]["last_key"], "")
            self.assertNotIn("Y", pet.window._bubble._label.text())
            self.assertEqual(
                [shape for shape in core_adapter.pet_get_scene()["shapes"] if shape.get("type") == "text"], []
            )
            # 隐私模式不映射键位，只按拍在左右手间交替。Z 的抬手拍还没走完时，
            # Y 只是排队等待换手，不能立刻翻成另一只手（打字节拍已被限速）。
            self.assertIn(
                pet.view.sprite().cacheKey(),
                {
                    pet.sprite_store.get("chibi", "type_r").cacheKey(),
                    pet.sprite_store.get("chibi", "type_r_l").cacheKey(),
                    pet.sprite_store.get("chibi", "type_r_r").cacheKey(),
                },
            )
            # 到 0.32s 节拍边界才切到排队的另一只手 type_l（同样允许位置朝内变体）。
            pet._on_frame(TYPING_TAP_HOLD_SECONDS + 0.01)
            pet.app.processEvents()
            self.assertIn(
                pet.view.sprite().cacheKey(),
                {
                    pet.sprite_store.get("chibi", "type_l").cacheKey(),
                    pet.sprite_store.get("chibi", "type_l_l").cacheKey(),
                    pet.sprite_store.get("chibi", "type_l_r").cacheKey(),
                },
            )
            self.assertIsNone(pet.view.keyboard_scene())
            self.assertNotIn("Y", json.dumps(
                pet_interface_state()["records"], ensure_ascii=False))

            pet.frame_timer.stop()
            pet.quit()

    def test_life_status_has_priority_but_healthy_uses_autonomy_not_emotion(self):
        with isolated_pet_data():
            pet = PetApp()
            self.app.processEvents()
            pet.frame_timer.stop()
            pet.sprite_animator.stop()
            try:
                store = pet.sprite_store
                # 生命状态（grave/fakedead/dying）优先级高于自主状态，沿用旧映射。
                life_cases = [
                    ({"emotion": "happy", "life": {"status": "fakedead"}, "interaction_mode": "idle"}, "sleep"),
                    ({"emotion": "happy", "life": {"status": "dying"}, "interaction_mode": "quiet"}, "sad"),
                    ({"emotion": "happy", "life": {"status": "grave"}, "interaction_mode": "idle"}, "normal"),
                ]
                for state, key in life_cases:
                    with self.subTest(key=key, state=state):
                        with mock.patch.object(core_adapter, "pet_get_ui_state", return_value=state):
                            pet._on_frame(0.0)
                        self.assertEqual(
                            pet.view.sprite().cacheKey(),
                            store.get("chibi", key).cacheKey(),
                        )
                        self.assertEqual(
                            pet.panel._avatar.sprite().cacheKey(),
                            store.get("chibi", key).cacheKey(),
                        )
                # healthy 时由自主状态机决定立绘：旧 emotion / interaction_mode
                # （如 quiet→lie、love→shy、angry→angry）不再直接改立绘。
                for state in (
                    {"emotion": "normal", "life": {"status": "healthy"}, "interaction_mode": "quiet"},
                    {"emotion": "love", "life": {"status": "healthy"}, "interaction_mode": "idle"},
                    {"emotion": "confused", "life": {"status": "healthy"}, "interaction_mode": "look"},
                    {"emotion": "angry", "life": {"status": "healthy"}, "interaction_mode": "company"},
                ):
                    with self.subTest(state=state):
                        with mock.patch.object(core_adapter, "pet_get_ui_state", return_value=state):
                            pet._on_frame(0.0)
                        self.assertEqual(pet.autonomy.state, "idle")
                        self.assertEqual(pet.view.sprite().cacheKey(), store.get("chibi", "normal").cacheKey())
                        self.assertEqual(pet.panel._avatar.sprite().cacheKey(), store.get("chibi", "normal").cacheKey())
            finally:
                pet.quit()

    def test_form_switch_updates_view_and_avatar(self):
        with isolated_pet_data():
            pet = PetApp()
            self.app.processEvents()
            pet.frame_timer.stop()
            pet.sprite_animator.stop()
            try:
                store = pet.sprite_store
                for form in ("human", "chibi"):
                    with self.subTest(form=form):
                        self.assertTrue(pet.set_form(form))
                        self.assertEqual(pet._sprite_form, form)
                        self.assertEqual(
                            pet.view.sprite().cacheKey(),
                            store.get(form, "normal").cacheKey(),
                        )
                        self.assertEqual(
                            pet.panel._avatar.sprite().cacheKey(),
                            store.get(form, "normal").cacheKey(),
                        )
                self.assertFalse(pet.set_form("no_such_form"))
                # 白狼形态已下线：不能再切回去。
                self.assertFalse(pet.set_form("wolf"))
                current, forms = pet._get_form_info()
                self.assertEqual(current, "chibi")
                self.assertEqual([k for k, _ in forms], ["human", "chibi"])
            finally:
                pet.quit()

    def test_click_shows_happy_expression_and_bubble_without_action_clip(self):
        with isolated_pet_data():
            pet = PetApp()
            self.app.processEvents()
            pet.frame_timer.stop()
            pet.sprite_animator.stop()
            try:
                store = pet.sprite_store
                window_rect = pet.window.geometry().getRect()
                view_rect = pet.view.geometry().getRect()
                self.assertEqual(
                    pet.view.sprite().cacheKey(),
                    store.get("chibi", "normal").cacheKey(),
                )
                self.assertEqual(pet.autonomy.state, "idle")

                # 单击：不写 pending、不播任何动作 clip；只把情绪表情切到 happy 并说句话。
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertIsNone(pet._pending_reaction)
                self.assertGreater(pet._click_expression_remaining, 0.0)
                pet._on_frame(0.01)
                self.assertIsNone(pet.sprite_animator.active_clip_name)
                self.assertIsNone(pet.sprite_animator.current_override)
                self.assertFalse(pet._reaction_active)
                self.assertEqual(
                    pet.view.sprite().cacheKey(), store.get("chibi", "happy").cacheKey()
                )
                self.assertEqual(
                    pet.panel._avatar.sprite().cacheKey(), pet.view.sprite().cacheKey()
                )
                self.assertIn("我在呢", pet.window._bubble._label.text())
                self.assertEqual(pet.window.geometry().getRect(), window_rect)
                self.assertEqual(pet.view.geometry().getRect(), view_rect)

                # 表情倒计时结束后回到 idle 的 normal（不会一直保持 happy，也不残留 clip）。
                pet._on_frame(CLICK_EXPRESSION_SECONDS + 0.01)
                self.assertEqual(pet._click_expression_remaining, 0.0)
                self.assertEqual(pet.autonomy.state, "idle")
                self.assertEqual(pet.autonomy.key, "normal")
                self.assertEqual(
                    pet.view.sprite().cacheKey(), store.get("chibi", "normal").cacheKey()
                )
                self.assertEqual(pet.window.geometry().getRect(), window_rect)
                self.assertEqual(pet.view.geometry().getRect(), view_rect)

                # 双击同样只换表情/换一句气泡，不再播“兴奋”动作 clip。
                pet.autonomy._enter_state("sit", form="chibi", hour=12, record=False)
                pet._on_frame(0.0)
                pet.dispatch_input(iface.EVENT_DOUBLE_CLICK, {"x": 100, "y": 100})
                pet._on_frame(0.0)
                self.assertIsNone(pet.sprite_animator.active_clip_name)
                self.assertFalse(pet._reaction_active)
                self.assertEqual(
                    pet.view.sprite().cacheKey(), store.get("chibi", "happy").cacheKey()
                )
                self.assertIn("两下", pet.window._bubble._label.text())
            finally:
                pet.quit()


def pet_interface_state():
    from ui import core_adapter

    return core_adapter.pet_get_ui_state()


def pet_interface_flush():
    from ui import core_adapter

    core_adapter.pet_flush()


if __name__ == "__main__":
    unittest.main()
