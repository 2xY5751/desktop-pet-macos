# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""纯代码参数化键盘布局（基准画布 200×200，位于头部下方）。

本模块只提供结构化布局数据与坐标计算，不包含任何绘图库调用；
渲染由 ``core.appearance`` 输出几何点列、``ui.pet_view`` 用 QPainter 绘制。

键盘是独立场景道具：由一块圆角底板 + 主键区按键（数字行、QWERTY 行、Home 行、
Shift 行、空格行）组成，不依赖宠物身体或四肢模型。按键宽度以键盘单位参数化，
后续可直接增减行/键或调整单位大小。
"""
from __future__ import annotations

# 键盘在 200×200 基准画布中的几何参数（单位：逻辑像素）
KEYBOARD_ORIGIN_X: float = 12.8
KEYBOARD_ORIGIN_Y: float = 147.5
KEY_UNIT: float = 11.6
KEY_GAP: float = 1.3
KEY_HEIGHT: float = 6.7
KEY_ROW_PITCH: float = 8.05
KEY_CORNER_RADIUS: float = 1.35
KEYBOARD_ROW_UNITS: float = 15.0
KEY_PRESS_SINK: float = 1.15
KEY_OVERALL_SINK: float = 0.7

# 圆角底板（包含主键区与空格；提供暖米色底托，让按键在浅色背景上仍有清晰轮廓）
KEYBOARD_BACKPLATE: dict = {
    "x": 9.8,
    "y": 144.3,
    "width": 178.7,
    "height": 44.9,
    "radius": 4.3,
}

# 每一行: (显示标签, 宽度[键盘单位], 唯一 key_id)
# 主键区为标准 15 单位宽。空格在最后一行；重复标签（Shift/Ctrl/Alt/Win）各有独立 id，
# 真实按键标签映射时取该标签的首个键位作为代表。
KEYBOARD_ROWS: tuple[tuple[tuple[str, float, str], ...], ...] = (
    (
        ("Esc", 1.0, "ESC"),
        ("1", 1.0, "D1"), ("2", 1.0, "D2"), ("3", 1.0, "D3"), ("4", 1.0, "D4"),
        ("5", 1.0, "D5"), ("6", 1.0, "D6"), ("7", 1.0, "D7"), ("8", 1.0, "D8"),
        ("9", 1.0, "D9"), ("0", 1.0, "D0"),
        ("-", 1.0, "MINUS"), ("=", 1.0, "EQUAL"), ("退格", 2.0, "BACKSPACE"),
    ),
    (
        ("Tab", 1.5, "TAB"),
        ("Q", 1.0, "Q"), ("W", 1.0, "W"), ("E", 1.0, "E"), ("R", 1.0, "R"),
        ("T", 1.0, "T"), ("Y", 1.0, "Y"), ("U", 1.0, "U"), ("I", 1.0, "I"),
        ("O", 1.0, "O"), ("P", 1.0, "P"),
        ("[", 1.0, "LBRACKET"), ("]", 1.0, "RBRACKET"), ("\\", 1.5, "BACKSLASH"),
    ),
    (
        ("Caps", 1.75, "CAPS"),
        ("A", 1.0, "A"), ("S", 1.0, "S"), ("D", 1.0, "D"), ("F", 1.0, "F"),
        ("G", 1.0, "G"), ("H", 1.0, "H"), ("J", 1.0, "J"), ("K", 1.0, "K"),
        ("L", 1.0, "L"),
        (";", 1.0, "SEMICOLON"), ("'", 1.0, "QUOTE"), ("回车", 2.25, "ENTER"),
    ),
    (
        ("Shift", 2.25, "LSHIFT"),
        ("Z", 1.0, "Z"), ("X", 1.0, "X"), ("C", 1.0, "C"), ("V", 1.0, "V"),
        ("B", 1.0, "B"), ("N", 1.0, "N"), ("M", 1.0, "M"),
        (",", 1.0, "COMMA"), (".", 1.0, "PERIOD"), ("/", 1.0, "SLASH"),
        ("Shift", 2.75, "RSHIFT"),
    ),
    (
        ("Ctrl", 1.25, "LCTRL"), ("Win", 1.25, "LWIN"), ("Alt", 1.25, "LALT"),
        ("空格", 6.25, "SPACE"),
        ("Alt", 1.25, "RALT"), ("Win", 1.25, "RWIN"), ("菜单", 1.0, "MENU"),
        ("Ctrl", 1.5, "RCTRL"),
    ),
)

KEY_ALIASES: dict[str, str] = {
    "escape": "ESC",
    "backspace": "退格",
    "enter": "回车",
    "return": "回车",
    "space": "SPACE",
    "空格键": "空格",
    "capslock": "CAPS",
    "caps lock": "CAPS",
    "control": "Ctrl",
    "ctrl": "Ctrl",
    "alt": "Alt",
    "option": "Alt",
    "windows": "Win",
    "win": "Win",
    "左shift": "LSHIFT",
    "右shift": "RSHIFT",
    "左ctrl": "LCTRL",
    "右ctrl": "RCTRL",
    "左alt": "LALT",
    "右alt": "RALT",
    "左win": "LWIN",
    "右win": "RWIN",
    "menu": "菜单",
    "tab": "TAB",
}


def _rounded(value: float) -> float:
    return round(float(value), 4)


def key_definitions() -> list[dict]:
    """返回所有按键的坐标定义（按行优先顺序，每次都是新字典列表）。"""
    result: list[dict] = []
    for row_index, row in enumerate(KEYBOARD_ROWS):
        x = KEYBOARD_ORIGIN_X
        y = KEYBOARD_ORIGIN_Y + row_index * KEY_ROW_PITCH
        for label, units, key_id in row:
            width = units * KEY_UNIT - KEY_GAP
            result.append({
                "id": key_id,
                "label": label,
                "row": row_index,
                "units": units,
                "x": _rounded(x),
                "y": _rounded(y),
                "width": _rounded(width),
                "height": KEY_HEIGHT,
                "radius": KEY_CORNER_RADIUS,
            })
            x += units * KEY_UNIT
    return result


def key_ids() -> tuple[str, ...]:
    return tuple(key[2] for row in KEYBOARD_ROWS for key in row)


KEY_IDS: tuple[str, ...] = key_ids()
KEY_ID_SET: frozenset[str] = frozenset(KEY_IDS)


def key_by_id(key_id: str) -> dict | None:
    if not isinstance(key_id, str):
        return None
    for key in key_definitions():
        if key["id"] == key_id:
            return key
    return None


def _build_label_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for row in KEYBOARD_ROWS:
        for label, _units, key_id in row:
            mapping.setdefault(label.casefold(), key_id)
    for alias, target in KEY_ALIASES.items():
        target_key = target if target in KEY_ID_SET else mapping.get(target.casefold())
        if target_key:
            mapping[alias.casefold()] = target_key
    return mapping


LABEL_TO_KEY_ID: dict[str, str] = _build_label_map()


def key_id_for_label(label) -> str | None:
    """把监听器给出的键名/标签映射到键盘布局中的 key_id；没有对应键位时返回 None。"""
    if not isinstance(label, str):
        return None
    text = label.strip()
    if not text:
        return None
    if text in KEY_ID_SET:
        return text
    return LABEL_TO_KEY_ID.get(text.casefold())


def normalize_pressed_keys(pressed) -> tuple[str, ...]:
    """将一组“key_id 或标签”规范成唯一的 key_id 元组，保持首次出现顺序。"""
    if pressed is None or isinstance(pressed, (str, bytes, dict)):
        values = [pressed] if isinstance(pressed, str) else []
    else:
        try:
            values = list(pressed)
        except TypeError:
            values = []
    result: list[str] = []
    for value in values:
        key_id = key_id_for_label(value) if isinstance(value, str) else None
        if key_id and key_id not in result:
            result.append(key_id)
    return tuple(result)


def keyboard_bounds() -> dict:
    """返回键盘（底板 + 按键 + 按下位移余量）在基准画布内的包围盒。"""
    keys = key_definitions()
    xs = [KEYBOARD_BACKPLATE["x"], KEYBOARD_BACKPLATE["x"] + KEYBOARD_BACKPLATE["width"]]
    ys = [KEYBOARD_BACKPLATE["y"], KEYBOARD_BACKPLATE["y"] + KEYBOARD_BACKPLATE["height"]]
    for key in keys:
        xs.extend((key["x"], key["x"] + key["width"]))
        ys.extend((key["y"], key["y"] + key["height"] + KEY_PRESS_SINK))
    return {"min_x": min(xs), "min_y": min(ys), "max_x": max(xs), "max_y": max(ys)}


def _self_test() -> None:
    keys = key_definitions()
    assert len(keys) == len(KEY_IDS) == len(KEY_ID_SET)
    assert any(key["id"] == "SPACE" for key in keys)
    assert len(KEYBOARD_ROWS) == 5
    for row in KEYBOARD_ROWS:
        assert abs(sum(key[1] for key in row) - KEYBOARD_ROW_UNITS) < 1e-9
    bounds = keyboard_bounds()
    assert 0 <= bounds["min_x"] < bounds["max_x"] <= 200
    assert 0 <= bounds["min_y"] < bounds["max_y"] <= 200
    assert key_id_for_label("A") == "A"
    assert key_id_for_label("空格") == "SPACE"
    assert key_id_for_label("CapsLock") == "CAPS"
    assert key_id_for_label("F12") is None
    assert normalize_pressed_keys(["A", "空格", "A", "F12"]) == ("A", "SPACE")
    print("keyboard_layout self-test ok")


if __name__ == "__main__":
    _self_test()
