# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""真实桌面窗口枚举（离线，仅依赖 Windows user32/dwmapi，无第三方库）。

桌宠“趴栏”需要定位电脑上真正打开的应用窗口标题栏，而不是自绘一个横条。
本模块枚举可见的顶层应用窗口，返回标题、矩形与趴栏落点；在非 Windows 或
枚举失败时返回空列表，调用方自行回退到原地，不抛异常。

坐标为虚拟屏幕全局坐标（与 Qt ``globalPosition`` / ``QWidget.pos`` 同一坐标系）。
"""
from __future__ import annotations

import sys
import ctypes
from ctypes import wintypes
from dataclasses import dataclass

TITLE_BAR_HEIGHT: int = 32  # 常规 Win10/11 标题栏高度（只用于落点判断，不绘制）

# 系统外壳 / 桌面 / 任务栏类名，不作为趴栏目标。
_SHELL_CLASSES = frozenset({
    "Progman", "WorkerW", "Shell_TrayWnd", "SystemTrayWnd",
    "IME", "MSCTFIME UI", "Windows.UI.Core.CoreWindow",
})

_WS_MINIMIZE = 0x20000000
_WS_EX_TOOLWINDOW = 0x00000080
_GWL_STYLE = -16
_GWL_EXSTYLE = -20
_GW_OWNER = 4
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_DWMWA_CLOAKED = 14
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79

_BOOL = ctypes.c_int
_HWND = wintypes.HWND

_user32: object | None = None
_dwmapi: object | None = None

if sys.platform == "win32":
    _user32 = ctypes.windll.user32
    _user32.IsWindowVisible.argtypes = [_HWND]
    _user32.IsWindowVisible.restype = _BOOL
    _user32.IsIconic.argtypes = [_HWND]
    _user32.IsIconic.restype = _BOOL
    _user32.GetWindow.argtypes = [_HWND, ctypes.c_uint]
    _user32.GetWindow.restype = _HWND
    _user32.GetWindowTextLengthW.argtypes = [_HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [_HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetClassNameW.argtypes = [_HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.GetWindowRect.argtypes = [_HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowRect.restype = _BOOL
    _user32.EnumWindows.argtypes = [
        ctypes.WINFUNCTYPE(_BOOL, _HWND, wintypes.LPARAM), wintypes.LPARAM,
    ]
    _user32.EnumWindows.restype = _BOOL
    # 32 位 Windows 没有 GetWindowLongPtrW，退回 GetWindowLongW。
    _get_style = getattr(_user32, "GetWindowLongPtrW", None) or getattr(
        _user32, "GetWindowLongW"
    )
    _get_style.argtypes = [_HWND, ctypes.c_int]
    _get_style.restype = ctypes.c_long

    try:
        _dwmapi = ctypes.windll.dwmapi
        _dwmapi.DwmGetWindowAttribute.argtypes = [
            _HWND, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
        ]
        _dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    except Exception:
        _dwmapi = None


@dataclass(frozen=True)
class AppWindow:
    """一个可见顶层应用窗口的几何与标题信息。"""

    hwnd: int
    title: str
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    def perch_target(self, pet_width: int, pet_height: int) -> tuple[int, int]:
        """计算趴到标题栏顶边时宠物窗口左上角坐标（底边贴标题栏顶边，水平居中）。"""
        x = self.left + (self.width - pet_width) // 2
        y = self.top - pet_height
        return x, y

    def contains_x(self, x: int) -> bool:
        return self.left <= x <= self.right


def _win32_available() -> bool:
    return sys.platform == "win32"


def _dwm_bounds(hwnd) -> wintypes.RECT | None:
    """用 DWM 扩展边框取可见矩形（去掉 7~8px 阴影）；失败返回 None。"""
    if _dwmapi is None:
        return None
    rect = wintypes.RECT()
    hr = _dwmapi.DwmGetWindowAttribute(
        hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
    )
    if hr != 0:
        return None
    return rect


def _is_cloaked(hwnd) -> bool:
    if _dwmapi is None:
        return False
    value = ctypes.c_int()
    hr = _dwmapi.DwmGetWindowAttribute(
        hwnd, _DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value)
    )
    return hr == 0 and value.value != 0


def _virtual_screen() -> tuple[int, int, int, int]:
    x = _user32.GetSystemMetrics(_SM_XVIRTUALSCREEN) if _user32 else 0
    y = _user32.GetSystemMetrics(_SM_YVIRTUALSCREEN) if _user32 else 0
    w = _user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN) if _user32 else 0
    h = _user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN) if _user32 else 0
    return x, y, x + w, y + h


def _list_windows_win32(exclude_hwnds: set[int]) -> list[AppWindow]:
    result: list[AppWindow] = []
    vx0, vy0, vx1, vy1 = _virtual_screen()

    def _callback(hwnd, _lparam) -> bool:
        if hwnd in exclude_hwnds:
            return True
        if not _user32.IsWindowVisible(hwnd):
            return True
        if _user32.IsIconic(hwnd):
            return True
        if _is_cloaked(hwnd):
            return True

        style = _get_style(hwnd, _GWL_STYLE)
        if style & _WS_MINIMIZE:
            return True
        ex_style = _get_style(hwnd, _GWL_EXSTYLE)
        if ex_style & _WS_EX_TOOLWINDOW:
            return True

        # 只取顶层窗口（无属主），避免弹窗/附属小窗被当成目标。
        if _user32.GetWindow(hwnd, _GW_OWNER):
            return True

        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()
        if not title:
            return True

        class_buffer = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, class_buffer, 256)
        if class_buffer.value in _SHELL_CLASSES:
            return True

        rect = _dwm_bounds(hwnd)
        if rect is None:
            rect = wintypes.RECT()
            if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if width <= 0 or height <= 0:
            return True
        # 与虚拟屏幕无交集（离屏 / 最小化残影）则跳过。
        if rect.right < vx0 or rect.left > vx1 or rect.bottom < vy0 or rect.top > vy1:
            return True

        result.append(AppWindow(
            hwnd=int(hwnd),
            title=title,
            left=int(rect.left),
            top=int(rect.top),
            right=int(rect.right),
            bottom=int(rect.bottom),
        ))
        return True

    enum_proc = ctypes.WINFUNCTYPE(_BOOL, _HWND, wintypes.LPARAM)
    _user32.EnumWindows(enum_proc(_callback), 0)
    return result


def list_app_windows(exclude_hwnds: set[int] | None = None) -> list[AppWindow]:
    """枚举可见顶层应用窗口；``exclude_hwnds`` 传入自身宠物窗口/面板的句柄。

    非 Windows 平台或调用失败时返回空列表。
    """
    exclude = {int(h) for h in (exclude_hwnds or ())}
    if not _win32_available():
        return []
    try:
        return _list_windows_win32(exclude)
    except Exception:
        return []


def pick_perch_window(
    windows: list[AppWindow],
    current_x: int,
    pet_width: int,
    pet_height: int = 270,
    area_top: int = 0,
) -> AppWindow | None:
    """选一个趴栏目标：水平方向离宠物中心最近、且竖直方向放得下的窗口。

    - 窗口必须比宠物宽，且 ``top - pet_height >= area_top``（宠物底边贴标题栏后不出屏）。
    - 没有满足条件的窗口时返回 None（调用方原地不动）。
    """
    if not windows:
        return None
    pet_center = current_x + pet_width // 2
    best: AppWindow | None = None
    best_dist = float("inf")
    for win in windows:
        if win.width <= pet_width:
            continue
        if win.top - pet_height < area_top:
            continue
        center = win.left + win.width // 2
        dist = abs(center - pet_center)
        if dist < best_dist:
            best_dist = dist
            best = win
    return best


__all__ = ["AppWindow", "TITLE_BAR_HEIGHT", "list_app_windows", "pick_perch_window"]
