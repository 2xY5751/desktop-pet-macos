# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""接口适配层：统一封装 core 的 5 个固定接口、扩展接口与存档工具。

本版已移除 mock 降级（图片假核心不再存在）；core 缺失时直接暴露导入错误。
ui 其余模块只 from ui import core_adapter，不直接 import core。
"""
from __future__ import annotations

import copy

import core as _core
from core import pet_interface as _pet_interface
from core import rules as _rules
from core import storage as _storage
from ui import interface as iface

# 5 个固定接口（签名和返回字段不变）
pet_init = _core.pet_init
pet_update = _core.pet_update
pet_input = _core.pet_input
pet_set_skin = _core.pet_set_skin
pet_get_skin_list = _core.pet_get_skin_list

# 扩展接口
pet_get_scene = _pet_interface.pet_get_scene
pet_get_view_state = _pet_interface.pet_get_view_state
pet_flush = _pet_interface.pet_flush
pet_shutdown = _pet_interface.pet_shutdown

# 存档/设置工具（设备本地 settings.json + 宠物 pet_save.json）
load_settings = _storage.load_settings
save_settings = _storage.save_settings
default_settings = _storage.default_settings
SAVE_VERSION = _storage.SAVE_VERSION


def backend() -> str:
    """当前后端名；保留接口，本版恒为 core。"""
    return "core"


def _build_default_ui_state() -> dict:
    """未初始化时的完整面板只读状态（含 v3 的商店/对话/键鼠等段）。"""
    try:
        state = _pet_interface._default_view_state()
        if isinstance(state, dict):
            return copy.deepcopy(state)
    except Exception:
        pass
    # 极端防御：即便核心默认值构造失败，也给出不会崩溃的最小结构。
    return {
        "emotion": "normal",
        "emotion_remaining": 0.0,
        "emotion_source": "system",
        "intimacy": {"current": 0.0, "max_ever": 0.0},
        "intimacy_stats": {},
        "life": {"health": 100, "health_max": 100, "revive_coins": 0, "status": "healthy"},
        "growth": {"interaction_count": 0},
        "appearance": {
            "skin": "default", "label": "默认", "mode": "idle",
            "headwear": "none", "accessory": "none", "species": "cat",
        },
        "intensity": "medium",
        "interaction_mode": "idle",
        "pet_id": "",
        "save_version": 3,
        "rules": [
            {"id": rule["id"], "text": "", "unlocked": False} for rule in _rules.RULES
        ],
        "records": {"mood": [], "speech": [], "trajectory": []},
        "dialogue": {"messages": []},
        "response": {},
        "keymouse": {"enabled": False, "privacy_mode": True, "last_key": ""},
        "shop": {
            "balance": 0, "currency": "灵石", "catalog": [], "owned": {},
            "equipped": {"skin": "default", "headwear": "none", "accessory": "none"},
            "categories": [], "notice": "", "notice_kind": "",
        },
        "inventory": {"owned": {}, "equipped": {}, "active_effects": []},
        "economy": {},
        "purchases": [],
    }


_DEFAULT_UI_STATE = _build_default_ui_state()
DEFAULT_UI_STATE = _DEFAULT_UI_STATE


def default_ui_state() -> dict:
    return copy.deepcopy(_DEFAULT_UI_STATE)


def _merge_state(default: dict, state: dict) -> dict:
    merged = copy.deepcopy(default)
    for key, value in state.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            nested = copy.deepcopy(merged[key])
            nested.update(value)
            merged[key] = nested
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def pet_get_ui_state() -> dict:
    """控制面板只读状态快照；读取失败时返回安全默认值。"""
    try:
        state = pet_get_view_state()
        if isinstance(state, dict):
            return _merge_state(_DEFAULT_UI_STATE, state)
    except Exception:
        pass
    return default_ui_state()
