# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""存档读写：settings.json（设备本地）与 pet_save.json（宠物本体）分离。

- 两个文件都带 ``save_version``（当前为 3）；缺失/非法字段用默认值容错。
- 旧版（v1/v2）宠物存档会在读取时自动迁移到 v3：保留全部旧进度，
  补齐灵石经济、道具库存/购买记录、对话消息、响应上下文、键鼠同步设置等字段。
- 写入统一使用临时文件 + os.replace 的原子写，避免写入中途崩溃导致存档损坏。
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import appearance
from .dialogue import normalize_dialogue_state
from .intimacy import default_intimacy_stats, quantize_intimacy
from .keymouse import normalize_keymouse_settings
from .life import (
    INITIAL_HEALTH,
    INITIAL_HEALTH_MAX,
    INITIAL_REVIVE_COINS,
    MAX_REVIVE_COUNT,
    STATUSES,
    STATUS_DYING,
    STATUS_FAKEDEAD,
    STATUS_GRAVE,
    STATUS_HEALTHY,
)
from .records import (
    MAX_MOOD_RECORDS,
    MAX_SPEECH_RECORDS,
    MAX_TRAJECTORY_RECORDS,
)
from .rules import RULE_TEXTS
from .response_engine import normalize_response_state
from .shop import (
    normalize_economy_state,
    normalize_inventory_state,
    normalize_purchases_state,
)

SAVE_VERSION: int = 3
SETTINGS_FILENAME: str = "settings.json"
PET_SAVE_FILENAME: str = "pet_save.json"

WINDOW_MIN_SIZE = 80
WINDOW_MAX_SIZE = 600
DEFAULT_WINDOW = {"width": 200, "height": 200, "x": 100, "y": 100}

INTERACTION_LEVELS = ("quiet", "medium", "high")
DEFAULT_INTERACTION_LEVEL = "medium"

# 角色形态由 UI 渲染层定义；存档层只校验这些稳定标识，用于设备本地记住上次选择。
# 白狼（生物形态）已下线，旧存档里的 "wolf" 会被视为非法并回到默认形态。
SETTINGS_FORMS = ("human", "chibi")
# 音色显示名从“我的声音”改为“序列1-阳子”；旧 settings 里的名称读取时迁移。
VOICE_PROFILE_NAME_ALIASES = {"我的声音": "序列1-阳子"}


