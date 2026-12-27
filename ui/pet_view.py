# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""角色渲染层：PetView 直接绘制 ``ui.sprite_assets.SpriteStore`` 提供的透明 PNG。

``PetView.set_sprite(pixmap)`` 保存当前立绘并请求重绘；``paintEvent`` 只按控件实际
大小等比缩放、居中 ``drawPixmap``，始终保留透明背景。情绪/生命/互动状态到素材 key
的映射在 ``ui.main._resolve_sprite_key``，本模块不感知 core 状态。

旧的 scene 点列渲染函数（``paint_scene`` 及其辅助函数）暂时保留供回退参考，但已不再
被 ``paintEvent`` 调用；``set_scene`` 仅为旧调用方保留为空操作，不驱动角色显示。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import QWidget

from ui.decorations import (
    ACCESSORY_NAMES,
    HEADWEAR_NAMES,
    detect_head_anchor,
    paint_decorations,
)

BASE_SIZE = 200

# 立绘交叉溶解（cross-fade）时长：旧帧透明度 1→0，新帧 0→1。
CROSSFADE_SECONDS = 0.15

# 拖拽甩动：整张立绘绕“被揪住的位置”旋转的最大角度，以及旋转轴在立绘可见高度上的比例。
LEAN_MAX_DEGREES = 40.0
LEAN_PIVOT_FRACTION = 0.10
# 甩得越狠整体缩一点，避免大幅甩动时身体被窗口边界切掉。
LEAN_SHRINK = 0.26

# 坐姿身前键盘：把原始键盘等比缩小并移到坐姿角色身前（200 基准画布）。
KB_LAP_SCALE = 0.55
KB_LAP_CENTER = (100.0, 148.0)
# 原始键盘底板中心（200 画布），用于计算平移量。
KB_PLATE_CENTER = (99.15, 166.75)

def sprite_target_rect(width: float, height: float, pixmap_width: float, pixmap_height: float) -> QRectF:
    """返回 pixmap 在控件内的等比缩放、居中目标矩形（仅由控件与素材尺寸决定）。"""
    try:
        width = float(width)
        height = float(height)
        pixmap_width = float(pixmap_width)
        pixmap_height = float(pixmap_height)
    except (TypeError, ValueError):
        return QRectF()
    if width <= 0 or height <= 0 or pixmap_width <= 0 or pixmap_height <= 0:
        return QRectF()
    scale = min(width / pixmap_width, height / pixmap_height)
    target_width = pixmap_width * scale
    target_height = pixmap_height * scale
    return QRectF(
        (width - target_width) / 2.0,
        (height - target_height) / 2.0,
        target_width,
        target_height,
    )


def _to_color(value):
    """把 '#RRGGBB' 或 [r,g,b,a] 转为 QColor；None/非法返回 None。"""
    if value is None:
        return None
    if isinstance(value, str):
        color = QColor(value)
        return color if color.isValid() else None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            if len(value) >= 4:
                return QColor(int(value[0]), int(value[1]), int(value[2]), int(value[3]))
            return QColor(int(value[0]), int(value[1]), int(value[2]))
        except (TypeError, ValueError):
            return None
    return None


def _to_polygon(points) -> QPolygonF:
    polygon = QPolygonF()
    if not isinstance(points, (list, tuple)):
        return polygon
    for item in points:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            polygon.append(QPointF(float(item[0]), float(item[1])))
        except (TypeError, ValueError):
            continue
    return polygon


