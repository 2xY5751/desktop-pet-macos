# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""应用图标工厂：从 ``assets/白狼透明底.png`` 加载白狼图标并生成多尺寸 QIcon。

实现要点：
- 源图是一张 1536×1536、带 alpha 透明通道的白狼 PNG，但白狼本体只占画布约
  75%×78%，四周留有很宽的透明边；直接整张缩小时，标题栏/任务栏/托盘里的
  白狼看起来偏小；
- 缩放前先按 alpha 通道求出白狼本体的包围盒，以包围盒中心取正方形裁切窗口，
  让本体最长边占窗口的 ``ICON_CONTENT_FILL_RATIO``（95%）后再缩放。图标外框
  尺寸不变，白狼本体线性放大约 1.2 倍，四周仍留极窄的透明呼吸位，不切内容；
- 按 ``ICON_SIZES`` 用 ``Qt.SmoothTransformation`` 平滑缩放成 16/32/48/64/128/256
  六种尺寸的 QPixmap，保留透明通道，不再做任何矢量重绘；
- 资源路径由 :func:`resolve_icon_asset_path` 解析：存在 ``sys._MEIPASS`` 时
  优先使用其下的 ``assets/白狼透明底.png``（PyInstaller 单文件解包目录），
  否则按开发态 ``Path(__file__).resolve().parent.parent / "assets"`` 定位；
- 图片缺失/无法解码时打印告警并回退到纯色 QIcon（冷灰 ``#B9C0C8``），绝不抛出
  FileNotFoundError。

所有对外函数签名保持不变：``make_app_pixmap`` / ``make_app_icon`` /
``make_tray_icon`` / ``make_title_icon`` / ``make_icon_from_scene``。
应用、窗口、面板、托盘共用同一套图标。
"""
from __future__ import annotations

import math
import sys
import warnings
from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap

ICON_SIZES: tuple[int, ...] = (16, 32, 48, 64, 128, 256)

# 白狼本体最长边在图标正方形里占的比例：95% 比源图原始的约 78% 明显更大，
# 又给四边留出约 2.5% 的透明呼吸位（高 DPI、圆角裁切时不会被切到）。
ICON_CONTENT_FILL_RATIO: float = 0.95
# 求主体包围盒时只认 alpha >= 该值的像素，忽略几乎看不见的抗锯齿杂点。
ICON_ALPHA_THRESHOLD: int = 8

# 资源文件名与缺失时的纯色兜底
ICON_ASSET_FILENAME: str = "白狼透明底.png"
ICON_ASSET_DIRNAME: str = "assets"
FALLBACK_ICON_COLOR: str = "#B9C0C8"

# (资源路径, 源文件 mtime_ns, 目标像素尺寸) -> 已平滑缩放的 QPixmap 缓存
_PIXMAP_CACHE: dict[tuple[str, int, int], QPixmap] = {}
# (资源路径, 源文件 mtime_ns) -> 放大主体用的正方形裁切 (left, top, side)
_CROP_CACHE: dict[tuple[str, int], tuple[int, int, int]] = {}


def _dev_asset_path() -> Path:
    """开发态资源路径：项目根目录/assets/白狼透明底.png。"""
    return Path(__file__).resolve().parent.parent / ICON_ASSET_DIRNAME / ICON_ASSET_FILENAME


def resolve_icon_asset_path() -> Path:
    """解析图标 PNG 的资源路径（兼容开发态与 PyInstaller 打包态）。

    - 存在 ``sys._MEIPASS`` 时优先返回 ``<_MEIPASS>/assets/白狼透明底.png``；
    - 否则返回 ``Path(__file__).resolve().parent.parent / "assets" / "白狼透明底.png"``。

    只做路径解析、不检查文件是否存在；缺失兜底由 :func:`_load_scaled_pixmap` 处理。
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / ICON_ASSET_DIRNAME / ICON_ASSET_FILENAME
    return _dev_asset_path()


def clear_icon_cache() -> None:
    """清空已缩放 pixmap 与裁切矩形的缓存（测试/更换资源后使用）。"""
    _PIXMAP_CACHE.clear()
    _CROP_CACHE.clear()


