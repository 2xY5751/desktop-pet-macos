# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""参数化宠物外观：纯代码生成绘图指令，零图片、零建模、零预渲染。

本模块属于核心层，只输出几何（点列 + 填充/描边），不 import 任何绘图库。
基准画布固定 200×200；渲染层按窗口尺寸等比缩放点列即可，换尺寸不改几何。
"""
from __future__ import annotations

import math

from . import keyboard_layout
from .geometry import (
    BASE_HEIGHT,
    BASE_WIDTH,
    arc_points,
    ellipse_points,
    polygon,
    polyline,
    rounded_rect_points,
    transform_points,
)

DEFAULT_SKIN: str = "default"

# 皮肤只影响配色，不影响几何点列。
SKINS: dict[str, dict[str, object]] = {
    "default": {
        "label": "默认",
        "body": "#F6C453",
        "stroke": "#A9741B",
        "belly": "#FFE6A8",
        "blush": "#F28B9C",
    },
    "pink": {
        "label": "粉色",
        "body": "#FFA8C4",
        "stroke": "#B55B7E",
        "belly": "#FFD9E6",
        "blush": "#F06C8C",
    },
    "blue": {
        "label": "蓝色",
        "body": "#8CC8FF",
        "stroke": "#3D78B8",
        "belly": "#CFE8FF",
        "blush": "#F28B9C",
    },
    "green": {
        "label": "绿色",
        "body": "#97D98F",
        "stroke": "#4C8B46",
        "belly": "#D6F5D0",
        "blush": "#F28B9C",
    },
    "purple": {
        "label": "紫色",
        "body": "#C6A2FF",
        "stroke": "#7E57C2",
        "belly": "#E8D8FF",
        "blush": "#F28B9C",
    },
    "red": {
        "label": "红色",
        "body": "#FF8E8E",
        "stroke": "#B94848",
        "belly": "#FFD1D1",
        "blush": "#E95B6B",
    },
    "cyan": {
        "label": "青色",
        "body": "#86DDE6",
        "stroke": "#2F8994",
        "belly": "#C9F4F8",
        "blush": "#F28B9C",
    },
}

# 初始模板可用的免费配色（全部纯代码）。旧的星辉皮肤已在 2026-12-26 随旧商店外观一起删除。
BASE_SKINS: tuple[str, ...] = (
    "default", "pink", "blue", "green", "purple", "red", "cyan",
)
# 保留这两个接口（游戏内已没有付费/商店皮肤）；旧存档里的 starlight 会经 skin_exists 回退 default。
PREMIUM_SKINS: tuple[str, ...] = ()
SUPPORTED_HEADWEAR: tuple[str, ...] = ("none", "bow", "flower", "crown", "halo")
SUPPORTED_ACCESSORY: tuple[str, ...] = ("none", "stars")

_MUTED_SKIN: dict[str, object] = {
    "label": "假死",
    "body": "#B9B4AC",
    "stroke": "#7E786F",
    "belly": "#D8D4CE",
    "blush": "#C9B4B4",
}

_EYE_COLOR = "#3B2A1A"
_SHADOW_COLOR = [30, 20, 10, 32]

# 脸部判定区（基准画布坐标）：悬停落在该椭圆内视为“停在脸上”。
FACE_CENTER = (100.0, 116.0)
FACE_RADIUS = (47.0, 36.0)

VALID_MODES = ("idle", "look", "approach", "quiet", "company")

# ---------------------------------------------------------------------------
# 纯代码参数化键盘场景道具（独立于宠物身体/四肢模型）
# ---------------------------------------------------------------------------
KEYBOARD_BACKPLATE_FILL = "#DDBE96"
KEYBOARD_BACKPLATE_STROKE = "#8A5A36"
KEYBOARD_KEY_FILL = "#FFF8EA"
KEYBOARD_KEY_STROKE = "#A8754B"
KEYBOARD_KEY_PRESSED_FILL = "#F6A34F"
KEYBOARD_KEY_PRESSED_STROKE = "#A85617"
KEYBOARD_KEY_OVERALL_FILL = "#F8C37A"
KEYBOARD_KEY_OVERALL_STROKE = "#C2782B"
KEYBOARD_HIDDEN_FILL = [0, 0, 0, 0]
KEY_LABEL_COLOR = "#5A4532"
KEY_LABEL_BOLD = False
KEY_LABEL_ALPHA = 1.0
KEY_LABEL_MIN_FONT_SIZE = 2.0
KEY_LABEL_HEIGHT_FACTOR = 0.53
KEY_LABEL_WIDTH_FACTOR = 0.72
# 宽度估算按“每个字符 1.0em”的保守上限计算（不再区分中英文），
# 与离线 QFontMetrics 的等宽兜底口径一致，避免英文窄估导致窄键帽溢出。
KEY_LABEL_EM_PER_CHAR = 1.0

# 显示键盘时，把当前头部/灵物本体等比缩小并上移，给下方键盘留出干净空间。
KEYBOARD_PET_SCALE = 0.74
KEYBOARD_PET_SHIFT_Y = -44.0
KEYBOARD_PET_PIVOT = (100.0, 176.0)

# 浮动键名回显（text 图元）：锚定键盘键帽，随回显进度上浮并渐隐。
KEY_ECHO_FONT_SIZE: float = 9.0
KEY_ECHO_COLOR: str = "#5A3B1F"
KEY_ECHO_RISE: float = 8.0
KEY_ECHO_BOLD: bool = True


def list_skins() -> list[str]:
    """全部已定义的皮肤名（顺序稳定，default 在首位）。"""
    return list(SKINS.keys())


def list_all_skins() -> list[str]:
    """全部已定义的皮肤名（供数据层校验/装扮判断）。"""
    return list(SKINS.keys())


def list_free_skins() -> list[str]:
    """初始即可使用的免费皮肤；商店皮肤需解锁后才出现在引擎列表里。"""
    return list(BASE_SKINS)


def is_premium_skin(skin_name) -> bool:
    return isinstance(skin_name, str) and skin_name in PREMIUM_SKINS


def skin_exists(skin_name) -> bool:
    return isinstance(skin_name, str) and skin_name in SKINS


def resolve_skin(skin_name) -> str:
    """非法皮肤名回退到 default。"""
    return skin_name if skin_exists(skin_name) else DEFAULT_SKIN


def skin_label(skin_name) -> str:
    palette = SKINS.get(resolve_skin(skin_name), SKINS[DEFAULT_SKIN])
    return str(palette.get("label", skin_name))


def _with_alpha(color, alpha: int) -> list[int]:
    """把 #RRGGBB 转成 [r, g, b, a]；已经是列表时覆盖 alpha。"""
    alpha = max(0, min(255, int(alpha)))
    if isinstance(color, (list, tuple)) and len(color) >= 3:
        return [int(color[0]), int(color[1]), int(color[2]), alpha]
    text = str(color or "#000000").strip().lstrip("#")
    if len(text) >= 6:
        try:
            return [int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16), alpha]
        except ValueError:
            pass
    return [0, 0, 0, alpha]


