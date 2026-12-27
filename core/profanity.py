# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本地脏话/不善关键词判定（不联网、不引入第三方词库）。

规则：输入文本只要包含任一关键词即视为命中；单字敏感词要求中文边界，
避免“滚动/愚蠢”等误伤。词库规则可由后续版本扩充，但始终为本地常量。
"""
from __future__ import annotations

import re

PROFANITY_KEYWORDS: tuple[str, ...] = (
    "滚开",
    "滚蛋",
    "滚",
    "闭嘴",
    "笨蛋",
    "讨厌",
    "烦人",
    "坏蛋",
    "傻瓜",
    "蠢",
    "废物",
    "垃圾",
    "白痴",
    "智障",
    "恶心",
    "低俗",
    "猥琐",
    "油腻",
    "打你",
    "揍你",
    "威胁",
    "吓唬",
    "都怪你",
    "怪你",
)

# 这些单字词需要中文边界，避免“滚动”“愚蠢”等误判。
_BOUNDARY_KEYWORDS: frozenset[str] = frozenset({"滚", "蠢"})


def _keyword_hit(text: str, keyword: str) -> bool:
    if keyword in _BOUNDARY_KEYWORDS:
        pattern = r"(?<![\u4e00-\u9fff])" + re.escape(keyword) + r"(?![\u4e00-\u9fff])"
        return re.search(pattern, text) is not None
    return keyword in text


def contains_profanity(text) -> bool:
    """返回文本是否命中本地脏话/不善关键词。非字符串/空文本返回 False。"""
    if not isinstance(text, str) or not text.strip():
        return False
    stripped = text.strip()
    for keyword in PROFANITY_KEYWORDS:
        if _keyword_hit(stripped, keyword):
            return True
    return False


def _self_test() -> None:
    assert contains_profanity("滚开") is True
    assert contains_profanity("你真笨蛋白痴") is True
    assert contains_profanity("滚动鼠标") is False
    assert contains_profanity("愚蠢") is False
    assert contains_profanity("今天天气不错") is False
    assert contains_profanity("") is False
    assert contains_profanity(None) is False
    print("profanity self-test ok")


if __name__ == "__main__":
    _self_test()