def _warn_fallback(path: Path, reason: str) -> None:
    """打印可读告警并发出 RuntimeWarning（图片缺失兜底，不抛异常）。"""
    message = (
        "[icon_factory] 警告：无法加载白狼图标资源 %s（%s），"
        "已回退为纯色图标 %s。" % (path, reason, FALLBACK_ICON_COLOR)
    )
    print(message, file=sys.stderr)
    warnings.warn(message, RuntimeWarning, stacklevel=3)


def _fallback_pixmap(pixel_size: int) -> QPixmap:
    """图片不可用时的纯色兜底：不透明纯冷灰方块。"""
    pixmap = QPixmap(pixel_size, pixel_size)
    pixmap.fill(QColor(FALLBACK_ICON_COLOR))
    return pixmap


def _alpha_content_bbox(image: QImage) -> tuple[int, int, int, int] | None:
    """用 alpha 通道求非透明主体的包围盒 ``(left, top, right, bottom)``。

    ``right`` / ``bottom`` 为开区间；只统计 alpha >= ``ICON_ALPHA_THRESHOLD``
    的像素。全透明、空图或解码异常时返回 None。
    """
    if not isinstance(image, QImage) or image.isNull():
        return None
    width, height = image.width(), image.height()
    if width <= 0 or height <= 0:
        return None
    alpha = image.convertToFormat(QImage.Format.Format_Alpha8)
    if alpha.isNull():
        return None
    stride = alpha.bytesPerLine()
    bits = bytes(alpha.constBits())
    cutoff = max(1, min(255, int(ICON_ALPHA_THRESHOLD)))
    table = bytes(1 if value >= cutoff else 0 for value in range(256))
    left, right = width, 0
    top = None
    bottom = None
    for y in range(height):
        start = y * stride
        row = bits[start:start + width].translate(table)
        first = row.find(b"\x01")
        if first < 0:
            continue
        last = row.rfind(b"\x01") + 1
        if top is None:
            top = y
        bottom = y + 1
        if first < left:
            left = first
        if last > right:
            right = last
    if top is None or bottom is None or right <= left:
        return None
    return (left, top, right, bottom)


def _zoom_crop_rect(image: QImage) -> tuple[int, int, int]:
    """返回放大主体的正方形裁切 ``(left, top, side)``。

    以 alpha 包围盒中心为中心，取最长边 / ``ICON_CONTENT_FILL_RATIO`` 的正方形；
    正方形超出源图时收窄到最短边并夹在画布内（不越界、不需要补边）。
    全透明图退回可裁的最大正方形（结果仍是全透明）。
    """
    width, height = image.width(), image.height()
    side_limit = max(1, min(width, height))
    bbox = _alpha_content_bbox(image)
    if bbox is None:
        return (0, 0, side_limit)
    left, top, right, bottom = bbox
    content_w = max(1, right - left)
    content_h = max(1, bottom - top)
    try:
        fill = float(ICON_CONTENT_FILL_RATIO)
    except (TypeError, ValueError):
        fill = 0.95
    fill = max(0.1, min(1.0, fill))
    side = int(math.ceil(max(content_w, content_h) / fill))
    side = max(1, min(side, side_limit))
    center_x = (left + right) / 2.0
    center_y = (top + bottom) / 2.0
    crop_left = int(round(center_x - side / 2.0))
    crop_top = int(round(center_y - side / 2.0))
    crop_left = max(0, min(width - side, crop_left))
    crop_top = max(0, min(height - side, crop_top))
    return (crop_left, crop_top, side)


def _candidate_asset_paths() -> list[Path]:
    """候选资源路径：优先解析结果（_MEIPASS 或开发态），再退回开发态路径。"""
    primary = resolve_icon_asset_path()
    candidates = [primary]
    dev = _dev_asset_path()
    if dev not in candidates:
        candidates.append(dev)
    return candidates