def _shape(points, fill=None, stroke=None, stroke_width: float = 2.0, closed: bool = True) -> dict:
    return polygon(points, fill=fill, stroke=stroke, stroke_width=stroke_width, closed=closed)


def _transform_shape(shape: dict, **kwargs) -> dict:
    return _shape(
        transform_points(shape["points"], **kwargs),
        fill=shape["fill"],
        stroke=shape["stroke"],
        stroke_width=shape["stroke_width"],
        closed=shape["closed"],
    )


def face_contains(x, y) -> bool:
    """判断基准画布坐标 (x, y) 是否落在宠物脸部判定椭圆内。"""
    try:
        px, py = float(x), float(y)
    except (TypeError, ValueError):
        return False
    cx, cy = FACE_CENTER
    rx, ry = FACE_RADIUS
    return ((px - cx) / rx) ** 2 + ((py - cy) / ry) ** 2 <= 1.0


def _base_shadow() -> dict:
    return _shape(ellipse_points(100, 187, 52, 8, 32), fill=_SHADOW_COLOR)


def _eye_shapes(
    palette: dict,
    emotion: str,
    blink: bool,
    closed: bool,
    look: bool,
    gaze_x: float = 0.0,
    gaze_y: float = 0.0,
) -> list[dict]:
    """生成眼睛与眉毛；``gaze_x/gaze_y`` 只移动眼珠与眼形，不改变画布尺寸。"""
    left, right = 79.0, 121.0
    eye_y = 112.0
    eye_color = _EYE_COLOR
    shapes: list[dict] = []
    gx = max(-1.0, min(1.0, float(gaze_x))) * 3.2
    gy = max(-1.0, min(1.0, float(gaze_y))) * 2.4

    if closed or blink:
        shapes.append(polyline([[left - 8 + gx, eye_y], [left + 8 + gx, eye_y]], eye_color, 3.2))
        shapes.append(polyline([[right - 8 + gx, eye_y], [right + 8 + gx, eye_y]], eye_color, 3.2))
        return shapes

    if emotion in ("happy", "love", "shy", "tender", "relieved"):
        # 眯眼微笑：弯弯的笑眼（向上拱），跟随视线轻移。
        for cx in (left + gx, right + gx):
            shapes.append(polyline(
                arc_points(cx, eye_y + 3 + gy * 0.4, 8.5, 7.0, math.pi * 1.05, math.pi * 1.95, 10),
                eye_color,
                3.2,
            ))
        if emotion in ("happy", "love"):
            shapes.append(_shape(ellipse_points(66, 133, 9, 5, 16), fill=_with_alpha(palette["blush"], 170)))
            shapes.append(_shape(ellipse_points(134, 133, 9, 5, 16), fill=_with_alpha(palette["blush"], 170)))
        return shapes

    if emotion in ("angry", "contempt", "disgust"):
        for cx in (left, right):
            shapes.append(_shape(ellipse_points(cx + gx, eye_y + gy, 6.5, 6.5, 20), fill=eye_color))
        shapes.append(polyline([[left - 11, eye_y - 14], [left + 8, eye_y - 7]], eye_color, 3.6))
        shapes.append(polyline([[right + 11, eye_y - 14], [right - 8, eye_y - 7]], eye_color, 3.6))
        return shapes

    if emotion in ("sad", "hurt", "despair", "lonely", "disappointed"):
        for cx in (left, right):
            shapes.append(_shape(ellipse_points(cx + gx, eye_y + 1 + gy, 5.8, 6.2, 20), fill=eye_color))
        shapes.append(polyline([[left - 10, eye_y - 12], [left + 7, eye_y - 16]], eye_color, 2.8))
        shapes.append(polyline([[right + 10, eye_y - 12], [right - 7, eye_y - 16]], eye_color, 2.8))
        return shapes

    if emotion in ("surprised", "fear", "anxious"):
        for cx in (left, right):
            shapes.append(_shape(ellipse_points(cx, eye_y, 9.5, 10.5, 24), fill="#FFFFFF", stroke=eye_color, stroke_width=2.4))
            shapes.append(_shape(ellipse_points(cx + gx, eye_y + (1.0 if look else 0.0) + gy, 3.8, 4.4, 16), fill=eye_color))
        return shapes

    if emotion in ("bored", "confused"):
        for cx in (left, right):
            shapes.append(_shape(ellipse_points(cx + gx, eye_y + 2 + gy, 5.0, 5.0, 16), fill=eye_color))
            shapes.append(polyline([[cx - 9, eye_y - 6], [cx + 9, eye_y - 6]], eye_color, 2.6))
        return shapes

    # normal / anticipation / trust / embarrassed / guilty / proud
    radius = 7.0 if look else 6.2
    for cx in (left, right):
        shapes.append(_shape(ellipse_points(cx + gx, eye_y + gy, radius, radius, 20), fill=eye_color))
        shapes.append(_shape(
            ellipse_points(cx - 2.0 + gx, eye_y - 2.0 + gy, 1.8, 1.8, 10),
            fill="#FFFFFF",
        ))
    return shapes


