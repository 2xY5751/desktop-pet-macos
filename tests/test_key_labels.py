# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""键盘常驻键帽标签：每键 text 图元、字号自适应、隐私/隐藏无 text、QImage 实绘。"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import appearance, keyboard_layout as layout  # noqa: E402

TEXT_FIELDS = {
    "type", "text", "x", "y", "font_size", "color", "bold", "alpha", "align",
}
LABEL_COLOR = "#5A4532"


def text_shapes(scene):
    return [shape for shape in scene["shapes"] if shape.get("type") == "text"]


def polygon_shapes(scene):
    return [shape for shape in scene["shapes"] if shape.get("type") != "text"]


def keyboard_polygons(scene):
    """键盘的 polygon（底板+61 键）位于所有 polygon 的末尾。"""
    count = 1 + len(layout.KEY_IDS)
    return polygon_shapes(scene)[-count:]


def key_index(key_id):
    return layout.KEY_IDS.index(key_id)


class PersistentKeyLabelGeometryTests(unittest.TestCase):
    def test_every_keycap_has_one_centered_persistent_text_label(self):
        keys = layout.key_definitions()
        scene = appearance.build_scene(show_keyboard=True)
        texts = text_shapes(scene)
        self.assertEqual(len(texts), len(keys))
        self.assertEqual(len(texts), len(layout.KEY_IDS))
        self.assertEqual([shape["text"] for shape in texts], [key["label"] for key in keys])
        # 既有 polygon 仍不带 type（默认 polygon 协议）
        polygons = keyboard_polygons(scene)
        for polygon in polygons:
            self.assertNotIn("type", polygon)
            self.assertEqual(set(polygon), {"points", "fill", "stroke", "stroke_width", "closed"})
        for key, shape in zip(keys, texts):
            with self.subTest(key=key["id"], label=key["label"]):
                self.assertEqual(set(shape), TEXT_FIELDS)
                self.assertEqual(shape["type"], "text")
                self.assertEqual(shape["text"], key["label"])
                self.assertEqual(shape["bold"], False)
                self.assertEqual(shape["alpha"], 1.0)
                self.assertEqual(shape["align"], "center")
                self.assertEqual(shape["color"], LABEL_COLOR)
                self.assertAlmostEqual(shape["x"], key["x"] + key["width"] / 2.0, places=4)
                self.assertAlmostEqual(shape["y"], key["y"] + key["height"] / 2.0, places=4)
                # 坐标落在自己的键帽矩形范围内（水平/垂直中心）
                self.assertGreaterEqual(shape["x"], key["x"])
                self.assertLessEqual(shape["x"], key["x"] + key["width"])
                self.assertGreaterEqual(shape["y"], key["y"])
                self.assertLessEqual(shape["y"], key["y"] + key["height"])
                self.assertAlmostEqual(shape["font_size"],
                                       round(appearance._key_label_font_size(key), 4), places=4)
                self.assertTrue(2.0 <= shape["font_size"] <= 3.551, shape["font_size"])
        # 每个键帽 polygon 后紧跟其标签 text：61 键 + 1 底板 = 62 polygon，总计 123 图元
        self.assertEqual(len(polygons), 1 + len(keys))
        self.assertEqual(len(scene["shapes"]), len(polygon_shapes(scene)) + len(keys))
        self.assertEqual(texts, [shape for shape in scene["shapes"] if shape.get("type") == "text"])

    def test_pressed_key_label_moves_down_with_keycap_and_stays_readable(self):
        base_scene = appearance.build_scene(show_keyboard=True)
        pressed_scene = appearance.build_scene(
            show_keyboard=True, pressed_keys=("A", "空格", "菜单"),
        )
        base_texts = text_shapes(base_scene)
        pressed_texts = text_shapes(pressed_scene)
        self.assertEqual(len(pressed_texts), len(layout.KEY_IDS), "按下不增加/不减少常驻文字数量")
        base_polygons = keyboard_polygons(base_scene)
        pressed_polygons = keyboard_polygons(pressed_scene)
        for key_id in ("A", "SPACE", "MENU"):
            key = layout.key_by_id(key_id)
            idx = key_index(key_id)
            before_text = base_texts[idx]
            after_text = pressed_texts[idx]
            polygon = pressed_polygons[1 + idx]  # +1 because first polygon is backplate
            self.assertEqual(polygon["fill"], appearance.KEYBOARD_KEY_PRESSED_FILL)
            self.assertEqual(after_text["text"], key["label"])
            self.assertEqual(after_text["color"], LABEL_COLOR, "橙色键帽上文字仍保持深棕可读")
            self.assertEqual(after_text["bold"], False)
            self.assertEqual(after_text["alpha"], 1.0)
            self.assertEqual(after_text["font_size"], before_text["font_size"])
            self.assertAlmostEqual(after_text["x"], before_text["x"], places=4)
            self.assertAlmostEqual(
                after_text["y"] - before_text["y"], layout.KEY_PRESS_SINK, places=4
            )
            # 文字中心仍落在（已下沉的）键帽矩形范围内
            shifted_y = key["y"] + layout.KEY_PRESS_SINK
            self.assertGreaterEqual(after_text["x"], key["x"])
            self.assertLessEqual(after_text["x"], key["x"] + key["width"])
            self.assertGreater(after_text["y"], shifted_y)
            self.assertLess(after_text["y"], shifted_y + key["height"])
        # 未按下的键文字与多边形都不变
        for key_id in ("B", "ENTER", "Q"):
            idx = key_index(key_id)
            self.assertEqual(pressed_texts[idx], base_texts[idx])
            self.assertEqual(pressed_polygons[1 + idx], base_polygons[1 + idx])

    def test_key_label_font_size_formula_height_and_width_constraints(self):
        self.assertEqual(appearance.KEY_LABEL_MIN_FONT_SIZE, 2.0)
        self.assertEqual(appearance.KEY_LABEL_HEIGHT_FACTOR, 0.53)
        self.assertEqual(appearance.KEY_LABEL_WIDTH_FACTOR, 0.72)
        height_limit = layout.KEY_HEIGHT * 0.53  # 6.7 * 0.53 = 3.551
        self.assertAlmostEqual(height_limit, 3.551, places=6)

        # 一、宽度估算：每个字符统一按 1.0em，不区分中英文/数字/标点；
        # em 总宽就是 len(label)，这是与离线 QFontMetrics 兜底一致的保守上限。
        self.assertEqual(appearance._label_em_width(""), 0.0)
        for text in ("A", "i", "1", "-", "A中", "Esc", "Ctrl", "菜单", "WWWW"):
            with self.subTest(text=text):
                self.assertAlmostEqual(appearance._label_em_width(text), float(len(text)), places=6)
        # ASCII 不再按 0.58em 低估：Ctrl 宽度 13.2、4 个字符 → fs_w=13.2*0.72/4=2.376
        ascii_narrow = {"label": "Ctrl", "width": 13.2, "height": 6.7}
        self.assertAlmostEqual(appearance._label_em_width("Ctrl"), 4.0, places=6)
        self.assertAlmostEqual(appearance._key_label_font_size(ascii_narrow), 2.376, places=6)

        # 二、预期结果 1：所有单字符键（字母/数字/单标点）仍由高度约束主导，
        # font_size 恒为 3.551，保持已确认“正好”的观感不变。
        single_keys = [key for key in layout.key_definitions() if len(key["label"]) == 1]
        self.assertEqual(len(single_keys), 46)
        single_labels = {key["label"] for key in single_keys}
        self.assertTrue(set("ABCDEFGHIJKLMNOPQRSTUVWXYZ") <= single_labels)
        self.assertTrue(set("0123456789") <= single_labels)
        self.assertTrue(set("-=[]\\;',./") <= single_labels)
        for key in single_keys:
            with self.subTest(key=key["id"], label=key["label"]):
                self.assertAlmostEqual(
                    appearance._key_label_font_size(key), key["height"] * 0.53, places=6
                )
                self.assertAlmostEqual(appearance._key_label_font_size(key), 3.551, places=6)
                self.assertLessEqual(appearance._key_label_font_size(key), 3.551 + 1e-9)
                # 单字符 fs_w = width*0.72 远大于高度约束
                self.assertGreater(key["width"] * 0.72, height_limit)

        # 三、预期结果 2：长标签窄键由宽度约束自动缩小（fs_w = width*0.72/len(label)）。
        # Esc≈2.47；Ctrl(1.25键)≈2.38；Ctrl(1.5键)≈2.90；Caps≈3.42；Win/Alt≈3.17。
        expected_long = {
            "ESC": 2.472,     # 10.3 * 0.72 / 3
            "LCTRL": 2.376,   # 13.2 * 0.72 / 4
            "RCTRL": 2.898,   # 16.1 * 0.72 / 4
            "CAPS": 3.420,    # 19.0 * 0.72 / 4
            "LWIN": 3.168,    # 13.2 * 0.72 / 3
            "RWIN": 3.168,
            "LALT": 3.168,
            "RALT": 3.168,
        }
        rounded_expectations = {
            "ESC": 2.47, "LCTRL": 2.38, "RCTRL": 2.90, "CAPS": 3.42,
            "LWIN": 3.17, "RWIN": 3.17, "LALT": 3.17, "RALT": 3.17,
        }
        for key_id, expected in expected_long.items():
            key = layout.key_by_id(key_id)
            with self.subTest(key=key_id, label=key["label"]):
                self.assertGreater(len(key["label"]), 1)
                self.assertAlmostEqual(appearance._label_em_width(key["label"]),
                                       float(len(key["label"])), places=6)
                width_limit = key["width"] * 0.72 / len(key["label"])
                self.assertLess(width_limit, height_limit)
                self.assertAlmostEqual(width_limit, expected, places=6)
                self.assertAlmostEqual(appearance._key_label_font_size(key), expected, places=6)
                self.assertAlmostEqual(appearance._key_label_font_size(key),
                                       rounded_expectations[key_id], places=2)
        # Esc / Ctrl 等长标签字号明显小于 3.55（不是只差一点点）
        for key_id in ("ESC", "LCTRL", "RCTRL"):
            self.assertLess(appearance._key_label_font_size(layout.key_by_id(key_id)), 3.0)
            self.assertLess(appearance._key_label_font_size(layout.key_by_id(key_id)), height_limit - 0.6)

        # 四、Tab / Shift / 菜单 / 退格 / 回车 / 空格 的宽度约束仍高于高度约束 → 3.551。
        for key_id in ("TAB", "LSHIFT", "RSHIFT", "MENU", "BACKSPACE", "ENTER", "SPACE"):
            key = layout.key_by_id(key_id)
            with self.subTest(key=key_id, label=key["label"]):
                width_limit = key["width"] * 0.72 / len(key["label"])
                self.assertGreater(width_limit, height_limit)
                self.assertAlmostEqual(appearance._key_label_font_size(key), height_limit, places=6)
                self.assertAlmostEqual(appearance._key_label_font_size(key), 3.551, places=6)

        # 混合字符不再按 0.58em：A中 → 2.0em，宽键仍由高度约束主导
        mixed = {"label": "A中", "width": 10.0, "height": 6.7}
        self.assertAlmostEqual(appearance._label_em_width("A中"), 2.0, places=6)
        expected_mixed = min(6.7 * 0.53, 10.0 * 0.72 / 2.0)
        self.assertAlmostEqual(appearance._key_label_font_size(mixed), expected_mixed, places=6)
        self.assertAlmostEqual(appearance._key_label_font_size(mixed), 3.551, places=6)

        # 五、极窄/多字符时先由宽度约束缩小；再小才触发新下限 2.0。
        narrow = {"label": "长长长", "width": 10.0, "height": 6.7}
        expected_narrow = 10.0 * 0.72 / 3.0
        self.assertAlmostEqual(expected_narrow, 2.4, places=6)
        self.assertAlmostEqual(appearance._key_label_font_size(narrow), expected_narrow, places=6)
        self.assertGreater(expected_narrow, 2.0)
        tiny = {"label": "很长很长的标签", "width": 5.0, "height": 2.0}
        self.assertEqual(appearance._key_label_font_size(tiny), 2.0)
        self.assertEqual(appearance._key_label_font_size({"label": "A"}), 2.0)
        self.assertEqual(appearance._key_label_font_size(None), 2.0)
        self.assertEqual(appearance._key_label_font_size({"label": "A", "width": "x", "height": None}), 2.0)

        # 六、全键盘实际输出：font_size 与纯函数一致，范围 [2.0, 3.551]，
        # 最小值来自 LCTRL≈2.376、最大值 3.551；实际键帽均未触发 2.0 下限。
        keys = layout.key_definitions()
        texts = text_shapes(appearance.build_scene(show_keyboard=True))
        self.assertEqual(len(texts), len(keys))
        actual_sizes = {key["id"]: shape["font_size"] for key, shape in zip(keys, texts)}
        expected_sizes = {
            key["id"]: round(appearance._key_label_font_size(key), 4) for key in keys
        }
        self.assertEqual(actual_sizes, expected_sizes)
        all_sizes = list(actual_sizes.values())
        self.assertGreaterEqual(min(all_sizes), 2.0)
        self.assertLessEqual(max(all_sizes), 3.551 + 1e-9)
        self.assertEqual(min(all_sizes), 2.376)
        self.assertEqual(max(all_sizes), 3.551)
        self.assertEqual(sorted(set(all_sizes)), [2.376, 2.472, 2.898, 3.168, 3.42, 3.551])
        self.assertEqual({actual_sizes[key["id"]] for key in single_keys}, {3.551})
        self.assertEqual(actual_sizes["ESC"], 2.472)
        self.assertEqual(actual_sizes["LCTRL"], 2.376)
        self.assertEqual(actual_sizes["RCTRL"], 2.898)
        self.assertEqual(actual_sizes["CAPS"], 3.42)
        self.assertEqual(actual_sizes["LWIN"], 3.168)
        self.assertEqual(actual_sizes["LALT"], 3.168)
        self.assertEqual(actual_sizes["MENU"], 3.551)
        self.assertEqual(actual_sizes["LSHIFT"], 3.551)
        self.assertEqual(actual_sizes["RSHIFT"], 3.551)
        # fs*len <= width*0.72：基准画布下字符盒宽度占比不超过 72%，与高度约束取小。
        for key in keys:
            with self.subTest(key=key["id"], label=key["label"]):
                self.assertLessEqual(
                    appearance._key_label_font_size(key) * len(key["label"]),
                    key["width"] * 0.72 + 1e-9,
                )

    def test_privacy_hidden_and_show_labels_false_have_no_text(self):
        self.assertEqual(len(text_shapes(appearance.build_scene(show_keyboard=True))),
                         len(layout.KEY_IDS))
        cases = [
            appearance.build_scene(show_keyboard=True, privacy_mode=True),
            appearance.build_scene(show_keyboard=False),
            appearance.build_scene(show_keyboard=True, show_key_labels=False),
            appearance.keyboard_shapes(visible=True, privacy_mode=True),
            appearance.keyboard_shapes(visible=True, show_labels=False),
            appearance.keyboard_shapes(visible=False),
        ]
        # 最后一个 keyboard_shapes 直接返回列表；前两个 build_scene 需要取 shapes
        for index, value in enumerate(cases):
            shapes = value["shapes"] if isinstance(value, dict) else value
            self.assertEqual([s for s in shapes if s.get("type") == "text"], [], index)
        # 隐藏键盘仍保持透明占位 polygon；隐私模式仍保留键帽 polygon、整体高亮能力
        hidden = appearance.build_scene(show_keyboard=False)
        self.assertTrue(polygon_shapes(hidden))
        privacy = appearance.build_scene(
            show_keyboard=True, privacy_mode=True, pressed_keys=("A",), overall_press=0.6,
        )
        self.assertEqual(text_shapes(privacy), [])
        privacy_polygons = keyboard_polygons(privacy)
        self.assertEqual(len(privacy_polygons), 1 + len(layout.KEY_IDS))
        # 普通键高亮仍为按下色；其他键为整体反馈色（真实“键帽空白只做反馈”）
        a_idx = 1 + key_index("A")
        self.assertEqual(privacy_polygons[a_idx]["fill"], appearance.KEYBOARD_KEY_PRESSED_FILL)

    def test_hidden_or_privacy_no_text_across_all_keyboard_combinations(self):
        for pressed in ((), ("A",), ("SPACE", "ENTER")):
            for overall in (0.0, 0.5, 1.0):
                for privacy in (True,):
                    scene = appearance.build_scene(
                        show_keyboard=True, pressed_keys=pressed,
                        overall_press=overall, privacy_mode=privacy,
                    )
                    self.assertEqual(text_shapes(scene), [])
                hidden = appearance.build_scene(
                    show_keyboard=False, pressed_keys=pressed, overall_press=overall,
                    privacy_mode=False,
                )
                self.assertEqual(text_shapes(hidden), [])
        # 非隐私模式所有键标签始终存在，即使整体反馈（无键帽键）被触发
        scene = appearance.build_scene(
            show_keyboard=True, pressed_keys=("A",), overall_press=0.4, privacy_mode=False,
        )
        self.assertEqual(len(text_shapes(scene)), len(layout.KEY_IDS))


class FontMetricsFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.font_family = None
        try:
            from PySide6.QtGui import QFontDatabase

            for font_path in (
                r"C:\Windows\Fonts\msyh.ttc",
                r"C:\Windows\Fonts\simhei.ttf",
                r"C:\Windows\Fonts\Deng.ttf",
            ):
                if not os.path.exists(font_path):
                    continue
                font_id = QFontDatabase.addApplicationFont(font_path)
                families = QFontDatabase.applicationFontFamilies(font_id)
                if font_id != -1 and families:
                    cls.font_family = families[0]
                    break
            if cls.font_family is None:
                families = QFontDatabase.families()
                if families:
                    cls.font_family = families[0]
        except Exception:
            cls.font_family = None

    def _test_font(self, pixel_size):
        from PySide6.QtGui import QFont

        font = QFont(self.font_family) if self.font_family else QFont()
        font.setPixelSize(max(1, int(pixel_size)))
        font.setBold(False)
        return font

    # 小 pixelSize（scale=1 时 2~4px）到放大后的较大 pixelSize（scale=24 时 57~85px）
    FIT_SCALES = (1, 2, 3, 4, 5, 8, 16, 24)
    # 模拟放大：同一 logical font_size 下小 / 大设备像素字号（约 16~28px / 48~85px）
    SMALL_PIXEL_SCALE = 8
    LARGE_PIXEL_SCALE = 24

    def _advance(self, key, scale):
        """在 pixelSize=round(font_size*scale) 的字体下实测 advance（换算回基准画布逻辑宽）。"""
        from PySide6.QtGui import QFontMetricsF

        font = self._test_font(round(appearance._key_label_font_size(key) * scale))
        return QFontMetricsF(font).horizontalAdvance(key["label"]) / float(scale)

    def _height(self, key, scale):
        from PySide6.QtGui import QFontMetricsF

        font = self._test_font(round(appearance._key_label_font_size(key) * scale))
        return QFontMetricsF(font).height() / float(scale)

    def test_qfontmetrics_every_label_fits_within_80_percent_width_and_height(self):
        if not self.font_family:
            self.skipTest("当前离屏 Qt 没有可用字体，无法做 QFontMetrics 实测")
        checked = 0
        worst_ratio = 0.0
        for scale in self.FIT_SCALES:
            for key in layout.key_definitions():
                text_width = self._advance(key, scale)
                text_height = self._height(key, scale)
                width_ratio = text_width / key["width"]
                worst_ratio = max(worst_ratio, width_ratio)
                with self.subTest(scale=scale, key=key["id"], label=key["label"]):
                    self.assertGreater(text_width, 0.0)
                    self.assertGreater(text_height, 0.0)
                    # 用 QFontMetrics 在各自 font_size（随缩放换算像素字号）下实测：
                    # advance ≤ 键帽宽×0.80（保守 1.0em/字符估算 + 0.72 宽度系数）
                    self.assertLessEqual(
                        text_width, key["width"] * 0.80 + 1e-6,
                        "标签文本宽应 ≤ 键帽宽×0.80 (%s @x%d)" % (key["label"], scale),
                    )
                    self.assertLessEqual(
                        text_height, key["height"] + 1e-6,
                        "标签文本高应 ≤ 键帽高 (%s @x%d)" % (key["label"], scale),
                    )
                checked += 1
        self.assertEqual(checked, len(self.FIT_SCALES) * len(layout.KEY_IDS))
        # 实测最宽的标签（菜单）也留有余量，不会贴边
        self.assertLess(worst_ratio, 0.80)
        # 长标签窄键（Esc/Ctrl）字体像素明显小于单字符键的 3.551
        for key_id in ("ESC", "LCTRL", "RCTRL"):
            self.assertLess(appearance._key_label_font_size(layout.key_by_id(key_id)), 3.0)

    def test_qfontmetrics_small_and_large_pixel_sizes_keep_constant_width_ratio(self):
        if not self.font_family:
            self.skipTest("当前离屏 Qt 没有可用字体，无法做 QFontMetrics 实测")
        small_scale = self.SMALL_PIXEL_SCALE
        large_scale = self.LARGE_PIXEL_SCALE
        differences = []
        for key in layout.key_definitions():
            small_ratio = self._advance(key, small_scale) / key["width"]
            large_ratio = self._advance(key, large_scale) / key["width"]
            differences.append((abs(small_ratio - large_ratio), key["id"]))
            with self.subTest(key=key["id"], label=key["label"]):
                # 两端都由保守公式约束
                self.assertLessEqual(small_ratio, 0.80 + 1e-6)
                self.assertLessEqual(large_ratio, 0.80 + 1e-6)
                # 小 pixelSize 与大 pixelSize（模拟放大）下宽度占比恒定：
                # 只有整数像素字号/字距取整带来的小偏差，不随放大累计。
                self.assertLessEqual(
                    abs(small_ratio - large_ratio), 0.02,
                    "宽度占比随 pixelSize 漂移: %s small=%.4f large=%.4f"
                    % (key["label"], small_ratio, large_ratio),
                )
                # 放大后文字高度仍不超过键帽高
                self.assertLessEqual(self._height(key, large_scale), key["height"] + 1e-6)
                # 几何宽度占比（逻辑字号×字符数/键帽宽）≤ 0.72，与放大倍数无关
                self.assertLessEqual(
                    appearance._key_label_font_size(key) * len(key["label"]) / key["width"],
                    appearance.KEY_LABEL_WIDTH_FACTOR + 1e-9,
                )
        # 打印信息式的兜底：最大偏差只来自像素取整
        worst = max(differences)
        self.assertLess(worst[0], 0.02, "最大占比漂移 %s: %.4f" % (worst[1], worst[0]))
        # 小/大 pixelSize 确实是两档不同的字号：放大后 pixelSize 至少是小的 2 倍
        for key in layout.key_definitions():
            font_size = appearance._key_label_font_size(key)
            self.assertGreaterEqual(
                round(font_size * large_scale), 2 * round(font_size * small_scale)
            )

    def test_qfontmetrics_adjacent_label_bounds_never_overlap(self):
        if not self.font_family:
            self.skipTest("当前离屏 Qt 没有可用字体，无法做 QFontMetrics 实测")
        rows = {}
        for key in layout.key_definitions():
            rows.setdefault(key["row"], []).append(key)
        self.assertEqual(sorted(rows), [0, 1, 2, 3, 4])
        for scale in self.FIT_SCALES:
            for row_index, row_keys in rows.items():
                ordered = sorted(row_keys, key=lambda key: key["x"])
                # 每个键的文字边界都落在自己的键帽矩形内
                for key in ordered:
                    advance = self._advance(key, scale)
                    height = self._height(key, scale)
                    center_x = key["x"] + key["width"] / 2.0
                    center_y = key["y"] + key["height"] / 2.0
                    with self.subTest(scale=scale, row=row_index, key=key["id"], label=key["label"]):
                        self.assertGreaterEqual(center_x - advance / 2.0, key["x"] - 1e-6)
                        self.assertLessEqual(
                            center_x + advance / 2.0, key["x"] + key["width"] + 1e-6
                        )
                        self.assertGreaterEqual(center_y - height / 2.0, key["y"] - 1e-6)
                        self.assertLessEqual(
                            center_y + height / 2.0, key["y"] + key["height"] + 1e-6
                        )
                # 相邻键帽文字边界不重叠：相邻文字半宽之和 ≤ 两键帽中心间距
                for left, right in zip(ordered, ordered[1:]):
                    left_half = self._advance(left, scale) / 2.0
                    right_half = self._advance(right, scale) / 2.0
                    left_center = left["x"] + left["width"] / 2.0
                    right_center = right["x"] + right["width"] / 2.0
                    center_distance = right_center - left_center
                    with self.subTest(
                        scale=scale, row=row_index,
                        pair="%s|%s" % (left["id"], right["id"]),
                    ):
                        self.assertGreater(center_distance, 0.0)
                        self.assertLessEqual(left_half + right_half, center_distance + 1e-6)
                        # 相邻键帽本身也不重叠（间隙为 KEY_GAP）
                        self.assertLessEqual(
                            left["x"] + left["width"], right["x"] + 1e-6
                        )


class OffscreenPersistentLabelRenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FontMetricsFitTests.setUpClass()
        cls.app = FontMetricsFitTests.app
        cls.font_family = FontMetricsFitTests.font_family

    def _render(self, scene, width=1000, height=1000, with_labels=True):
        from PySide6.QtGui import QColor, QFont, QImage, QPainter
        from ui.pet_view import paint_scene

        image = QImage(width, height, QImage.Format.Format_ARGB32)
        image.fill(QColor("#FFFFFF"))
        painter = QPainter(image)
        try:
            font = QFont(self.font_family) if self.font_family else QFont()
            painter.setFont(font)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            paint_scene(painter, scene, width, height)
        finally:
            painter.end()
        return image

    def test_qimage_every_keycap_region_contains_dark_label_pixels(self):
        if not self.font_family:
            self.skipTest("当前离屏 Qt 没有可用字体，无法做像素实测")
        scale = 5
        scene = appearance.build_scene(show_keyboard=True)
        image = self._render(scene, 200 * scale, 200 * scale)
        self.assertFalse(image.isNull())
        text_color = appearance.KEY_LABEL_COLOR
        # 文字深棕色应为 #5A4532，明显暗于键帽米白底与橙底
        self.assertEqual(text_color, LABEL_COLOR)
        for key in layout.key_definitions():
            x0 = int(round(key["x"] * scale)) + 3
            x1 = int(round((key["x"] + key["width"]) * scale)) - 3
            y0 = int(round(key["y"] * scale)) + 2
            y1 = int(round((key["y"] + key["height"]) * scale)) - 2
            dark_pixels = 0
            for y in range(y0, y1):
                for x in range(x0, x1):
                    color = image.pixelColor(x, y)
                    if color.red() < 135 and color.green() < 115 and color.blue() < 100:
                        dark_pixels += 1
            with self.subTest(key=key["id"], label=key["label"]):
                self.assertGreater(
                    dark_pixels, 0,
                    "键帽 %s(%s) 区域应检测到深色文字像素" % (key["label"], key["id"]),
                )

    def test_qimage_label_pixels_stay_inside_own_keycap_at_100_and_enlarged(self):
        """离屏 QImage 像素实测：100%（200×200）与放大（4×/8×）下文字像素都不出键帽矩形。"""
        if not self.font_family:
            self.skipTest("当前离屏 Qt 没有可用字体，无法做像素实测")
        from array import array

        keys = layout.key_definitions()
        for scale in (1, 4, 8):
            size = 200 * scale
            labeled = self._render(
                appearance.build_scene(show_keyboard=True), size, size
            )
            plain = self._render(
                appearance.build_scene(show_keyboard=True, show_key_labels=False), size, size
            )
            self.assertFalse(labeled.isNull())
            self.assertEqual(labeled.size(), plain.size())
            labeled_pixels = array("I")
            labeled_pixels.frombytes(bytes(labeled.constBits()))
            plain_pixels = array("I")
            plain_pixels.frombytes(bytes(plain.constBits()))
            self.assertEqual(len(labeled_pixels), size * size)
            self.assertEqual(len(plain_pixels), size * size)
            # 有标签 / 无标签两次离屏渲染的差异像素就是文字（含抗锯齿）像素。
            diff = [
                index for index, (with_label, without_label)
                in enumerate(zip(labeled_pixels, plain_pixels))
                if with_label != without_label
            ]
            self.assertGreater(len(diff), 0, "scale=%d 应实际画出文字像素" % scale)
            counts = {key["id"]: 0 for key in keys}
            outside = []
            for index in diff:
                px = index % size
                py = index // size
                owner = None
                for key in keys:
                    if (
                        key["x"] * scale <= px < (key["x"] + key["width"]) * scale
                        and key["y"] * scale <= py < (key["y"] + key["height"]) * scale
                    ):
                        owner = key["id"]
                        break
                if owner is None:
                    outside.append((px, py))
                else:
                    counts[owner] += 1
            with self.subTest(scale=scale):
                self.assertEqual(
                    outside, [],
                    "scale=%d 有 %d 个文字像素越出全部键帽矩形（示例 %s）"
                    % (scale, len(outside), outside[:8]),
                )
                # 每个键帽内都有文字像素，且全部差异像素都归属唯一键帽
                self.assertEqual(
                    [key_id for key_id, count in counts.items() if count <= 0], [],
                    "scale=%d 以下键帽未检测到文字像素" % scale,
                )
                self.assertEqual(sum(counts.values()), len(diff))
                # 放大 8× 的差异像素数显著多于 100%，说明文字确实随缩放真实绘制
                if scale == 8:
                    self.assertGreater(len(diff), 1000)

    def test_qimage_pressed_orange_key_still_shows_dark_label_and_privacy_is_blank(self):
        if not self.font_family:
            self.skipTest("当前离屏 Qt 没有可用字体，无法做像素实测")
        scale = 5
        scene = appearance.build_scene(show_keyboard=True, pressed_keys=("A", "空格", "菜单"))
        image = self._render(scene, 200 * scale, 200 * scale)
        for key_id in ("A", "SPACE", "MENU"):
            key = layout.key_by_id(key_id)
            y_shift = layout.KEY_PRESS_SINK
            x0 = int(round(key["x"] * scale)) + 3
            x1 = int(round((key["x"] + key["width"]) * scale)) - 3
            y0 = int(round((key["y"] + y_shift) * scale)) + 2
            y1 = int(round((key["y"] + y_shift + key["height"]) * scale)) - 2
            dark = 0
            for y in range(y0, y1):
                for x in range(x0, x1):
                    color = image.pixelColor(x, y)
                    if color.red() < 135 and color.green() < 115 and color.blue() < 100:
                        dark += 1
            self.assertGreater(dark, 0, "橙色按下键帽 %s 上仍应显示深色文字" % key_id)
        # 隐私模式（键帽空白）：与无标签渲染在键帽内部区域没有深色文字像素
        privacy_scene = appearance.build_scene(show_keyboard=True, privacy_mode=True)
        privacy_image = self._render(privacy_scene, 200 * scale, 200 * scale)
        for key in layout.key_definitions():
            x0 = int(round(key["x"] * scale)) + 3
            x1 = int(round((key["x"] + key["width"]) * scale)) - 3
            y0 = int(round(key["y"] * scale)) + 2
            y1 = int(round((key["y"] + key["height"]) * scale)) - 2
            dark = 0
            for y in range(y0, y1):
                for x in range(x0, x1):
                    color = privacy_image.pixelColor(x, y)
                    if color.red() < 135 and color.green() < 115 and color.blue() < 100:
                        dark += 1
            self.assertEqual(dark, 0, "隐私模式键帽应空白：%s" % key["label"])