def _load_scaled_pixmap(pixel_size: int) -> QPixmap:
    """加载源 PNG，裁掉多余透明边并放大主体后按 ``pixel_size`` 平滑缩放；失败走纯色兜底。"""
    primary = resolve_icon_asset_path()
    for candidate in _candidate_asset_paths():
        try:
            if not candidate.is_file():
                continue
            stat = candidate.stat()
        except OSError:
            continue
        cache_key = (str(candidate), int(stat.st_mtime_ns), pixel_size)
        cached = _PIXMAP_CACHE.get(cache_key)
        if cached is not None:
            return cached

        image = QImage(str(candidate))
        if image.isNull():
            _warn_fallback(candidate, "PNG 解码失败")
            return _fallback_pixmap(pixel_size)

        # 图标外框还是 pixel_size × pixel_size；先裁掉多余透明边并放大主体，
        # 让白狼在原尺寸的标题栏/任务栏/托盘里也明显更大。
        crop_key = (str(candidate), int(stat.st_mtime_ns))
        crop_rect = _CROP_CACHE.get(crop_key)
        if crop_rect is None:
            crop_rect = _zoom_crop_rect(image)
            _CROP_CACHE[crop_key] = crop_rect
        crop_left, crop_top, crop_side = crop_rect
        cropped = image.copy(QRect(crop_left, crop_top, crop_side, crop_side))
        if cropped.isNull():
            _warn_fallback(candidate, "图标主体裁切失败")
            return _fallback_pixmap(pixel_size)
        scaled = cropped.scaled(
            pixel_size,
            pixel_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if scaled.isNull():
            _warn_fallback(candidate, "平滑缩放失败")
            return _fallback_pixmap(pixel_size)
        # 预乘 alpha 让半透明边缘在 QPixmap 中正确合成，同时保留透明通道。
        scaled = scaled.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        pixmap = QPixmap.fromImage(scaled)
        if pixmap.isNull():
            _warn_fallback(candidate, "QPixmap 转换失败")
            return _fallback_pixmap(pixel_size)
        _PIXMAP_CACHE[cache_key] = pixmap
        return pixmap

    _warn_fallback(primary, "文件不存在")
    return _fallback_pixmap(pixel_size)


def _safe_size(size) -> int:
    try:
        value = int(size)
    except (TypeError, ValueError, OverflowError):
        value = 64
    return max(8, min(512, value))


def make_app_pixmap(size: int = 256) -> QPixmap:
    """为指定像素尺寸生成白狼图标 QPixmap（SmoothTransformation，保留 alpha）。

    资源缺失时不会崩溃：打印告警并返回纯色（``FALLBACK_ICON_COLOR``）QPixmap。
    """
    return _load_scaled_pixmap(_safe_size(size))


def make_app_icon(sizes: tuple[int, ...] | list[int] = ICON_SIZES) -> QIcon:
    """返回包含多尺寸 pixmap 的应用图标；所有入口共用同一套白狼 PNG。"""
    icon = QIcon()
    for size in sizes:
        pixel_size = _safe_size(size)
        icon.addPixmap(make_app_pixmap(pixel_size))
    return icon


def make_tray_icon() -> QIcon:
    return make_app_icon()


def make_icon_from_scene(scene: dict | None = None, size: int = 64) -> QIcon:
    """兼容旧调用：忽略 scene，返回同款单尺寸白狼图标。"""
    return QIcon(make_app_pixmap(_safe_size(size)))


def make_title_icon() -> QIcon:
    return make_app_icon()


if __name__ == "__main__":
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    print("icon asset:", resolve_icon_asset_path())
    icon = make_app_icon()
    assert len(icon.availableSizes()) == len(ICON_SIZES)
    with tempfile.TemporaryDirectory() as tmp:
        for pixel in ICON_SIZES:
            pixmap = make_app_pixmap(pixel)
            assert not pixmap.isNull()
            assert (pixmap.width(), pixmap.height()) == (pixel, pixel)
            path = os.path.join(tmp, "icon_%d.png" % pixel)
            assert pixmap.save(path)
    print("icon_factory self-test ok")