def _mouth_shape(emotion: str, mode: str) -> dict:
    mouth_color = "#5A3B2A"
    if emotion in ("happy", "love", "relieved"):
        return polyline(arc_points(100, 130, 13, 10, math.pi * 0.15, math.pi * 0.85, 14), mouth_color, 3.0)
    if emotion in ("sad", "hurt", "despair", "lonely", "disappointed"):
        return polyline(arc_points(100, 146, 12, 8, math.pi * 1.15, math.pi * 1.85, 12), mouth_color, 3.0)
    if emotion in ("angry", "contempt", "disgust"):
        return polyline([[88, 142], [96, 138], [104, 142], [112, 138]], mouth_color, 3.0)
    if emotion in ("surprised", "fear", "anxious"):
        return _shape(ellipse_points(100, 138, 4.5, 6.0, 16), fill=mouth_color)
    if emotion in ("bored",):
        return polyline([[90, 139], [110, 139]], mouth_color, 3.0)
    if mode == "quiet":
        return polyline(arc_points(100, 136, 8, 5, math.pi * 0.2, math.pi * 0.8, 10), mouth_color, 2.6)
    # normal 与未覆盖的情绪：小微笑
    return polyline(arc_points(100, 132, 10, 7, math.pi * 0.2, math.pi * 0.8, 12), mouth_color, 2.8)


def _heart_shape(cx: float, cy: float, scale: float = 1.0, fill: str = "#F26D85",
                 stroke: str = "#C24A62") -> dict:
    points = [
        [0, 6], [-9, -4], [-9, -11], [-4, -13], [0, -9],
        [4, -13], [9, -11], [9, -4],
    ]
    return _shape(
        [[cx + x * scale, cy + y * scale] for x, y in points],
        fill=fill,
        stroke=stroke,
        stroke_width=2.0,
    )


def _build_grave() -> list[dict]:
    """坟墓状态：纯代码墓碑几何。"""
    shapes: list[dict] = []
    shapes.append(_base_shadow())
    shapes.append(_shape(
        [[46, 183], [154, 183], [146, 171], [54, 171]],
        fill="#8F887E",
        stroke="#5E5952",
        stroke_width=2.0,
    ))
    shapes.append(_shape(
        [[62, 172], [62, 104], [72, 79], [100, 68], [128, 79], [138, 104], [138, 172]],
        fill="#BEB8AD",
        stroke="#6F6A62",
        stroke_width=3.0,
    ))
    shapes.append(_shape(
        [[95, 94], [105, 94], [105, 139], [95, 139]],
        fill="#7D776E",
    ))
    shapes.append(_shape(
        [[82, 107], [118, 107], [118, 117], [82, 117]],
        fill="#7D776E",
    ))
    # 小草
    for x, top in ((42, 166), (156, 164), (170, 170)):
        shapes.append(polyline([[x - 4, 178], [x, top]], "#6FA85F", 2.4))
        shapes.append(polyline([[x, 178], [x + 4, top + 4]], "#6FA85F", 2.4))
    return shapes