class SceneNoFloatingEchoTests(unittest.TestCase):
    def test_build_scene_never_adds_floating_echo_and_pressed_keeps_labels(self):
        base = appearance.build_scene(show_keyboard=True)
        base_texts = text_shapes(base)
        self.assertEqual(len(base_texts), len(layout.KEY_IDS))
        # 传入任意旧 key_echo 参数：场景完全不追加浮动图元（等于不传时的相同状态场景）
        plain_pressed = appearance.build_scene(show_keyboard=True, pressed_keys=("A",))
        with_echo = appearance.build_scene(
            show_keyboard=True, pressed_keys=("A",),
            key_echo_label="A", key_echo_key_id="A", key_echo_progress=0.2,
        )
        self.assertEqual(with_echo, plain_pressed)
        self.assertEqual(len(text_shapes(with_echo)), len(layout.KEY_IDS))
        self.assertEqual(text_shapes(with_echo), text_shapes(plain_pressed))
        # 按下只改变 A 的键帽 fill/sink 与 A 常驻文字随动，文字仍存在
        idx = key_index("A")
        self.assertEqual(base_texts[idx]["text"], "A")
        self.assertEqual(text_shapes(with_echo)[idx]["text"], "A")
        self.assertEqual(text_shapes(with_echo)[idx]["color"], LABEL_COLOR)
        self.assertEqual(
            keyboard_polygons(with_echo)[1 + idx]["fill"], appearance.KEYBOARD_KEY_PRESSED_FILL
        )
        self.assertEqual(keyboard_polygons(base)[1 + idx]["fill"], appearance.KEYBOARD_KEY_FILL)
        # 旧 key_echo_shape 纯函数仍可独立工作，但绝不会出现在 build_scene 中
        legacy = appearance.key_echo_shape("A", "A", 0.2)
        self.assertIsNotNone(legacy)
        self.assertNotIn(legacy, with_echo["shapes"])

    def test_engine_scene_labels_follow_press_privacy_and_hidden_flags(self):
        from core.pet_interface import _PetEngine

        with tempfile.TemporaryDirectory() as tmp:
            engine = _PetEngine(1920, 1080, Path(tmp), clock=lambda: 1_700_000_000)
            # 初始关闭：隐藏键盘 -> 无 text
            self.assertEqual(text_shapes(engine.scene()), [])
            engine.handle_input("panel_set_keymouse", {"enabled": True, "privacy_mode": False})
            scene = engine.scene()
            self.assertEqual([s["text"] for s in text_shapes(scene)],
                             [key["label"] for key in layout.key_definitions()])
            # 按下 A：常驻标签仍在，只有 A 键帽高亮+文字随键帽下沉；回显状态字段仍是运行时保留能力
            engine.handle_input("keymouse_key", {"key": "A"})
            frame = engine.update(0.0)
            self.assertFalse(frame["show_bubble"])
            self.assertEqual(frame["bubble_text"], "")
            state = engine.view_state()["keymouse"]
            self.assertEqual(state["key_echo_label"], "A")
            texts = text_shapes(engine.scene())
            self.assertEqual(len(texts), len(layout.KEY_IDS))
            a_index = key_index("A")
            self.assertEqual(texts[a_index]["text"], "A")
            self.assertEqual(texts[a_index]["color"], LABEL_COLOR)
            self.assertAlmostEqual(texts[a_index]["y"], layout.key_by_id("A")["y"]
                                   + layout.key_by_id("A")["height"] / 2.0 + layout.KEY_PRESS_SINK,
                                   places=4)
            self.assertEqual(keyboard_polygons(engine.scene())[1 + a_index]["fill"],
                             appearance.KEYBOARD_KEY_PRESSED_FILL)
            # 松开后仍保持全部常驻标签
            engine.handle_input("keymouse_key_up", {"key": "A"})
            self.assertEqual(len(text_shapes(engine.scene())), len(layout.KEY_IDS))
            # 隐私模式：键帽空白，无 text；总开关保持开启
            engine.handle_input("panel_set_keymouse", {"privacy_mode": True})
            self.assertEqual(text_shapes(engine.scene()), [])
            self.assertEqual(len(keyboard_polygons(engine.scene())), 1 + len(layout.KEY_IDS))
            engine.handle_input("keymouse_key", {"key": "B"})
            self.assertEqual(text_shapes(engine.scene()), [])
            engine.handle_input("keymouse_key_up", {"key": "B"})
            # 非隐私但隐藏键盘：也无 text
            engine.handle_input("panel_set_keymouse", {"privacy_mode": False})
            engine.handle_input("panel_set_keymouse", {"show_keyboard": False})
            self.assertEqual(text_shapes(engine.scene()), [])
            engine.handle_input("panel_set_keymouse", {"show_keyboard": True})
            self.assertEqual(len(text_shapes(engine.scene())), len(layout.KEY_IDS))


if __name__ == "__main__":
    unittest.main()
