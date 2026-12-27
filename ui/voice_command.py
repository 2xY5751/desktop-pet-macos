# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""语音指令解析（纯逻辑，不依赖 Qt，也不碰窗口）。

把一句识别出来的中文转成界面层能直接执行的动作：

- ``move``     去屏幕左上 / 右上 / 左下 / 右下 / 上 / 下 / 左 / 右 / 中间
- ``move_rel`` 往左 / 右 / 上 / 下挪一点（相对当前位置）
- ``come``     过来 / 回来 / 到我这儿（回到默认的底部居中）
- ``stop``     别动 / 站住 / 停一下（暂停自主漫游）
- ``mode``     待机 / 巡逻 / 自动（切换长期行为模式）
- ``zoom``     放大 / 缩小 / 恢复默认大小 / 放到最大 / 缩到最小
- ``talk``     其余全部当聊天，交给现有对话链路

之所以放在 ui 层，是为了不破坏“界面层只依赖 core 五个接口”的约定：解析只做
字符串到动作的映射，真正的窗口移动由 ui.main 执行。
"""
from __future__ import annotations

# 贴边时的留白（像素）。0 表示真正贴到屏幕边缘。
MARGIN = 0
# “挪一点”的默认步长（像素）。
STEP_PX = 140
# 缩放指令：等比缩放，范围与 PetWindow 的 MIN_SIZE / MAX_SIZE / PET_SIZE 对齐。
ZOOM_DEFAULT = 200
ZOOM_MIN = 80
ZOOM_MAX = 600
ZOOM_IN_FACTOR = 1.2
ZOOM_OUT_FACTOR = 0.8

# 四角优先识别，避免“左上”被拆成“左”+“上”。
_CORNER_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("top_left", ("左上",)),
    ("top_right", ("右上",)),
    ("bottom_left", ("左下",)),
    ("bottom_right", ("右下",)),
)

# 单方向：先认“边/侧/面/最/角”这类明确的方位表述。
_SIDE_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("top", ("上面", "上边", "上方", "顶上", "顶部", "最高", "最上")),
    ("bottom", ("下面", "下边", "下方", "底下", "底部", "最低", "最下")),
    ("left", ("左边", "左侧", "左面", "最左", "靠左", "左角")),
    ("right", ("右边", "右侧", "右面", "最右", "靠右", "右角")),
    ("center", ("中间", "中央", "正中", "中心")),
)

# 相对位移用的单字方向（必须同时出现位移标志词才算“挪一点”）。
_REL_DIRS: tuple[tuple[str, str], ...] = (
    ("left", (-1, 0)),
    ("right", (1, 0)),
    ("top", (0, -1)),
    ("bottom", (0, 1)),
)
_REL_WORDS: dict[str, tuple[str, ...]] = {
    "left": ("左",),
    "right": ("右",),
    "top": ("上",),
    "bottom": ("下",),
}
_REL_HINTS: tuple[str, ...] = ("一点", "一些", "点儿", "一点", "挪", "移", "靠", "走")

# 明确的移动动词：有它才允许长句被判成指令。
_ACTION_WORDS: tuple[str, ...] = (
    "去", "到", "往", "向", "移", "挪", "跑", "飞", "走", "跳", "蹦", "蹲", "待", "呆", "站",
)
_QUESTION_WORDS: tuple[str, ...] = ("为什么", "怎么", "什么", "是不是", "为啥")
_QUESTION_TAILS: tuple[str, ...] = ("吗", "？", "?")

_COME_WORDS: tuple[str, ...] = (
    "过来", "回来", "靠近", "到我这", "来我这", "回原位", "回原位", "回原位",
    "回老地方", "过来吧",
)
_STOP_WORDS: tuple[str, ...] = (
    "别动", "不要动", "不用动", "站住", "停下", "停一下", "别走", "待着别动",
    "别乱跑", "不要跑", "老实待着",
)

# 行为模式：切换自主状态机的长期行为（待机/巡逻/自动），不是一次性的“停一下”。
_MODE_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("idle", ("待机", "休眠", "进入待机", "安静待着", "原地待着", "别到处跑", "不要走动")),
    ("patrol", ("巡逻", "四处走走", "到处走走", "随便走走", "多走动", "溜达", "逛一逛")),
    ("auto", ("自动模式", "恢复自动", "自动吧", "自己安排", "自由活动", "正常模式", "随便你")),
)

_ZOOM_RESET_WORDS: tuple[str, ...] = (
    "恢复大小", "恢复尺寸", "恢复到默认大小", "恢复到原始大小",
    "恢复默认大小", "恢复默认尺寸", "恢复原始大小", "恢复原始尺寸",
    "恢复原来大小", "恢复原来的大小", "恢复原来尺寸", "恢复原大小", "恢复原尺寸",
    "还原大小", "还原尺寸", "重置大小", "重置尺寸", "恢复原样",
    "变回原来大小", "变回原来的大小", "变回原大小", "默认大小", "原始大小",
)
_ZOOM_MAX_WORDS: tuple[str, ...] = (
    "放到最大", "放到最大号", "变到最大", "变成最大", "变最大", "调到最大", "放大到最大",
    "开最大", "最大号", "最大模式", "最大尺寸",
)
_ZOOM_MIN_WORDS: tuple[str, ...] = (
    "缩到最小", "缩到最小号", "放到最小", "变到最小", "变成最小", "变最小", "调到最小", "缩小到最小",
    "最小号", "最小模式", "最小尺寸",
)
_ZOOM_IN_WORDS: tuple[str, ...] = (
    "放大", "变大", "调大", "大一点", "大点", "大一些", "大些", "再大一点", "再大点", "再大些", "更大", "大一圈",
)
_ZOOM_OUT_WORDS: tuple[str, ...] = (
    "缩小", "变小", "调小", "缩一点", "小一点", "小点", "小一些", "小些", "再小一点", "再小点", "再小些", "更小", "小一圈",
)
# 这些句子里的“大/小”不是指窗口大小，不能触发缩放。
_ZOOM_OFF_TOPIC: tuple[str, ...] = (
    "声", "音量", "字体", "文字", "胆子", "雨", "太阳", "力气", "力度", "岁数", "年龄",
)
_ZOOM_NEGATIONS: tuple[str, ...] = (
    "别放大", "别缩小", "别变大", "别变小", "别调大", "别调小",
    "不要放大", "不要缩小", "不要变大", "不要变小", "不要调大", "不要调小",
    "不想放大", "不想缩小", "不想变大", "不想变小", "不用放大", "不用缩小",
    "不用变大", "不用变小", "不许放大", "不许缩小", "不许变大", "不许变小",
    "不再放大", "不再缩小",
)
_ZOOM_QUESTION_WORDS: tuple[str, ...] = ("为什么", "为啥", "怎么", "什么", "是不是")
# 关键词后面只允许跟这些语气/请求尾巴，避免“我喜欢大一点的房子”被误判成缩放。
_ZOOM_TAILS: frozenset[str] = frozenset((
    "", "吧", "啊", "呀", "嘛", "哦", "呢", "吗", "啦", "一下", "一点", "点", "些",
    "好不好", "行吗", "行不行", "可以吗", "好吗", "好吗呀", "吗吧", "试试", "看看",
))

# 供测试与界面文案使用的动作名。
ACTIONS: tuple[str, ...] = ("move", "move_rel", "come", "stop", "mode", "zoom", "talk")
ZOOM_DIRECTIONS: tuple[str, ...] = ("in", "out", "reset", "max", "min")
MODE_NAMES: tuple[str, ...] = ("auto", "idle", "patrol")
MODE_REPLIES: dict[str, str] = {
    "auto": "行，我自己安排。",
    "idle": "嗯，我在这儿待着。",
    "patrol": "好，我四处走走。",
}
ANCHORS: tuple[str, ...] = (
    "top_left", "top_right", "bottom_left", "bottom_right",
    "top", "bottom", "left", "right", "center",
)
ANCHOR_LABELS: dict[str, str] = {
    "top_left": "左上角",
    "top_right": "右上角",
    "bottom_left": "左下角",
    "bottom_right": "右下角",
    "top": "屏幕上方",
    "bottom": "屏幕下方",
    "left": "屏幕左边",
    "right": "屏幕右边",
    "center": "屏幕中间",
}


def normalize(text) -> str:
    """去掉空白与标点，全角转半角，便于关键词匹配。"""
    if not isinstance(text, str):
        return ""
    chars: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:  # 全角 ASCII（！到～）
            ch = chr(code - 0xFEE0)
        elif code == 0x3000:
            ch = " "
        if ch.isspace():
            continue
        if ch in "，。！？、；：,.!?;:'\"“”‘’（）()【】[]…—-~":
            continue
        chars.append(ch)
    return "".join(chars)


def _contains_any(text: str, words) -> str:
    for word in words:
        if word and word in text:
            return word
    return ""


def _has_any(text: str, words) -> bool:
    return bool(_contains_any(text, words))


def _detect_anchor(text: str) -> str:
    """返回方位锚点名；识别不到返回空串。"""
    for anchor, words in _CORNER_WORDS:
        if _has_any(text, words):
            return anchor
    # “屏幕上方”这类：先看有没有“面/边/方/顶/底”等明确表述。
    for anchor, words in _SIDE_WORDS:
        if _has_any(text, words):
            return anchor
    return ""


def _detect_relative(text: str) -> tuple[int, int] | None:
    """识别“往左一点 / 再往上挪挪”这类相对位移，返回 (dx, dy)。"""
    if not _has_any(text, _REL_HINTS):
        return None
    # 出现角落或明确边侧表述时，按绝对方位处理，不当相对位移。
    if _detect_anchor(text):
        return None
    # 单字方向可能同时出现（“往上再往左”），按出现顺序取第一个即可，简单可预期。
    for name, delta in _REL_DIRS:
        if _has_any(text, _REL_WORDS[name]):
            return delta
    return None


def _looks_like_question(text: str) -> bool:
    if _has_any(text, _QUESTION_WORDS):
        return not _has_any(text, ("去", "到", "移", "飞", "跑", "跳"))
    return text.endswith(_QUESTION_TAILS) if text else False


def _detect_zoom(text: str) -> str:
    """返回缩放方向 in/out/reset/max/min；不像缩放指令时返回空串。"""
    if not text or _has_any(text, _ZOOM_QUESTION_WORDS):
        return ""
    if _has_any(text, _ZOOM_NEGATIONS) or _has_any(text, _ZOOM_OFF_TOPIC):
        return ""
    for direction, words in (
        ("reset", _ZOOM_RESET_WORDS),
        ("max", _ZOOM_MAX_WORDS),
        ("min", _ZOOM_MIN_WORDS),
        ("in", _ZOOM_IN_WORDS),
        ("out", _ZOOM_OUT_WORDS),
    ):
        for word in words:
            start = 0
            while word:
                index = text.find(word, start)
                if index < 0:
                    break
                if text[index + len(word):] in _ZOOM_TAILS:
                    return direction
                start = index + 1
    return ""


def zoom_target(current, direction) -> int:
    """按当前边长和方向算缩放后的目标边长；非法输入回默认大小，结果夹到 80~600。"""
    try:
        value = int(round(float(current)))
    except (TypeError, ValueError, OverflowError):
        return ZOOM_DEFAULT
    value = max(ZOOM_MIN, min(ZOOM_MAX, value))
    if direction == "in":
        value = int(round(value * ZOOM_IN_FACTOR))
    elif direction == "out":
        value = int(round(value * ZOOM_OUT_FACTOR))
    elif direction == "reset":
        value = ZOOM_DEFAULT
    elif direction == "max":
        value = ZOOM_MAX
    elif direction == "min":
        value = ZOOM_MIN
    return max(ZOOM_MIN, min(ZOOM_MAX, value))


def parse_command(text) -> dict:
    """把一句话解析成动作字典；永远返回可用结构，不抛异常。

    返回字段：
    - ``action``：move / move_rel / come / stop / talk
    - ``anchor``：move 时的方位名
    - ``dx`` / ``dy``：move_rel 时的方向（-1 / 0 / 1）
    - ``text``：原始清洗后的文本（talk 时交给对话）
    """
    raw = text if isinstance(text, str) else ""
    clean = normalize(raw)
    if not clean:
        return {"action": "talk", "text": raw.strip() if isinstance(raw, str) else ""}

    anchor = _detect_anchor(clean)
    has_action = _has_any(clean, _ACTION_WORDS)
    question = _looks_like_question(clean)

    # 0) 行为模式：先于“停一下”判定，「待机」「巡逻」是长期行为而不是一次暂停。
    #    带方位词的（“去左边待着”）仍按移动处理，避免把命令里的位置吃掉。
    if not question and not anchor:
        for mode, words in _MODE_WORDS:
            if _has_any(clean, words):
                return {"action": "mode", "mode": mode, "text": clean}

    # 1) 停止：必须没有方位词，否则“别在左边待着，去右边”会误判。
    if not anchor and _has_any(clean, _STOP_WORDS):
        return {"action": "stop", "text": clean}

    # 2) 过来 / 回来
    if not anchor and _has_any(clean, _COME_WORDS):
        return {"action": "come", "text": clean}

    # 3) 相对位移
    relative = _detect_relative(clean)
    if relative is not None:
        dx, dy = relative
        return {"action": "move_rel", "dx": dx, "dy": dy, "text": clean}

    # 4) 缩放：独立于移动；允许“你能变大一点吗”这类礼貌问句，但不抢疑问句/否定句。
    zoom = _detect_zoom(clean)
    if zoom:
        return {"action": "zoom", "direction": zoom, "text": clean}

    # 5) 绝对方位：短句（“右上角”）直接算，长句要有移动动词且不是提问。
    if anchor and not question:
        if has_action or len(clean) <= 8:
            return {"action": "move", "anchor": anchor, "text": clean}

    # 6) 其余交给对话
    return {"action": "talk", "text": clean}


def resolve_anchor(anchor, screen, window) -> tuple[int, int] | None:
    """把方位名换算成窗口左上角坐标。

    ``screen`` 为 (left, top, width, height)，``window`` 为 (w, h)。
    越界/未知参数返回 None，由调用方忽略这一次移动。
    """
    try:
        sx, sy, sw, sh = (int(v) for v in screen)
        ww, wh = (int(v) for v in window)
    except (TypeError, ValueError, OverflowError):
        return None
    if sw <= 0 or sh <= 0 or ww <= 0 or wh <= 0:
        return None
    if not isinstance(anchor, str) or anchor not in ANCHORS:
        return None

    left, right = sx + MARGIN, sx + sw - ww - MARGIN
    top, bottom = sy + MARGIN, sy + sh - wh - MARGIN
    if right < left:
        right = left
    if bottom < top:
        bottom = top
    mid_x = sx + (sw - ww) // 2
    mid_y = sy + (sh - wh) // 2

    table = {
        "top_left": (left, top),
        "top_right": (right, top),
        "bottom_left": (left, bottom),
        "bottom_right": (right, bottom),
        "top": (mid_x, top),
        "bottom": (mid_x, bottom),
        "left": (left, mid_y),
        "right": (right, mid_y),
        "center": (mid_x, mid_y),
    }
    x, y = table[anchor]
    # 最终再夹一次，保证不会把窗口推到屏幕外。
    x = max(sx, min(x, sx + sw - ww))
    y = max(sy, min(y, sy + sh - wh))
    return int(x), int(y)


def command_reply(cmd) -> str:
    """给一句简短的口头确认（气泡用），口吻与月言一致：短、不啰嗦。"""
    if not isinstance(cmd, dict):
        return ""
    action = cmd.get("action")
    if action == "move":
        label = ANCHOR_LABELS.get(cmd.get("anchor"), "那边")
        return "好，去%s。" % label
    if action == "move_rel":
        dx = int(cmd.get("dx") or 0)
        dy = int(cmd.get("dy") or 0)
        if dx < 0:
            return "往左挪一点。"
        if dx > 0:
            return "往右挪一点。"
        if dy < 0:
            return "往上挪一点。"
        if dy > 0:
            return "往下挪一点。"
        return "挪一下。"
    if action == "come":
        return "来了。"
    if action == "stop":
        return "嗯，不动了。"
    if action == "mode":
        return MODE_REPLIES.get(cmd.get("mode"), "")
    if action == "zoom":
        return {
            "in": "好，大一点。",
            "out": "嗯，小一点。",
            "reset": "好，恢复原来的大小。",
            "max": "好，放到最大。",
            "min": "嗯，缩到最小。",
        }.get(cmd.get("direction"), "")
    return ""


__all__ = [
    "MARGIN",
    "STEP_PX",
    "ZOOM_DEFAULT",
    "ZOOM_MIN",
    "ZOOM_MAX",
    "ZOOM_IN_FACTOR",
    "ZOOM_OUT_FACTOR",
    "ACTIONS",
    "ZOOM_DIRECTIONS",
    "ANCHORS",
    "ANCHOR_LABELS",
    "MODE_NAMES",
    "MODE_REPLIES",
    "normalize",
    "parse_command",
    "zoom_target",
    "resolve_anchor",
    "command_reply",
]
