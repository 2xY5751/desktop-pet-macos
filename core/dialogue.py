# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""持久化对话历史（chat 式气泡的原始消息）。

- 只保存 role（user/pet）、text（原文）、time（Unix 时间戳）；
- 追加式存储并限制最大条数，避免存档无限增长；
- 纯数据模块，不依赖 GUI。时间由调用方传入，便于离线测试。
"""
from __future__ import annotations

import copy

MAX_DIALOGUE_MESSAGES: int = 200
MESSAGE_ROLES: tuple[str, ...] = ("user", "pet")


def default_dialogue_state() -> dict:
    return {"messages": []}


def _as_time(value) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def normalize_dialogue_state(raw) -> dict:
    """校验角色/文本/时间并截断到最近 200 条；脏数据安全跳过。"""
    source = raw if isinstance(raw, dict) else {}
    messages_raw = source.get("messages")
    messages: list[dict] = []
    if isinstance(messages_raw, (list, tuple)):
        for item in messages_raw:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            text = item.get("text")
            if role not in MESSAGE_ROLES:
                continue
            if not isinstance(text, str) or not text.strip():
                continue
            messages.append({
                "role": role,
                "text": text.strip()[:2000],
                "time": _as_time(item.get("time")),
            })
    return {"messages": messages[-MAX_DIALOGUE_MESSAGES:]}


class DialogueHistory:
    """操作存档 ``dialogue`` 段；只修改传入的 save 字典。"""

    def __init__(self, save: dict):
        if not isinstance(save, dict):
            raise TypeError("save 必须是字典")
        section = save.get("dialogue")
        if not isinstance(section, dict):
            save["dialogue"] = default_dialogue_state()
            section = save["dialogue"]
        normalized = normalize_dialogue_state(section)
        section.clear()
        section.update(normalized)
        self._save = save
        self._section = section

    def append(self, role: str, text, time: int) -> bool:
        if role not in MESSAGE_ROLES:
            return False
        if not isinstance(text, str) or not text.strip():
            return False
        messages = self._section["messages"]
        messages.append({"role": role, "text": text.strip()[:2000], "time": _as_time(time)})
        if len(messages) > MAX_DIALOGUE_MESSAGES:
            del messages[: len(messages) - MAX_DIALOGUE_MESSAGES]
        return True

    def messages(self) -> list[dict]:
        return copy.deepcopy(self._section["messages"])

    def clear(self) -> None:
        self._section["messages"] = []

    def remove_indices(self, indices) -> list[dict]:
        """按当前存档顺序删除指定下标的聊天记录，返回被删掉的副本。

        下标来自面板显示的 ``messages`` 列表；非法、布尔值、重复项安静忽略，
        越界不报错。没有删除任何内容时原列表保持不变。
        """
        if not isinstance(indices, (list, tuple, set)):
            return []
        messages = self._section["messages"]
        selected: set[int] = set()
        for value in indices:
            if isinstance(value, bool):
                continue
            try:
                index = int(value)
            except (TypeError, ValueError, OverflowError):
                continue
            if 0 <= index < len(messages):
                selected.add(index)
        if not selected:
            return []
        removed: list[dict] = []
        kept: list[dict] = []
        for index, message in enumerate(messages):
            if index in selected:
                removed.append(copy.deepcopy(message))
            else:
                kept.append(message)
        self._section["messages"] = kept
        return removed

    def __len__(self) -> int:
        return len(self._section["messages"])