def _paint_text_shape(painter: QPainter, shape: dict, view_scale: float = 1.0) -> None:
    """绘制 scene 的 text 图元（基准画布坐标由当前 world transform 映射到设备坐标）。

    字体从当前 painter 字体复制（即沿用应用/面板中文字体），只按图元覆盖像素字号、
    粗体与颜色透明度；文本内容、坐标全部来自 core 输出的纯数据。

    ``font_size`` 是 200×200 基准画布下的逻辑字号；设备像素字号为
    ``round(font_size * view_scale)``。QPainter 的字体本身会随 world transform
    再缩放一次，所以这里把文字中心经 world transform 映射到设备坐标后，
    在单位变换下按设备像素测量并绘制——字号只乘一次缩放，任意放大倍数下
    “字宽 / 键帽宽”的占比恒定，不会因二次放大而重叠或越界。
    """
    text = shape.get("text")
    if not isinstance(text, str) or not text:
        return
    try:
        x = float(shape.get("x"))
        y = float(shape.get("y"))
        font_size = float(shape.get("font_size", 8.0))
        alpha = float(shape.get("alpha", 1.0))
    except (TypeError, ValueError, OverflowError):
        return
    if x != x or y != y or font_size != font_size or alpha != alpha:
        return
    if font_size <= 0.0 or alpha <= 0.0:
        return
    alpha = max(0.0, min(1.0, alpha))
    color = _to_color(shape.get("color")) or QColor("#3A3658")
    color.setAlphaF(alpha)

    font = QFont(painter.font())
    # font_size 是基准画布 200×200 下的逻辑字号；乘当前渲染缩放得到设备像素字号，
    # 随后在单位变换下绘制（见下），保证不同窗口尺寸下文字视觉比例与基准画布一致。
    try:
        glyph_scale = max(0.01, float(view_scale))
    except (TypeError, ValueError, OverflowError):
        glyph_scale = 1.0
    font.setPixelSize(max(1, int(round(font_size * glyph_scale))))
    font.setBold(bool(shape.get("bold", False)))

    painter.save()
    try:
        # 世界变换只用来把逻辑中心映射到设备坐标；映射后重置为单位变换，
        # 使已经乘过 view_scale 的像素字号不再被世界变换二次放大。
        center = painter.worldTransform().map(QPointF(x, y))
        painter.resetTransform()
        painter.setFont(font)
        painter.setPen(QPen(color))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        metrics = QFontMetricsF(font)
        text_width = max(float(metrics.horizontalAdvance(text)), 1.0)
        text_height = max(float(metrics.height()), 1.0)
        align = shape.get("align", "center")
        if align == "left":
            rect = QRectF(center.x(), center.y() - text_height / 2.0, text_width, text_height)
            flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        elif align == "right":
            rect = QRectF(center.x() - text_width, center.y() - text_height / 2.0, text_width, text_height)
            flags = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            rect = QRectF(center.x() - text_width / 2.0, center.y() - text_height / 2.0,
                          text_width, text_height)
            # 以设备坐标中的 (cx, cy) 为 QRectF 中心，不依赖字体基线；
            # AlignCenter 本身含水平+垂直居中。
            flags = Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(rect, flags, text)
    finally:
        painter.restore()


