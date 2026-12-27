# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""真实窗口枚举的纯逻辑测试：趴栏落点几何、按距离选窗、跳过过窄窗口、平台回退。

这里不调用真实 user32：只验证 AppWindow / pick_perch_window 的纯计算，
以及 list_app_windows 在非 Windows / 内部异常时返回空列表不抛异常。
"""
from __future__ import annotations

import unittest
from unittest import mock

from ui import windows as W


def _win(hwnd, left, top, width, height, title="app"):
    return W.AppWindow(hwnd, title, left, top, left + width, top + height)


class AppWindowGeometryTests(unittest.TestCase):
    def test_perch_target_puts_pet_bottom_on_titlebar_top_and_centers(self):
        w = _win(1, 100, 300, 600, 400)
        x, y = w.perch_target(200, 270)
        self.assertEqual(y + 270, w.top)  # 宠物底边贴标题栏顶边
        self.assertEqual(x + 100, w.left + w.width // 2)  # 水平居中
        self.assertEqual(x, 100 + (600 - 200) // 2)

    def test_app_window_metrics_and_contains_x(self):
        w = _win(1, -10, 20, 500, 300)
        self.assertEqual(w.width, 500)
        self.assertEqual(w.height, 300)
        self.assertTrue(w.contains_x(-10))
        self.assertTrue(w.contains_x(490))
        self.assertFalse(w.contains_x(-11))
        self.assertFalse(w.contains_x(491))


class PickPerchWindowTests(unittest.TestCase):
    def test_empty_list_returns_none(self):
        self.assertIsNone(W.pick_perch_window([], 0, 200, 100))

    def test_picks_window_with_nearest_horizontal_center(self):
        far = _win(1, 0, 100, 400, 300)       # 中心 200
        near = _win(2, 500, 100, 400, 300)    # 中心 700
        self.assertIs(W.pick_perch_window([far, near], 620, 200, 100), near)
        self.assertIs(W.pick_perch_window([far, near], 260, 200, 100), far)

    def test_skips_windows_too_narrow_for_pet(self):
        narrow = _win(1, 300, 100, 100, 300)  # 放不下 200 宽的宠物（即使中心最近）
        wide = _win(2, 600, 100, 400, 300)
        self.assertIs(W.pick_perch_window([narrow, wide], 350, 200, 100), wide)

    def test_returns_none_when_every_window_is_too_narrow(self):
        narrow = _win(1, 300, 100, 100, 300)
        self.assertIsNone(W.pick_perch_window([narrow], 350, 200, 100))

    def test_skips_window_too_close_to_screen_top(self):
        # top - pet_height < area_top：宠物贴栏后会出屏，跳过。
        high = _win(1, 100, 40, 400, 300)
        low = _win(2, 600, 400, 400, 300)
        self.assertIs(W.pick_perch_window([high, low], 700, 200, 270, 0), low)
        self.assertIsNone(W.pick_perch_window([high], 700, 200, 270, 0))


class ListAppWindowsFallbackTests(unittest.TestCase):
    def test_non_windows_returns_empty(self):
        with mock.patch.object(W.sys, "platform", "linux"):
            self.assertEqual(W.list_app_windows({1, 2}), [])

    def test_win32_exception_returns_empty_and_passes_exclusions(self):
        with mock.patch.object(W.sys, "platform", "win32"), mock.patch.object(
            W, "_list_windows_win32", side_effect=RuntimeError("boom")
        ):
            self.assertEqual(W.list_app_windows({1}), [])
        with mock.patch.object(W.sys, "platform", "win32"), mock.patch.object(
            W, "_list_windows_win32", return_value=[]
        ) as lister:
            self.assertEqual(W.list_app_windows({7, 9}), [])
            self.assertEqual(lister.call_args.args[0], {7, 9})

    def test_default_exclusion_is_empty_set(self):
        with mock.patch.object(W.sys, "platform", "win32"), mock.patch.object(
            W, "_list_windows_win32", return_value=[]
        ) as lister:
            W.list_app_windows(None)
            self.assertEqual(lister.call_args.args[0], set())


if __name__ == "__main__":
    unittest.main()
