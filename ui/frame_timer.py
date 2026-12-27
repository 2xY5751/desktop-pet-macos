# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""帧刷新定时器：30fps，每帧调用 core 的 pet_update()。"""
from PySide6.QtCore import Qt, QElapsedTimer, QTimer

FPS = 30
INTERVAL_MS = int(1000 / FPS)  # ≈33ms


class FrameTimer:
    def __init__(self, on_frame):
        """on_frame: (delta_time: float 秒) -> None"""
        self._on_frame = on_frame
        self._timer = QTimer()
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._clock = QElapsedTimer()

    def start(self):
        self._clock.start()
        self._timer.start(INTERVAL_MS)

    def stop(self):
        self._timer.stop()

    def _tick(self):
        delta_time = self._clock.restart() / 1000.0  # 秒
        self._on_frame(delta_time)