def paint_scene(painter: QPainter, scene: dict, width: float, height: float) -> None:
    """在 painter 当前设备上绘制一个 scene（自动等比缩放到 width×height）。"""
    if not isinstance(scene, dict):
        return
    canvas = scene.get("canvas")
    canvas = canvas if isinstance(canvas, dict) else {}
    try:
        canvas_w = float(canvas.get("width", BASE_SIZE))
        canvas_h = float(canvas.get("height", BASE_SIZE))
    except (TypeError, ValueError):
        canvas_w, canvas_h = float(BASE_SIZE), float(BASE_SIZE)
    if canvas_w <= 0 or canvas_h <= 0:
        return
    try:
        width = float(width)
        height = float(height)
    except (TypeError, ValueError):
        return
    if width <= 0 or height <= 0:
        return

    scale = min(width / canvas_w, height / canvas_h)
    offset_x = (width - canvas_w * scale) / 2.0
    offset_y = (height - canvas_h * scale) / 2.0

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.translate(offset_x, offset_y)
    painter.scale(scale, scale)

    shapes = scene.get("shapes")
    if not isinstance(shapes, (list, tuple)):
        shapes = []
    for shape in shapes:
        if not isinstance(shape, dict):
            continue
        if shape.get("type") == "text":
            # 文字与多边形共用同一套 translate/scale 基准画布变换。
            _paint_text_shape(painter, shape, scale)
            continue
        polygon = _to_polygon(shape.get("points"))
        if polygon.isEmpty():
            continue
        fill = _to_color(shape.get("fill"))
        stroke = _to_color(shape.get("stroke"))
        try:
            stroke_width = max(0.0, float(shape.get("stroke_width", 2.0) or 0.0))
        except (TypeError, ValueError):
            stroke_width = 2.0
        closed = bool(shape.get("closed", True))

        if fill is not None:
            painter.setBrush(QBrush(fill))
        else:
            painter.setBrush(Qt.NoBrush)

        if stroke is not None and stroke_width > 0:
            painter.setPen(QPen(stroke, stroke_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        else:
            painter.setPen(Qt.NoPen)

        if closed:
            painter.drawPolygon(polygon)
        elif fill is not None:
            painter.drawPolygon(polygon)
        else:
            painter.drawPolyline(polygon)

    painter.restore()


def transform_scene_shapes(shapes, sx, sy, dx, dy):
    """在 200 逻辑画布上对 scene 形状做仿射：多边形点与 text 坐标/字号一起变换。"""
    out = []
    font_scale = (sx + sy) / 2.0
    for shape in shapes:
        if shape.get("type") == "text":
            item = dict(shape)
            item["x"] = shape["x"] * sx + dx
            item["y"] = shape["y"] * sy + dy
            item["font_size"] = shape["font_size"] * font_scale
            out.append(item)
            continue
        item = dict(shape)
        item["points"] = [
            [point[0] * sx + dx, point[1] * sy + dy] for point in shape["points"]
        ]
        out.append(item)
    return out


class PetView(QWidget):
    """宠物显示区：持有一张透明 PNG 立绘并按控件大小自适应绘制。"""

    def __init__(self, size=BASE_SIZE, parent=None):
        super().__init__(parent)
        try:
            w, h = size if isinstance(size, (tuple, list)) else (size, size)
            w, h = max(1, int(w)), max(1, int(h))
        except (TypeError, ValueError):
            w = h = BASE_SIZE
        self.setFixedSize(w, h)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self._pixmap: QPixmap | None = None
        # 交叉溶解：只多持有上一帧一张 pixmap；当前新帧由 _pixmap 持有。
        self._previous_pixmap: QPixmap | None = None
        self._fade_elapsed: float = 0.0
        self._fade_active: bool = False
        # 键鼠弹跳：基于 200 基准画布的逻辑上移量，paintEvent 按控件尺寸换算成像素。
        self._bounce: float = 0.0
        # 拖拽甩动倾角（度）：正值顺时针、负值逆时针，绕立绘上部的“被揪住点”旋转。
        self._lean: float = 0.0
        # 键盘场景（只含键盘形状）；None 表示键盘隐藏、不绘制。
        self._kb_scene: dict | None = None
        # 按键字块雨：由 ui.main 每帧写入 ui.key_rain.KeyRain.drops 的不可变快照。
        self._key_drops: tuple = ()
        # 水平镜像：待机/坐姿类原画默认朝左，贴在屏幕左缘时翻成朝右（右侧/中间保持原画）。
        self._mirror: bool = False
        # 纯代码头饰 / 配饰：商店购买装备后由 main 同步进来，直接画在立绘上（不占素材帧）。
        self._headwear: str = "none"
        self._accessory: str = "none"
        self._decor_time: float = 0.0
        self._decor_anchor_cache: dict = {}

    def set_scene(self, scene) -> None:
        """已停用：scene 点列不再驱动角色显示，保留空操作以兼容旧调用方。"""
        return None

    def scene(self) -> dict:
        """旧点列场景已不再使用；返回空场景，避免旧调用方拿到过期点列。"""
        return {
            "canvas": {"width": BASE_SIZE, "height": BASE_SIZE},
            "shapes": [],
        }

    def set_sprite(self, pixmap, *, animate: bool = True) -> None:
        """设置当前立绘；与当前帧不同时默认启动交叉溶解（``animate=False`` 立即切）。

        None/非 QPixmap/空图一律视为“不绘制”。同一帧重复设置不重启溶解。
        """
        new_pixmap = pixmap if (isinstance(pixmap, QPixmap) and not pixmap.isNull()) else None
        old_pixmap = self._pixmap
        if new_pixmap is old_pixmap:
            if not animate:
                self._previous_pixmap = None
                self._fade_active = False
            return
        if (
            new_pixmap is not None and old_pixmap is not None
            and new_pixmap.cacheKey() == old_pixmap.cacheKey()
        ):
            return
        if animate and old_pixmap is not None and new_pixmap is not None:
            self._previous_pixmap = old_pixmap
            self._fade_elapsed = 0.0
            self._fade_active = True
        else:
            # 首次设置 / dragging 等特殊情况：立即切，不做溶解。
            self._previous_pixmap = None
            self._fade_elapsed = 0.0
            self._fade_active = False
        self._pixmap = new_pixmap
        self.update()

    def tick_crossfade(self, delta_time) -> None:
        """用帧循环 dt 推进交叉溶解；结束后立刻释放上一帧引用。"""
        if not self._fade_active:
            return
        try:
            dt = float(delta_time)
        except (TypeError, ValueError, OverflowError):
            dt = 0.0
        if dt != dt or dt < 0.0:
            dt = 0.0
        self._fade_elapsed += dt
        if self._fade_elapsed >= CROSSFADE_SECONDS:
            self._fade_elapsed = CROSSFADE_SECONDS
            self._fade_active = False
            self._previous_pixmap = None
        self.update()

    @property
    def crossfade_progress(self) -> float:
        """0=完全旧帧；1=完全新帧（无过渡时返回 1）。"""
        if not self._fade_active:
            return 1.0
        return max(0.0, min(1.0, self._fade_elapsed / CROSSFADE_SECONDS))

    def is_crossfading(self) -> bool:
        return self._fade_active

    def previous_sprite(self) -> QPixmap | None:
        """过渡期间持有的上一帧；结束后为 None（供内存/回归测试）。"""
        return self._previous_pixmap

    def sprite(self) -> QPixmap | None:
        """返回当前立绘（可能为 None）；不复制 QPixmap，只读使用。"""
        return self._pixmap

    def set_bounce(self, value) -> None:
        """设置键鼠弹跳的逻辑上移量（基于 200 基准画布；非法/负值按 0 处理）。"""
        try:
            self._bounce = max(0.0, float(value))
        except (TypeError, ValueError):
            self._bounce = 0.0
        self.update()

    def bounce(self) -> float:
        """返回当前弹跳逻辑量。"""
        return self._bounce

    def set_keyboard(self, scene) -> None:
        """设置/清除键盘场景：传入只含键盘形状的 scene 显示，传 None 隐藏。"""
        self._kb_scene = scene if isinstance(scene, dict) else None
        self.update()

    def keyboard_scene(self) -> dict | None:
        """返回当前键盘场景（隐藏时为 None）。"""
        return self._kb_scene

    # ---------------- 按键字块雨 ----------------
    def set_key_drops(self, drops) -> None:
        """设置正在下落的按键字块（ui.key_rain.KeyDrop 快照）；传空/None 清除。

        快照与上一帧不同（字块移动/新增/消失）时才重绘，没有字块时不额外刷新。
        """
        try:
            new = tuple(drops or ())
        except TypeError:
            new = ()
        if new == self._key_drops:
            return
        self._key_drops = new
        self.update()

    def key_drops(self) -> tuple:
        """返回当前用于绘制的按键字块快照（测试/调试用）。"""
        return self._key_drops

    def set_mirror(self, mirror: bool) -> None:
        """设置是否水平镜像立绘；与当前一致时不触发重绘。"""
        value = bool(mirror)
        if value == self._mirror:
            return
        self._mirror = value
        self.update()

    @property
    def mirror(self) -> bool:
        """当前是否水平镜像绘制。"""
        return self._mirror

    # ---------------- 纯代码头饰 / 配饰 ----------------
    def set_decorations(self, headwear="none", accessory="none") -> None:
        """设置当前头饰/配饰（商店 equip 值）；未知值按 none 处理，不变时不再重绘。"""
        head = headwear if isinstance(headwear, str) and headwear in HEADWEAR_NAMES else "none"
        acc = accessory if isinstance(accessory, str) and accessory in ACCESSORY_NAMES else "none"
        if head == self._headwear and acc == self._accessory:
            return
        self._headwear = head
        self._accessory = acc
        self.update()

    @property
    def decorations(self) -> tuple[str, str]:
        """返回当前 (headwear, accessory) 名字（测试/调试用）。"""
        return (self._headwear, self._accessory)

    def tick_decorations(self, delta_time) -> None:
        """推进头饰/配饰的轻动画时钟（芽的轻晃、云朵漂浮、星星闪烁）。"""
        if self._headwear == "none" and self._accessory == "none":
            return
        try:
            dt = float(delta_time)
        except (TypeError, ValueError, OverflowError):
            dt = 0.0
        if dt != dt or dt <= 0.0 or dt == float("inf"):
            return
        self._decor_time = (self._decor_time + min(dt, 0.25)) % 3600.0
        self.update()

    def _head_anchor(self, pixmap):
        """当前帧头顶的归一化坐标；按 pixmap cacheKey 缓存（同一帧不重复扫 alpha）。"""
        try:
            key = pixmap.cacheKey()
        except Exception:
            key = 0
        cached = self._decor_anchor_cache.get(key)
        if cached is not None:
            return cached
        try:
            anchor = detect_head_anchor(pixmap.toImage())
        except Exception:
            anchor = (0.5, 0.06)
        if len(self._decor_anchor_cache) > 96:
            self._decor_anchor_cache.clear()
        self._decor_anchor_cache[key] = anchor
        return anchor

    def _paint_decorations(self, painter, pixmap, width, height, unit) -> None:
        """用与立绘相同的变换（弹跳/缩小旋转/镜像）画头饰配饰，再映射到归一化坐标。"""
        if pixmap is None or pixmap.isNull():
            return
        if self._headwear == "none" and self._accessory == "none":
            return
        target = sprite_target_rect(width, height, pixmap.width(), pixmap.height())
        if target.isEmpty():
            return
        try:
            target.translate(0.0, -float(self._bounce) * unit)
        except (TypeError, ValueError):
            pass
        anchor = self._head_anchor(pixmap)
        painter.save()
        try:
            painter.setOpacity(1.0)
            if self._mirror:
                mirror_transform = QTransform()
                mirror_transform.translate(target.center().x(), 0.0)
                mirror_transform.scale(-1.0, 1.0)
                mirror_transform.translate(-target.center().x(), 0.0)
            else:
                mirror_transform = None
            lean = self._lean
            if abs(lean) > 0.01:
                pivot = QPointF(
                    target.center().x(),
                    target.top() + target.height() * LEAN_PIVOT_FRACTION,
                )
                shrink = 1.0 - LEAN_SHRINK * min(1.0, abs(lean) / LEAN_MAX_DEGREES)
                if shrink < 1.0:
                    target = QRectF(
                        pivot.x() + (target.x() - pivot.x()) * shrink,
                        pivot.y() + (target.y() - pivot.y()) * shrink,
                        target.width() * shrink,
                        target.height() * shrink,
                    )
                painter.translate(pivot)
                painter.rotate(lean)
                painter.translate(-pivot)
            if mirror_transform is not None:
                painter.setTransform(mirror_transform, combine=True)
            painter.translate(target.x(), target.y())
            painter.scale(target.width(), target.height())
            paint_decorations(
                painter, anchor, self._headwear, self._accessory, self._decor_time
            )
        except Exception:
            pass
        finally:
            painter.restore()

    def set_lean(self, degrees) -> None:
        """设置拖拽甩动倾角（度，正值顺时针）。非法值忽略，超限按 LEAN_MAX_DEGREES 夹取。"""
        try:
            value = float(degrees)
        except (TypeError, ValueError, OverflowError):
            return
        if value != value or value in (float("inf"), float("-inf")):
            return
        value = max(-LEAN_MAX_DEGREES, min(LEAN_MAX_DEGREES, value))
        if abs(value - self._lean) < 0.01:
            return
        self._lean = value
        self.update()

    @property
    def lean(self) -> float:
        """当前甩动倾角（度）。"""
        return self._lean

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt 命名)
        pixmap = self._pixmap
        if pixmap is None or pixmap.isNull():
            return
        width, height = self.width(), self.height()
        kb_visible = self._kb_scene is not None
        unit = min(width, height) / BASE_SIZE
        previous = self._previous_pixmap if self._fade_active else None
        progress = self.crossfade_progress

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if previous is not None and not previous.isNull() and progress < 1.0:
                # 无“整图透底”的交叉溶解：新帧先作为不透明底层画满，旧帧再盖在上面
                # 从 1→0 渐隐。这样两层重叠的不透明区域权重和始终为 1，切帧中点
                # 不会整体透出桌面变暗/发闪；旧帧独有的轮廓部分按透明度渐隐。
                if progress > 0.0:
                    self._draw_sprite_layer(painter, pixmap, 1.0, width, height, unit)
                    self._draw_sprite_layer(painter, previous, 1.0 - progress, width, height, unit)
                else:
                    self._draw_sprite_layer(painter, previous, 1.0, width, height, unit)
            else:
                self._draw_sprite_layer(painter, pixmap, 1.0, width, height, unit)
            painter.setOpacity(1.0)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            # 纯代码头饰 / 配饰：跟着立绘的弹跳、拖拽倾角与水平镜像一起动。
            self._paint_decorations(painter, pixmap, width, height, unit)
            painter.setOpacity(1.0)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            # 键盘缩小并移到坐姿角色身前，再叠加绘制。
            if kb_visible:
                scale = KB_LAP_SCALE
                cx0, cy0 = KB_PLATE_CENTER
                tcx, tcy = KB_LAP_CENTER
                offset_x = tcx - cx0 * scale
                offset_y = tcy - cy0 * scale
                lap_shapes = transform_scene_shapes(
                    self._kb_scene.get("shapes", []), scale, scale, offset_x, offset_y
                )
                lap_scene = {
                    "canvas": self._kb_scene.get(
                        "canvas", {"width": BASE_SIZE, "height": BASE_SIZE}
                    ),
                    "shapes": lap_shapes,
                }
                paint_scene(painter, lap_scene, width, height)
            # 按键字块雨：画在立绘（以及键盘）之上，从身体周围掉落。
            self._paint_key_drops(painter, width, height)
        finally:
            painter.end()

    def _paint_key_drops(self, painter, width, height) -> None:
        """把当前字块快照画成带浅色圆角键帽的字符；任何坏数据都跳过不崩。"""
        drops = self._key_drops
        if not drops:
            return
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            for drop in drops:
                try:
                    self._paint_one_key_drop(painter, drop, width, height)
                except Exception:
                    continue
        finally:
            painter.restore()

    def _paint_one_key_drop(self, painter, drop, width, height) -> None:
        label = str(getattr(drop, "label", "") or "")
        if not label:
            return
        x = float(drop.x)
        y = float(drop.y)
        age = float(drop.age)
        ttl = float(drop.ttl)
        size = max(6.0, float(drop.size))
        angle = float(getattr(drop, "angle", 0.0))
        if ttl <= 0.0 or age >= ttl:
            return
        if any(v != v for v in (x, y, age, ttl, size, angle)):  # NaN 保护
            return

        # 出现时快速淡入、寿命末段淡出、贴近底边也淡出（避免被硬裁一刀、且不掉到气泡区）。
        fade = 1.0
        if age < 0.06:
            fade *= max(0.0, age / 0.06)
        fade *= min(1.0, max(0.0, (ttl - age) / 0.26))
        bottom_room = max(0.0, float(height) + size * 0.35 - y)
        fade *= min(1.0, bottom_room / max(1.0, float(height) * 0.16))
        if fade <= 0.02:
            return

        font = QFont(self.font())
        font.setPixelSize(max(6, int(round(size))))
        font.setBold(True)
        metrics = QFontMetricsF(font)
        text_w = max(1.0, float(metrics.horizontalAdvance(label)))
        text_h = max(1.0, float(metrics.height()))
        pad_x = size * 0.34
        pad_y = max(1.0, size * 0.16)
        box_w = text_w + pad_x * 2.0
        box_h = text_h + pad_y * 2.0
        radius = min(box_w, box_h) * 0.32
        rect = QRectF(-box_w / 2.0, -box_h / 2.0, box_w, box_h)

        painter.save()
        try:
            painter.translate(x, y)
            painter.rotate(angle)
            # 轻微投影，让字块从透明桌面上“浮”出来。
            shadow = QColor(30, 20, 15, int(round(52 * fade)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(shadow))
            painter.drawRoundedRect(
                rect.translated(0.0, max(1.0, size * 0.09)), radius, radius
            )

            color = QColor(str(getattr(drop, "color", "") or ""))
            if not color.isValid():
                color = QColor("#FFD166")
            color.setAlpha(max(0, min(255, int(round(235 * fade)))))
            painter.setBrush(QBrush(color))
            painter.setPen(
                QPen(QColor(255, 255, 255, int(round(170 * fade))), max(1.0, size * 0.07))
            )
            painter.drawRoundedRect(rect, radius, radius)

            painter.setFont(font)
            painter.setPen(QPen(QColor(58, 43, 34, int(round(245 * fade)))))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        finally:
            painter.restore()

    def _draw_sprite_layer(self, painter, pixmap, opacity, width, height, unit) -> None:
        """按控件尺寸等比居中绘制一张立绘层，并应用键鼠弹跳位移与给定不透明度。"""
        if pixmap is None or pixmap.isNull():
            return
        target = sprite_target_rect(width, height, pixmap.width(), pixmap.height())
        if target.isEmpty():
            return
        try:
            target.translate(0.0, -float(self._bounce) * unit)
        except (TypeError, ValueError):
            pass
        painter.setOpacity(max(0.0, min(1.0, float(opacity))))
        lean = self._lean
        if self._mirror:
            # 水平镜像：绕目标矩形竖直中线翻转，使贴左缘时脸朝屏幕内。
            mirror_transform = QTransform()
            mirror_transform.translate(target.center().x(), 0.0)
            mirror_transform.scale(-1.0, 1.0)
            mirror_transform.translate(-target.center().x(), 0.0)
        else:
            mirror_transform = None
        if abs(lean) > 0.01:
            # 被揪住的点在整个甩动过程中保持不动：先定锚点，再绕锚点缩小，最后绕锚点旋转。
            pivot = QPointF(
                target.center().x(),
                target.top() + target.height() * LEAN_PIVOT_FRACTION,
            )
            shrink = 1.0 - LEAN_SHRINK * min(1.0, abs(lean) / LEAN_MAX_DEGREES)
            if shrink < 1.0:
                target = QRectF(
                    pivot.x() + (target.x() - pivot.x()) * shrink,
                    pivot.y() + (target.y() - pivot.y()) * shrink,
                    target.width() * shrink,
                    target.height() * shrink,
                )
            painter.save()
            painter.translate(pivot)
            painter.rotate(lean)
            painter.translate(-pivot)
            if mirror_transform is not None:
                painter.setTransform(mirror_transform, combine=True)
            painter.drawPixmap(
                target,
                pixmap,
                QRectF(0.0, 0.0, float(pixmap.width()), float(pixmap.height())),
            )
            painter.restore()
            return
        if mirror_transform is not None:
            painter.save()
            painter.setTransform(mirror_transform, combine=True)
            painter.drawPixmap(
                target,
                pixmap,
                QRectF(0.0, 0.0, float(pixmap.width()), float(pixmap.height())),
            )
            painter.restore()
            return
        painter.drawPixmap(
            target,
            pixmap,
            QRectF(0.0, 0.0, float(pixmap.width()), float(pixmap.height())),
        )


def _self_test() -> None:
    """最小自测（offscreen）：透明 PNG 立绘可被缩放绘制成非空图像。"""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from ui.sprite_assets import DEFAULT_FORM, SpriteStore

    app = QApplication.instance() or QApplication([])
    view = PetView(size=137)
    store = SpriteStore()
    normal = store.get_or_fallback(DEFAULT_FORM, "normal")
    assert normal is not None and not normal.isNull()
    view.set_sprite(normal)
    pixmap = view.grab()
    assert not pixmap.isNull()
    # 换尺寸只改绘制目标矩形，素材与当前立绘保持不变。
    view2 = PetView(size=61)
    view2.set_sprite(view.sprite())
    assert view2.sprite() is normal
    assert not view2.grab().isNull()
    # 旧 scene 不再驱动角色显示，也不会清空已设置的立绘。
    view2.set_scene({"canvas": {"width": 200, "height": 200}, "shapes": [{"points": [[0, 0]], "fill": "#000"}]})
    assert view2.sprite() is normal
    # 空 pixmap 不绘制、不报错。
    view2.set_sprite(None)
    assert view2.sprite() is None
    assert not view2.grab().isNull()
    print("pet_view self-test ok")


if __name__ == "__main__":
    _self_test()
