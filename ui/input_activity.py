# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本机输入活动探测：快速打字、深夜长时间无操作。

- 仅使用 Python 标准库（Windows 下 ctypes 调 GetAsyncKeyState/GetLastInputInfo）；
- 不做全局键盘记录、不保存按键内容、不联网；只统计“按键次数”和系统空闲秒数；
- 非 Windows 或接口不可用时自动禁用，不影响主程序。
"""
from __future__ import annotations

import sys
import time
from collections import deque

from PySide6.QtCore import QTimer

from ui import interface as iface

_WIN32_AVAILABLE = False
_ctypes = None
_user32 = None
_kernel32 = None
_LASTINPUTINFO = None

try:  # pragma: no cover - 平台相关
    if sys.platform == "win32":
        import ctypes

        _ctypes = ctypes
        _user32 = ctypes.windll.user32
        _kernel32 = ctypes.windll.kernel32

        class _LASTINPUTINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint),
                ("dwTime", ctypes.c_uint),
            ]

        _WIN32_AVAILABLE = True
except Exception:  # pragma: no cover
    _WIN32_AVAILABLE = False

# 只统计常见文字输入键，不读取内容。
_TYPING_VIRTUAL_KEYS: tuple[int, ...] = (
    tuple(range(0x30, 0x3A))   # 0-9
    + tuple(range(0x41, 0x5B))  # A-Z
    + (0x20, 0x08, 0x0D, 0x09, 0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0)
)


class InputActivityProbe:
    """用 QTimer 轮询本机输入活动，并向 core 转发事件。"""

    POLL_MS = 100
    KEY_WINDOW_SECONDS = 2.0
    MIN_KEY_COUNT = 2
    TYPING_EMIT_INTERVAL = 0.4
    NIGHT_MIN_IDLE_SECONDS = 60.0
    NIGHT_EMIT_INTERVAL = 30.0
    NIGHT_START_HOUR = 22
    NIGHT_END_HOUR = 6

    def __init__(self, on_event, enabled: bool = True):
        self._on_event = on_event
        self._enabled = bool(enabled) and _WIN32_AVAILABLE and callable(on_event)
        self._timer = QTimer()
        self._timer.setInterval(self.POLL_MS)
        self._timer.timeout.connect(self._tick)
        self._press_times: deque[float] = deque()
        self._previous_down: set[int] = set()
        self._last_typing_emit = 0.0
        self._last_night_emit = 0.0
        self._last_idle_seconds = 0.0

    @property
    def available(self) -> bool:
        return self._enabled

    def start(self) -> None:
        if self._enabled:
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    # ---------------- 轮询 ----------------
    def _tick(self) -> None:
        if not self._enabled:
            return
        now = time.monotonic()
        try:
            new_presses = self._new_key_presses()
        except Exception:
            new_presses = 0
        for _ in range(new_presses):
            self._press_times.append(now)
        while self._press_times and now - self._press_times[0] > self.KEY_WINDOW_SECONDS:
            self._press_times.popleft()
        count = len(self._press_times)
        if count >= self.MIN_KEY_COUNT and now - self._last_typing_emit >= self.TYPING_EMIT_INTERVAL:
            rate = count / self.KEY_WINDOW_SECONDS
            self._last_typing_emit = now
            self._emit(
                iface.EVENT_TYPING_FAST,
                {iface.PARAM_RATE: round(rate, 3)},
            )

        try:
            idle = self._idle_seconds()
        except Exception:
            idle = None
        if idle is not None:
            self._last_idle_seconds = idle
            hour = time.localtime().tm_hour
            is_night = hour >= self.NIGHT_START_HOUR or hour < self.NIGHT_END_HOUR
            if (
                is_night
                and idle >= self.NIGHT_MIN_IDLE_SECONDS
                and now - self._last_night_emit >= self.NIGHT_EMIT_INTERVAL
            ):
                self._last_night_emit = now
                self._emit(
                    iface.EVENT_NIGHT_IDLE,
                    {
                        iface.PARAM_IDLE_SECONDS: round(idle, 1),
                        iface.PARAM_HOUR: hour,
                    },
                )

    def _emit(self, event_type: str, param: dict) -> None:
        try:
            self._on_event(event_type, param)
        except Exception:
            pass

    # ---------------- Windows 标准库实现 ----------------
    def _new_key_presses(self) -> int:
        if not _WIN32_AVAILABLE or _user32 is None:
            return 0
        down: set[int] = set()
        for vk in _TYPING_VIRTUAL_KEYS:
            try:
                if _user32.GetAsyncKeyState(vk) & 0x8000:
                    down.add(vk)
            except Exception:
                continue
        new_presses = len(down - self._previous_down)
        self._previous_down = down
        return new_presses

    def _idle_seconds(self):
        if (
            not _WIN32_AVAILABLE
            or _ctypes is None
            or _user32 is None
            or _kernel32 is None
            or _LASTINPUTINFO is None
        ):
            return None
        info = _LASTINPUTINFO()
        info.cbSize = _ctypes.sizeof(_LASTINPUTINFO)
        if not _user32.GetLastInputInfo(_ctypes.byref(info)):
            return None
        tick_count = _kernel32.GetTickCount()
        elapsed_ms = (int(tick_count) - int(info.dwTime)) & 0xFFFFFFFF
        return max(0.0, elapsed_ms / 1000.0)
