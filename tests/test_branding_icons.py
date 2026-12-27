# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""改名统一与 PNG 资源应用图标（assets/白狼透明底.png，裁掉透明留白后放大主体再缩放）。

图标约定：
- 唯一图标来源是 1536×1536 带 alpha 的 ``assets/白狼透明底.png``；
- ``ui/icon_factory.py`` 负责路径解析（兼容 PyInstaller ``sys._MEIPASS``）与
  按 alpha 包围盒放大白狼主体（最长边占画幅 ``ICON_CONTENT_FILL_RATIO`` = 95%，
  原图只有约 75%×78%），再用 ``Qt.SmoothTransformation`` 做六尺寸缩放
  （16/32/48/64/128/256），保留透明通道与四周极窄的透明呼吸位；
- 资源缺失/损坏时打印告警并回退到纯色 QIcon，不抛 FileNotFoundError；
- 应用、窗口、面板、托盘共用同一套图标。
"""
from __future__ import annotations

import contextlib
import inspect
import io
import math
import os
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests._support import ROOT  # noqa: F401

ASSET_RELATIVE = Path("assets") / "白狼透明底.png"


def _visible_alpha_bounds(image, min_alpha=1):
    """返回不透明像素的包围盒 (left, top, right, bottom)（右/下开区间）。"""
    width, height = image.width(), image.height()
    left, top, right, bottom = width, height, 0, 0
    for y in range(height):
        for x in range(width):
            if image.pixelColor(x, y).alpha() >= min_alpha:
                if x < left:
                    left = x
                if x + 1 > right:
                    right = x + 1
                if y < top:
                    top = y
                if y + 1 > bottom:
                    bottom = y + 1
    if right <= left or bottom <= top:
        return None
    return (left, top, right, bottom)


class BrandingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_formal_name_is_unified_in_labels_titles_and_tray(self):
        from ui import interface as iface
        from ui.icon_factory import make_app_icon
        from ui.labels import APP_NAME, PET_DEFAULT_NAME
        from ui.pet_window import PetWindow
        from ui.tray import TrayIcon

        self.assertEqual(APP_NAME, "虚生桌宠")
        self.assertNotIn("猫", APP_NAME)
        self.assertNotIn("猫", PET_DEFAULT_NAME)
        self.assertEqual(iface.REQUIRED_FUNCS, (
            "pet_init", "pet_update", "pet_input", "pet_set_skin", "pet_get_skin_list",
        ))
        window = PetWindow()
        self.assertEqual(window.windowTitle(), "虚生桌宠")
        icon = make_app_icon()
        tray = TrayIcon(icon, lambda: None, lambda: None, lambda: None, on_panel=lambda: None)
        self.assertEqual(tray._tray.toolTip(), "虚生桌宠")
        self.assertFalse(tray._tray.icon().isNull())
        self.assertEqual(tray._tray.icon().availableSizes(), icon.availableSizes())

        # UI 源文件不再把旧正式名“桌面宠物”作为窗口/托盘提示写死（仅文档/兼容入口可保留说明）。
        for relative in ("ui/main.py", "ui/tray.py", "ui/control_panel.py", "ui/pet_window.py"):
            text = (Path(ROOT) / relative).read_text(encoding="utf-8")
            self.assertNotIn('setWindowTitle("宠物控制面板")', text)
            self.assertNotIn('setToolTip("桌面宠物")', text)
            self.assertNotIn('APP_NAME = "桌面宠物"', text)

    def test_control_panel_title_and_brand_label(self):
        import copy
        from ui.control_panel import ControlPanel
        from ui.labels import APP_NAME

        panel = ControlPanel(
            pet_input=lambda e, p: None,
            get_skin_list=lambda: ["default"],
            set_skin=lambda name: name == "default",
            get_ui_state=lambda: copy.deepcopy(ControlPanel.DEFAULT_UI_STATE),
            get_pet_size=lambda: (200, 200),
        )
        self.assertEqual(panel.windowTitle(), APP_NAME)
        panel.close()

    def test_app_window_panel_and_tray_share_the_same_new_icon(self):
        from ui.icon_factory import make_app_icon, make_app_pixmap, make_tray_icon

        source = (Path(ROOT) / "ui" / "main.py").read_text(encoding="utf-8")
        # 同一份 _app_icon 依次挂到 QApplication、PetWindow、ControlPanel；托盘也来自同一工厂。
        self.assertIn("self._app_icon = make_app_icon()", source)
        self.assertIn("self.app.setWindowIcon(self._app_icon)", source)
        self.assertIn("self.window.setWindowIcon(self._app_icon)", source)
        self.assertIn("self.panel.setWindowIcon(self._app_icon)", source)
        self.assertIn("make_tray_icon()", source)
        self.assertIn("from ui.icon_factory import make_app_icon, make_tray_icon", source)
        self.assertEqual(make_tray_icon().availableSizes(), make_app_icon().availableSizes())
        self.assertEqual(
            make_tray_icon().pixmap(64, 64).toImage(),
            make_app_pixmap(64).toImage(),
        )


class IconFactoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_icon_has_six_sizes_and_each_pixmap_is_valid(self):
        from ui.icon_factory import ICON_SIZES, make_app_icon, make_app_pixmap

        self.assertEqual(tuple(ICON_SIZES), (16, 32, 48, 64, 128, 256))
        icon = make_app_icon()
        self.assertFalse(icon.isNull())
        sizes = sorted((size.width(), size.height()) for size in icon.availableSizes())
        self.assertEqual(sizes, [(size, size) for size in ICON_SIZES])
        for size in ICON_SIZES:
            with self.subTest(size=size):
                pixmap = make_app_pixmap(size)
                self.assertFalse(pixmap.isNull())
                self.assertEqual((pixmap.width(), pixmap.height()), (size, size))
                self.assertTrue(pixmap.hasAlphaChannel())
                image = pixmap.toImage()
                self.assertTrue(image.hasAlphaChannel())
                total = size * size
                alphas = [
                    image.pixelColor(x, y).alpha()
                    for y in range(size) for x in range(size)
                ]
                transparent = sum(1 for alpha in alphas if alpha == 0)
                translucent = sum(1 for alpha in alphas if 0 < alpha < 255)
                opaque = sum(1 for alpha in alphas if alpha == 255)
                # 保留 alpha：四角透明、主体不透明、边缘有半透明抗锯齿。
                for x, y in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)):
                    self.assertEqual(image.pixelColor(x, y).alpha(), 0)
                self.assertGreater(image.pixelColor(size // 2, size // 2).alpha(), 240)
                # 放大主体后透明区变小（16px 约 23%、256px 约 35%），但仍留透明边。
                self.assertGreater(transparent, total * 0.20)
                self.assertGreater(opaque, total * 0.20)
                self.assertGreater(translucent, 0)
                # 非透明像素占比合理：非空白、非整块实心。
                visible = (total - transparent) / float(total)
                self.assertGreater(visible, 0.60)
                self.assertLess(visible, 0.82)

    def test_pixmaps_are_smooth_scaled_from_the_zoomed_transparent_png(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage
        from ui.icon_factory import (
            ICON_ALPHA_THRESHOLD,
            ICON_CONTENT_FILL_RATIO,
            ICON_SIZES,
            make_app_pixmap,
            resolve_icon_asset_path,
        )

        asset = resolve_icon_asset_path()
        self.assertTrue(asset.is_file())
        self.assertEqual(asset, Path(ROOT) / ASSET_RELATIVE)
        source = QImage(str(asset))
        self.assertFalse(source.isNull())
        self.assertEqual((source.width(), source.height()), (1536, 1536))
        self.assertTrue(source.hasAlphaChannel())
        self.assertEqual(source.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(source.pixelColor(1535, 1535).alpha(), 0)
        self.assertEqual(source.pixelColor(768, 768).alpha(), 255)

        # 独立按 alpha 通道（alpha >= ICON_ALPHA_THRESHOLD）求白狼本体包围盒。
        alpha = source.convertToFormat(QImage.Format.Format_Alpha8)
        stride = alpha.bytesPerLine()
        bits = bytes(alpha.constBits())
        src_w, src_h = source.width(), source.height()
        left, right, top, bottom = src_w, 0, src_h, 0
        for y in range(src_h):
            row = bits[y * stride:y * stride + src_w]
            columns = [x for x, value in enumerate(row) if value >= ICON_ALPHA_THRESHOLD]
            if not columns:
                continue
            top = min(top, y)
            bottom = max(bottom, y + 1)
            left = min(left, columns[0])
            right = max(right, columns[-1] + 1)
        content_w, content_h = right - left, bottom - top
        # 源图透明留白很宽：白狼本体只占画幅约 75%×78%，这正是旧图标显小的原因。
        self.assertLess(content_w / float(src_w), 0.80)
        self.assertLess(content_h / float(src_h), 0.80)
        self.assertEqual(ICON_CONTENT_FILL_RATIO, 0.95)

        side = min(src_w, src_h, int(math.ceil(max(content_w, content_h) / ICON_CONTENT_FILL_RATIO)))
        crop_left = max(0, min(src_w - side, int(round((left + right) / 2.0 - side / 2.0))))
        crop_top = max(0, min(src_h - side, int(round((top + bottom) / 2.0 - side / 2.0))))
        zoomed = source.copy(crop_left, crop_top, side, side)
        self.assertEqual((zoomed.width(), zoomed.height()), (side, side))
        self.assertGreater(zoomed.width(), content_w)
        self.assertGreater(zoomed.height(), content_h)

        premultiplied = QImage.Format.Format_ARGB32_Premultiplied
        for size in ICON_SIZES:
            with self.subTest(size=size):
                actual = make_app_pixmap(size).toImage()
                smooth = zoomed.scaled(
                    size, size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ).convertToFormat(premultiplied)
                nearest = zoomed.scaled(
                    size, size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                ).convertToFormat(premultiplied)
                # 与人工「按包围盒放大裁切 → SmoothTransformation 缩放」的结果逐像素一致。
                self.assertEqual(actual, smooth)
                self.assertNotEqual(actual, nearest)

    def test_icon_artwork_is_enlarged_inside_the_same_canvas(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage
        from ui.icon_factory import ICON_CONTENT_FILL_RATIO, ICON_SIZES, make_app_pixmap, resolve_icon_asset_path

        self.assertGreaterEqual(ICON_CONTENT_FILL_RATIO, 0.90)
        self.assertLessEqual(ICON_CONTENT_FILL_RATIO, 0.97)
        source = QImage(str(resolve_icon_asset_path()))
        self.assertFalse(source.isNull())

        for size in ICON_SIZES:
            with self.subTest(size=size):
                actual = make_app_pixmap(size).toImage()
                # 对照：改造前是整张源图直接缩小，白狼本体只占约 75% 的边长。
                old_icon = source.scaled(
                    size, size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                old_bounds = _visible_alpha_bounds(old_icon)
                new_bounds = _visible_alpha_bounds(actual)
                self.assertIsNotNone(old_bounds)
                self.assertIsNotNone(new_bounds)
                old_w, old_h = old_bounds[2] - old_bounds[0], old_bounds[3] - old_bounds[1]
                new_w, new_h = new_bounds[2] - new_bounds[0], new_bounds[3] - new_bounds[1]
                self.assertEqual((actual.width(), actual.height()), (size, size))
                # 图标外框尺寸不变，白狼可见本体线性变大 1.2 倍左右（16px 更明显）。
                self.assertGreaterEqual(max(new_w, new_h) / float(max(old_w, old_h)), 1.18)
                self.assertGreater(new_w, old_w)
                self.assertGreater(new_h, old_h)
                # 放大后仍完整落在画布内：大尺寸四周保留透明呼吸位，不贴边裁切。
                self.assertGreaterEqual(new_bounds[0], 0)
                self.assertGreaterEqual(new_bounds[1], 0)
                self.assertLessEqual(new_bounds[2], size)
                self.assertLessEqual(new_bounds[3], size)
                if size >= 48:
                    self.assertGreater(new_bounds[0], 0)
                    self.assertGreater(new_bounds[1], 0)
                    self.assertLess(new_bounds[2], size)
                    self.assertLess(new_bounds[3], size)
                if size >= 128:
                    self.assertGreaterEqual(max(new_w, new_h) / float(size), 0.90)
                    self.assertLessEqual(max(new_w, new_h) / float(size), 0.96)

    def test_asset_path_resolution_prefers_meipass(self):
        from PySide6.QtGui import QColor, QImage
        from ui import icon_factory as factory

        dev_path = Path(ROOT) / ASSET_RELATIVE
        with mock.patch.object(sys, "_MEIPASS", None, create=True):
            self.assertEqual(factory.resolve_icon_asset_path(), dev_path)

        with tempfile.TemporaryDirectory(prefix="wolf_meipass_") as tmp:
            bundle_assets = Path(tmp) / "assets"
            bundle_assets.mkdir()
            bundle_icon = bundle_assets / "白狼透明底.png"
            # 在 _MEIPASS 下放一张明显不同的纯色图，验证确实优先从这里加载。
            probe = QImage(64, 64, QImage.Format.Format_ARGB32)
            probe.fill(QColor(190, 40, 80, 255))
            self.assertTrue(probe.save(str(bundle_icon), "PNG"))
            with mock.patch.object(sys, "_MEIPASS", tmp, create=True):
                factory.clear_icon_cache()
                self.assertEqual(factory.resolve_icon_asset_path(), bundle_icon)
                pixmap = factory.make_app_pixmap(16)
                self.assertEqual((pixmap.width(), pixmap.height()), (16, 16))
                color = pixmap.toImage().pixelColor(8, 8)
                self.assertEqual(
                    (color.red(), color.green(), color.blue(), color.alpha()),
                    (190, 40, 80, 255),
                )
            factory.clear_icon_cache()

        factory.clear_icon_cache()
        self.assertEqual(factory.resolve_icon_asset_path(), dev_path)
        restored = factory.make_app_pixmap(16).toImage()
        self.assertEqual(restored.pixelColor(0, 0).alpha(), 0)

    def test_missing_asset_falls_back_to_solid_icon_with_warning(self):
        from PySide6.QtGui import QColor
        from ui import icon_factory as factory

        fallback = QColor(factory.FALLBACK_ICON_COLOR)
        stderr_text = io.StringIO()
        with mock.patch.object(factory, "ICON_ASSET_FILENAME", "__missing_white_wolf__.png"):
            factory.clear_icon_cache()
            with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stderr(stderr_text):
                warnings.simplefilter("always")
                pixmap = factory.make_app_pixmap(32)
                icon = factory.make_app_icon()
                tray = factory.make_tray_icon()
                title = factory.make_title_icon()
                scene_icon = factory.make_icon_from_scene(None, 32)
            factory.clear_icon_cache()

        self.assertFalse(pixmap.isNull())
        image = pixmap.toImage()
        self.assertEqual((image.width(), image.height()), (32, 32))
        # 纯色兜底：每个像素都是 FALLBACK_ICON_COLOR 且不透明。
        for x, y in ((0, 0), (16, 16), (31, 31)):
            self.assertEqual(image.pixelColor(x, y).rgb(), fallback.rgb())
            self.assertEqual(image.pixelColor(x, y).alpha(), 255)
        for fallback_icon in (icon, tray, title, scene_icon):
            self.assertFalse(fallback_icon.isNull())
        self.assertEqual(
            sorted((s.width(), s.height()) for s in icon.availableSizes()),
            [(size, size) for size in factory.ICON_SIZES],
        )
        # 明确告警：既发出 RuntimeWarning，也向 stderr 打印可读告警（不抛异常）。
        self.assertTrue(any(issubclass(w.category, RuntimeWarning) for w in caught))
        self.assertTrue(any("回退" in str(w.message) and "白狼" in str(w.message) for w in caught))
        self.assertIn("警告", stderr_text.getvalue())
        self.assertIn("__missing_white_wolf__.png", stderr_text.getvalue())

        # 资源恢复后，下一次调用重新加载真正的白狼图（不带兜底纯色）。
        factory.clear_icon_cache()
        restored = factory.make_app_pixmap(32).toImage()
        self.assertEqual(restored.pixelColor(0, 0).alpha(), 0)
        self.assertNotEqual(restored.pixelColor(16, 16).rgb(), fallback.rgb())

    def test_corrupt_asset_file_also_falls_back(self):
        from ui import icon_factory as factory

        with tempfile.TemporaryDirectory(prefix="wolf_corrupt_") as tmp:
            bad_dir = Path(tmp) / "assets"
            bad_dir.mkdir()
            (bad_dir / "白狼透明底.png").write_bytes(b"not a png at all")
            stderr_text = io.StringIO()
            with mock.patch.object(sys, "_MEIPASS", tmp, create=True):
                factory.clear_icon_cache()
                with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stderr(stderr_text):
                    warnings.simplefilter("always")
                    pixmap = factory.make_app_pixmap(16)
                factory.clear_icon_cache()
            self.assertFalse(pixmap.isNull())
            self.assertEqual((pixmap.width(), pixmap.height()), (16, 16))
            self.assertEqual(
                pixmap.toImage().pixelColor(0, 0).rgb(),
                pixmap.toImage().pixelColor(15, 15).rgb(),
            )
            self.assertTrue(caught)
            self.assertIn("解码失败", stderr_text.getvalue())
        factory.clear_icon_cache()

    def test_public_icon_factory_signatures_are_kept(self):
        from ui import icon_factory as factory

        pixmap_params = inspect.signature(factory.make_app_pixmap).parameters
        self.assertEqual(list(pixmap_params), ["size"])
        self.assertEqual(pixmap_params["size"].default, 256)

        icon_params = inspect.signature(factory.make_app_icon).parameters
        self.assertEqual(list(icon_params), ["sizes"])
        self.assertEqual(icon_params["sizes"].default, factory.ICON_SIZES)

        self.assertEqual(list(inspect.signature(factory.make_tray_icon).parameters), [])
        self.assertEqual(list(inspect.signature(factory.make_title_icon).parameters), [])

        scene_params = inspect.signature(factory.make_icon_from_scene).parameters
        self.assertEqual(list(scene_params), ["scene", "size"])
        self.assertIsNone(scene_params["scene"].default)
        self.assertEqual(scene_params["size"].default, 64)

        # 单尺寸兼容入口也是同款白狼图。
        scene_icon = factory.make_icon_from_scene({"shapes": []}, 64)
        self.assertEqual(
            sorted((s.width(), s.height()) for s in scene_icon.availableSizes()), [(64, 64)]
        )
        self.assertEqual(
            scene_icon.pixmap(64, 64).toImage(),
            factory.make_app_pixmap(64).toImage(),
        )

    def test_icon_factory_loads_png_asset_not_qpainter(self):
        from ui.icon_factory import make_app_pixmap

        source = (Path(ROOT) / "ui" / "icon_factory.py").read_text(encoding="utf-8")
        # 新实现：QImage 读 PNG + SmoothTransformation 缩放 + _MEIPASS 解析。
        for expected in ("QImage", "QPixmap", "SmoothTransformation", "_MEIPASS", "assets", "白狼透明底.png"):
            self.assertIn(expected, source)
        # 不再用 QPainter 绘制；旧的白狼矢量配色/太极/腮红实现已全部移除。
        self.assertNotIn("QPainter", source)
        for legacy in ("太极", "腮红", "暖橙", "_ORANGE_LIGHT", "_ORANGE_DARK", "_BLUSH", "_draw_halo"):
            self.assertNotIn(legacy, source)

        # 资源真实存在且是 1536×1536 的透明 PNG；ui/ 下不放任何图片。
        asset = Path(ROOT) / ASSET_RELATIVE
        self.assertTrue(asset.is_file())
        self.assertEqual(list((Path(ROOT) / "ui").glob("*.png")), [])
        self.assertFalse(make_app_pixmap(256).isNull())

    def test_pyinstaller_packaging_includes_assets_directory(self):
        spec = (Path(ROOT) / "DesktopPet.spec").read_text(encoding="utf-8")
        self.assertIn("assets", spec)
        self.assertIn("白狼透明底.png", spec)
        self.assertIn("datas=", spec)
        bat = (Path(ROOT) / "打包成exe.bat").read_text(encoding="utf-8")
        self.assertIn("DesktopPet.spec", bat)
        self.assertIn("PyInstaller", bat)


if __name__ == "__main__":
    unittest.main()
