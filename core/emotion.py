# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本地情绪规则：24 种情绪枚举、关键词词库与交互反应。

和旧版相比：
- 不做“时间到了就变难过/绝望”的空闲递进，不做“承诺未兑现”等缺席惩罚；
- 不维护第二份亲密度（亲密度由 pet_interface 统一维护）；
- 只响应事件/文本，纯本地规则，不联网、不依赖 GUI。
"""
from __future__ import annotations

import re

CORE_EMOTIONS: tuple[str, ...] = (
    "normal", "happy", "sad", "angry", "fear", "disgust",
    "surprised", "anticipation", "trust", "shy",
)
COMPOSITE_EMOTIONS: tuple[str, ...] = (
    "despair", "disappointed", "confused", "hurt", "embarrassed", "guilty",
    "proud", "tender", "relieved", "bored", "love", "contempt",
    "anxious", "lonely",
)
EMOTIONS: tuple[str, ...] = CORE_EMOTIONS + COMPOSITE_EMOTIONS

# pet_save.json 的 emotion.current 初始值为 calm；运行时映射为 normal。
STORAGE_CALM = "calm"
CALM_ALIASES = frozenset({"calm", "normal"})

TEXT_RULES: tuple[tuple[str, int, tuple[str, ...]], ...] = (
    ("love", 100, ("我爱你", "喜欢你", "爱你", "最爱", "永远在一起", "一辈子", "亲爱的")),
    ("hurt", 95, ("冤枉", "都怪你", "怪你", "委屈")),
    ("angry", 90, ("滚", "闭嘴", "笨蛋", "讨厌", "烦人", "坏蛋", "傻瓜", "蠢")),
    ("fear", 85, ("威胁", "吓唬", "吓死", "打你", "揍你")),
    ("disgust", 80, ("低俗", "恶心", "猥琐", "油腻")),
    ("contempt", 75, ("也就那样", "不过如此", "一般般", "切")),
    ("confused", 70, ("听不懂", "矛盾", "无意义", "不明白")),
    ("shy", 65, ("表白", "亲亲", "亲一下", "想你", "抱抱", "害羞")),
    ("tender", 60, ("辛苦啦", "辛苦了", "我陪你", "陪你")),
    ("trust", 55, ("别怕", "我在", "相信你", "靠你了")),
    ("anticipation", 50, ("等一下", "马上", "等我", "待会", "一会儿")),
    ("anxious", 45, ("来不及", "催促", "快点", "着急")),
    ("proud", 40, ("完成任务", "完成", "做到", "成功", "搞定")),
    ("happy", 35, ("夸奖", "好棒", "可爱", "加油", "真棒", "厉害", "谢谢")),
)
_BOUNDARY_KEYWORDS: frozenset[str] = frozenset({"切"})

POSITIVE_EMOTIONS: frozenset[str] = frozenset(
    {"happy", "shy", "tender", "trust", "anticipation", "proud", "love", "relieved"}
)
NEGATIVE_EMOTIONS: frozenset[str] = frozenset(
    {"angry", "fear", "disgust", "contempt", "hurt", "confused", "anxious", "sad"}
)

# 没命中关键词时“在听”的表情时长。短一点，只表示它在看着你听，
# 不抢后续真正命中情绪的表达。
LISTEN_DURATION: float = 1.5

# 兜底台词（对话引擎没给出内容时使用）。语气基准：话少、不肯直说，
# 关心藏在动作里；不用“啦/呀/哦”与表情符号，句子短、以句号收尾。
REPLIES: dict[str, tuple[str, ...]] = {
    "normal": ("嗯，我在。", "你说，我听着。"),
    "happy": ("……还行吧，别笑。", "这种事，不用一直说。"),
    "sad": ("有点没精神。", "让我安静一会儿，陪着就行。"),
    "angry": ("哼。", "现在别跟我说话。"),
    "fear": ("刚才有点吓到。", "别突然靠这么近。"),
    "disgust": ("这个我不喜欢。", "别拿这个给我看。"),
    "surprised": ("什么？", "你再说一遍。"),
    "anticipation": ("行，我等着。", "快点。"),
    "trust": ("你说的话，我信。", "有你在，我不担心。"),
    "shy": ("别这么说。", "耳朵不许碰。"),
    "despair": ("等太久了。", "有点撑不住。"),
    "disappointed": ("说好的事，不算数了。", "算了。"),
    "confused": ("没听懂。", "说清楚一点。"),
    "hurt": ("这话有点过分。", "我不是无所谓。"),
    "embarrassed": ("被看见了。", "别看我。"),
    "guilty": ("这次是我没做好。", "下次不会了。"),
    "proud": ("本来就该这样。", "这点事，不用夸。"),
    "tender": ("你也不轻松。", "去歇着，我在这儿。"),
    "relieved": ("那就好。", "没事就行。"),
    "bored": ("有点闲。", "陪我一会儿，随便做什么都行。"),
    "love": ("别问了。", "在的，一直在。"),
    "contempt": ("切。", "也就这样。"),
    "anxious": ("来不及了。", "别催。"),
    "lonely": ("有点冷清。", "你什么时候回来。"),
}

INTERACTION_EMOTIONS: dict[str, str] = {
    "click_left": "happy",
    "click_right": "happy",
    "double_click": "happy",
    "drag_start": "surprised",
    "drag_end": "shy",
    "hover_enter": "shy",
    "hover_leave": "normal",
    "typing_fast": "normal",
    "night_idle": "tender",
    "window_return": "normal",
}


def _safe_delta(delta_time) -> float:
    try:
        value = float(delta_time)
    except (TypeError, ValueError):
        return 0.0
    if value != value:
        return 0.0
    return max(0.0, value)


def _keyword_hit(text: str, keyword: str) -> bool:
    if keyword in _BOUNDARY_KEYWORDS:
        pattern = r"(?<![\u4e00-\u9fff])" + re.escape(keyword) + r"(?![\u4e00-\u9fff])"
        return re.search(pattern, text) is not None
    return keyword in text


def match_text(text: str) -> str | None:
    if not isinstance(text, str) or not text:
        return None
    for emotion, _priority, keywords in TEXT_RULES:
        for keyword in keywords:
            if _keyword_hit(text, keyword):
                return emotion
    return None


def listening_emotion(text) -> str:
    """没命中关键词时，按句子形状给一个"在听"的表情。

    疑问句给 anticipation（等着你继续说），其余给 trust（安静看着你）。
    两者都是现有核心立绘，不需要新素材；空输入回 trust，由调用方决定要不要用。
    """
    if not isinstance(text, str) or not text.strip():
        return "trust"
    body = text.strip()
    if "？" in body or "?" in body:
        return "anticipation"
    if body.endswith(("吗", "呢", "么")):
        return "anticipation"
    if any(word in body for word in ("什么", "怎么", "为什么", "是不是", "能不能", "要不要")):
        return "anticipation"
    return "trust"


def canonical_emotion(value) -> str:
    """把存档/外部情绪名规范为运行时情绪（calm -> normal）。"""
    if not isinstance(value, str) or not value.strip():
        return "normal"
    name = value.strip()
    if name in CALM_ALIASES:
        return "normal"
    return name if name in EMOTIONS else "normal"


class EmotionEngine:
    """规则驱动的情绪状态机；一个实例对应一只宠物。"""

    TEXT_DURATION: float = 4.0
    INSTINCT_DURATION: float = 2.5
    LOVE_DURATION: float = 8.0
    HISTORY_LIMIT: int = 32

    def __init__(self):
        self._current = "normal"
        self._source = "system"
        self._remaining = 0.0
        self._history: list[str] = []

    # ---------------- 查询 ----------------
    def current(self) -> str:
        return self._current

    def source(self) -> str:
        return self._source

    def remaining(self) -> float:
        """当前情绪的剩余秒数；存档恢复的情绪为 0.0（不衰减）。"""
        return float(self._remaining)

    def extend(self, duration: float) -> float:
        """把当前情绪的剩余时间拉到至少 duration 秒；normal 不受影响。"""
        try:
            value = float(duration)
        except (TypeError, ValueError):
            return self._remaining
        if value != value or value <= 0.0:
            return self._remaining
        if self._current == "normal":
            return self._remaining
        self._remaining = max(self._remaining, value)
        return self._remaining

    def history(self) -> list[str]:
        return list(self._history)

    def storage_name(self) -> str:
        """写入 pet_save.json 的 emotion.current（normal 写成 calm）。"""
        return STORAGE_CALM if self._current == "normal" else self._current

    # ---------------- 恢复/推进 ----------------
    def restore(self, emotion_name) -> str:
        """从存档恢复情绪；只恢复名称，不恢复旧倒计时。"""
        self._current = canonical_emotion(emotion_name)
        self._source = "system"
        self._remaining = 0.0
        return self._current

    def tick(self, delta_time: float) -> None:
        delta_time = _safe_delta(delta_time)
        if delta_time <= 0 or self._remaining <= 0:
            return
        self._remaining -= delta_time
        if self._remaining <= 0:
            self._remaining = 0.0
            self._set("normal", "system", 0.0)

    # ---------------- 事件 ----------------
    def on_interaction(self, event_type: str) -> str:
        emotion = INTERACTION_EMOTIONS.get(event_type)
        if emotion is None:
            return self._current
        if emotion == "normal":
            self._set("normal", "system", 0.0)
        else:
            self._set(emotion, "instinct", self.INSTINCT_DURATION)
        return self._current

    def set_emotion(self, emotion: str, duration: float = 0.0, source: str = "internal") -> str:
        """给核心层的事件处理器设置一个短暂情绪。"""
        self._set(emotion, source, duration)
        return self._current

    def on_text(self, text: str, responder=None) -> tuple[str, str]:
        """本地关键词聊天：先按原状态机更新 24 情绪，再交给数据驱动响应引擎回复。

        ``responder`` 可选，签名为 ``responder(emotion_name, text) -> str``；
        实际引擎通过它接入带上下文/个体风格的响应器。未提供时调用
        ``core.response_engine.generate_reply`` 生成一条离线回复。
        旧的固定 ``REPLIES`` 只保留作兼容常量，不再在这里随机抽取。
        """
        if not isinstance(text, str) or not text.strip():
            return self._current, ""
        text = text.strip()
        matched = match_text(text)
        if matched is None:
            # 没命中词库也要有表情：疑问给 anticipation，其余给 trust。
            self._set(listening_emotion(text), "text", LISTEN_DURATION)
        elif matched == "love":
            self._set("love", "text", self.LOVE_DURATION)
        else:
            self._set(matched, "text", self.TEXT_DURATION)
        reply = ""
        if callable(responder):
            try:
                candidate = responder(self._current, text)
                reply = candidate if isinstance(candidate, str) else ""
            except Exception:
                reply = ""
        else:
            try:
                from .response_engine import generate_reply

                reply = generate_reply(text, emotion=self._current)
            except Exception:
                reply = ""
        if not reply.strip():
            # 极端的内部异常兜底：不联网、不随机，取该情绪的第一条兼容短句。
            reply = REPLIES.get(self._current, REPLIES["normal"])[0]
        return self._current, reply

    # ---------------- 内部 ----------------
    def _set(self, emotion: str, source: str, duration: float = 0.0) -> bool:
        if emotion not in EMOTIONS:
            return False
        if not isinstance(duration, (int, float)) or duration != duration or duration < 0:
            duration = 0.0
        if emotion == "normal":
            if self._current == "normal":
                self._remaining = 0.0
                return False
            self._current = "normal"
            self._source = "system"
            self._remaining = 0.0
            self._record("normal")
            return True
        if emotion == self._current:
            if duration > 0:
                self._remaining = max(self._remaining, float(duration))
            return False
        self._current = emotion
        self._source = source
        self._remaining = float(duration)
        self._record(emotion)
        return True

    def _record(self, emotion: str) -> None:
        if not self._history or self._history[-1] != emotion:
            self._history.append(emotion)
            if len(self._history) > self.HISTORY_LIMIT:
                del self._history[: len(self._history) - self.HISTORY_LIMIT]


def _self_test() -> None:
    """最小自测：枚举、关键词、事件反应、无时间驱动的缺席惩罚。"""
    import sys

    assert len(EMOTIONS) == 24 and len(set(EMOTIONS)) == 24
    assert canonical_emotion("calm") == "normal"
    assert canonical_emotion("未知") == "normal"

    engine = EmotionEngine()
    assert engine.on_text("你好可爱呀")[0] == "happy"
    assert engine.on_text("滚开")[0] == "angry"
    assert engine.on_text("我爱你")[0] == "love"
    assert engine.tick(9999.0) or True
    assert engine.current() == "normal"

    engine = EmotionEngine()
    engine.tick(100000.0)
    assert engine.current() == "normal", "长时间无操作不应自动变负面"
    assert engine.on_interaction("click_left") == "happy"
    engine.tick(4.0)
    assert engine.current() == "normal"
    assert engine.on_interaction("drag_start") == "surprised"
    assert engine.on_interaction("hover_leave") == "normal"
    assert engine.on_interaction("night_idle") == "tender"

    engine = EmotionEngine()
    engine.restore("love")
    assert engine.current() == "love" and engine.storage_name() == "love"
    assert engine.restore("calm") == "normal" and engine.storage_name() == "calm"

    gui_modules = [name for name in sys.modules if name.split(".")[0] in
                   ("PySide6", "PyQt5", "PyQt6", "tkinter")]
    assert gui_modules == []
    print("emotion self-test ok")


if __name__ == "__main__":
    _self_test()
