# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""宠物档案记录：心情历史、发言历史、行动轨迹。

三类记录都以列表追加，最多保留最近 N 条（默认 50），防止存档无限膨胀。
时间统一使用 Unix 时间戳（秒）。
"""
from __future__ import annotations

import copy

MAX_MOOD_RECORDS: int = 50
MAX_SPEECH_RECORDS: int = 50
MAX_TRAJECTORY_RECORDS: int = 50


def _as_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _trim(items: list, limit: int) -> None:
    if len(items) > limit:
        del items[: len(items) - limit]


class PetRecords:
    """操作 pet_save 字典中的 records 部分，不负责落盘。"""

    def __init__(self, save: dict):
        if not isinstance(save, dict):
            raise TypeError("save 必须是字典")
        section = save.get("records")
        if not isinstance(section, dict):
            section = {}
            save["records"] = section
        for key in ("mood", "speech", "trajectory"):
            if not isinstance(section.get(key), list):
                section[key] = []
        section["mood"] = [dict(item) for item in section["mood"] if isinstance(item, dict)]
        section["speech"] = [dict(item) for item in section["speech"] if isinstance(item, dict)]
        section["trajectory"] = [
            dict(item) for item in section["trajectory"] if isinstance(item, dict)
        ]
        _trim(section["mood"], MAX_MOOD_RECORDS)
        _trim(section["speech"], MAX_SPEECH_RECORDS)
        _trim(section["trajectory"], MAX_TRAJECTORY_RECORDS)
        self._section = section

    # ---------------- 追加 ----------------
    def add_mood(self, time: int, emotion: str) -> None:
        if not isinstance(emotion, str) or not emotion:
            return
        self._section["mood"].append({"time": _as_int(time), "emotion": emotion})
        _trim(self._section["mood"], MAX_MOOD_RECORDS)

    def add_speech(self, time: int, text: str) -> None:
        if not isinstance(text, str) or not text.strip():
            return
        self._section["speech"].append({"time": _as_int(time), "text": text})
        _trim(self._section["speech"], MAX_SPEECH_RECORDS)

    def clear_speech(self) -> None:
        """删除“说过的话”记录；不影响心情历史和行动轨迹。"""
        self._section["speech"].clear()

    def remove_speech_for_messages(self, messages) -> int:
        """删除与指定宠物聊天记录对应的“说过的话”，返回删掉的条数。

        对话记录与说话记录都带同一个气泡时间和文本；只用文本匹配可能误删
        重复短句，因此还要求时间相差不超过 1 秒。
        """
        if not isinstance(messages, (list, tuple)):
            return 0
        speech = self._section["speech"]
        removed = 0
        for message in messages:
            if not isinstance(message, dict) or message.get("role") != "pet":
                continue
            text = message.get("text")
            try:
                moment = int(message.get("time", 0))
            except (TypeError, ValueError, OverflowError):
                continue
            for index in range(len(speech) - 1, -1, -1):
                record = speech[index]
                if not isinstance(record, dict) or record.get("text") != text:
                    continue
                try:
                    record_time = int(record.get("time", 0))
                except (TypeError, ValueError, OverflowError):
                    continue
                if abs(record_time - moment) <= 1:
                    del speech[index]
                    removed += 1
                    break
        return removed

    def add_trajectory(self, time: int, x, y) -> None:
        try:
            px = int(round(float(x)))
            py = int(round(float(y)))
        except (TypeError, ValueError, OverflowError):
            return
        self._section["trajectory"].append({"time": _as_int(time), "x": px, "y": py})
        _trim(self._section["trajectory"], MAX_TRAJECTORY_RECORDS)

    # ---------------- 读取 ----------------
    def mood(self) -> list[dict]:
        return copy.deepcopy(self._section["mood"])

    def speech(self) -> list[dict]:
        return copy.deepcopy(self._section["speech"])

    def trajectory(self) -> list[dict]:
        return copy.deepcopy(self._section["trajectory"])

    def snapshot(self) -> dict:
        """返回最新在前排列的副本（界面展示用）。"""
        return {
            "mood": list(reversed(self.mood())),
            "speech": list(reversed(self.speech())),
            "trajectory": list(reversed(self.trajectory())),
        }


def _self_test() -> None:
    save = {}
    records = PetRecords(save)
    for index in range(MAX_MOOD_RECORDS + 5):
        records.add_mood(1000 + index, "happy" if index % 2 else "normal")
    for index in range(MAX_SPEECH_RECORDS + 5):
        records.add_speech(2000 + index, "你好 %d" % index)
    for index in range(MAX_TRAJECTORY_RECORDS + 5):
        records.add_trajectory(3000 + index, index, -index)
    assert len(save["records"]["mood"]) == MAX_MOOD_RECORDS
    assert len(save["records"]["speech"]) == MAX_SPEECH_RECORDS
    assert len(save["records"]["trajectory"]) == MAX_TRAJECTORY_RECORDS
    last_index = MAX_MOOD_RECORDS + 4
    assert save["records"]["mood"][-1]["emotion"] == ("happy" if last_index % 2 else "normal")
    assert save["records"]["trajectory"][-1] == {
        "time": 3000 + MAX_TRAJECTORY_RECORDS + 4,
        "x": MAX_TRAJECTORY_RECORDS + 4,
        "y": -(MAX_TRAJECTORY_RECORDS + 4),
    }
    snapshot = records.snapshot()
    assert snapshot["mood"][0]["time"] == save["records"]["mood"][-1]["time"]
    print("records self-test ok")


if __name__ == "__main__":
    _self_test()
