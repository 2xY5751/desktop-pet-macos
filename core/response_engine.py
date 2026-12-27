# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""数据驱动的本地响应引擎：纯离线、零大模型、零网络。

流程：
1. ``classify_intent`` 用 ``response_data`` 中的正则与同义词识别意图，未命中为 fallback；
2. ``choose_style`` 按个体 ``language.tone_weights``、当前情绪、亲密度选择温柔/活泼/安静；
3. 用「情绪语气组 × 意图」套模板，再组合 发语词/称呼/核心内容/语气尾词 槽位；
4. 维护最近已说队列做短期去重，保存上一轮内容用于引用、承接和反问；
5. 未命中时在 歪头/撒娇/反问/转移话题 四类自然反应中按情绪与亲密度加权选择。

本模块只读写传入的普通 dict，不依赖 GUI，也不依赖具体宠物物种。
"""
from __future__ import annotations

import random
import re
import time

from .response_data import (
    ADDRESS_TIERS,
    CORES,
    EMOTIONS,
    EMOTION_TONE_GROUP,
    FALLBACK_BASE_WEIGHTS,
    FALLBACK_CATEGORIES,
    FALLBACK_EMOTION_BONUS,
    FALLBACK_INTIMACY_BONUS,
    FALLBACK_LABELS,
    FALLBACK_TEMPLATES,
    FALLBACK_TEMPLATES_NO_CONTEXT,
    FOLLOWUP_CORES,
    FOLLOWUP_PATTERNS,
    GROUP_TEMPLATES,
    IDENTITY_INNER_CORES,
    IDENTITY_INNER_HINTS,
    INTENT_GROUP_TEMPLATES,
    INTENT_TONE_OVERRIDES,
    INTENTS,
    INTENT_ORDER,
    LEADS,
    NO_QUESTION_INTENTS,
    SWEET_ADDRESSES,
    STYLES,
    TAILS,
    TEMPLATES,
)

MAX_RECENT_REPLIES: int = 40
MAX_TEXT_LENGTH: int = 500
RECENT_REPLY_LIMIT: int = MAX_RECENT_REPLIES
EXCERPT_LIMIT: int = 24
# 问句结尾在正常意图里的抽样权重（陈述句尾词权重为 1.0），确保“默认陈述句”。
QUESTION_WEIGHT: float = 0.08

# 紧贴在肯定词前面的否定 cue（可夹程度副词/判断词）：用来避免“不想你”命中喜欢、
# “你不笨”命中嘲讽、“别难过”命中抱怨。只在同一分句内、且紧邻匹配片段时生效，
# 所以“不是，你是人工智障吗”前半句的“不是”不会妨碍后半句命中嘲讽。
_NEGATION_TAIL_RE = re.compile(
    r"(?:不|没|没有|别|未|非|莫|勿|无|并不|绝不|毫不|算不上|谈不上|不算|不太|不怎么|没那么|不是|不算是)"
    r"(?:是|会|算|太|很|真|怎么|那么|这么|够|要|该|能)?$"
)
_CLAUSE_BREAKS = "，,。.！!？?；;：:\n\r\t "
_QUESTION_RE = re.compile(r"[?？]|[吗嘛][。.!！~～…\s]*$")


def default_response_state() -> dict:
    """存档 ``response`` 段的默认值（响应引擎上下文）。"""
    return {
        "turn_count": 0,
        "last_intent": "",
        "last_user_text": "",
        "last_reply": "",
        "last_style": "",
        "last_emotion": "",
        "recent_replies": [],
    }


def normalize_response_state(raw) -> dict:
    """补齐响应上下文并做类型/长度容错，保留可用的历史上下文。"""
    source = raw if isinstance(raw, dict) else {}
    result = default_response_state()
    for key in ("turn_count",):
        value = source.get(key, 0)
        if isinstance(value, bool):
            value = 0
        try:
            result[key] = max(0, int(value))
        except (TypeError, ValueError, OverflowError):
            result[key] = 0
    for key in ("last_intent", "last_user_text", "last_reply", "last_style", "last_emotion"):
        value = source.get(key, "")
        if isinstance(value, str):
            result[key] = value.strip()[:MAX_TEXT_LENGTH]
    if result["last_intent"] not in INTENTS:
        result["last_intent"] = ""
    if result["last_style"] not in STYLES:
        result["last_style"] = ""
    if result["last_emotion"] not in EMOTIONS:
        result["last_emotion"] = ""
    recent_raw = source.get("recent_replies")
    recent: list[str] = []
    if isinstance(recent_raw, (list, tuple)):
        for item in recent_raw:
            if isinstance(item, str) and item.strip():
                text = item.strip()[:MAX_TEXT_LENGTH]
                if text not in recent:
                    recent.append(text)
    result["recent_replies"] = recent[-MAX_RECENT_REPLIES:]
    return result


class _SafeDict(dict):
    def __missing__(self, key):  # pragma: no cover - 防御性，格式串来自可信语料
        return "{" + str(key) + "}"


def _clamp_number(value, low, high, default=0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number:
        return default
    return max(low, min(high, number))


def _clean_user_text(text) -> str:
    if not isinstance(text, str):
        return ""
    collapsed = re.sub(r"\s+", " ", text).strip()
    return collapsed[:MAX_TEXT_LENGTH]


def _excerpt(text: str, limit: int = EXCERPT_LIMIT) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    if len(clean) <= limit:
        return clean
    return clean[: max(1, limit - 1)] + "…"


def _negated_before(text: str, start: int) -> bool:
    """匹配片段前面是否紧跟否定词（仅看同一分句内、紧邻的词）。"""
    clause_start = max(text.rfind(ch, 0, start) for ch in _CLAUSE_BREAKS) + 1
    prefix = text[clause_start:start].rstrip()
    if not prefix:
        return False
    return bool(_NEGATION_TAIL_RE.search(prefix))


def _is_question_sentence(text: str) -> bool:
    """粗判一句话是否以问句收尾（问号或句末“吗/嘛”）。"""
    return bool(_QUESTION_RE.search((text or "").strip()))


def _clean_rendered(sentence: str) -> str:
    """清理空称呼/空发语词留下的悬空标点，让“不带称呼直接回答”读起来自然。"""
    text = re.sub(r"\s{2,}", " ", sentence).strip()
    # “（歪头），核心” / “（小声地）！核心” → 括号后直接接核心。
    text = re.sub(r"([）)])\s*[，,、；;：:！!～~]+", r"\1", text)
    # 句首不允许残留逗号/感叹号/波浪号等空槽位留下的标点。
    text = re.sub(r"^[，,、；;：:。.!！?？～~\s]+", "", text)
    # 合并重复标点。
    text = re.sub(r"[，,]{2,}", "，", text)
    text = re.sub(r"([。！？～])[，,]+", r"\1", text)
    text = re.sub(r"[。！？]{2,}", lambda m: m.group(0)[0], text)
    return text.strip()


def time_period(hour: int | None = None) -> str:
    """把 0~23 的小时映射为可引用的时间段槽位。"""
    try:
        value = int(hour)
    except (TypeError, ValueError, OverflowError):
        value = time.localtime().tm_hour
    if 5 <= value < 11:
        return "清晨"
    if 11 <= value < 14:
        return "午间"
    if 14 <= value < 18:
        return "午后"
    if 18 <= value < 23:
        return "晚上"
    return "深夜"


def _compile_patterns(patterns) -> tuple[re.Pattern, ...]:
    compiled: list[re.Pattern] = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern, re.IGNORECASE))
        except re.error:
            continue
    return tuple(compiled)


_COMPILED_INTENTS: dict[str, tuple[re.Pattern, ...]] = {
    key: _compile_patterns(cfg.get("patterns", ())) for key, cfg in INTENTS.items()
}
_FOLLOWUP_REGEX = _compile_patterns(FOLLOWUP_PATTERNS)


def is_followup(text) -> bool:
    clean = _clean_user_text(text)
    if not clean:
        return False
    return any(regex.search(clean) for regex in _FOLLOWUP_REGEX)


def match_intent(text, hour: int | None = None) -> dict:
    """识别意图并返回 ``intent/label/method/matched/score``；未命中返回 fallback。"""
    clean = _clean_user_text(text)
    if not clean:
        cfg = INTENTS["fallback"]
        return {
            "intent": "fallback",
            "label": cfg["label"],
            "method": "empty",
            "matched": "",
            "score": 0,
        }
    lower = clean.lower()
    for intent in INTENT_ORDER:
        if intent == "fallback":
            continue
        cfg = INTENTS[intent]
        found = ""
        method = ""
        score = int(cfg.get("priority", 0))
        for regex in _COMPILED_INTENTS[intent]:
            for hit in regex.finditer(clean):
                if _negated_before(clean, hit.start()):
                    continue
                found = hit.group(0)
                method = "regex"
                break
            if found:
                break
        if not found:
            for keyword in cfg.get("keywords", ()):
                needle = str(keyword).lower()
                if not needle:
                    continue
                position = lower.find(needle)
                while position != -1:
                    if not _negated_before(clean, position):
                        found = keyword
                        method = "keyword"
                        break
                    position = lower.find(needle, position + 1)
                if found:
                    break
        if not found and intent == "late_night" and hour is not None:
            try:
                hour_value = int(hour) % 24
            except (TypeError, ValueError, OverflowError):
                hour_value = 12
            if hour_value >= 23 or hour_value < 5:
                for keyword in cfg.get("night_keywords", ()):
                    position = lower.find(str(keyword).lower())
                    if position != -1 and not _negated_before(clean, position):
                        found = keyword
                        method = "night-keyword"
                        break
        if found:
            return {
                "intent": intent,
                "label": cfg["label"],
                "method": method,
                "matched": found,
                "score": score,
            }
    cfg = INTENTS["fallback"]
    return {"intent": "fallback", "label": cfg["label"], "method": "none", "matched": "", "score": 0}


def classify_intent(text, hour: int | None = None) -> str:
    """返回意图 ID；未命中为 ``fallback``。"""
    return match_intent(text, hour=hour)["intent"]


def style_weights(tone_weights, intimacy, emotion: str = "normal") -> dict[str, float]:
    """个体风格权重：基础权重来自 language.tone_weights，亲密度越高越放松。"""
    source = tone_weights if isinstance(tone_weights, dict) else {}
    base: dict[str, float] = {}
    for style in STYLES:
        value = source.get(style, 1.0)
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            number = 1.0
        if number != number or number < 0:
            number = 1.0 if number != number else 0.0
        base[style] = number
    if sum(base.values()) <= 0:
        base = {style: 1.0 for style in STYLES}

    relax = _clamp_number(intimacy, 0.0, 100.0) / 100.0
    # 低亲密度时更克制；高亲密度时更活泼放松。
    playful_factor = 0.55 + 1.25 * relax
    calm_factor = 1.20 - 0.30 * relax
    gentle_factor = 1.0 + 0.12 * relax
    weights = {
        "gentle": base["gentle"] * gentle_factor,
        "playful": base["playful"] * playful_factor,
        "calm": base["calm"] * calm_factor,
    }

    group = EMOTION_TONE_GROUP.get(emotion, "lively")
    if group == "bright":
        weights["playful"] *= 1.30
        weights["calm"] *= 0.90
    elif group == "warm":
        weights["gentle"] *= 1.20
        weights["playful"] *= 1.10
    elif group == "lively":
        weights["playful"] *= 1.15
    elif group == "low":
        weights["gentle"] *= 1.30
        weights["playful"] *= 0.80
        weights["calm"] *= 1.05
    elif group == "storm":
        weights["calm"] *= 1.15
        weights["playful"] *= 0.75
    elif group == "uneasy":
        weights["gentle"] *= 1.20
        weights["calm"] *= 1.05
    return {style: round(max(0.01, weights[style]), 6) for style in STYLES}


def choose_style(tone_weights, intimacy, emotion: str, rng=None, allowed_styles=None) -> str:
    """按个体风格权重抽取一种语气；传入 rng 可做确定性测试。

    ``allowed_styles`` 可临时收窄可选风格（负面用户情绪时禁用轻佻的 playful）。
    """
    picker = rng if rng is not None else random
    weights = style_weights(tone_weights, intimacy, emotion)
    allowed = tuple(s for s in (allowed_styles or STYLES) if s in STYLES)
    if not allowed:
        allowed = STYLES
    active = {style: max(0.0, weights.get(style, 0.0)) for style in allowed}
    total = sum(active.values())
    if total <= 0:
        active = {style: 1.0 for style in allowed}
        total = float(len(allowed))
    threshold = picker.random() * total
    cumulative = 0.0
    for style in allowed:
        cumulative += active[style]
        if threshold < cumulative:
            return style
    return allowed[-1]


def address_tier(intimacy) -> tuple[int, str, tuple[str, ...]]:
    """按亲密度返回称呼分层；完全不涉及数值披露。"""
    value = _clamp_number(intimacy, 0.0, 100.0)
    chosen = ADDRESS_TIERS[0]
    for tier in ADDRESS_TIERS:
        if value >= tier[0]:
            chosen = tier
    return chosen


def _fill_dynamic(text: str, dynamic: dict[str, str]) -> str:
    if "{" not in text:
        return text
    try:
        return text.format_map(_SafeDict(dynamic))
    except (ValueError, KeyError, IndexError):
        return text


_TRAILING_PARTICLES = "呀呢啦哦吧嘛吗啊"


def _allowed_leads(core_text: str, leads) -> tuple[str, ...]:
    """避免“嗯，嗯，我听见了”这类发语词与核心开头重复的别扭组合。"""
    result = []
    for lead in leads:
        bare = lead.rstrip("，,～~ ")
        if bare and core_text.startswith(bare):
            continue
        result.append(lead)
    return tuple(result) or (("",) if "" in leads else tuple(leads[:1]))


def _allowed_tails(core_text: str, tails) -> tuple[str, ...]:
    """按核心内容结尾挑选可自然衔接的语气尾词，避免“吧吧。”“吗啦！”这类叠词。"""
    stripped = core_text.rstrip()
    if stripped.endswith(("？", "?")):
        return ("……", "～") if any("……" in tail for tail in tails) else ("……",)
    if stripped.endswith("吗"):
        return ("……",)
    if stripped.endswith(tuple(_TRAILING_PARTICLES)):
        allowed = tuple(
            tail for tail in tails
            if tail and tail[0] not in _TRAILING_PARTICLES
        )
        if allowed:
            return allowed
    if stripped.endswith("～"):
        return ("",) if "" in tails else ("！",)
    return tuple(tails)


class ResponseEngine:
    """有状态的本地响应引擎；把上下文直接保存在 ``state``（即存档 response 段）。"""

    def __init__(self, state: dict | None = None, rng=None):
        self.state = state if isinstance(state, dict) else default_response_state()
        self._normalize_state_in_place()
        self.rng = rng if rng is not None else random.Random()
        # 仅运行期记忆：保证连续两次兜底不重复同一类别（不写入存档结构）。
        self._last_fallback_category = ""

    # ---------------- 状态 ----------------
    def _normalize_state_in_place(self) -> None:
        normalized = normalize_response_state(self.state)
        self.state.clear()
        self.state.update(normalized)

    def snapshot(self) -> dict:
        return {
            **{key: self.state.get(key) for key in default_response_state() if key != "recent_replies"},
            "recent_replies": list(self.state.get("recent_replies", [])),
        }

    def clear_context(self) -> None:
        """清空上一轮/近期回复等对话上下文；不改动亲密度、道具或其它状态。"""
        self.state.clear()
        self.state.update(default_response_state())
        self._last_fallback_category = ""

    @property
    def last_intent(self) -> str:
        return str(self.state.get("last_intent", ""))

    @property
    def recent_replies(self) -> list[str]:
        return list(self.state.get("recent_replies", []))

    # ---------------- 主入口 ----------------
    def respond(
        self,
        text,
        *,
        emotion: str = "normal",
        intimacy=0.0,
        tone_weights=None,
        hour: int | None = None,
        interaction_count=0,
    ) -> dict:
        """生成一条回复并更新上下文。

        返回字典字段：``text/intent/intent_label/style/emotion/tone_group/followup/fallback_category``。
        输入为空或非法时返回 ``text == ""``，且不改变上下文。
        """
        clean = _clean_user_text(text)
        if not clean:
            return {
                "text": "", "intent": "", "intent_label": "", "style": "",
                "emotion": "", "tone_group": "", "followup": False, "fallback_category": "",
            }
        emotion_name = emotion if emotion in EMOTIONS else "normal"
        group = EMOTION_TONE_GROUP.get(emotion_name, "lively")
        hour_value = hour
        if hour_value is None:
            hour_value = time.localtime().tm_hour

        previous_intent = str(self.state.get("last_intent", ""))
        previous_reply = str(self.state.get("last_reply", ""))
        previous_excerpt = _excerpt(previous_reply)
        has_previous = bool(previous_excerpt)
        resolved_intent = ""
        followup = False
        if is_followup(clean) and previous_intent in CORES and has_previous:
            resolved_intent = previous_intent
            followup = True
            match = {
                "intent": previous_intent,
                "label": INTENTS[previous_intent]["label"],
                "method": "followup",
                "matched": clean,
                "score": 0,
            }
        else:
            match = match_intent(clean, hour=hour_value)
            resolved_intent = match["intent"]

        # 用户情绪 → 回复语气：嘲讽/质疑走 storm，明显负面/抱怨走 uneasy；
        # 其它意图（平静/友好）仍沿用宠物当前情绪到语气组的原有映射。
        tone_override = INTENT_TONE_OVERRIDES.get(resolved_intent, "")
        group = tone_override or group
        style = choose_style(
            tone_weights, intimacy, emotion_name, self.rng,
            allowed_styles=("gentle", "calm") if tone_override else None,
        )
        tier_threshold, _tier_label, addresses = address_tier(intimacy)
        address_pool = tuple(addresses)
        if tone_override or group in ("low", "storm", "uneasy"):
            neutral = tuple(a for a in address_pool if a not in SWEET_ADDRESSES)
            if neutral:
                address_pool = neutral
        tails = TAILS[group]
        if resolved_intent in NO_QUESTION_INTENTS:
            tails = tuple(
                t for t in tails
                if not _is_question_sentence(t) and not t.startswith(("，", ","))
            )
            # 短而准：这些直答意图用空称呼直接回答，不堆叠甜蜜称呼和发语词。
            address_pool = ("",)
        leads = ("",) if resolved_intent in NO_QUESTION_INTENTS else LEADS[style]
        inner_identity = (
            resolved_intent == "identity_capability"
            and not followup
            and any(hint in clean for hint in IDENTITY_INNER_HINTS)
        )
        dynamic = {
            "时间段": time_period(hour_value),
            "上一轮内容": previous_excerpt,
            "互动次数": str(max(0, self._safe_int(interaction_count))),
            "亲密度称呼": address_pool[0],
        }
        recent_list = list(self.state.get("recent_replies", []))
        recent = set(recent_list)

        fallback_category = ""
        if resolved_intent == "fallback":
            reply, fallback_category = self._render_fallback(
                style=style,
                emotion=emotion_name,
                intimacy=intimacy,
                leads=leads,
                addresses=address_pool,
                tails=tails,
                dynamic=dynamic,
                recent=recent,
                has_previous=has_previous,
            )
        else:
            reply = self._render_intent(
                intent=resolved_intent,
                emotion=emotion_name,
                style=style,
                followup=followup,
                leads=leads,
                addresses=address_pool,
                tails=tails,
                dynamic=dynamic,
                recent=recent,
                group=group,
                cores_override=IDENTITY_INNER_CORES if inner_identity else None,
            )
            if not reply:
                # 极端情况下（最近队列异常大、全部候选都重复）走分层兜底，避免固定复读。
                resolved_intent = "fallback"
                reply, fallback_category = self._render_fallback(
                    style=style,
                    emotion=emotion_name,
                    intimacy=intimacy,
                    leads=leads,
                    addresses=address_pool,
                    tails=tails,
                    dynamic=dynamic,
                    recent=recent,
                    has_previous=has_previous,
                )

        # 更新可持久化的上下文（只保存生成结果与用户输入文本，不保存任何键鼠内容）
        self.state["turn_count"] = self._safe_int(self.state.get("turn_count", 0)) + 1
        self.state["last_intent"] = resolved_intent
        self.state["last_user_text"] = clean
        self.state["last_reply"] = reply[:MAX_TEXT_LENGTH]
        self.state["last_style"] = style
        self.state["last_emotion"] = emotion_name
        updated_recent = [item for item in recent_list if item != reply]
        updated_recent.append(reply)
        self.state["recent_replies"] = updated_recent[-MAX_RECENT_REPLIES:]

        return {
            "text": reply,
            "intent": resolved_intent,
            "intent_label": INTENTS[resolved_intent]["label"],
            "style": style,
            "emotion": emotion_name,
            "tone_group": group,
            "followup": followup,
            "fallback_category": fallback_category,
        }

    # ---------------- 模板组合 ----------------
    def _render_intent(
        self,
        *,
        intent: str,
        emotion: str,
        style: str,
        followup: bool,
        leads,
        addresses,
        tails,
        dynamic: dict[str, str],
        recent: set[str],
        group: str | None = None,
        cores_override=None,
    ) -> str:
        pool = self._template_pool(
            intent, emotion, style, followup, leads, addresses, tails, dynamic,
            group=group, cores_override=cores_override,
        )
        if not pool:
            return ""
        available = [sentence for sentence in pool if sentence not in recent]
        if not available:
            # 最近队列占满时不再重复旧句：清空早期记录中不属于当前上下文的部分。
            recent.clear()
            available = pool
        return self._pick_sentence(available)

    def _template_pool(
        self, intent, emotion, style, followup, leads, addresses, tails, dynamic,
        group: str | None = None,
        cores_override=None,
    ) -> list[str]:
        if group is None:
            templates = (
                TEMPLATES.get(intent, {}).get(emotion)
                or TEMPLATES.get(intent, {}).get("normal", ())
            )
        else:
            templates = INTENT_GROUP_TEMPLATES.get(intent, {}).get(group) or GROUP_TEMPLATES.get(group)
            if not templates:
                templates = (
                    TEMPLATES.get(intent, {}).get(emotion)
                    or TEMPLATES.get(intent, {}).get("normal", ())
                )
        if followup:
            cores = FOLLOWUP_CORES.get(style, ())
        elif cores_override is not None:
            cores = cores_override.get(style, ())
        else:
            cores = CORES.get(intent, {}).get(style, ())
        if not templates or not cores:
            return []
        sentences: list[str] = []
        seen: set[str] = set()
        formatted_cores = [_fill_dynamic(core, dynamic) for core in cores]
        for template in templates:
            for core_text in formatted_cores:
                core_leads = _allowed_leads(core_text, leads)
                core_tails = _allowed_tails(core_text, tails)
                for lead in core_leads:
                    for address in addresses:
                        for tail in core_tails:
                            slot_values = {
                                "发语词": lead,
                                "称呼": address,
                                "核心内容": core_text,
                                "语气尾词": tail,
                            }
                            try:
                                sentence = template.format_map(_SafeDict(slot_values))
                            except (ValueError, KeyError, IndexError):
                                continue
                            sentence = _clean_rendered(sentence)
                            if not sentence or sentence in seen:
                                continue
                            seen.add(sentence)
                            sentences.append(sentence)
        return sentences

    def _pick_sentence(self, candidates: list[str]) -> str:
        """按“陈述句优先、问句低权重”从候选句子中抽样，避免机械反问。"""
        if not candidates:
            return ""
        weights = [
            QUESTION_WEIGHT if _is_question_sentence(sentence) else 1.0
            for sentence in candidates
        ]
        total = sum(weights)
        threshold = self.rng.random() * total
        cumulative = 0.0
        for sentence, weight in zip(candidates, weights):
            cumulative += weight
            if threshold < cumulative:
                return sentence
        return candidates[-1]

    # ---------------- 分层兜底 ----------------
    def fallback_category_weights(self, emotion: str = "normal", intimacy=0.0) -> dict[str, float]:
        """给定情绪与亲密度时四类兜底反应的权重；供测试与调参使用。"""
        group = EMOTION_TONE_GROUP.get(emotion, "lively")
        relax = _clamp_number(intimacy, 0.0, 100.0) / 100.0
        weights: dict[str, float] = {}
        for category in FALLBACK_CATEGORIES:
            value = FALLBACK_BASE_WEIGHTS.get(category, 1.0)
            value += FALLBACK_EMOTION_BONUS.get(group, {}).get(category, 0.0)
            value += FALLBACK_INTIMACY_BONUS.get(category, 0.0) * relax
            weights[category] = round(max(0.02, value), 6)
        return weights

    def _pick_weighted(self, weights: dict[str, float], exclude=()) -> str:
        remaining = [key for key in weights if key not in exclude]
        total = sum(max(0.0, weights[key]) for key in remaining)
        if not remaining or total <= 0:
            return ""
        threshold = self.rng.random() * total
        cumulative = 0.0
        for key in remaining:
            cumulative += max(0.0, weights[key])
            if threshold < cumulative:
                return key
        return remaining[-1]

    def _fallback_pool(
        self, category: str, style: str, emotion: str, leads, addresses, tails, dynamic,
        has_previous: bool = True,
    ) -> list[str]:
        if has_previous:
            phrases = FALLBACK_TEMPLATES.get(category, {}).get(style, ())
        else:
            # 首轮/空上下文：优先使用独立短句，绝不引用不存在的“上一轮内容”。
            phrases = FALLBACK_TEMPLATES_NO_CONTEXT.get(category, {}).get(style, ())
            if not phrases:
                phrases = FALLBACK_TEMPLATES.get(category, {}).get(style, ())
        group = EMOTION_TONE_GROUP.get(emotion, "lively")
        group_tails = TAILS[group]
        sentences: list[str] = []
        seen: set[str] = set()
        for phrase in phrases:
            if not has_previous and "{上一轮内容}" in phrase:
                continue
            base_phrase = phrase.replace("{语气尾词}", "")
            for lead in leads:
                for address in addresses:
                    values = {
                        "发语词": lead,
                        "称呼": address,
                        **dynamic,
                    }
                    try:
                        prefix = base_phrase.format_map(_SafeDict(values))
                    except (ValueError, KeyError, IndexError):
                        continue
                    prefix = re.sub(r"\s{2,}", " ", prefix).strip()
                    for tail in _allowed_tails(prefix, group_tails):
                        sentence = _clean_rendered((prefix + tail).strip())
                        if not sentence or sentence in seen:
                            continue
                        seen.add(sentence)
                        sentences.append(sentence)
        return sentences

    def _render_fallback(
        self, *, style, emotion, intimacy, leads, addresses, tails, dynamic, recent,
        has_previous: bool = True,
    ) -> tuple[str, str]:
        weights = self.fallback_category_weights(emotion, intimacy)
        # 连续两次兜底时禁用上一次的类别，避免“歪头→歪头”的复读。
        last_category = self._last_fallback_category
        tried: list[str] = []
        if self.state.get("last_intent") == "fallback" and last_category in FALLBACK_CATEGORIES:
            tried.append(last_category)
        for _ in range(len(FALLBACK_CATEGORIES)):
            category = self._pick_weighted(weights, exclude=tried)
            if not category:
                break
            tried.append(category)
            pool = self._fallback_pool(
                category, style, emotion, leads, addresses, tails, dynamic,
                has_previous=has_previous,
            )
            available = [sentence for sentence in pool if sentence not in recent]
            if available:
                self._last_fallback_category = category
                return self._pick_sentence(available), category
        # 全部类别都被最近队列覆盖的极端情况：任选一个可用句子，不空回复。
        for category in FALLBACK_CATEGORIES:
            pool = self._fallback_pool(
                category, style, emotion, leads, addresses, tails, dynamic,
                has_previous=has_previous,
            )
            if pool:
                self._last_fallback_category = category
                return self._pick_sentence(pool), category
        self._last_fallback_category = "head_tilt"
        return "（歪了歪头）嗯……我还在认真听呢。", "head_tilt"

    @staticmethod
    def _safe_int(value) -> int:
        if isinstance(value, bool):
            return 0
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return 0


def generate_reply(
    text,
    *,
    emotion: str = "normal",
    intimacy=0.0,
    tone_weights=None,
    hour: int | None = None,
    interaction_count=0,
    rng=None,
) -> str:
    """一次性生成回复的便捷函数（无长期上下文时使用）。"""
    engine = ResponseEngine(rng=rng)
    return engine.respond(
        text,
        emotion=emotion,
        intimacy=intimacy,
        tone_weights=tone_weights,
        hour=hour,
        interaction_count=interaction_count,
    )["text"]


def fallback_category_for(emotion: str, intimacy, rng=None) -> str:
    """按情绪与亲密度抽一个兜底类别，便于界面/测试观察分层策略。"""
    picker = rng if rng is not None else random
    engine = ResponseEngine(rng=picker)
    weights = engine.fallback_category_weights(emotion, intimacy)
    return engine._pick_weighted(weights)


def intent_catalog() -> list[dict]:
    """给 UI/文档用的意图目录（不含语料正文）。"""
    return [
        {"id": intent, "label": INTENTS[intent]["label"], "priority": INTENTS[intent]["priority"]}
        for intent in INTENT_ORDER
    ]


__all__ = [
    "MAX_RECENT_REPLIES",
    "FALLBACK_LABELS",
    "ResponseEngine",
    "classify_intent",
    "match_intent",
    "is_followup",
    "time_period",
    "style_weights",
    "choose_style",
    "address_tier",
    "generate_reply",
    "fallback_category_for",
    "intent_catalog",
    "default_response_state",
    "normalize_response_state",
]
