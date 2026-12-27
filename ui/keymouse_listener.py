# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""原创本机键鼠监听（Python 标准库 + Win32 低级钩子）。

- Windows 下用 ctypes 安装 WH_KEYBOARD_LL / WH_MOUSE_LL 全局低级钩子；
- 仅把“按键显示名”和“光标屏幕坐标”交给主线程做实时动画，不保存、不上传；
- 不读取剪贴板、输入法、输入文本内容；不依赖或复制任何第三方/开源项目资源；
- 非 Windows 或钩子不可用时自动禁用，不影响程序其他功能；
- 后端可注入，便于离线 unittest 用假后端验证开关、信号与隐私行为，而无需真的安装全局钩子。

隐私模式最终由 core.keymouse.KeyMouseSync 裁决：开启隐私模式时，core 不显示/不记录键名。
"""
from __future__ import annotations

import sys
import threading
import time

from PySide6.QtCore import QObject, Signal

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_KEYUP = 0x0101
WM_SYSKEYUP = 0x0105
WM_MOUSEMOVE = 0x0200
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x00000010
LLMHF_INJECTED = 0x00000001

_VK_NAMES: dict[int, str] = {
    0x08: "退格", 0x09: "Tab", 0x0D: "回车", 0x10: "Shift", 0x11: "Ctrl",
    0x12: "Alt", 0x13: "Pause", 0x14: "CapsLock", 0x1B: "Esc", 0x20: "空格",
    0xA0: "左Shift", 0xA1: "右Shift", 0xA2: "左Ctrl", 0xA3: "右Ctrl",
    0xA4: "左Alt", 0xA5: "右Alt",
    0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home",
    0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓", 0x2C: "PrintScreen",
    0x2D: "Insert", 0x2E: "Delete", 0x5B: "左Win", 0x5C: "右Win", 0x5D: "菜单",
    0x90: "NumLock", 0x91: "ScrollLock", 0x6A: "*", 0x6B: "+", 0x6D: "-",
    0x6E: ".", 0x6F: "/", 0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-",
    0xBE: ".", 0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]",
    0xDE: "'",
}


def key_name_from_vk(vk_code) -> str:
    """把 Win32 虚拟键码映射为可展示的键名（仅为显示，不读取字符内容）。"""
    try:
        vk = int(vk_code)
    except (TypeError, ValueError, OverflowError):
        return "按键"
    if vk in _VK_NAMES:
        return _VK_NAMES[vk]
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x60 <= vk <= 0x69:
        return "数字%d" % (vk - 0x60)
    if 0x70 <= vk <= 0x87:
        return "F%d" % (vk - 0x6F)
    return "按键"


class Win32LowLevelBackend:
    """独立消息线程中安装/卸载 WH_KEYBOARD_LL 与 WH_MOUSE_LL 的原生后端。"""

    name = "win32-low-level-hook"

    def __init__(self):
        self.available = sys.platform == "win32"
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._thread_id = 0
        self._error = ""
        self._on_key = None
        self._on_key_up = None
        self._on_mouse = None

    @property
    def last_error(self) -> str:
        return self._error

    def set_key_up_callback(self, callback) -> None:
        """注册松开回调（可选；旧调用方不注册时仍只处理按下）。"""
        self._on_key_up = callback if callable(callback) else None

    def start(self, on_key, on_mouse) -> bool:
        if not self.available:
            self._error = "仅支持 Windows"
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        if not callable(on_key) or not callable(on_mouse):
            return False
        self._on_key = on_key
        self._on_mouse = on_mouse
        self._ready.clear()
        self._stop.clear()
        self._thread_id = 0
        self._error = ""
        self._thread = threading.Thread(
            target=self._run, name="虚生桌宠-键鼠同步", daemon=True
        )
        self._thread.start()
        self._ready.wait(2.0)
        return (self._thread.is_alive() and not self._error)

    def stop(self) -> None:
        self._stop.set()
        thread_id = self._thread_id
        if thread_id and sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(int(thread_id), WM_QUIT, 0, 0)
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(2.0)
        self._thread = None

    # ---------------- 原生消息线程（平台相关） ----------------
    def _run(self) -> None:  # pragma: no cover - 需要真实 Windows 消息循环
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

            class KBDLLHOOKSTRUCT(ctypes.Structure):
                _fields_ = [
                    ("vkCode", wintypes.DWORD),
                    ("scanCode", wintypes.DWORD),
                    ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t),
                ]

            class MSLLHOOKSTRUCT(ctypes.Structure):
                _fields_ = [
                    ("pt", wintypes.POINT),
                    ("mouseData", wintypes.DWORD),
                    ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t),
                ]

            hook_proc_type = ctypes.WINFUNCTYPE(
                ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t
            )
            user32.SetWindowsHookExW.argtypes = [
                ctypes.c_int, hook_proc_type, wintypes.HMODULE, wintypes.DWORD,
            ]
            user32.SetWindowsHookExW.restype = ctypes.c_void_p
            user32.CallNextHookEx.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t,
            ]
            user32.CallNextHookEx.restype = ctypes.c_ssize_t
            user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
            user32.UnhookWindowsHookEx.restype = wintypes.BOOL
            user32.GetMessageW.argtypes = [
                ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
            ]
            user32.GetMessageW.restype = wintypes.BOOL
            user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.DispatchMessageW.restype = ctypes.c_ssize_t
            kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wintypes.HMODULE
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD

            self._thread_id = int(kernel32.GetCurrentThreadId())
            module_handle = kernel32.GetModuleHandleW(None)
            last_mouse_emit = [0.0]

            def keyboard_proc(n_code, w_param, l_param):
                try:
                    if n_code == HC_ACTION and int(w_param) in (
                        WM_KEYDOWN, WM_SYSKEYDOWN, WM_KEYUP, WM_SYSKEYUP,
                    ):
                        info = ctypes.cast(
                            l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)
                        ).contents
                        if not (int(info.flags) & LLKHF_INJECTED):
                            name = key_name_from_vk(int(info.vkCode))
                            if int(w_param) in (WM_KEYUP, WM_SYSKEYUP):
                                released = self._on_key_up
                                if released is not None:
                                    released(name)
                            else:
                                callback = self._on_key
                                if callback is not None:
                                    callback(name)
                except Exception:
                    pass
                try:
                    return user32.CallNextHookEx(None, n_code, w_param, l_param)
                except Exception:
                    return 0

            def mouse_proc(n_code, w_param, l_param):
                try:
                    if n_code == HC_ACTION and int(w_param) == WM_MOUSEMOVE:
                        info = ctypes.cast(
                            l_param, ctypes.POINTER(MSLLHOOKSTRUCT)
                        ).contents
                        if not (int(info.flags) & LLMHF_INJECTED):
                            now = time.monotonic()
                            if now - last_mouse_emit[0] >= 0.016:
                                last_mouse_emit[0] = now
                                callback = self._on_mouse
                                if callback is not None:
                                    callback(int(info.pt.x), int(info.pt.y))
                except Exception:
                    pass
                try:
                    return user32.CallNextHookEx(None, n_code, w_param, l_param)
                except Exception:
                    return 0

            # 回调对象必须在整个消息循环期间保持强引用。
            kb_proc = hook_proc_type(keyboard_proc)
            mouse_proc_ref = hook_proc_type(mouse_proc)
            kb_handle = user32.SetWindowsHookExW(
                WH_KEYBOARD_LL, kb_proc, module_handle, 0
            )
            if not kb_handle:
                raise ctypes.WinError(ctypes.get_last_error())
            mouse_handle = user32.SetWindowsHookExW(
                WH_MOUSE_LL, mouse_proc_ref, module_handle, 0
            )
            if not mouse_handle:
                user32.UnhookWindowsHookEx(kb_handle)
                raise ctypes.WinError(ctypes.get_last_error())

            self._ready.set()
            message = wintypes.MSG()
            try:
                while not self._stop.is_set():
                    result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                    if result <= 0:
                        break
                    user32.TranslateMessage(ctypes.byref(message))
                    user32.DispatchMessageW(ctypes.byref(message))
            finally:
                user32.UnhookWindowsHookEx(mouse_handle)
                user32.UnhookWindowsHookEx(kb_handle)
        except Exception as exc:  # pragma: no cover - 平台相关
            self._error = "%s: %s" % (type(exc).__name__, exc)
        finally:
            self._ready.set()


class KeyMouseListener(QObject):
    """把低级钩子的按键名/鼠标坐标转成 Qt 信号（可注入假后端进行离线测试）。"""

    key_pressed = Signal(str)
    key_released = Signal(str)
    mouse_moved = Signal(int, int)

    def __init__(self, backend=None, parent=None):
        super().__init__(parent)
        if backend is None and sys.platform == "win32":
            backend = Win32LowLevelBackend()
        self._backend = backend
        self._running = False
        self._last_error = ""

    @property
    def available(self) -> bool:
        return self._backend is not None and bool(getattr(self._backend, "available", True))

    @property
    def running(self) -> bool:
        return self._running

    @property
    def last_error(self) -> str:
        if self._last_error:
            return self._last_error
        return str(getattr(self._backend, "last_error", "") or "")

    @property
    def backend_name(self) -> str:
        return str(getattr(self._backend, "name", "none"))

    def start(self) -> bool:
        if self._running:
            return True
        if self._backend is None or not self.available:
            return False
        try:
            ok = bool(self._backend.start(self._forward_key, self._forward_mouse))
        except Exception as exc:
            self._last_error = "%s: %s" % (type(exc).__name__, exc)
            ok = False
        if ok:
            setter = getattr(self._backend, "set_key_up_callback", None)
            if callable(setter):
                try:
                    setter(self._forward_key_up)
                except Exception:
                    pass
        self._running = ok
        if not ok:
            self._last_error = self._last_error or str(getattr(self._backend, "last_error", ""))
        return self._running

    def stop(self) -> None:
        if self._backend is not None:
            try:
                self._backend.stop()
            except Exception:
                pass
        self._running = False

    def _forward_key(self, name):
        # 后端只会在 start 后回调；信号不携带任何额外数据。
        self.key_pressed.emit(str(name))

    def _forward_key_up(self, name):
        self.key_released.emit(str(name))

    def _forward_mouse(self, x, y):
        try:
            self.mouse_moved.emit(int(x), int(y))
        except (TypeError, ValueError, OverflowError):
            return


__all__ = [
    "WH_KEYBOARD_LL", "WH_MOUSE_LL",
    "key_name_from_vk", "Win32LowLevelBackend", "KeyMouseListener",
]