def _as_int(value, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _as_float(value, default: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number:  # NaN
        return default
    return number


def _as_str(value, default: str) -> str:
    return value if isinstance(value, str) and value.strip() else default


def _as_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    return default


def _clamp(value, minimum, maximum):
    return max(minimum, min(value, maximum))


def default_settings() -> dict:
    """settings.json 的默认结构（设备本地，不随宠物迁移）。"""
    return {
        "save_version": SAVE_VERSION,
        "window": dict(DEFAULT_WINDOW),
    }


def default_pet_save() -> dict:
    """pet_save.json 的默认结构（v3）。"""
    return {
        "save_version": SAVE_VERSION,
        "growth": {
            "age": 0.0,
            "stage": "young",
            "birth_time": 0,
            "interaction_count": 0,
        },
        "emotion": {
            "current": "calm",
            "pad": [0.0, 0.0, 0.0],
        },
        "intimacy": {
            "current": 30.0,
            "max_ever": 30.0,
        },
        "intimacy_stats": default_intimacy_stats(),
        "life": {
            "health": INITIAL_HEALTH,
            "health_max": INITIAL_HEALTH_MAX,
            "revive_coins": INITIAL_REVIVE_COINS,
            "revive_count": 0,
            "status": STATUS_HEALTHY,
            "last_check_time": 0,
            "last_late_night_day": 0,
        },
        "language": {
            "tone_weights": {
                "gentle": 1.0,
                "playful": 1.0,
                "calm": 1.0,
            },
        },
        "appearance": {
            "skin": "default",
            "mode": "idle",
            "headwear": "none",
            "accessory": "none",
            "species": "cat",
        },
        "lease": {
            "pet_id": "",
            "device_id": "",
            "expire_at": 0,
        },
        "records": {
            "mood": [],
            "speech": [],
            "trajectory": [],
        },
        "rules": {
            "unlocked": [],
        },
        "economy": normalize_economy_state({}),
        "inventory": normalize_inventory_state({}, default_skin="default"),
        "purchases": [],
        "dialogue": normalize_dialogue_state({}),
        "response": normalize_response_state({}),
        "keymouse": normalize_keymouse_settings({}),
    }


def normalize_settings(raw) -> dict:
    """合并默认值并做范围容错；兼容旧版顶层 width/height 的 settings。"""
    source = raw if isinstance(raw, dict) else {}
    result = default_settings()
    result["save_version"] = SAVE_VERSION

    window_raw = source.get("window")
    if isinstance(window_raw, dict):
        window = window_raw
    elif any(key in source for key in ("width", "height")):
        window = {key: source.get(key) for key in ("width", "height")}
    else:
        window = {}

    width = _clamp(_as_int(window.get("width"), 200), WINDOW_MIN_SIZE, WINDOW_MAX_SIZE)
    height = _clamp(_as_int(window.get("height"), 200), WINDOW_MIN_SIZE, WINDOW_MAX_SIZE)
    x = _as_int(window.get("x"), 100)
    y = _as_int(window.get("y"), 100)
    result["window"] = {"width": width, "height": height, "x": x, "y": y}

    interaction_raw = source.get("interaction")
    if isinstance(interaction_raw, dict):
        level = interaction_raw.get("intensity")
        if level in INTERACTION_LEVELS:
            # 设备本地的可选扩展：互动强度（不进入 pet_save.json）。
            result["interaction"] = {"intensity": level}
    keyboard_raw = source.get("keyboard")
    if isinstance(keyboard_raw, dict) and isinstance(keyboard_raw.get("visible"), bool):
        # 设备本地的可选呈现偏好：是否显示纯代码键盘道具。
        # 默认结构不包含此键；缺席时由引擎让键盘显示状态跟随键鼠同步总开关。
        result["keyboard"] = {"visible": keyboard_raw["visible"]}
    form_raw = source.get("form")
    if isinstance(form_raw, str) and form_raw in SETTINGS_FORMS:
        # 设备本地记住上次形态；默认结构不含此键，缺席时由 UI 回退其默认形态。
        result["form"] = form_raw
    # 本地模型与语音回复的开关/音色/热键也是设备本地偏好。它们由 ui 层写入，
    # 必须在这里保留；否则 save_settings() 归一化时会静默丢掉，重启又回默认值。
    chat_raw = source.get("chat")
    if isinstance(chat_raw, dict) and isinstance(chat_raw.get("local_model"), bool):
        result["chat"] = {"local_model": chat_raw["local_model"]}
    voice_raw = source.get("voice")
    if isinstance(voice_raw, dict):
        voice = {}
        if isinstance(voice_raw.get("reply"), bool):
            voice["reply"] = voice_raw["reply"]
        profile = voice_raw.get("profile")
        if isinstance(profile, str) and profile.strip():
            profile = profile.strip()
            voice["profile"] = VOICE_PROFILE_NAME_ALIASES.get(profile, profile)
        hotkey = voice_raw.get("hotkey")
        if isinstance(hotkey, str):
            hotkey = hotkey.strip().upper()
            if (
                hotkey.startswith("F")
                and hotkey[1:].isdigit()
                and hotkey[1:] == str(int(hotkey[1:]))
            ):
                if 1 <= int(hotkey[1:]) <= 12:
                    voice["hotkey"] = hotkey
        if voice:
            result["voice"] = voice
    guide_raw = source.get("guide")
    if isinstance(guide_raw, dict) and isinstance(guide_raw.get("seen"), bool):
        result["guide"] = {"seen": guide_raw["seen"]}
    return result


def _normalize_intimacy_stats(raw_stats) -> dict:
    result = default_intimacy_stats()
    source = raw_stats if isinstance(raw_stats, dict) else {}
    for key, default_value in result.items():
        if key not in source:
            continue
        if isinstance(default_value, bool):
            result[key] = _as_bool(source[key], default_value)
        elif isinstance(default_value, int):
            result[key] = max(0, _as_int(source[key], default_value))
        else:
            result[key] = source[key]
    return result


def _normalize_records(raw_records) -> dict:
    source = raw_records if isinstance(raw_records, dict) else {}
    mood: list[dict] = []
    for item in source.get("mood", []) if isinstance(source.get("mood"), list) else []:
        if not isinstance(item, dict):
            continue
        emotion = item.get("emotion")
        if isinstance(emotion, str) and emotion.strip():
            mood.append({"time": max(0, _as_int(item.get("time"), 0)), "emotion": emotion})
    speech: list[dict] = []
    for item in source.get("speech", []) if isinstance(source.get("speech"), list) else []:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if isinstance(text, str) and text.strip():
            speech.append({"time": max(0, _as_int(item.get("time"), 0)), "text": text})
    trajectory: list[dict] = []
    for item in source.get("trajectory", []) if isinstance(source.get("trajectory"), list) else []:
        if not isinstance(item, dict):
            continue
        trajectory.append({
            "time": max(0, _as_int(item.get("time"), 0)),
            "x": _as_int(item.get("x"), 0),
            "y": _as_int(item.get("y"), 0),
        })
    return {
        "mood": mood[-MAX_MOOD_RECORDS:],
        "speech": speech[-MAX_SPEECH_RECORDS:],
        "trajectory": trajectory[-MAX_TRAJECTORY_RECORDS:],
    }


def _normalize_rules(raw_rules, source_version: int, life: dict) -> list[str]:
    source = raw_rules if isinstance(raw_rules, dict) else {}
    unlocked: list[str] = []
    raw_unlocked = source.get("unlocked")
    candidates: list = []
    if isinstance(raw_unlocked, (list, tuple)):
        candidates.extend(raw_unlocked)

    # v1 -> v2 迁移：旧存档没有规则图鉴，根据已有生命状态补齐已触发规则。
    if source_version < 2:
        status = life.get("status")
        revive_count = _as_int(life.get("revive_count"), 0)
        health_max = _as_int(life.get("health_max"), INITIAL_HEALTH_MAX)
        revive_coins = _as_int(life.get("revive_coins"), INITIAL_REVIVE_COINS)
        if status in (STATUS_DYING, STATUS_FAKEDEAD, STATUS_GRAVE):
            candidates.append("life_dying")
        if status in (STATUS_FAKEDEAD, STATUS_GRAVE):
            candidates.append("life_fakedead")
        if status == STATUS_GRAVE:
            candidates.append("life_grave")
        if revive_count > 0 or health_max < INITIAL_HEALTH_MAX:
            candidates.extend(("life_revive", "life_recover_hourly"))
        if status == STATUS_FAKEDEAD and revive_coins <= 0:
            candidates.append("revive_coin_free")

    for rule_id in candidates:
        if isinstance(rule_id, str) and rule_id in RULE_TEXTS and rule_id not in unlocked:
            unlocked.append(rule_id)
    return unlocked


def normalize_pet_save(raw) -> dict:
    """补全缺失字段、做类型容错，并执行 v1/v2 -> v3 迁移。"""
    source = raw if isinstance(raw, dict) else {}
    source_version = max(1, _as_int(source.get("save_version"), 1))
    result = default_pet_save()
    result["save_version"] = SAVE_VERSION

    growth_raw = source.get("growth") if isinstance(source.get("growth"), dict) else {}
    result["growth"] = {
        "age": max(0.0, _as_float(growth_raw.get("age"), 0.0)),
        "stage": _as_str(growth_raw.get("stage"), "young"),
        "birth_time": max(0, _as_int(growth_raw.get("birth_time"), 0)),
        "interaction_count": max(0, _as_int(growth_raw.get("interaction_count"), 0)),
    }

    emotion_raw = source.get("emotion") if isinstance(source.get("emotion"), dict) else {}
    pad_raw = emotion_raw.get("pad")
    pad = list(pad_raw) if isinstance(pad_raw, (list, tuple)) and len(pad_raw) >= 3 else [0.0, 0.0, 0.0]
    pad = [_as_float(pad[index], 0.0) for index in range(3)]
    result["emotion"] = {
        "current": _as_str(emotion_raw.get("current"), "calm"),
        "pad": pad,
    }

    intimacy_raw = source.get("intimacy") if isinstance(source.get("intimacy"), dict) else {}
    # 新存档默认亲密度 30；只给 current 时 max_ever 跟随当前值。
    default_intimacy = default_pet_save()["intimacy"]
    current = quantize_intimacy(intimacy_raw.get("current", default_intimacy["current"]))
    max_ever = quantize_intimacy(intimacy_raw.get("max_ever", current))
    if max_ever < current:
        max_ever = current
    result["intimacy"] = {"current": current, "max_ever": max_ever}

    life_raw = source.get("life") if isinstance(source.get("life"), dict) else {}
    health_max = _clamp(_as_int(life_raw.get("health_max"), INITIAL_HEALTH_MAX), 0, 100)
    health = _clamp(_as_int(life_raw.get("health"), INITIAL_HEALTH), 0, health_max)
    status = life_raw.get("status")
    if status not in STATUSES:
        status = STATUS_HEALTHY
    result["life"] = {
        "health": health,
        "health_max": health_max,
        "revive_coins": max(0, _as_int(life_raw.get("revive_coins"), INITIAL_REVIVE_COINS)),
        "revive_count": _clamp(_as_int(life_raw.get("revive_count"), 0), 0, MAX_REVIVE_COUNT),
        "status": status,
        "last_check_time": max(0, _as_int(life_raw.get("last_check_time"), 0)),
        "last_late_night_day": max(0, _as_int(life_raw.get("last_late_night_day"), 0)),
    }

    stats = _normalize_intimacy_stats(source.get("intimacy_stats"))
    # v1 没有时间锚点：沿用旧存档的生命 last_check_time 作为未使用计时起点。
    if source_version < 2 and stats.get("last_use_time", 0) <= 0:
        stats["last_use_time"] = result["life"]["last_check_time"]
    result["intimacy_stats"] = stats

    language_raw = source.get("language") if isinstance(source.get("language"), dict) else {}
    tones_raw = language_raw.get("tone_weights")
    tones_raw = tones_raw if isinstance(tones_raw, dict) else {}
    result["language"] = {
        "tone_weights": {
            "gentle": _as_float(tones_raw.get("gentle"), 1.0),
            "playful": _as_float(tones_raw.get("playful"), 1.0),
            "calm": _as_float(tones_raw.get("calm"), 1.0),
        }
    }

    appearance_raw = source.get("appearance") if isinstance(source.get("appearance"), dict) else {}
    skin_value = appearance_raw.get("skin")
    if not isinstance(skin_value, str) or not appearance.skin_exists(skin_value):
        skin_value = "default"
    species_value = appearance_raw.get("species")
    if not isinstance(species_value, str) or not species_value.strip():
        species_value = "cat"
    species_value = species_value.strip()[:32]

    raw_inventory = source.get("inventory") if isinstance(source.get("inventory"), dict) else {}
    inventory = normalize_inventory_state(raw_inventory, default_skin=skin_value)
    result["inventory"] = inventory
    result["appearance"] = {
        "skin": inventory["equipped"]["skin"],
        "mode": _as_str(appearance_raw.get("mode"), "idle"),
        "headwear": inventory["equipped"]["headwear"],
        "accessory": inventory["equipped"]["accessory"],
        "species": species_value,
    }

    lease_raw = source.get("lease") if isinstance(source.get("lease"), dict) else {}
    result["lease"] = {
        "pet_id": _as_str(lease_raw.get("pet_id"), ""),
        "device_id": _as_str(lease_raw.get("device_id"), ""),
        "expire_at": max(0, _as_int(lease_raw.get("expire_at"), 0)),
    }

    result["records"] = _normalize_records(source.get("records"))
    result["rules"] = {
        "unlocked": _normalize_rules(source.get("rules"), source_version, result["life"]),
    }
    # v2 -> v3：以下字段缺失/脏数据时回退默认值；已有值按类型与范围容错保留。
    result["economy"] = normalize_economy_state(source.get("economy"))
    result["purchases"] = normalize_purchases_state(source.get("purchases"))
    result["dialogue"] = normalize_dialogue_state(source.get("dialogue"))
    result["response"] = normalize_response_state(source.get("response"))
    result["keymouse"] = normalize_keymouse_settings(source.get("keymouse"))
    return result


def _read_json(path) -> object:
    """读取 JSON 文件；文件缺失/损坏/非 JSON 时返回 None。"""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
        return json.loads(text)
    except (OSError, ValueError, TypeError):
        return None


def load_settings(path) -> dict:
    return normalize_settings(_read_json(path))


def load_pet_save(path) -> dict:
    return normalize_pet_save(_read_json(path))


def atomic_write_json(path, data) -> bool:
    """原子写 JSON：同目录临时文件 → fsync → os.replace。

    Returns:
        bool: 成功 True；失败 False（原文件保持不变，临时文件清理）。
    """
    target = Path(path)
    temp_name = ""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=target.name + ".",
            suffix=".tmp",
            dir=str(target.parent),
        )
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
        temp_name = ""
        return True
    except (OSError, TypeError, ValueError):
        return False
    finally:
        if temp_name:
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def save_settings(path, data) -> bool:
    return atomic_write_json(path, normalize_settings(data))


def save_pet_save(path, data) -> bool:
    return atomic_write_json(path, normalize_pet_save(data))


def _self_test() -> None:
    """最小自测：结构、容错、分离、v1 迁移、原子写。"""
    import tempfile as _tempfile
    from unittest import mock

    settings = default_settings()
    assert settings["save_version"] == 3
    assert settings["window"] == {"width": 200, "height": 200, "x": 100, "y": 100}
    pet = default_pet_save()
    assert pet["save_version"] == 3
    assert pet["intimacy"] == {"current": 30.0, "max_ever": 30.0}
    assert pet["rules"] == {"unlocked": []}
    assert pet["records"] == {"mood": [], "speech": [], "trajectory": []}

    # v1 -> v3 迁移：亲密度 208 钳制为 100，浮点化，新增字段补齐
    old = {
        "save_version": 1,
        "intimacy": {"current": 208, "max_ever": 208},
        "life": {
            "health": 40, "health_max": 80, "revive_coins": 2,
            "revive_count": 1, "status": "healthy", "last_check_time": 123456,
        },
    }
    migrated = normalize_pet_save(old)
    assert migrated["save_version"] == 3
    assert migrated["intimacy"] == {"current": 100.0, "max_ever": 100.0}
    assert migrated["intimacy_stats"]["last_use_time"] == 123456
    assert "life_revive" in migrated["rules"]["unlocked"]
    assert migrated["records"] == {"mood": [], "speech": [], "trajectory": []}

    # 容错：缺字段、非法类型
    assert normalize_pet_save({"life": {"health": "bad"}})["life"]["health"] == 100
    partial = normalize_pet_save({"intimacy": {"current": 5, "max_ever": 1}})
    assert partial["intimacy"] == {"current": 5.0, "max_ever": 5.0}
    old_settings = normalize_settings({"width": 240, "height": 260})
    assert old_settings["window"]["width"] == 240
    assert old_settings["save_version"] == 3
    assert "interaction" not in old_settings

    with _tempfile.TemporaryDirectory(prefix="pet_storage_") as tmp:
        root = Path(tmp)
        pet_path = root / "pet_save.json"
        settings_path = root / "settings.json"

        assert load_pet_save(pet_path) == default_pet_save()
        assert save_pet_save(pet_path, {}) is True
        assert load_pet_save(pet_path) == default_pet_save()
        assert save_settings(settings_path, {"interaction": {"intensity": "high"}}) is True
        loaded = load_settings(settings_path)
        assert loaded["interaction"]["intensity"] == "high"
        assert loaded["window"]["width"] == 200

        # 原子写失败：原文件内容保持不变，不残留 .tmp
        pet_path.write_text(json.dumps({"save_version": 2, "life": {"health": 33}}), encoding="utf-8")
        before = pet_path.read_text(encoding="utf-8")
        with mock.patch("core.storage.os.replace", side_effect=OSError("disk full")):
            assert atomic_write_json(pet_path, {"save_version": 2, "life": {"health": 1}}) is False
        assert pet_path.read_text(encoding="utf-8") == before
        assert not list(root.glob("*.tmp"))

        # 损坏 JSON 不抛异常
        pet_path.write_text("{not json", encoding="utf-8")
        assert load_pet_save(pet_path) == default_pet_save()

        print("storage self-test ok")


if __name__ == "__main__":
    _self_test()