def _aura_color(palette: dict) -> str:
    return str(palette.get("aura", "#F2B755"))


def _headwear_shapes(name: str) -> list[dict]:
    """纯代码头饰（200 基准画布，旧 scene 渲染用）；新 PNG 立绘用 ui/decorations.py 单独绘制。

    2026-12-26：旧的灵芽（sprout）已随旧商店外观删除；现在只有 Q版 用的 4 种头饰。
    """
    if name == "bow":
        return [
            _shape(ellipse_points(88, 52, 8, 5, 14), fill="#FF9DB9", stroke="#C9547A", stroke_width=1.8),
            _shape(ellipse_points(104, 52, 8, 5, 14), fill="#FF9DB9", stroke="#C9547A", stroke_width=1.8),
            _shape(ellipse_points(96, 52, 3.5, 3.5, 12), fill="#FF7EA3", stroke="#C9547A", stroke_width=1.6),
        ]
    if name == "flower":
        shapes = []
        for dx, dy in ((0, -6), (5.7, -1.8), (3.5, 4.8), (-3.5, 4.8), (-5.7, -1.8)):
            shapes.append(_shape(
                ellipse_points(96 + dx, 52 + dy, 3.2, 3.2, 10),
                fill="#FFF7FA", stroke="#D7A9BC", stroke_width=1.4,
            ))
        shapes.append(_shape(ellipse_points(96, 52, 2.4, 2.4, 10), fill="#FFE27A", stroke="#C99A2E", stroke_width=1.2))
        return shapes
    if name == "crown":
        return [
            _shape(
                [[86, 56], [86, 42], [92, 48], [96, 36], [100, 48], [104, 36], [108, 48], [114, 42], [114, 56]],
                fill="#F7CB52", stroke="#A77715", stroke_width=2.2,
            ),
            _shape(ellipse_points(100, 51, 2.2, 2.2, 10), fill="#FF6B8B", stroke="#A77715", stroke_width=1.0),
        ]
    if name == "halo":
        return [
            polyline(arc_points(94, 32, 22, 7, 0, 360, 28), "#F2C14E", 2.6),
            polyline(arc_points(94, 32, 16, 5, 0, 360, 22), "#FFE6A0", 1.2),
        ]
    return []


def _accessory_shapes(name: str) -> list[dict]:
    """纯代码配饰（200 基准画布，旧 scene 渲染用）；新 PNG 立绘用 ui/decorations.py 单独绘制。

    2026-12-26：旧的流云（cloud）已随旧商店外观删除；现在只有 Q版 用的星屑。
    """
    if name == "stars":
        shapes = []
        for cx, cy, r, color in ((42, 104, 5.0, "#F7CB52"), (158, 124, 4.2, "#8FD3FF"), (52, 152, 3.6, "#CDB4FF")):
            pts = []
            for i in range(8):
                angle = math.pi * i / 4.0
                radius = r if i % 2 == 0 else r * 0.35
                pts.append([cx + math.cos(angle) * radius, cy + math.sin(angle) * radius])
            shapes.append(_shape(pts, fill=color, stroke="#FFFFFF", stroke_width=0.8))
        return shapes
    return []


def _clamp_unit(value, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number:
        return default
    return max(0.0, min(1.0, number))


def _label_em_width(label: str) -> float:
    """估算标签的 em 总宽（保守上限）：每个字符统一按 1.0em，总宽 = 字符数。

    不区分中文/英文/数字/标点，与离线 QFontMetrics 的等宽兜底口径一致。
    真实字体里英文数字的 advance 通常小于 1em，因此该估算保证宽度约束
    只会偏保守、不会因低估字宽而让长标签溢出窄键帽。
    """
    if not isinstance(label, str):
        label = "" if label is None else str(label)
    return float(len(label)) * KEY_LABEL_EM_PER_CHAR


def _key_label_font_size(key: dict) -> float:
    """键帽常驻标签的自适应字号（纯数学估算，不依赖任何字体/GUI 库）。

    高度约束 ``fs_h = height * 0.53``；宽度约束
    ``fs_w = width * 0.72 / len(label)``（每个字符保守按 1.0em 计）；
    取两者较小并夹到下限 2.0。

    - 所有单字符键（字母/数字/单标点）：``fs_w = width*0.72`` 远大于高度约束，
      仍由高度约束主导，恒为 ``6.7*0.53 = 3.551``，观感保持不变；
    - 长标签窄键自动缩字：Esc≈2.47、Ctrl(1.25键)≈2.38、Ctrl(1.5键)≈2.90、
      Caps≈3.42、Win/Alt≈3.17；Tab/Shift/菜单/退格/回车/空格仍为 3.55；
    - 字号是 200×200 基准画布的逻辑值，渲染层按窗口比例等比换算像素字号，
      字在键帽内的宽度占比与放大倍数无关。
    """
    source = key if isinstance(key, dict) else {}
    label = source.get("label", "")
    if not isinstance(label, str):
        label = str(label or "")
    try:
        width = max(0.0, float(source.get("width", 0.0)))
        height = max(0.0, float(source.get("height", 0.0)))
    except (TypeError, ValueError, OverflowError):
        width = height = 0.0
    if width != width:
        width = 0.0
    if height != height:
        height = 0.0
    fs_h = height * KEY_LABEL_HEIGHT_FACTOR
    em_total = _label_em_width(label)
    fs_w = (width * KEY_LABEL_WIDTH_FACTOR / em_total) if em_total > 0.0 else fs_h
    font_size = min(fs_h, fs_w)
    if font_size != font_size or font_size <= 0.0:
        font_size = KEY_LABEL_MIN_FONT_SIZE
    return max(KEY_LABEL_MIN_FONT_SIZE, font_size)


def keyboard_shapes(
    visible: bool = True,
    pressed_keys=(),
    overall_press: float = 0.0,
    show_labels: bool = True,
    privacy_mode: bool = False,
) -> list[dict]:
    """生成键盘场景道具的几何绘图指令（圆角底板 + 参数化圆角矩形按键 + 常驻键帽标签）。

    - ``visible=False`` 时不绘制：返回与显示状态同数量、同位置但完全透明的占位指令，
      便于场景在显示/隐藏切换时保持稳定的指令结构；QPainter 不会画出任何像素。
    - ``pressed_keys`` 可传 key_id 或键名标签（如 ``"A"`` / ``"空格"``），对应按键会
      高亮为暖橙色并向下沉 ``KEY_PRESS_SINK``；松开（从集合移除）即回弹复原。
    - ``overall_press`` 为 0..1 的整体反馈强度（隐私模式不暴露具体键位时使用）：
      所有按键一起轻微下沉并变成柔和的金橙高亮，不指向任何单个键。
    - ``show_labels``（默认 True）且非 ``privacy_mode`` 时，每个可见键帽额外输出一个
      常驻 text 图元：文本为该键 label，居中于键帽（随按键下沉），深棕 #5A4532、非粗体、
      alpha=1.0，字号由纯函数 ``_key_label_font_size(key)`` 自适应（留白调优：
      高度约束 height×0.53 / 宽度约束 width×0.72/len(label)（每字符保守 1.0em）/
      下限 2.0）。隐藏键盘或隐私模式
      （``privacy_mode=True`` 或 ``show_labels=False``）不输出任何 text 图元。
    """
    show = bool(visible)
    labels_enabled = show and bool(show_labels) and not bool(privacy_mode)
    pressed = set(keyboard_layout.normalize_pressed_keys(pressed_keys)) if show else set()
    overall = _clamp_unit(overall_press) if show else 0.0
    shapes: list[dict] = []

    plate = keyboard_layout.KEYBOARD_BACKPLATE
    plate_points = rounded_rect_points(
        plate["x"], plate["y"], plate["width"], plate["height"], plate["radius"], segments=3
    )
    if show:
        shapes.append(_shape(
            plate_points, fill=KEYBOARD_BACKPLATE_FILL, stroke=KEYBOARD_BACKPLATE_STROKE,
            stroke_width=1.25, closed=True,
        ))
    else:
        shapes.append(_shape(
            plate_points, fill=list(KEYBOARD_HIDDEN_FILL), stroke=None,
            stroke_width=0.0, closed=True,
        ))

    for key in keyboard_layout.key_definitions():
        key_id = key["id"]
        if not show:
            points = rounded_rect_points(
                key["x"], key["y"], key["width"], key["height"],
                key["radius"], segments=3,
            )
            shapes.append(_shape(
                points, fill=list(KEYBOARD_HIDDEN_FILL), stroke=None,
                stroke_width=0.0, closed=True,
            ))
            continue
        sink = 0.0
        if key_id in pressed:
            fill = KEYBOARD_KEY_PRESSED_FILL
            stroke = KEYBOARD_KEY_PRESSED_STROKE
            stroke_width = 1.05
            sink = keyboard_layout.KEY_PRESS_SINK
        elif overall > 0.005:
            fill = KEYBOARD_KEY_OVERALL_FILL
            stroke = KEYBOARD_KEY_OVERALL_STROKE
            stroke_width = 0.95
            sink = keyboard_layout.KEY_OVERALL_SINK * overall
        else:
            fill = KEYBOARD_KEY_FILL
            stroke = KEYBOARD_KEY_STROKE
            stroke_width = 0.8
        points = rounded_rect_points(
            key["x"], key["y"] + sink, key["width"], key["height"],
            key["radius"], segments=3,
        )
        shapes.append(_shape(
            points, fill=fill, stroke=stroke, stroke_width=stroke_width, closed=True,
        ))
        if labels_enabled:
            shapes.append({
                "type": "text",
                "text": key["label"],
                "x": round(float(key["x"]) + float(key["width"]) / 2.0, 4),
                "y": round(float(key["y"]) + sink + float(key["height"]) / 2.0, 4),
                "font_size": round(_key_label_font_size(key), 4),
                "color": KEY_LABEL_COLOR,
                "bold": KEY_LABEL_BOLD,
                "alpha": KEY_LABEL_ALPHA,
                "align": "center",
            })
    return shapes


def _fit_for_keyboard(shapes: list[dict]) -> list[dict]:
    """键盘显示时把头部等既有几何等比缩小并上移，保持全部点仍在基准画布内。"""
    return [
        _transform_shape(
            shape,
            scale_x=KEYBOARD_PET_SCALE,
            scale_y=KEYBOARD_PET_SCALE,
            dy=KEYBOARD_PET_SHIFT_Y,
            pivot=KEYBOARD_PET_PIVOT,
        )
        for shape in shapes
    ]


def key_echo_anchor(key_id=None) -> tuple[float, float]:
    """返回浮动键名的锚点 (x, y)：键帽中心/上缘；无键帽键用键盘底板顶部中央。"""
    normalized = keyboard_layout.key_id_for_label(key_id) if key_id is not None else None
    key = keyboard_layout.key_by_id(normalized) if normalized else None
    if key is not None:
        return (
            float(key["x"]) + float(key["width"]) / 2.0,
            float(key["y"]),
        )
    plate = keyboard_layout.KEYBOARD_BACKPLATE
    return (
        float(plate["x"]) + float(plate["width"]) / 2.0,
        float(plate["y"]),
    )


def key_echo_shape(label, key_id=None, progress: float = 0.0) -> dict | None:
    """构造浮动键名 text 图元（core 只输出纯数据，不依赖任何 GUI 字体库）。

    - ``label`` 为空/非字符串时返回 None；
    - ``x`` 为键帽中心（或键盘底板顶部中央），``y`` 从锚点上缘随进度上浮
      ``KEY_ECHO_RISE``，``alpha`` 由 1 线性渐隐到 0；
    - 图元字段严格为 text 协议的九个键。
    """
    if not isinstance(label, str) or not label.strip():
        return None
    amount = _clamp_unit(progress)
    x, top = key_echo_anchor(key_id)
    return {
        "type": "text",
        "text": label.strip(),
        "x": round(x, 4),
        "y": round(top - KEY_ECHO_RISE * amount, 4),
        "font_size": KEY_ECHO_FONT_SIZE,
        "color": KEY_ECHO_COLOR,
        "bold": KEY_ECHO_BOLD,
        "alpha": round(max(0.0, 1.0 - amount), 4),
        "align": "center",
    }


def _build_lying(palette: dict, emotion: str) -> list[dict]:
    """安静趴下/假死姿态：圆润灵物团子，无尖耳等物种特征。"""
    body = palette["body"]
    stroke = palette["stroke"]
    belly = palette["belly"]
    aura = _aura_color(palette) if palette.get("body") != _MUTED_SKIN["body"] else "#B9B4AC"
    shapes: list[dict] = []

    # 灵光环随安静姿态压成柔和的一圈。
    ring = ellipse_points(100, 123, 22, 5.5, 28)
    ring.append(ring[0])
    shapes.append(polyline(ring, aura, 2.4))
    # 圆润的头部本体压扁。
    shapes.append(_shape(ellipse_points(100, 156, 64, 30, 40), fill=body, stroke=stroke, stroke_width=4.0))
    shapes.append(_shape(ellipse_points(100, 164, 36, 14, 32), fill=belly))

    eye_y = 148.0
    shapes.append(polyline([[71, eye_y], [89, eye_y]], _EYE_COLOR, 3.0))
    shapes.append(polyline([[111, eye_y], [129, eye_y]], _EYE_COLOR, 3.0))
    if emotion in ("sad", "hurt", "despair", "lonely", "disappointed"):
        shapes.append(polyline(arc_points(100, 166, 10, 6, math.pi * 1.15, math.pi * 1.85, 10), "#5A3B2A", 2.6))
    else:
        shapes.append(polyline(arc_points(100, 158, 8, 5, math.pi * 0.2, math.pi * 0.8, 10), "#5A3B2A", 2.6))
    return shapes


def _build_standing(
    palette: dict,
    emotion: str,
    blink: bool,
    look: bool,
    mode: str,
    gaze_x: float = 0.0,
    gaze_y: float = 0.0,
    headwear: str = "none",
    accessory: str = "none",
) -> list[dict]:
    """通用灵物头像：圆润团子 + 头顶灵气光环，不依赖猫耳等物种专属轮廓。"""
    body = palette["body"]
    stroke = palette["stroke"]
    belly = palette["belly"]
    aura = _aura_color(palette)
    shapes: list[dict] = []

    # 头顶灵气光环（极简太极/灵珠意象：一环一珠）。
    ring = ellipse_points(100, 23, 22, 6.5, 28)
    ring.append(ring[0])
    shapes.append(polyline(ring, aura, 2.8))
    shapes.append(_shape(
        ellipse_points(100, 23, 4.2, 3.2, 12), fill="#FFF4D6", stroke=aura, stroke_width=1.6,
    ))

    # 自本体升起的一缕灵气小焰，代替物种耳朵。
    shapes.append(_shape(
        [[100, 68], [92, 56], [93, 47], [100, 39], [107, 47], [108, 56]],
        fill=body, stroke=stroke, stroke_width=3.4,
    ))
    # 圆润本体（当前形象只有头部，不含四肢）。
    shapes.append(_shape(ellipse_points(100, 128, 58, 59, 44), fill=body, stroke=stroke, stroke_width=4.0))
    # 内部柔光。
    shapes.append(_shape(ellipse_points(100, 148, 32, 27, 32), fill=belly))
    # 脸部。
    closed = mode == "quiet"
    shapes.extend(_eye_shapes(palette, emotion, blink, closed, look, gaze_x, gaze_y))
    shapes.append(_mouth_shape(emotion, mode))
    shapes.append(_shape(ellipse_points(65, 134, 8, 5, 16), fill=_with_alpha(palette["blush"], 110)))
    shapes.append(_shape(ellipse_points(135, 134, 8, 5, 16), fill=_with_alpha(palette["blush"], 110)))

    if emotion == "tender":
        shapes.append(_heart_shape(166, 76, 0.62))

    # 纯代码装扮：头饰/配饰只追加几何，不引入图片资源。
    shapes.extend(_headwear_shapes(headwear))
    shapes.extend(_accessory_shapes(accessory))
    return shapes


def build_scene(
    skin: str = DEFAULT_SKIN,
    emotion: str = "normal",
    mode: str = "idle",
    status: str = "healthy",
    blink: bool = False,
    breath_phase: float = 0.0,
    mode_progress: float = 0.0,
    headwear: str = "none",
    accessory: str = "none",
    gaze_x: float = 0.0,
    gaze_y: float = 0.0,
    hop: float = 0.0,
    show_keyboard: bool = False,
    pressed_keys=(),
    overall_press: float = 0.0,
    show_key_labels: bool = True,
    privacy_mode: bool = False,
    key_echo_label: str = "",
    key_echo_key_id: str | None = None,
    key_echo_progress: float = 0.0,
    key_echo: dict | None = None,
) -> dict:
    """生成当前帧绘图指令。

    Args:
        skin: 皮肤名（非法值回退 default）
        emotion: 情绪名（只影响表情几何，不影响画布尺寸）
        mode: 外观/微互动姿态：idle / look / approach / quiet / company
        status: 生命状态：healthy / dying / fakedead / grave
        blink: 是否眨眼
        breath_phase: 待机呼吸相位（弧度）
        mode_progress: 当前微互动进度 0..1
        show_keyboard: 是否显示纯代码参数化键盘道具（独立场景道具）
        pressed_keys: 当前按下的键盘 key_id/标签集合；对应键位高亮并下沉
        overall_press: 0..1 整体键盘反馈强度（隐私模式只做整体键位反馈）
        show_key_labels: 键盘可见且非隐私时是否为每个键帽输出常驻标签 text 图元
        privacy_mode: True 时不输出任何键帽标签 text（键帽空白，只保留高亮/下沉）
        key_echo_label/key_echo_key_id/key_echo_progress/key_echo: 历史浮动键名入参，
            为向后兼容保留但**不再挂进场景**（键名已改为常驻键帽标签）

    Returns:
        dict: ``{"canvas": {"width": 200, "height": 200}, "shapes": [...]}``
              绘图指令，不含任何图片路径。
    """
    normalized_skin = resolve_skin(skin)
    palette = dict(_MUTED_SKIN if status == "fakedead" else SKINS[normalized_skin])
    if not isinstance(emotion, str) or not emotion:
        emotion = "normal"
    if mode not in VALID_MODES:
        mode = "idle"
    try:
        progress = max(0.0, min(1.0, float(mode_progress)))
    except (TypeError, ValueError):
        progress = 0.0
    try:
        phase = float(breath_phase)
    except (TypeError, ValueError):
        phase = 0.0
    if headwear not in SUPPORTED_HEADWEAR:
        headwear = "none"
    if accessory not in SUPPORTED_ACCESSORY:
        accessory = "none"
    try:
        look_x = max(-1.0, min(1.0, float(gaze_x)))
    except (TypeError, ValueError):
        look_x = 0.0
    if look_x != look_x:
        look_x = 0.0
    try:
        look_y = max(-1.0, min(1.0, float(gaze_y)))
    except (TypeError, ValueError):
        look_y = 0.0
    if look_y != look_y:
        look_y = 0.0
    try:
        lift = max(0.0, min(12.0, float(hop)))
    except (TypeError, ValueError):
        lift = 0.0
    if lift != lift:
        lift = 0.0
    show_kb = bool(show_keyboard)
    kb_pressed = tuple(pressed_keys) if isinstance(pressed_keys, (list, tuple, set, frozenset)) else ()
    kb_overall = _clamp_unit(overall_press)
    keyboard = keyboard_shapes(
        visible=show_kb, pressed_keys=kb_pressed, overall_press=kb_overall,
        show_labels=show_key_labels, privacy_mode=privacy_mode,
    )
    # 浮动键名已停用：key_echo_shape 纯函数保留为后续能力，但 build_scene 不再输出它。
    kb_parts = list(keyboard)

    if status == "grave":
        grave_shapes = _build_grave()
        if show_kb:
            grave_shapes = _fit_for_keyboard(grave_shapes)
        return {
            "canvas": {"width": BASE_WIDTH, "height": BASE_HEIGHT},
            "shapes": [*grave_shapes, *kb_parts],
            "keyboard": list(kb_parts),
        }

    if status == "fakedead":
        shapes = [_base_shadow(), *_build_lying(palette, emotion)]
        if show_kb:
            shapes = _fit_for_keyboard(shapes)
        return {
            "canvas": {"width": BASE_WIDTH, "height": BASE_HEIGHT},
            "shapes": [*shapes, *kb_parts],
            "keyboard": list(kb_parts),
        }

    if mode == "quiet":
        shapes = _build_lying(palette, emotion)
    else:
        shapes = _build_standing(
            palette, emotion, blink, mode == "look", mode,
            gaze_x=look_x, gaze_y=look_y, headwear=headwear, accessory=accessory,
        )

    # 只对宠物本体（不含阴影）做整体姿态变换；阴影保持在底部。
    shadow = _base_shadow()
    body_shapes = shapes
    lean_x = look_x * 1.6
    lean_y = look_y * 1.0 - lift
    if mode == "look":
        body_shapes = [
            _transform_shape(
                shape, scale_x=1.02, scale_y=1.02, dx=lean_x, dy=lean_y, pivot=(100, 152)
            )
            for shape in shapes
        ]
    elif mode == "approach":
        scale = 1.0 + 0.06 * math.sin(math.pi * progress)
        body_shapes = [
            _transform_shape(
                shape, scale_x=scale, scale_y=scale, dx=lean_x, dy=lean_y, pivot=(100, 152)
            )
            for shape in shapes
        ]
    elif mode == "company":
        dx = 2.5 * math.sin(math.pi * progress)
        body_shapes = [
            _transform_shape(shape, dx=dx + lean_x, dy=lean_y) for shape in shapes
        ]
    elif mode == "idle":
        dy = math.sin(phase) * 1.0 + lean_y
        body_shapes = [_transform_shape(shape, dx=lean_x, dy=dy) for shape in shapes]

    pet_shapes = [shadow, *body_shapes]

    if mode == "company":
        pet_shapes.append(_heart_shape(157, 58, 0.8))
        pet_shapes.append(_heart_shape(43, 76, 0.5))
    if show_kb:
        pet_shapes = _fit_for_keyboard(pet_shapes)

    output_shapes = [*pet_shapes, *kb_parts]

    return {
        "canvas": {"width": BASE_WIDTH, "height": BASE_HEIGHT},
        "shapes": output_shapes,
        "keyboard": list(kb_parts),
    }


def _self_test() -> None:
    """最小自测：零图片、点列完整、几何不受尺寸影响、状态姿态可用。"""
    import sys

    scene = build_scene(skin="default", emotion="happy", mode="idle", status="healthy")
    assert scene["canvas"] == {"width": 200, "height": 200}
    assert scene["shapes"], "至少应有一个绘图指令"
    assert all(set(shape) == {"points", "fill", "stroke", "stroke_width", "closed"}
               for shape in scene["shapes"])
    assert all(shape["points"] for shape in scene["shapes"])
    assert list_skins()[0] == "default"
    assert resolve_skin("不存在") == "default"
    assert skin_label("pink") == "粉色"
    assert face_contains(100, 116) is True
    assert face_contains(5, 5) is False
    assert build_scene(status="grave")["shapes"]
    assert build_scene(status="fakedead")["shapes"]
    assert build_scene(mode="quiet")["shapes"]
    assert build_scene(mode="company")["shapes"]

    gui_modules = [name for name in sys.modules if name.split(".")[0] in
                   ("PySide6", "PyQt5", "PyQt6", "tkinter")]
    assert gui_modules == []
    print("appearance self-test ok")


if __name__ == "__main__":
    _self_test()
