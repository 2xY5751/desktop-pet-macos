# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""程序入口：装配透明 PNG 立绘宠物、控制面板、托盘、帧循环与本机输入活动探测。"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from pathlib import Path

# 允许 python ui/main.py 直接运行：把项目根目录加入模块搜索路径
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QRunnable,
    QThreadPool,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from ui import core_adapter
from ui import interface as iface
from ui import llm_client
from ui import voice_command
from ui import voice_input
from ui import voice_output
from ui.bubble import Bubble
from ui.context_menu import ContextMenuBuilder
from ui.control_panel import ControlPanel
from ui.frame_timer import FrameTimer
from ui.icon_factory import make_app_icon, make_tray_icon
from ui.input_activity import InputActivityProbe
from ui.key_rain import KeyRain
from ui.keymouse_listener import KeyMouseListener
from ui.labels import APP_NAME
from ui.pet_view import PetView
from ui.pet_window import PetWindow
from ui.behavior import BehaviorBrain
from ui.sprite_animator import SpriteAnimator, TypingMotion
from ui import autonomy
from ui.autonomy import (
    STATE_FALL,
    STATE_ROAM,
    Autonomy,
    TYPE_FORMS,
)
from ui import windows as win_env
from core.intimacy import band_of
from core import ownership
from core.paths import resolve_data_dir as _resolve_app_data_dir
from ui.sprite_assets import (
    COMPOSITE_EMOTION_FALLBACK,
    CORE_EMOTION_KEYS,
    DEFAULT_FORM,
    FORM_LABELS,
    FORM_ORDER,
    get_sprite_store,
    resource_path,
)
from ui.tray import TrayIcon

SETTINGS_FILENAME = "settings.json"

# 拖拽甩动：角度 = -水平速度 × 增益，夹到 ±上限；曲线只由鼠标移动方向与快慢决定。
DRAG_LEAN_GAIN = 0.09
DRAG_LEAN_MAX = 38.0
DRAG_LEAN_FOLLOW = 9.0
DRAG_LEAN_RECOVER = 7.0
DRAG_VELOCITY_BLEND = 20.0

# 点击反馈：只做一个短暂的情绪表情 + 气泡，不播任何反应动作 clip（用户 2026-12-26 要求）。
# 时长与 core.emotion 的 INSTINCT_DURATION(2.5s) 对齐：情绪回到 normal 时表情刚好结束。
CLICK_EXPRESSION_SECONDS = 2.5
# 点击台词：本地模型即兴生成一句短反应（不重复 core 的固定句；失败/未启用回退 core 默认气泡）。
CLICK_LLM_BUBBLE_SECONDS = 4.5
CLICK_LLM_MAX_WAIT_SECONDS = 20.0
CLICK_LLM_RECENT_LINES = 8
LLM_WARMUP_TIMEOUT_SECONDS = 25.0
CHAT_LLM_TIMEOUT_SECONDS = 15.0
# “正在想”只用于占位，不是要说出口的台词；切换成正式回复前不能把它交给 TTS。
NON_SPEECH_BUBBLE_TEXTS = frozenset(("……", "…", "...", "。。。"))


def drag_lean_target(vx) -> float:
    """由窗口水平速度（px/s，向右为正）算身体倾角：向右甩时身体向左拖尾。

    纯函数，非法输入返回 0.0（不抛异常）；结果已夹到 ±DRAG_LEAN_MAX。
    """
    try:
        velocity = float(vx)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if velocity != velocity or velocity in (float("inf"), float("-inf")):
        return 0.0
    degrees = -velocity * DRAG_LEAN_GAIN
    return max(-DRAG_LEAN_MAX, min(DRAG_LEAN_MAX, degrees))


class _LlmResultBus(QObject):
    """把后台推理线程的结果排队回主线程。

    推理跑在 QThreadPool 里，绝不能在工作线程里直接调 Qt 控件或 core；
    finished 用 QueuedConnection 连到自身槽，槽在主线程事件循环里执行。
    """

    finished = Signal(str, str, int)

    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback
        self.finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    @Slot(str, str, int)
    def _deliver(self, user_text, reply, token=0):
        callback = self._callback
        if callable(callback):
            callback(user_text, reply, token)


class _LlmWorker(QRunnable):
    """一次本地模型推理任务：成功回文本，失败回空串（由调用方回退规则对话）。"""

    def __init__(self, model, messages, bus, user_text, timeout=25.0, chat_kwargs=None, token=0):
        super().__init__()
        self._model = model
        self._messages = messages
        self._bus = bus
        self._user_text = user_text
        self._timeout = timeout
        self._chat_kwargs = dict(chat_kwargs) if isinstance(chat_kwargs, dict) else {}
        self._token = int(token)

    def run(self):
        reply = ""
        try:
            reply = self._model.chat(
                self._messages, timeout=self._timeout, **self._chat_kwargs
            ) or ""
        except Exception:
            reply = ""
        try:
            self._bus.finished.emit(self._user_text, str(reply), self._token)
        except Exception:
            pass


class _LlmWarmBus(QObject):
    """后台预热完成通知：只把状态排队回主线程，不携带任何聊天内容。"""

    finished = Signal(bool, str, int)

    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback
        self.finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    @Slot(bool, str, int)
    def _deliver(self, ok, error, token=0):
        callback = self._callback
        if callable(callback):
            callback(ok, error, token)


class _LlmWarmWorker(QRunnable):
    """启动时在后台把本地模型加载好；就绪前聊天走内置规则，不让首条消息干等。"""

    def __init__(self, model, bus, timeout=LLM_WARMUP_TIMEOUT_SECONDS, token=0):
        super().__init__()
        self._model = model
        self._bus = bus
        self._timeout = float(timeout)
        self._token = int(token)

    def run(self):
        ok = False
        error = ""
        try:
            ok = bool(self._model.ensure_started(timeout=self._timeout))
            if not ok:
                error = str(getattr(self._model, "last_error", "") or "启动失败")
        except Exception as exc:
            error = "%s: %s" % (type(exc).__name__, exc)
        try:
            self._bus.finished.emit(bool(ok), error, self._token)
        except Exception:
            pass


class _VoiceResultBus(QObject):
    """把后台语音识别结果排队回主线程；令牌用于丢弃被新一轮录音作废的结果。"""

    finished = Signal(str, int)

    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback
        self.finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    @Slot(str, int)
    def _deliver(self, text, token):
        callback = self._callback
        if callable(callback):
            callback(text, token)


class _TtsResultBus(QObject):
    """把后台合成结果排队回主线程；令牌用于丢弃已被新一句作废的音频。"""

    finished = Signal(object, int, int)

    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback
        self.finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    @Slot(object, int, int)
    def _deliver(self, samples, rate, token):
        callback = self._callback
        if callable(callback):
            callback(samples, rate, token)


class _TtsWorker(QRunnable):
    """一次离线合成任务：成功回 PCM，失败回 None（调用方静默不出声）。"""

    def __init__(self, synthesizer, text, bus, token):
        super().__init__()
        self._synth = synthesizer
        self._text = str(text)
        self._bus = bus
        self._token = int(token)

    def run(self):
        samples, rate = None, 0
        try:
            result = self._synth.synthesize(self._text)
            if result is not None:
                samples, rate = result
        except Exception:
            samples, rate = None, 0
        try:
            self._bus.finished.emit(samples, int(rate or 0), self._token)
        except Exception:
            pass


class _TtsWarmWorker(QRunnable):
    """后台把 TTS 模型加载好（只加载，不出声）。

    ZipVoice 首次合成要先建引擎，要 3~6 秒；不预热的话第一句话会「文字都
    显示完了才出声」。程序启动/打开语音回复时先在后台把它加载掉。
    """

    def __init__(self, synthesizer):
        super().__init__()
        self._synth = synthesizer

    def run(self):
        try:
            self._synth.load()
        except Exception:
            pass


class _VoiceWorker(QRunnable):
    """一次离线识别任务：成功回文本，失败回空串（由调用方提示“没听清”）。"""

    def __init__(self, recognizer, samples, rate, bus, token):
        super().__init__()
        self._recognizer = recognizer
        self._samples = samples
        self._rate = rate
        self._bus = bus
        self._token = int(token)

    def run(self):
        text = ""
        try:
            text = self._recognizer.transcribe(self._samples, self._rate) or ""
        except Exception:
            text = ""
        try:
            self._bus.finished.emit(str(text), self._token)
        except Exception:
            pass


def _resolve_data_dir() -> Path:
    """与 core 共用解析：macOS 打包态写 ~/Library/Application Support/虚生桌宠。"""
    return _resolve_app_data_dir(_PROJECT_ROOT)


# 生命状态优先于互动模式与情绪；healthy 不在此表，继续向下判断。
_LIFE_STATUS_SPRITE: dict[str, str] = {
    iface.STATUS_GRAVE: "normal",
    iface.STATUS_FAKEDEAD: "sleep",
    iface.STATUS_DYING: "sad",
}


def _emotion_sprite_key(emotion) -> str:
    """情绪名 → 素材 key（不含形态）。脏数据安全回退 normal，绝不抛异常。"""
    if not isinstance(emotion, str):
        return "normal"
    name = emotion.strip()
    if name == "calm":
        name = "normal"
    if name in CORE_EMOTION_KEYS:
        return name
    return COMPOSITE_EMOTION_FALLBACK.get(name, "normal")


def _resolve_sprite_key(frame, state) -> str:
    """把本帧 core 状态解析为角色素材 key（不含形态；形态由调用方决定）。

    优先级：生命状态（grave→normal / fakedead→sleep / dying→sad / healthy 继续）
    → 互动模式（quiet→lie，其余落情绪）→ 情绪（10 核心直接使用，14 复合按表回退）。
    任何缺失或脏数据都安全回退到 ``normal``，绝不抛异常。
    """
    frame = frame if isinstance(frame, dict) else {}
    state = state if isinstance(state, dict) else {}

    life = state.get("life")
    if not isinstance(life, dict):
        life = frame.get("life")
    status = life.get("status") if isinstance(life, dict) else None
    if isinstance(status, str):
        status = status.strip()
    if status in _LIFE_STATUS_SPRITE:
        return _LIFE_STATUS_SPRITE[status]

    mode = state.get("interaction_mode")
    if not isinstance(mode, str) or not mode.strip():
        mode = frame.get("interaction_mode")
    if isinstance(mode, str) and mode.strip() == "quiet":
        return "lie"

    emotion = state.get("emotion")
    if not isinstance(emotion, str) or not emotion.strip():
        emotion = frame.get("emotion")
    if not isinstance(emotion, str):
        return "normal"
    return _emotion_sprite_key(emotion)


class PetApp:
    def __init__(self):
        self.app = QApplication.instance() or QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setApplicationName(APP_NAME)
        self.app.setApplicationDisplayName(APP_NAME)
        self.app.setOrganizationName(APP_NAME)
        self._app_icon = make_app_icon()
        self.app.setWindowIcon(self._app_icon)
        self._visible = False
        # 拖拽状态：由 DRAG_START/DRAG_END 事件维护，用于让动画器显示“被拎起”姿态。
        self._dragging = False
        # 拖拽甩动：按窗口水平速度积分的倾角，松手后回正。
        self._drag_lean = 0.0
        self._drag_vx = 0.0
        self._drag_sample = None
        # 当前角色形态集中在此变量；启动时读取上次选择，未保存过则用默认形态。
        self._sprite_form = DEFAULT_FORM
        self.sprite_store = get_sprite_store()

        self._data_dir = _resolve_data_dir()
        self._settings_path = self._data_dir / SETTINGS_FILENAME
        self._settings = core_adapter.load_settings(self._settings_path)
        self._sprite_form = self._read_saved_form()
        _guide_settings = self._settings.get("guide")
        self._guide_seen = (
            isinstance(_guide_settings, dict) and _guide_settings.get("seen") is True
        )
        self._guide_dialog = None

        # 本地小模型对话：模型与推理引擎都随包落在本机，请求只发往 127.0.0.1。
        # 找不到模型时 available 为 False，全部对话自动退回内置规则。
        self._llm = llm_client.LocalChatModel(
            llm_client.resolve_base_dir(_PROJECT_ROOT),
            log_dir=self._data_dir / "logs",
        )
        self._llm_history: list = []
        self._llm_generation = 0
        # 后台预热状态：就绪前不发起模型请求，直接走内置规则即时回复。
        self._llm_ready = True
        self._llm_warming = False
        self._llm_error = ""
        self._llm_chat_started = 0.0
        self._llm_warm_token = 0
        self._llm_warm_started = 0.0
        self._llm_warm_bus = _LlmWarmBus(self._on_llm_warm_done)
        self._llm_bus = _LlmResultBus(self._on_llm_reply)
        # 点击即兴台词：独立结果总线 + 请求令牌；同一时间只允许一条在途，过期的忽略。
        self._click_llm_bus = _LlmResultBus(self._on_click_llm_reply)
        self._click_llm_token = 0
        self._click_llm_pending = False
        self._click_llm_started = 0.0
        self._click_recent_lines: list = []
        self._llm_pool = QThreadPool(self.app)
        self._llm_pool.setMaxThreadCount(1)
        _chat_settings = self._settings.get("chat")
        _saved_llm = _chat_settings.get("local_model") if isinstance(_chat_settings, dict) else None
        # 离屏环境（单测/自动化）默认不启用，避免测试顺带拉起真的推理进程；
        # 需要端到端验证时用 PET_FORCE_LOCAL_MODEL=1 显式打开。
        _forced_llm = os.environ.get("PET_FORCE_LOCAL_MODEL") == "1"
        _blocked_llm = os.environ.get("PET_DISABLE_LOCAL_MODEL") == "1" or (
            os.environ.get("QT_QPA_PLATFORM") == "offscreen" and not _forced_llm
        )
        self._llm_enabled = (not _blocked_llm) and (
            bool(_saved_llm) if isinstance(_saved_llm, bool) else bool(self._llm.available)
        )

        # 帧定时器先创建，避免初始化阶段的几何信号访问未定义对象
        self._save_timer = QTimer(self.app)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self._save_settings_now)

        # 1) 初始化 core（纯代码核心，不再有 mock / AI）
        screen = self.app.primaryScreen().availableGeometry()
        full_screen = self.app.primaryScreen().geometry()
        self._screen_size = (int(full_screen.width()), int(full_screen.height()))
        self.config = core_adapter.pet_init(screen.width(), screen.height())
        window_settings = self._settings.get("window", {})
        pet_w = int(window_settings.get("width", 200) or 200)
        pet_h = int(window_settings.get("height", 200) or 200)
        self._window_x = int(window_settings.get("x", 100))
        self._window_y = int(window_settings.get("y", 100))
        print("[ui] 后端:", core_adapter.backend(), "| 尺寸:", pet_w, "x", pet_h)
        # 旧纯代码配色在 PNG 立绘上没有效果，统一把当前皮肤收敛为默认（存档同步，不影响已购道具）。
        core_adapter.pet_set_skin("default")

        # 2) 窗口 / 透明 PNG 立绘容器 / 气泡
        self.window = PetWindow()
        self.window.setWindowTitle(APP_NAME)
        self.window.setWindowIcon(self._app_icon)
        self.view = PetView(size=(pet_w, pet_h))
        # 立绘按实际显示的设备像素长边解码并做 LRU 缓存，避免 1536/1024 大图长期全部驻留。
        self.sprite_store.set_display_size(self._sprite_display_size(pet_w, pet_h))
        self.bubble = Bubble(self.window)
        self.window.set_children(self.view, self.bubble)
        self.window.set_forward_input(self.dispatch_input)
        self.window.size_changed.connect(self._schedule_save)
        self.window.size_changed.connect(self._on_pet_size_changed)
        self.window.geometry_changed.connect(self._schedule_save)

        # 3) 右键菜单
        menu_builder = ContextMenuBuilder(
            get_skin_list=self._ui_skin_list,
            set_skin=core_adapter.pet_set_skin,
            on_toggle=self.toggle_visible,
            on_about=self.show_about,
            on_quit=self.quit,
            on_zoom_in=lambda: self.window.scale_pet(1.1),
            on_zoom_out=lambda: self.window.scale_pet(0.9),
            on_zoom_reset=self.window.reset_pet_size,
            on_panel=self.open_panel,
            on_guide=self.show_guide,
            on_set_form=self.set_form,
            get_form_info=self._get_form_info,
        )
        self.window.set_menu_builder(menu_builder.build)

        # 4) 系统托盘（图标从 assets/白狼透明底.png 加载）
        self.tray = TrayIcon(
            make_tray_icon(),
            self.show_pet,
            self.hide_pet,
            self.quit,
            on_panel=self.open_panel,
            on_guide=self.show_guide,
        )
        self.window.set_on_close_to_tray(self.hide_to_tray)
        self.window.set_on_quit(self.quit)
        self.tray.show()

        # 4.6) 语音输入：麦克风录音 + 随包离线模型（按住说话，或全局热键 F8）。
        # 模型/麦克风缺失时 available 为 False，按钮自动禁用，文字输入完全不受影响。
        self._voice = voice_input.VoiceRecorder()
        # 模型查找顺序：开发态项目根 → 打包解包目录 → exe 所在目录
        # （允许把 models/asr 外置在 exe 旁边，不把 200MB+ 模型塞进 exe 本体）。
        _voice_bases = [str(_PROJECT_ROOT), str(resource_path(""))]
        if getattr(sys, "frozen", False):
            try:
                _voice_bases.append(str(Path(sys.executable).resolve().parent))
            except Exception:
                pass
        self._asr = voice_input.SpeechRecognizer(_voice_bases)
        self._voice_pool = QThreadPool(self.app)
        self._voice_pool.setMaxThreadCount(1)
        self._voice_bus = _VoiceResultBus(self._on_voice_text)
        self._voice_req = 0
        self._voice_active = False
        self._voice_anim = None
        self._voice_moving = False
        self._voice_fly_key = "fly_r"
        self._voice_pause_until = 0.0
        # 全局热键：按住说话。默认 F8（F2 在资源管理器/Excel 里是“重命名”，容易误触），
        # 可在 settings.json 的 voice.hotkey 改。
        self._voice_hotkey = "F8"
        # 语音回复（TTS）：默认关闭，开启后用随包离线参考音色念气泡。
        self._voice_reply_enabled = False
        self._voice_profile = voice_output.DEFAULT_PROFILE_NAME
        _voice_settings = self._settings.get("voice")
        if isinstance(_voice_settings, dict):
            saved_hotkey = _voice_settings.get("hotkey")
            if isinstance(saved_hotkey, str) and saved_hotkey.strip():
                self._voice_hotkey = saved_hotkey.strip().upper()
            saved_reply = _voice_settings.get("reply")
            if isinstance(saved_reply, bool):
                self._voice_reply_enabled = saved_reply
            saved_profile = _voice_settings.get("profile")
            if isinstance(saved_profile, str) and saved_profile.strip():
                self._voice_profile = saved_profile.strip()

        # 4.7) 语音输出：ZipVoice 零样本克隆，离线合成（懒加载，首次合成才吃内存）。
        # 念过的句子缓存到 data 目录，同一句第二次就是 0 延迟直接出声。
        self._tts = voice_output.SpeechSynthesizer(
            _voice_bases, cache_dir=_resolve_data_dir() / "tts_cache"
        )
        self._voice_player = voice_output.VoicePlayer()
        self._tts_pool = QThreadPool(self.app)
        self._tts_pool.setMaxThreadCount(1)
        self._tts_bus = _TtsResultBus(self._on_tts_audio)
        self._tts_req = 0
        self._speak_pending = 0.0   # >0 表示下一个新气泡要念出来
        self._speak_seen = ""       # 上一次已处理的气泡文字
        # 语音还没念完时把气泡"粘住"，别让文字先消失（合成要 1~4 秒，
        # 等语音出来时气泡往往已经收起来了）。
        self._bubble_hold_text = ""
        self._bubble_hold_until = 0.0
        self._tts_text = ""

        # 5) 控制面板（独立窗口，关闭只隐藏）
        self._panel_placed = False
        self.panel = ControlPanel(
            pet_input=self.dispatch_input,
            get_skin_list=self._ui_skin_list,
            set_skin=core_adapter.pet_set_skin,
            on_toggle_visible=self.toggle_visible,
            on_zoom_in=lambda: self.window.scale_pet(1.1),
            on_zoom_out=lambda: self.window.scale_pet(0.9),
            on_zoom_reset=self.window.reset_pet_size,
            on_reset_position=self._reset_position,
            on_show=self.show_pet,
            on_hide=self.hide_pet,
            initial_skin=self.config.get("default_skin", "") or "",
            get_ui_state=core_adapter.pet_get_ui_state,
            get_pet_size=self.window.current_pet_size,
            on_zoom_set=lambda size: self.window.set_pet_size(int(size), int(size)),
            get_form=self._get_form_info,
            set_form=self.set_form,
            get_llm_state=self._llm_state,
            on_llm_toggle=self._set_llm_enabled,
            on_voice_start=self._voice_begin,
            on_voice_stop=self._voice_end,
            on_behavior_mode=self._on_behavior_mode_changed,
            on_voice_reply=self._set_voice_reply,
            on_voice_profile=self._set_voice_profile,
            on_guide=self.show_guide,
        )
        self.panel.setWindowIcon(self._app_icon)
        self.panel.set_voice_hotkey(self._voice_hotkey)
        self.panel.set_voice_available(self._voice_available())
        self.panel.set_voice_reply_available(
            bool(self._tts.available),
            self._tts.last_error or "没有找到语音合成模型（models/tts），只能用文字气泡。",
        )
        self.panel.set_voice_profiles(self._tts.voices(), self._voice_profile)
        self.panel.set_voice_reply(self._voice_reply_enabled)

        # 6) 首启互动强度选择（已持久化则跳过）
        self._ensure_intensity_selected()

        # 7) 本机输入活动探测：快速打字 / 深夜空闲（非 Windows 自动禁用）
        self.activity_probe = InputActivityProbe(
            on_event=self.dispatch_input,
            enabled=self._activity_probe_enabled(),
        )

        # 7.5) 原创键鼠同步监听：默认关闭；只在设置开启且非 offscreen/禁用环境时安装低级钩子
        self.keymouse_listener = KeyMouseListener(parent=self.app)
        self.keymouse_listener.key_pressed.connect(self._on_global_key)
        self.keymouse_listener.key_released.connect(self._on_global_key_up)
        self.keymouse_listener.mouse_moved.connect(self._on_global_mouse)

        # 8) 帧定时器
        self.frame_timer = FrameTimer(self._on_frame)
        # 角色动作调度：独立内部计时器（ANIMATION_INTERVAL_MS=320ms/帧，> 2× 150ms 交叉溶解），
        # 只切换素材 key/pixmap，不改窗口几何。
        self.sprite_animator = SpriteAnimator(self.window)
        # 行为大脑：情境化反应 + 记忆防重复 + 主动行为（纯逻辑，不碰窗口）。
        self.behavior = BehaviorBrain()
        self._pending_reaction = None
        self._reaction_active = False
        # 单击/双击后的“只换情绪表情”倒计时；>0 时本帧 key 取 core 的情绪表情（如 happy）。
        self._click_expression_remaining = 0.0
        self._last_frame_key = "normal"
        self._was_healthy = True
        # 自主行为状态机：idle/roam/sit/sleep/groom/type/fall（纯逻辑，不碰 QPixmap/窗口）。
        # 行为模式（自动/待机/巡逻）从 settings.json 恢复，默认自动。
        self.autonomy = Autonomy(hour=time.localtime().tm_hour, mode=self._saved_behavior_mode())
        self.panel.sync_behavior_mode(self.autonomy.mode)
        # 开启键鼠同步时（人形态/Q版）：切回真实键鼠事件驱动的四帧跟随，暂停自主行为；
        # 关闭同步时由 Autonomy 的 type 状态偶发自主打字。
        self.typing_motion = TypingMotion()
        # 显示键盘时，真实敲下的按键化作字块从立绘周围掉落（纯逻辑粒子，不写盘）。
        self.key_rain = KeyRain()
        self._keymouse_enabled = False
        self._keymouse_privacy_mode = True
        self._keymouse_show_keyboard = False
        self._sync_active = False

        # 恢复窗口位置/尺寸并显示
        self.window.place_at(self._window_x, self._window_y)
        self.autonomy.configure_environment(
            screen.x(), screen.y(), screen.width(), screen.height(),
            self.window.width(), self.window.height(),
        )
        self.autonomy.sync_position(self.window.x(), self.window.y())
        self._on_frame(0.0)
        self.window.show()
        self._visible = True
        self.dispatch_input(
            iface.EVENT_WINDOW_POSITION,
            {iface.PARAM_X: int(self.window.x()), iface.PARAM_Y: int(self.window.y())},
        )
        self.open_panel()
        self._on_frame(0.0)
        self.activity_probe.start()
        self._sync_keymouse_listener()
        self.frame_timer.start()
        self.sprite_animator.start()
        self._save_settings_now()
        # 界面就绪后立刻在后台加载本地模型；加载期间聊天由内置规则秒回。
        if self._llm_enabled:
            self._start_llm_warmup()

    # ---------------- 首次启动：互动强度 ----------------
    def _activity_probe_enabled(self) -> bool:
        if os.environ.get("PET_DISABLE_ACTIVITY_PROBE", "") in ("1", "true", "True"):
            return False
        try:
            return self.app.platformName() != "offscreen"
        except Exception:
            return True

    def _ensure_intensity_selected(self):
        if "interaction" in self._settings:
            return
        level = iface.INTENSITY_MEDIUM
        try:
            headless = self.app.platformName() == "offscreen"
        except Exception:
            headless = False
        if not headless:
            labels = ["安静", "适中", "高频"]
            choice, accepted = QInputDialog.getItem(
                self.window,
                "首次启动",
                "选择互动强度（之后可在控制面板修改）：",
                labels,
                1,
                False,
            )
            mapping = {
                "安静": iface.INTENSITY_QUIET,
                "适中": iface.INTENSITY_MEDIUM,
                "高频": iface.INTENSITY_HIGH,
            }
            if accepted and choice in mapping:
                level = mapping[choice]
        self._settings.setdefault("interaction", {})["intensity"] = level
        core_adapter.pet_input(
            iface.EVENT_PANEL_SET_INTENSITY, {iface.PARAM_LEVEL: level}
        )

    # ---------------- 行为模式（自动 / 待机 / 巡逻） ----------------
    def _saved_behavior_mode(self) -> str:
        """从设备 settings 读取上次的行为模式；非法或未保存过时回退自动。"""
        saved = self._settings.get("behavior")
        if isinstance(saved, dict):
            return autonomy.normalize_mode(saved.get("mode"))
        return autonomy.MODE_AUTO

    def _set_behavior_mode(self, mode, *, announce=True, persist=True):
        """切换自主行为模式：改状态机、持久化、回填面板，必要时说一句。"""
        target = autonomy.normalize_mode(mode)
        output = self.autonomy.set_mode(target)
        if persist:
            self._settings.setdefault("behavior", {})["mode"] = target
            self._save_settings_now()
        panel = getattr(self, "panel", None)
        syncer = getattr(panel, "sync_behavior_mode", None)
        if callable(syncer):
            try:
                syncer(target)
            except Exception:
                pass
        if announce:
            self._voice_say(
                voice_command.MODE_REPLIES.get(target, ""), 3.0
            )
        return output

    def _on_behavior_mode_changed(self, mode):
        """面板下拉回调（主线程）。"""
        self._set_behavior_mode(mode, announce=False)

    # ---------------- 皮肤（PNG 立绘只保留默认） ----------------
    def _ui_skin_list(self):
        """PNG 立绘不随旧纯代码配色变化，界面只暴露一个默认皮肤。"""
        return ["default"]

    # ---------------- 形态切换 ----------------
    def _get_form_info(self):
        forms = [(key, FORM_LABELS[key]) for key in FORM_ORDER]
        return self._sprite_form, forms

    def _read_saved_form(self) -> str:
        """从设备 settings 读取上次选择的形态；非法或未保存过时回退默认形态。"""
        saved = self._settings.get("form")
        if isinstance(saved, str) and saved in FORM_ORDER:
            return saved
        return DEFAULT_FORM

    def set_form(self, form) -> bool:
        if not isinstance(form, str) or form not in FORM_ORDER:
            return False
        if form == self._sprite_form:
            return True
        self._sprite_form = form
        # 持久化形态选择，下次启动保持，不再重置为默认形态。
        self._settings["form"] = form
        self._save_settings_now()
        # 切换形态：清掉当前交互/随机动作与 idle 计时，避免把旧形态动作带过来。
        self.sprite_animator.reset()
        self.typing_motion.reset()
        self._reaction_active = False
        self._pending_reaction = None
        self._click_expression_remaining = 0.0
        self.autonomy.reset(hour=time.localtime().tm_hour, form=form)
        screen_area = self.app.primaryScreen().availableGeometry()
        self.autonomy.configure_environment(
            screen_area.x(), screen_area.y(), screen_area.width(), screen_area.height(),
            self.window.width(), self.window.height(),
        )
        self.autonomy.sync_position(self.window.x(), self.window.y())
        # 只保留新形态的立绘缓存，释放旧形态的非当前帧。
        self.sprite_store.retain_form(form)
        self._update_keymouse_flags()
        self._on_frame(0.0)
        # 同步控制面板的形态下拉（右键菜单与面板两条入口保持一致）。
        panel = getattr(self, "panel", None)
        if panel is not None and hasattr(panel, "sync_form"):
            panel.sync_form()
        return True

    # ---------------- 帧循环 ----------------
    def _intimacy_band(self, state) -> str:
        try:
            return band_of(state["intimacy"]["current"])
        except Exception:
            return "low"

    def _drag_sprite_key(self) -> str:
        """拖拽时使用「被揪后颈」单帧素材；该形态缺这张图时退回腾空帧，不再播挣扎循环。"""
        form = self._sprite_form
        try:
            if self.sprite_store.has(form, "held"):
                return "held"
        except Exception:
            pass
        return self.sprite_animator.resolve("normal", form=form, dragging=True)

    def _emotion_expression_key(self, state):
        """core 正在表达的情绪 → 本帧要显示的立绘 key；返回 None 表示不接管。

        判定用 emotion_remaining > 0，而不是 emotion != normal：
        存档恢复的情绪 remaining 为 0、不会衰减，用名字判断会让读档后一直卡在旧表情。
        """
        if not isinstance(state, dict):
            return None
        try:
            remaining = float(state.get("emotion_remaining") or 0.0)
        except (TypeError, ValueError, OverflowError):
            return None
        if remaining != remaining or remaining <= 0.0:
            return None
        key = _emotion_sprite_key(state.get("emotion"))
        return None if key == "normal" else key

    def _update_drag_lean(self, dt) -> None:
        try:
            step_dt = float(dt)
        except (TypeError, ValueError, OverflowError):
            step_dt = 0.0

        if self._dragging:
            now = time.monotonic()
            pos = (self.window.x(), self.window.y())
            sample = self._drag_sample
            if isinstance(sample, tuple) and len(sample) == 2:
                last_pos, last_t = sample
                span = max(1e-3, now - last_t)
                velocity = (pos[0] - last_pos[0]) / span
                blend = min(1.0, span * DRAG_VELOCITY_BLEND)
                self._drag_vx += (velocity - self._drag_vx) * blend
            self._drag_sample = (pos, now)
            target = drag_lean_target(self._drag_vx)
            follow = max(0.0, min(1.0, step_dt * DRAG_LEAN_FOLLOW))
            self._drag_lean += (target - self._drag_lean) * follow
            self.view.set_lean(self._drag_lean)
            return

        # 松手：倾角平滑回正，速度清零。
        self._drag_sample = None
        self._drag_vx = 0.0
        if abs(self._drag_lean) > 0.05:
            self._drag_lean *= max(0.0, 1.0 - step_dt * DRAG_LEAN_RECOVER)
            self.view.set_lean(self._drag_lean)
        elif self._drag_lean != 0.0:
            self._drag_lean = 0.0
            self.view.set_lean(0.0)

    def _on_frame(self, dt):
        frame = core_adapter.pet_update(dt)
        self._maybe_speak_bubble(frame)
        state = core_adapter.pet_get_ui_state()
        base_key = _resolve_sprite_key(frame, state)
        appearance = state.get("appearance") if isinstance(state, dict) else None
        if not isinstance(appearance, dict):
            appearance = {}
        headwear = appearance.get("headwear", "none")
        accessory = appearance.get("accessory", "none")
        life = state.get("life") if isinstance(state, dict) else None
        status = life.get("status") if isinstance(life, dict) else None
        hour = time.localtime().tm_hour
        band = self._intimacy_band(state)
        keymouse = state.get("keymouse") if isinstance(state, dict) else None
        self._update_keymouse_flags(keymouse)
        if self._keyboard_glyphs_active():
            self.key_rain.tick(dt, self.view.width(), self.view.height())
        else:
            self.key_rain.clear()
        self._update_drag_lean(dt)

        # 点击表情倒计时（无有效 dt 时保持不变；大 dt 直接归零回普通 idle）。
        try:
            click_dt = float(dt)
        except (TypeError, ValueError, OverflowError):
            click_dt = 0.0
        if click_dt == click_dt and 0.0 < click_dt < float("inf"):
            self._click_expression_remaining = max(
                0.0, self._click_expression_remaining - click_dt
            )

        # 行为大脑只保留点击/双击反应记忆；自主行为由 Autonomy 统一驱动。
        self.behavior.tick(dt)

        immediate = False
        healthy = status == iface.STATUS_HEALTHY

        if self._dragging:
            # 拖拽优先：用单帧“被揪住后颈”立绘，靠倾角表现甩动，不再循环多帧。
            self._pending_reaction = None
            key = self._drag_sprite_key()
            immediate = True
        elif not healthy:
            # 生命状态优先于自主行为：grave/fakedead/dying 沿用原有立绘映射。
            if self._was_healthy:
                self.autonomy.interrupt(hour=hour, form=self._sprite_form)
                self.typing_motion.reset()
                self.sprite_animator.clear_clip()
                self._reaction_active = False
                self._pending_reaction = None
                self._click_expression_remaining = 0.0
            self._was_healthy = False
            key = base_key
        else:
            self._was_healthy = True
            # 情绪表情层：core 正在表达的情绪（悬停 shy、对话情绪、深夜/复活 tender…）
            # 只要 emotion_remaining > 0 就接管本帧立绘，靠 core 的剩余时间自动收回。
            expr_key = self._emotion_expression_key(state)
            # 让反应 clip 播放器与当前形态同步（否则首次 request 会被 resolve 的
            # form 变化清掉）。
            self.sprite_animator.sync_form(self._sprite_form)
            # 1) 旧的反应 clip 通路：点击不再写入 _pending_reaction（改为只换情绪表情），
            #    保留分支以便将来其它事件复用；当前它一直是 None。
            if self._pending_reaction is not None:
                event_type = self._pending_reaction
                self._pending_reaction = None
                self.behavior.note_interaction()
                requested = self.behavior.decide_reaction(
                    event_type, self._sprite_form, band, hour
                )
                self._reaction_active = bool(
                    requested and self.sprite_animator.request(requested, "normal")
                )

            if self._reaction_active:
                key = self.sprite_animator.resolve(
                    "normal", form=self._sprite_form, dragging=False
                )
                if self.sprite_animator.active_clip_name is None:
                    # 反应动作播完：回 idle；自主循环从完整 idle 时长重新开始。
                    self._reaction_active = False
                    key = self.typing_motion.frame_key() if self._sync_active else "normal"
            elif self._click_expression_remaining > 0.0:
                # 点击轻反馈：只把本帧 key 换成 core 的情绪表情（单击/双击 → happy）
                # + core 已写好的气泡短句；不播 jump/yawn/hairfix 等动作 clip，也不推进
                # 自主状态机。倒计时结束后从完整 idle 继续（回到普通立绘）。
                key = base_key
            elif self._voice_moving:
                # 语音指令“飞过去”：窗口由缓动动画驱动，这里只出飞行帧，不推进自主位移。
                key = self._voice_fly_key
            elif time.monotonic() < self._voice_pause_until:
                # 说了“别动”：保持站立帧，自主状态机暂不接管（到点自动恢复）。
                key = "normal"
            elif self._sync_active and self.autonomy.state not in (STATE_ROAM, STATE_FALL):
                # 键鼠同步开启：跟着真实键盘/鼠标事件驱动四帧；坠落/飞行状态优先推进自主状态机。
                # 情绪表情优先于键鼠帧：跟它说话时它得先有个反应。
                self.typing_motion.tick(dt)
                key = expr_key or self.typing_motion.frame_key()
            else:
                # 2) 自主状态机：每帧只推进 dt；窗口按“逻辑坐标 + 纯视觉 bob”绝对定位。
                out = self.autonomy.tick(dt, form=self._sprite_form, hour=hour)
                # 飞行/坠落时不让表情接管（空中换站姿表情很怪），落地后表情自然过期。
                expr_ok = (
                    expr_key is not None
                    and self.autonomy.state not in (STATE_ROAM, STATE_FALL)
                )
                key = expr_key if expr_ok else out.key
                if out.dx or out.dy:
                    lx, ly = self.autonomy.position
                    bob = self.autonomy.bob_offset
                    wx, wy = int(round(lx)), int(round(ly)) + bob
                    self.window.place_at(wx, wy)
                    awx, awy = self.window.x(), self.window.y()
                    if awx != wx or awy != wy:
                        # 贴边被夹取后，逻辑位置去掉视觉 bob 再跟上窗口。
                        self.autonomy.sync_position(awx, awy - bob)

        if key == "perch" and self._last_frame_key != "perch":
            self._place_on_perch_window()
        self._last_frame_key = key
        # 待机/情绪原画默认朝左：在屏幕左 1/3 镜像成朝右（脸朝内），右 1/3 保持朝左。
        # 飞行帧按运动方向、打字帧按朝左/朝右变体选图，二者都不做整图镜像。
        screen = QGuiApplication.screenAt(self.window.pos()) or self.app.primaryScreen()
        area = screen.availableGeometry() if screen is not None else None
        mirror = False
        facing_key = key
        if area is not None:
            third = _screen_third(
                self.window.x(), self.window.width(), area.x(), area.width()
            )
            # 变体缺失时回退原正脸帧：先按分区取变体，缺帧再退回原 key。
            candidate = _typing_variant(key, third)
            # 变体素材真实存在才采用，缺帧回退原正脸帧。
            if candidate is not None and self.sprite_store.has(self._sprite_form, candidate):
                facing_key = candidate
            else:
                facing_key = key
            mirror = _should_mirror_frame(
                key, self.window.x(), self.window.width(), area.x(), area.width()
            )
        facing_pixmap = self.sprite_store.get_or_fallback(self._sprite_form, facing_key)
        if facing_pixmap is None or facing_pixmap.isNull():
            facing_key = key
            facing_pixmap = self.sprite_store.get_or_fallback(self._sprite_form, key)
        pixmap = facing_pixmap
        self.view.set_mirror(mirror)
        # 纯代码头饰 / 配饰目前只在 Q版 立绘上显示；人形态暂时不显示（equip 存档值不动，
        # 切回 Q版 会原样出现）。未知值在 PetView 内会被当作 none。
        if self._sprite_form == "chibi":
            show_headwear, show_accessory = headwear, accessory
        else:
            show_headwear, show_accessory = "none", "none"
        self.view.set_decorations(show_headwear, show_accessory)
        if immediate:
            self.view.set_sprite(pixmap, animate=False)
        # 语音还在排/正在念：core 已经收泡了也别让文字先消失。
        bubble_frame = self._hold_bubble_frame(frame)
        self.window.apply_frame(bubble_frame, pixmap)
        # 立绘切换（御剑飞行/坠落等状态帧、反应）统一走 150ms cross-fade。
        self.view.tick_crossfade(dt)
        self.view.tick_decorations(dt)
        # 新自主行为下不再叠加代码绘制的键盘（白狼任何情况都无键盘）。
        self.view.set_keyboard(None)
        # 把本帧的按键字块快照交给视图绘制（空快照不触发额外重绘）。
        self.view.set_key_drops(self.key_rain.drops)
        if self.panel.isVisible():
            self.panel.update_pet_frame(frame, pixmap)
            avatar = getattr(self.panel, "_avatar", None)
            if avatar is not None:
                avatar.set_mirror(mirror)
                avatar.set_decorations(show_headwear, show_accessory)
                avatar.tick_crossfade(dt)
                avatar.tick_decorations(dt)
        ox = frame.get(iface.KEY_OFFSET_X, 0)
        oy = frame.get(iface.KEY_OFFSET_Y, 0)
        if ox or oy:
            self.window.move_by(ox, oy)
            self.autonomy.sync_position(self.window.x(), self.window.y())

    # ---------------- 原创键鼠同步监听 ----------------
    def _keymouse_hooks_disabled(self) -> bool:
        if os.environ.get("PET_DISABLE_KEYMOUSE_HOOK", "") in ("1", "true", "True"):
            return True
        try:
            return self.app.platformName() == "offscreen"
        except Exception:
            return True

    def _sync_keymouse_listener(self):
        """根据 core 中的总开关启动/停止低级钩子；关闭时不监听任何键鼠。"""
        listener = getattr(self, "keymouse_listener", None)
        try:
            enabled = bool(core_adapter.pet_get_ui_state().get("keymouse", {}).get("enabled", False))
        except Exception:
            enabled = False
        if listener is not None:
            # 语音热键（F2）也要用到同一个低级钩子：即使键鼠同步关闭，
            # 只要语音可用就保持监听，否则桌宠在桌面上时按 F2 没反应。
            should_run = (enabled or self._voice_hotkey_enabled()) and not self._keymouse_hooks_disabled()
            if should_run:
                if not listener.running:
                    started = listener.start()
                    if not started:
                        print("[ui] 键鼠同步监听未启动:", listener.last_error or "当前平台不可用")
            elif listener.running:
                listener.stop()

    def _on_pet_size_changed(self, width, height):
        """窗口缩放后按新的显示尺寸重新解码立绘，并更新自主移动边界。"""
        try:
            self.sprite_store.set_display_size(self._sprite_display_size(width, height))
        except (TypeError, ValueError, OverflowError):
            pass
        try:
            area = self.app.primaryScreen().availableGeometry()
            self.autonomy.configure_environment(
                area.x(), area.y(), area.width(), area.height(),
                self.window.width(), self.window.height(),
            )
            self.autonomy.sync_position(self.window.x(), self.window.y())
        except Exception:
            pass

    def _update_keymouse_flags(self, keymouse=None):
        """同步键鼠开关/隐私/键盘可见状态，并处理“进入/退出键鼠跟随模式”。"""
        if keymouse is None:
            try:
                keymouse = core_adapter.pet_get_ui_state().get("keymouse", {})
            except Exception:
                keymouse = {}
        if not isinstance(keymouse, dict):
            keymouse = {}
        was_privacy = bool(getattr(self, "_keymouse_privacy_mode", False))
        self._keymouse_enabled = bool(keymouse.get("enabled"))
        self._keymouse_privacy_mode = bool(keymouse.get("privacy_mode"))
        self._keymouse_show_keyboard = bool(keymouse.get("show_keyboard"))
        if self._keymouse_privacy_mode and not was_privacy:
            # 切到隐私模式：清掉还在下落的键名字块，避免旧字母继续显示。
            rain = getattr(self, "key_rain", None)
            if rain is not None:
                rain.clear()
        wanted = (
            self._keymouse_enabled
            and self._keymouse_show_keyboard
            and self._sprite_form in TYPE_FORMS
        )
        was = bool(getattr(self, "_sync_active", False))
        self._sync_active = wanted
        if wanted != was:
            motion = getattr(self, "typing_motion", None)
            if motion is not None:
                motion.reset()
            autonomy = getattr(self, "autonomy", None)
            if wanted and autonomy is not None:
                # 进入同步跟随：暂停自主循环（清掉可能正在进行的自主 type/roam 等）。
                autonomy.interrupt(hour=time.localtime().tm_hour, form=self._sprite_form)
        return wanted

    def _keyboard_glyphs_active(self) -> bool:
        """「显示键盘」且可按字块的状态：键鼠同步开启 + 显示键盘 + 人/Q版形态。

        隐私模式不关闭字块雨，只是由 ``_spawn_key_glyph`` 把键名换成中性圆点。
        """
        return bool(
            self._keymouse_enabled
            and self._keymouse_show_keyboard
            and self._sprite_form in TYPE_FORMS
        )

    def _spawn_key_glyph(self, key_name) -> None:
        """把一次真实按键丢成下落字块；隐私模式只显示中性圆点，不泄露键名。"""
        try:
            if not self._keyboard_glyphs_active():
                return
            label = "•" if self._keymouse_privacy_mode else key_name
            self.key_rain.spawn(label, self.view.width(), self.view.height())
        except Exception:
            return

    def _interrupt_autonomy(self, *, sync_position=False):
        """用户互动（点击/双击/对话/拖拽）立即打断自主状态回 idle。"""
        # 任何新的互动都会结束上一条点击表情（点击分支会在调用后再重新计时）。
        self._click_expression_remaining = 0.0
        autonomy = getattr(self, "autonomy", None)
        if autonomy is None:
            return
        motion = getattr(self, "typing_motion", None)
        if motion is not None:
            motion.reset()
        if sync_position:
            autonomy.sync_position(self.window.x(), self.window.y())
        autonomy.interrupt(hour=time.localtime().tm_hour, form=self._sprite_form)

    def _sprite_display_size(self, width, height) -> int:
        """实际显示长边（逻辑像素 × 设备像素比），作为立绘解码目标尺寸。"""
        base = max(int(width), int(height))
        try:
            dpr = float(self.view.devicePixelRatioF())
        except Exception:
            dpr = 1.0
        return max(1, int(round(base * max(1.0, dpr))))

    def _on_global_key(self, key_name):
        name = str(key_name)
        # 全局热键（默认 F8）= 按住说话。作为语音热键时直接吞掉，不再驱动打字动作。
        if self._voice_hotkey_enabled() and name == self._voice_hotkey:
            self._voice_begin()
            return
        # 钩子可能只为语音热键而运行：键鼠同步关闭时不转发按键，保持原来的行为。
        if not self._keymouse_enabled:
            return
        self.dispatch_input(iface.EVENT_KEYMOUSE_KEY, {iface.PARAM_KEY: name})

    def _on_global_key_up(self, key_name):
        name = str(key_name)
        if self._voice_hotkey_enabled() and name == self._voice_hotkey:
            self._voice_end()
            return
        if not self._keymouse_enabled:
            return
        self.dispatch_input(iface.EVENT_KEYMOUSE_KEY_UP, {iface.PARAM_KEY: name})

    def _on_global_mouse(self, x, y):
        if not self._keymouse_enabled:
            return
        self.dispatch_input(
            iface.EVENT_KEYMOUSE_MOUSE,
            {
                iface.PARAM_X: int(x), iface.PARAM_Y: int(y),
                "screen_width": int(self._screen_size[0]),
                "screen_height": int(self._screen_size[1]),
            },
        )

    # ---------------- 语音输入：按住说话 / F2，离线识别 ----------------
    def _voice_say(self, text, duration=3.0):
        """让宠物用气泡说一句（复用 core 的 panel_say，不额外落盘）。"""
        if not text:
            return
        # 录音期间不出声（会串音），静音时把这句话也念出来。
        # 窗口给足 60 秒：本地模型推理偶尔很慢，气泡晚到几秒也不能当成"不用念"。
        if not getattr(self, "_voice_active", False):
            self._speak_pending = time.monotonic() + 60.0
        try:
            core_adapter.pet_input(
                iface.EVENT_PANEL_SAY,
                {iface.PARAM_TEXT: str(text), iface.PARAM_DURATION: float(duration)},
            )
        except Exception:
            pass

    def _voice_status(self, text):
        """把语音状态写到面板提示行（面板没开也不报错）。"""
        panel = getattr(self, "panel", None)
        setter = getattr(panel, "set_voice_status", None)
        if callable(setter):
            try:
                setter(text)
            except Exception:
                pass

    def _voice_available(self) -> bool:
        """模型和麦克风都在才可用；任一缺失都静默降级为纯文字。"""
        try:
            return bool(self._asr.available) and bool(self._voice.available())
        except Exception:
            return False

    # ---------------- 语音回复：离线克隆 TTS ----------------
    def _set_voice_reply(self, on: bool):
        """面板开关：打开后用随包离线参考音色念气泡。"""
        self._voice_reply_enabled = bool(on)
        if not on:
            self._tts_req += 1  # 作废在途合成
            try:
                self._voice_player.stop()
            except Exception:
                pass
        self._settings.setdefault("voice", {})["reply"] = bool(on)
        self._save_settings_now()
        if on:
            self._warmup_voice()
        self._voice_status(
            "语音回复已打开，她会用离线音色念出回复。" if on else "语音回复已关闭，只显示文字。"
        )

    def _set_voice_profile(self, name):
        self._voice_profile = str(name or voice_output.DEFAULT_PROFILE_NAME)
        self._settings.setdefault("voice", {})["profile"] = self._voice_profile
        self._save_settings_now()

    def _warmup_voice(self):
        """程序启动时若语音回复已经开着，先把音频流和 TTS 模型都建好。

        音频设备第一次开流有一次与音量无关的起振瞬态；让它落在程序刚启动
        的静音里，而不是第一句话的开头。TTS 引擎的构建（3~6 秒）也一起在
        后台做掉，免得第一句话「文字显示完了才开始出声」。
        """
        try:
            self._voice_player.warmup(24000)
        except Exception:
            pass
        self._warmup_tts()

    def _warmup_tts(self):
        """后台预加载 TTS 模型；已经加载过就什么都不做。"""
        tts = getattr(self, "_tts", None)
        if tts is None or getattr(tts, "loaded", False):
            return
        pool = getattr(self, "_tts_pool", None)
        if pool is None:
            return
        try:
            pool.start(_TtsWarmWorker(tts))
        except Exception:
            pass

    def _speak(self, text):
        """交给后台线程合成并播放；新的一句会打断还没出声的旧一句。"""
        text = str(text or "").strip()
        if not text or not self._voice_reply_enabled or not self._tts.available:
            return
        self._tts_req += 1
        token = self._tts_req
        self._tts_text = text
        try:
            self._voice_player.stop()
        except Exception:
            pass
        try:
            self._tts_pool.start(_TtsWorker(self._tts, text, self._tts_bus, token))
        except Exception:
            pass

    def _on_tts_audio(self, samples, rate, token):
        """主线程：合成回来了就播（被新一句作废的丢弃）。"""
        if token != getattr(self, "_tts_req", 0):
            return
        if samples is None or not rate or not self._voice_reply_enabled:
            # 这句没合成出来：别再粘着气泡，省得文字一直挂在那儿。
            if token == getattr(self, "_tts_req", 0):
                self._bubble_hold_until = min(
                    self._bubble_hold_until, time.monotonic() + 1.0
                )
            return
        try:
            self._voice_player.play_samples(samples, rate)
        except Exception:
            pass
        # 用音频真实长度改写粘泡截止：多留 1.2 秒，让她说完、话停住再收。
        spoken = len(samples) / float(rate)
        hold_text = getattr(self, "_tts_text", "") or self._bubble_hold_text
        if hold_text:
            self._bubble_hold_text = hold_text
            self._bubble_hold_until = max(
                self._bubble_hold_until, time.monotonic() + spoken + 1.2
            )

    def _maybe_speak_bubble(self, frame):
        """气泡一变就判断要不要念：只有对话回复/语音指令回应标记过的才念。"""
        if not self._voice_reply_enabled or not isinstance(frame, dict):
            return
        text = str(frame.get(iface.KEY_BUBBLE_TEXT) or "").strip()
        if not text:
            self._speak_seen = ""
            return
        # 同一句话只念一次：core 每帧都会把当前气泡重发一遍，不去重就会一帧念一遍。
        if text == self._speak_seen:
            return
        self._speak_seen = text
        if text in NON_SPEECH_BUBBLE_TEXTS:
            # 不消费本轮 _speak_pending：等真正的回复出现时仍要念出来。
            return
        if self._speak_pending <= 0 or time.monotonic() > self._speak_pending:
            return  # 系统提示类气泡（打字/回来/点击等），不念，免得吵
        self._speak_pending = 0.0
        self._bubble_hold_text = text
        self._bubble_hold_until = time.monotonic() + self._speech_eta(text)
        self._speak(text)

    @staticmethod
    def _speech_eta(text):
        """粗估一句「文字出现 → 念完」要多久：合成（比实时慢一点）+ 播放 + 收尾。"""
        n = max(1, len(str(text or "")))
        return 0.6 + n * 0.10 + 0.35 + n * 0.19 + 0.6

    def _hold_bubble_frame(self, frame):
        """语音还没念完时，core 把气泡收起来了也继续显示那句话。

        合成一句话要 1~4 秒，而 core 的气泡只挂两三秒：不粘住的话会出现
        「文字先闪完、过一会儿才听见声音」。真正开念时 ``_on_tts_audio``
        会用音频真实长度改写这里的截止时间。
        """
        if not self._voice_reply_enabled or not isinstance(frame, dict):
            return frame
        hold = self._bubble_hold_text
        if not hold:
            return frame
        if time.monotonic() >= self._bubble_hold_until:
            self._bubble_hold_text = ""
            return frame
        text = str(frame.get(iface.KEY_BUBBLE_TEXT) or "").strip()
        if text == hold:
            return frame
        if text:
            # core 已经换成新的一句：让新的接管，旧的不再粘。
            self._bubble_hold_text = ""
            return frame
        patched = dict(frame)
        patched[iface.KEY_SHOW_BUBBLE] = True
        patched[iface.KEY_BUBBLE_TEXT] = hold
        return patched

    def _voice_hotkey_enabled(self) -> bool:
        return bool(getattr(self, "_voice_hotkey", "")) and self._voice_available()

    def _voice_begin(self):
        """开始录音（面板按钮与全局热键共用）。"""
        if getattr(self, "_voice_active", False):
            return
        if not self._asr.available:
            self._voice_status("没找到语音模型（models/asr），先用文字聊吧。")
            return
        if not self._voice.start():
            reason = self._voice.last_error or "麦克风不可用"
            self._voice_status("麦克风打不开：%s" % reason)
            return
        self._voice_active = True
        self._voice_req += 1  # 作废上一轮还在路上的识别
        self._voice_status("在听……说完松开。")
        self._voice_say("嗯，你说。", 8.0)
        # 说话时先停下自主漫游，免得它一边听一边飞走。
        self._interrupt_autonomy(sync_position=True)

    def _voice_end(self):
        """松开：停止录音，把识别丢到后台线程，绝不卡住 30fps 帧循环。"""
        if not getattr(self, "_voice_active", False):
            return
        self._voice_active = False
        result = self._voice.stop()
        if not result:
            self._voice_status("没听清，再说一次？")
            return
        samples, rate = result
        self._voice_status("识别中……")
        token = self._voice_req
        try:
            self._voice_pool.start(
                _VoiceWorker(self._asr, samples, rate, self._voice_bus, token)
            )
        except Exception:
            self._voice_status("识别线程没起来，再说一次？")

    def _on_voice_text(self, text, token):
        """主线程：识别结果到了。过期结果直接丢，空结果提示再说一次。"""
        try:
            token = int(token)
        except (TypeError, ValueError, OverflowError):
            return
        if token != self._voice_req:
            return
        clean = text.strip() if isinstance(text, str) else ""
        if not clean:
            self._voice_status("没听清，再说一次？")
            self._voice_say("没听清。", 2.5)
            return
        self._apply_voice_command(voice_command.parse_command(clean), clean)

    def _perform_zoom_command(self, cmd) -> str:
        """执行缩放指令（语音或文字输入共用）；返回要说的气泡文案。"""
        direction = cmd.get("direction") if isinstance(cmd, dict) else ""
        if direction not in voice_command.ZOOM_DIRECTIONS:
            return "这个大小我没听懂。"
        try:
            current = int(self.window.current_pet_size()[0])
        except Exception:
            current = voice_command.ZOOM_DEFAULT
        target = voice_command.zoom_target(current, direction)
        if target == current:
            if direction in ("in", "max"):
                return "已经最大了。"
            if direction in ("out", "min"):
                return "已经最小了。"
            return voice_command.command_reply(cmd) or "大小没变。"
        # 自己的窗口大小自己调：停掉自主漫游，等比缩放并保持底边不跳动。
        self._interrupt_autonomy(sync_position=True)
        self._reaction_active = False
        try:
            self.sprite_animator.clear_clip()
        except Exception:
            pass
        self.window.set_pet_size(target, target, animate=True)
        return voice_command.command_reply(cmd) or "大小调好了。"

    def _apply_voice_command(self, cmd, text):
        """把解析结果落到界面：移动窗口 / 缩放 / 停下 / 切换行为模式 / 聊天。"""
        if not isinstance(cmd, dict):
            return
        action = cmd.get("action")
        window_size = (self.window.width(), self.window.height())
        area = self._current_screen_area()

        if action == "move":
            target = voice_command.resolve_anchor(cmd.get("anchor"), area, window_size)
            if target is None:
                self._voice_status("这个位置我没听懂。")
                return
            self._voice_move_to(*target)
            self._voice_say(voice_command.command_reply(cmd), 3.0)
            self._voice_status("听到了：「%s」" % text)
            return

        if action == "move_rel":
            step = voice_command.STEP_PX
            dx = int(cmd.get("dx") or 0) * step
            dy = int(cmd.get("dy") or 0) * step
            self._voice_move_to(self.window.x() + dx, self.window.y() + dy, duration=320)
            self._voice_say(voice_command.command_reply(cmd), 3.0)
            self._voice_status("听到了：「%s」" % text)
            return

        if action == "come":
            x = area[0] + (area[2] - window_size[0]) // 2
            y = area[1] + area[3] - window_size[1]
            self._voice_move_to(x, y)
            self._voice_say(voice_command.command_reply(cmd), 3.0)
            self._voice_status("听到了：「%s」" % text)
            return

        if action == "mode":
            mode = cmd.get("mode")
            if mode not in voice_command.MODE_NAMES:
                self._voice_status("这个模式我没听懂。")
                return
            self._interrupt_autonomy(sync_position=True)
            self._set_behavior_mode(mode)
            self._voice_status("听到了：「%s」" % text)
            return

        if action == "zoom":
            reply = self._perform_zoom_command(cmd)
            self._voice_say(reply, 3.0)
            self._voice_status("听到了：「%s」" % text)
            return

        if action == "stop":
            # 停 90 秒：期间自主状态机不接管，它就在原地待着。
            self._voice_pause_until = time.monotonic() + 90.0
            self._interrupt_autonomy(sync_position=True)
            self._voice_say(voice_command.command_reply(cmd), 3.0)
            self._voice_status("听到了：「%s」" % text)
            return

        # 其余当聊天：与手动输入同一条链路（面板回显 + 本地模型/规则对话 + 落盘）。
        panel = getattr(self, "panel", None)
        appender = getattr(panel, "append_user_text", None)
        if callable(appender):
            try:
                appender(text)
            except Exception:
                pass
        self._voice_status("听到了：「%s」" % text)
        self._interrupt_autonomy()
        self.dispatch_input(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: text})

    def _current_screen_area(self):
        """宠物窗口当前所在屏的可用区域 (x, y, w, h)。"""
        try:
            screen = QGuiApplication.screenAt(self.window.pos()) or self.app.primaryScreen()
            area = screen.availableGeometry()
            return (int(area.x()), int(area.y()), int(area.width()), int(area.height()))
        except Exception:
            return (0, 0, 1920, 1040)

    def _voice_move_to(self, x, y, duration=520):
        """平滑飞到目标位置：飞行帧 + 400~600ms 缓动，不用瞬移。"""
        target = (int(x), int(y))
        start = (int(self.window.x()), int(self.window.y()))
        if target == start:
            return
        anim = getattr(self, "_voice_anim", None)
        if anim is not None:
            try:
                anim.stop()
            except Exception:
                pass
        self._reconfigure_for_current_screen()
        self._interrupt_autonomy(sync_position=True)
        try:
            self.sprite_animator.clear_clip()
        except Exception:
            pass
        # 按左右方向选飞行帧（素材已存在）；没素材时 SpriteStore 会回退 normal。
        self._voice_fly_key = "fly_r" if target[0] >= start[0] else "fly_l"
        self._voice_moving = True
        anim = QVariantAnimation(self.window)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(max(120, int(duration)))
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(
            lambda value, s=start, t=target: self._voice_move_step(value, s, t)
        )
        anim.finished.connect(self._voice_move_done)
        anim.start(QVariantAnimation.DeleteWhenStopped)
        self._voice_anim = anim

    def _voice_move_step(self, value, start, target):
        try:
            progress = float(value)
        except (TypeError, ValueError, OverflowError):
            return
        x = int(round(start[0] + (target[0] - start[0]) * progress))
        y = int(round(start[1] + (target[1] - start[1]) * progress))
        self.window.place_at(x, y)

    def _voice_move_done(self):
        self._voice_anim = None
        self._voice_moving = False
        try:
            self.autonomy.sync_position(self.window.x(), self.window.y())
        except Exception:
            pass
        self.dispatch_input(
            iface.EVENT_WINDOW_POSITION,
            {iface.PARAM_X: int(self.window.x()), iface.PARAM_Y: int(self.window.y())},
        )

    # ---------------- 本地小模型 ----------------
    def _log_event(self, event, **fields):
        """把本地模型链路状态写到 logs/app.log；只记技术状态，不记用户或宠物原话。"""
        try:
            log_dir = self._data_dir / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            record = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": str(event)}
            record.update(fields)
            with open(log_dir / "app.log", "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _llm_backend_label(self):
        device = getattr(self._llm, "_device", "") or ""
        if device:
            return "gpu:" + str(device)
        return "gpu" if getattr(self._llm, "prefer_gpu", lambda: False)() else "cpu"

    def _llm_status_text(self):
        if not bool(getattr(self._llm, "available", False)):
            return "未找到本地模型，当前使用内置规则对话。"
        if not self._llm_enabled:
            return ""
        if self._llm_warming:
            return "本地模型正在后台准备，期间先用内置对话；就绪后自动增强。"
        if not self._llm_ready:
            return "本地模型暂未就绪，已由内置对话即时回复；可关闭再打开重试。"
        return ""

    def _refresh_llm_status(self):
        panel = getattr(self, "panel", None)
        sync = getattr(panel, "sync_llm_status", None)
        if callable(sync):
            try:
                sync()
            except Exception:
                pass

    def _llm_state(self):
        """给控制面板的 (可用, 已启用, 状态提示)。"""
        available = bool(getattr(self._llm, "available", False))
        return available, bool(available and self._llm_enabled), self._llm_status_text()

    def _start_llm_warmup(self):
        """在后台加载本地模型；非阻塞，就绪前由内置规则即时回复。"""
        if not self._llm_enabled or not getattr(self._llm, "available", False):
            self._llm_ready = False
            self._refresh_llm_status()
            return False
        if self._llm_warming:
            return False
        ensure_started = getattr(self._llm, "ensure_started", None)
        if not callable(ensure_started):
            # 单测/注入的轻量模型不需要真实预热。
            self._llm_ready = True
            return False
        self._llm_ready = False
        self._llm_warming = True
        self._llm_error = ""
        self._llm_warm_token += 1
        token = self._llm_warm_token
        self._llm_warm_started = time.monotonic()
        label = getattr(self._llm, "model_label", lambda: "")()
        self._log_event(
            "llm_warmup_start",
            model=str(label or ""),
            backend=self._llm_backend_label(),
            timeout_s=LLM_WARMUP_TIMEOUT_SECONDS,
        )
        try:
            self._llm_pool.start(
                _LlmWarmWorker(
                    self._llm,
                    self._llm_warm_bus,
                    timeout=LLM_WARMUP_TIMEOUT_SECONDS,
                    token=token,
                )
            )
        except Exception as exc:
            self._llm_warming = False
            self._llm_ready = False
            self._llm_error = "%s: %s" % (type(exc).__name__, exc)
            self._log_event("llm_warmup_start_error", error=self._llm_error)
            self._refresh_llm_status()
            return False
        self._refresh_llm_status()
        return True

    def _on_llm_warm_done(self, ok, error, token=0):
        """主线程：预热完成（或失败）；只在当前启用且令牌有效时更新状态。"""
        if token != self._llm_warm_token:
            # 预热途中被关闭：可能刚刚才拉起进程，再收一次，避免留下空闲服务。
            if not self._llm_enabled:
                try:
                    self._llm.stop()
                except Exception:
                    pass
            return
        self._llm_warming = False
        self._llm_ready = bool(ok and self._llm_enabled)
        if self._llm_ready:
            self._llm_error = ""
        else:
            self._llm_error = str(
                error or getattr(self._llm, "last_error", "") or "本地模型未就绪"
            )
        elapsed = max(0.0, time.monotonic() - self._llm_warm_started)
        self._log_event(
            "llm_warmup_done",
            ok=bool(self._llm_ready),
            elapsed_s=round(elapsed, 3),
            backend=self._llm_backend_label(),
            error=self._llm_error,
        )
        self._refresh_llm_status()

    def _set_llm_enabled(self, enabled):
        was_enabled = bool(self._llm_enabled)
        self._llm_enabled = bool(enabled)
        self._settings.setdefault("chat", {})["local_model"] = self._llm_enabled
        self._save_settings_now()
        if not self._llm_enabled:
            self._llm_warm_token += 1
            self._llm_warming = False
            self._llm_ready = False
            self._llm_error = ""
            self._cancel_click_line()
            self._llm_history.clear()
            self._llm.stop()
            self._log_event("llm_disabled")
        else:
            if not was_enabled:
                self._llm_ready = False
                self._llm_error = ""
                self._start_llm_warmup()
            self._log_event("llm_enabled")
        self._refresh_llm_status()

    def _llm_context(self):
        """现场信息：时间 + 当前形态 + 最近一次情绪，让模型的话贴近此刻。"""
        hour = time.localtime().tm_hour
        part = "凌晨" if hour < 5 else "早上" if hour < 9 else "上午" if hour < 12 else "中午" if hour < 14 else "下午" if hour < 18 else "晚上"
        return "现在是" + part + "（" + str(hour) + "点）。"

    def _cancel_click_line(self):
        """作废还在路上的“点击即兴台词”（聊天/拖拽/关闭模型等新互动优先）。"""
        self._click_llm_token += 1
        self._click_llm_pending = False

    def _request_click_line(self, event_type):
        """点击后用本地模型即兴生成一句短反应；失败/未启用则保留 core 的默认气泡。

        同一时间只允许一条在途；再次点击不会排队堆积。20s 还没回来就当过期丢掉。
        """
        if (
            not self._llm_enabled
            or not self._llm_ready
            or not getattr(self._llm, "available", False)
        ):
            return
        now = time.monotonic()
        if self._click_llm_pending:
            if now - self._click_llm_started < CLICK_LLM_MAX_WAIT_SECONDS:
                return
            self._click_llm_token += 1  # 旧请求过期，丢弃它的结果
            self._click_llm_pending = False
        kind = "double" if event_type == iface.EVENT_DOUBLE_CLICK else "single"
        try:
            messages = llm_client.build_click_messages(
                kind,
                self._click_recent_lines,
                self._llm_context(),
                angle=random.choice(llm_client.CLICK_REACTION_ANGLES),
            )
            token = self._click_llm_token + 1
            self._click_llm_token = token
            self._click_llm_pending = True
            self._click_llm_started = now
            self._llm_pool.start(
                _LlmWorker(
                    self._llm,
                    messages,
                    self._click_llm_bus,
                    "%d:%s" % (token, kind),
                    timeout=25.0,
                    chat_kwargs={
                        "max_tokens": llm_client.CLICK_REACTION_MAX_TOKENS,
                        "temperature": llm_client.CLICK_REACTION_TEMPERATURE,
                        "top_p": llm_client.CLICK_REACTION_TOP_P,
                        "seed": random.randrange(1, 2 ** 31 - 1),
                    },
                )
            )
        except Exception:
            self._click_llm_pending = False

    def _on_click_llm_reply(self, tag, reply, _token=0):
        """主线程：点击的模型回复到了。只接受当前请求；过期/空白/重复的一律丢弃。"""
        try:
            token_text, _, _kind = str(tag).partition(":")
            token = int(token_text)
        except (TypeError, ValueError, OverflowError):
            return
        if token != self._click_llm_token:
            return
        self._click_llm_pending = False
        if not self._llm_enabled:
            return
        if time.monotonic() - self._click_llm_started > CLICK_LLM_MAX_WAIT_SECONDS:
            return
        text = reply.strip() if isinstance(reply, str) else ""
        if not text:
            return
        # 完全重复最近说过的话（忽略标点/空白）→ 不显示，保留 core 的默认气泡。
        def _norm(value):
            return "".join(ch for ch in value if ch.isalnum())
        recent_norm = {_norm(line) for line in self._click_recent_lines}
        if _norm(text) and _norm(text) in recent_norm:
            return
        self._click_recent_lines.append(text)
        if len(self._click_recent_lines) > CLICK_LLM_RECENT_LINES:
            del self._click_recent_lines[:-CLICK_LLM_RECENT_LINES]
        try:
            duration = max(3.0, min(6.0, 1.8 + 0.13 * len(text)))
            core_adapter.pet_input(
                iface.EVENT_PANEL_SAY,
                {iface.PARAM_TEXT: text, iface.PARAM_DURATION: duration},
            )
        except Exception:
            return

    def _try_local_model(self, param):
        """尝试用本地模型接管这一轮对话；返回 True 表示已转异步，事件不再交给 core。"""
        if (
            not self._llm_enabled
            or not self._llm_ready
            or not getattr(self._llm, "available", False)
        ):
            return False
        text = param.get("text")
        if not isinstance(text, str) or not text.strip():
            return False
        # 正式对话优先：作废还没回来的点击即兴台词。
        self._cancel_click_line()
        # 先给一个“在想”的气泡，真正的回复等模型回来再覆盖。
        core_adapter.pet_input(
            iface.EVENT_PANEL_SAY, {iface.PARAM_TEXT: "……", "duration": 12.0}
        )
        self._llm_chat_started = time.monotonic()
        try:
            messages = llm_client.build_messages(
                text.strip(), self._llm_history, self._llm_context()
            )
            self._log_event("llm_request", chars=len(text.strip()))
            self._llm_pool.start(
                _LlmWorker(
                    self._llm, messages, self._llm_bus, text.strip(),
                    timeout=CHAT_LLM_TIMEOUT_SECONDS,
                    token=self._llm_generation,
                )
            )
        except Exception as exc:
            self._log_event("llm_request_error", error="%s: %s" % (type(exc).__name__, exc))
            return False
        return True

    def _on_llm_reply(self, user_text, reply, token=0):
        """主线程：模型回来了就带着 reply 交给 core，失败则不带，让规则对话秒回。"""
        # 聊天记录被清空后，之前还在推理的旧回复必须作废，不能重新写回历史。
        if token != self._llm_generation:
            return
        text = user_text if isinstance(user_text, str) else ""
        if not text.strip():
            return
        answer = reply.strip() if isinstance(reply, str) else ""
        self._cancel_click_line()  # 正式对话回复优先，别让点击台词插嘴
        param = {iface.PARAM_TEXT: text}
        elapsed = max(0.0, time.monotonic() - self._llm_chat_started)
        if answer:
            param["reply"] = answer
            self._llm_history.append(["user", text])
            self._llm_history.append(["assistant", answer])
            if len(self._llm_history) > 16:
                del self._llm_history[:-16]
            self._log_event(
                "llm_reply",
                chars=len(answer),
                elapsed_s=round(elapsed, 3),
                backend=self._llm_backend_label(),
            )
        else:
            last_error = str(getattr(self._llm, "last_error", "") or "")
            if last_error or bool(getattr(self._llm, "_disabled", False)):
                self._llm_ready = False
                self._llm_error = last_error or "本地模型未就绪"
                self._refresh_llm_status()
            self._log_event(
                "llm_fallback_rule",
                elapsed_s=round(elapsed, 3),
                error=last_error,
            )
        self.dispatch_input(iface.EVENT_PANEL_TALK, param)

    # ---------------- 事件分发 ----------------
    def dispatch_input(self, event_type, param):
        param = param if isinstance(param, dict) else {}
        if event_type in (
            iface.EVENT_PANEL_CLEAR_CHAT,
            iface.EVENT_PANEL_DELETE_CHAT_MESSAGES,
        ):
            # 旧上下文全部作废：在途模型回复、点击台词、正在合成/播放的语音都不能
            # 把已经删除的旧对话重新带回面板或重新念出来。
            self._cancel_click_line()
            self._llm_generation += 1
            self._llm_history.clear()
            self._tts_req += 1
            try:
                self._voice_player.stop()
            except Exception:
                pass
            self._speak_pending = 0.0
            self._bubble_hold_text = ""
            self._bubble_hold_until = 0.0
            self._tts_text = ""
            self._speak_seen = ""
        if event_type == iface.EVENT_PANEL_TALK:
            # 正式对话优先：作废还没回来的点击即兴台词。
            self._cancel_click_line()
            # 这一轮的气泡要念出来（规则回复与模型回复都会出气泡，统一标记）。
            # 60 秒窗口：本地模型慢的时候气泡可能晚好几秒才出来，别让它过期。
            self._speak_pending = time.monotonic() + 60.0
            # 文字输入同样支持缩放指令：自己调窗口，不让本地模型“口头答应但不做”。
            if "reply" not in param:
                raw_text = param.get("text")
                cmd = voice_command.parse_command(raw_text)
                if cmd.get("action") == "zoom":
                    reply = self._perform_zoom_command(cmd)
                    self.dispatch_input(
                        event_type, {iface.PARAM_TEXT: raw_text, "reply": reply}
                    )
                    return {}
        # 本地模型优先：这一轮已经拿到回复（带 reply）就按普通对话走完存档流程。
        if (
            event_type == iface.EVENT_PANEL_TALK
            and "reply" not in param
            and self._try_local_model(param)
        ):
            self._interrupt_autonomy()
            self._reaction_active = False
            self.sprite_animator.clear_clip()
            return {}
        result = core_adapter.pet_input(event_type, param)
        if self._sync_active:
            motion = getattr(self, "typing_motion", None)
            if motion is not None:
                if event_type == iface.EVENT_KEYMOUSE_KEY:
                    motion.on_key_press(
                        param.get(iface.PARAM_KEY),
                        use_zone=not self._keymouse_privacy_mode,
                    )
                elif event_type == iface.EVENT_KEYMOUSE_KEY_UP:
                    motion.on_key_up(param.get(iface.PARAM_KEY))
                elif event_type == iface.EVENT_KEYMOUSE_MOUSE:
                    motion.on_mouse_move()
        if event_type == iface.EVENT_KEYMOUSE_KEY:
            # 显示键盘时：本次真实按键化作字块，从立绘周围掉落（松键不生成）。
            self._spawn_key_glyph(param.get(iface.PARAM_KEY))
        if event_type == iface.EVENT_DRAG_START:
            self._dragging = True
            self._drag_sample = None
            self._drag_vx = 0.0
            self._pending_reaction = None
            self._reaction_active = False
            self.sprite_animator.clear_clip()
            self._cancel_click_line()  # 拖拽优先：作废还在路上的点击台词
            self._interrupt_autonomy()
        elif event_type == iface.EVENT_DRAG_END:
            self._dragging = False
            self.behavior.note_interaction()
            self._reaction_active = False
            self._pending_reaction = None
            self.sprite_animator.clear_clip()
            # 松手前按当前所在屏重配边界，避免副屏落点沿用主屏底边。
            self._reconfigure_for_current_screen()
            # 松手随机各一半：踩上飞剑继续漫游，或失衡摔到桌面最下方。
            fall = random.random() < 0.5
            self.autonomy.sync_position(self.window.x(), self.window.y())
            hour = time.localtime().tm_hour
            self.autonomy.release_after_drag(fall, self._sprite_form, hour)
        elif event_type in (iface.EVENT_CLICK_LEFT, iface.EVENT_DOUBLE_CLICK):
            # 点击的轻反馈：core 已把情绪设为 happy（2.5s）并写好气泡短句；这里只安排
            # 一段“情绪表情”覆盖，不再写 _pending_reaction、不播任何反应动作 clip。
            self._interrupt_autonomy()  # 同时清掉上一条点击表情
            self._pending_reaction = None
            self._reaction_active = False
            self.sprite_animator.clear_clip()
            self._click_expression_remaining = CLICK_EXPRESSION_SECONDS
            # 本地模型可用时：把 core 的固定句换成它即兴生成的一句短反应（不重复）。
            self._request_click_line(event_type)
        elif event_type == iface.EVENT_PANEL_TALK:
            # 对话立即打断当前自主状态，回到 idle，回复气泡结束后继续自主循环。
            self._interrupt_autonomy()
            self._reaction_active = False
            self.sprite_animator.clear_clip()
        if event_type == iface.EVENT_PANEL_SET_INTENSITY:
            level = param.get(iface.PARAM_LEVEL)
            if level in iface.INTENSITY_LEVELS:
                self._settings.setdefault("interaction", {})["intensity"] = level
                self._save_settings_now()
        elif event_type == iface.EVENT_PANEL_SET_KEYMOUSE:
            self._sync_keymouse_listener()
            self._persist_keyboard_setting()
            self._update_keymouse_flags()
        return result

    def _persist_keyboard_setting(self):
        """把当前键盘显示状态写入设备本地 settings.json（总开关变化时默认跟随）。"""
        try:
            keymouse = core_adapter.pet_get_ui_state().get("keymouse", {})
        except Exception:
            return
        if not isinstance(keymouse, dict) or "show_keyboard" not in keymouse:
            return
        self._settings.setdefault("keyboard", {})["visible"] = bool(
            keymouse.get("show_keyboard")
        )
        self._save_settings_now()

    # ---------------- 设置持久化 ----------------
    def _schedule_save(self, *_args):
        if hasattr(self, "_save_timer"):
            self._save_timer.start()

    def _save_settings_now(self):
        if not hasattr(self, "window"):
            return False
        try:
            w, h = self.window.current_pet_size()
            self._settings["window"] = {
                "width": int(w),
                "height": int(h),
                "x": int(self.window.x()),
                "y": int(self.window.y()),
            }
            self._settings["save_version"] = core_adapter.SAVE_VERSION
            ok = core_adapter.save_settings(self._settings_path, self._settings)
            if not ok:
                print("[ui] 保存设置失败")
            return bool(ok)
        except Exception as exc:
            print("[ui] 保存设置失败:", exc)
            return False

    # ---------------- 显示 / 隐藏 ----------------
    def show_pet(self):
        was_hidden = (not self._visible) or (not self.window.isVisible())
        self.window.show()
        self.window.raise_()
        self._visible = True
        if was_hidden:
            # 安全基地：回来只平静欢迎，不扣亲密度、不责备。
            self.dispatch_input(iface.EVENT_WINDOW_RETURN, {})

    def hide_pet(self):
        self.window.hide()
        self._visible = False

    def toggle_visible(self):
        if self._visible:
            self.hide_pet()
        else:
            self.show_pet()

    def hide_to_tray(self):
        self.window.hide()
        self._visible = False
        self.tray.notify(APP_NAME, "已最小化到系统托盘，右键托盘图标可操作")

    def _reconfigure_for_current_screen(self):
        """按宠物窗口当前所在屏重算自主行为边界（多显示器兜底）。"""
        try:
            screen = QGuiApplication.screenAt(self.window.pos()) or self.app.primaryScreen()
            area = screen.availableGeometry()
            self.autonomy.configure_environment(
                area.x(), area.y(), area.width(), area.height(),
                self.window.width(), self.window.height(),
            )
        except Exception:
            return

    def _reset_position(self):
        self.window.center_bottom()
        self.dispatch_input(
            iface.EVENT_WINDOW_POSITION,
            {iface.PARAM_X: int(self.window.x()), iface.PARAM_Y: int(self.window.y())},
        )
        # 手动回到默认位置也视为用户操作：立即打断当前自主状态并在新位置继续。
        self._interrupt_autonomy(sync_position=True)

    def _place_on_perch_window(self):
        """趴栏定位到电脑上真实打开的应用窗口标题栏顶边；无可用窗口时原地不动。"""
        try:
            exclude = {int(self.window.winId())}
            panel = getattr(self, "panel", None)
            if panel is not None:
                exclude.add(int(panel.winId()))
            wins = win_env.list_app_windows(exclude)
            area = self.app.primaryScreen().availableGeometry()
            win = win_env.pick_perch_window(
                wins, self.window.x(), self.window.width(),
                pet_height=self.window.height(), area_top=area.top(),
            )
            if win is None:
                return
            x, y = win.perch_target(self.window.width(), self.window.height())
            self.window.place_at(x, y)
            self.autonomy.sync_position(self.window.x(), self.window.y())
        except Exception:
            return

    # ---------------- 控制面板 ----------------
    def open_panel(self):
        if not self._panel_placed:
            self.panel.adjustSize()
            area = self.app.primaryScreen().availableGeometry()
            self.panel.move(area.center() - self.panel.rect().center())
            self._panel_placed = True
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    def close_panel(self):
        self.panel.close()

    # ---------------- 关于 / 退出 ----------------
    def _should_auto_show_guide(self):
        """首次启动（未看过引导）自动展示；离屏自动化测试默认不弹。"""
        if self._guide_seen:
            return False
        if os.environ.get("PET_DISABLE_GUIDE") == "1":
            return False
        if os.environ.get("PET_FORCE_GUIDE") == "1":
            return True
        try:
            if self.app.platformName().lower() in ("offscreen", "minimal"):
                return False
        except Exception:
            pass
        return True

    def show_guide(self):
        """打开玩法引导（首次自动弹出；之后可从面板/右键/托盘重开）。"""
        if self._guide_dialog is None:
            from ui.guide_dialog import GuideDialog

            dialog = GuideDialog(None, voice_hotkey=self._voice_hotkey)
            dialog.finished.connect(self._on_guide_finished)
            self._guide_dialog = dialog
        self._guide_dialog.show()
        self._guide_dialog.raise_()
        self._guide_dialog.activateWindow()

    def _on_guide_finished(self, _result=0):
        """用户主动关闭引导后才记为已看；下次启动不再自动弹。"""
        if self._guide_seen:
            return
        self._guide_seen = True
        self._settings.setdefault("guide", {})["seen"] = True
        self._save_settings_now()

    def show_about(self):
        QMessageBox.about(
            self.window,
            "关于 " + APP_NAME,
            APP_NAME
            + "\n通用灵宠陪伴 · 纯离线本地响应\n透明 PNG 立绘 · 键鼠同步仅在本机实时驱动动画\n\n"
            + ownership.ownership_notice(),
        )

    def quit(self):
        self.frame_timer.stop()
        self.sprite_animator.stop()
        self.activity_probe.stop()
        self._llm_warm_token += 1
        self._llm_warming = False
        self._llm_ready = False
        try:
            self._llm.stop()
        except Exception:
            pass
        try:
            self._llm_pool.waitForDone(1500)
        except Exception:
            pass
        if getattr(self, "keymouse_listener", None) is not None:
            self.keymouse_listener.stop()
        # 退出前收掉还在进行的录音/识别，避免麦克风句柄和后台线程留在系统里。
        try:
            self._voice.stop_silently()
        except Exception:
            pass
        try:
            self._voice_pool.waitForDone(1500)
        except Exception:
            pass
        # 语音回复：停掉在途合成与播放，删临时 wav。
        self._tts_req += 1
        try:
            self._voice_player.close()
        except Exception:
            pass
        try:
            self._tts_pool.waitForDone(1500)
        except Exception:
            pass
        if getattr(self, "_guide_dialog", None) is not None:
            try:
                self._guide_dialog.blockSignals(True)
                self._guide_dialog.close()
            except Exception:
                pass
        self._save_settings_now()
        core_adapter.pet_shutdown()
        self.panel.close()
        self.tray.hide()
        self.window.hide()
        self.app.quit()

    def run(self):
        if getattr(self, "_voice_reply_enabled", False):
            QTimer.singleShot(600, self._warmup_voice)
        if self._should_auto_show_guide():
            QTimer.singleShot(900, self.show_guide)
        return self.app.exec()


# 水平镜像时不参与翻转的帧：飞行帧按行进方向本身已有左右之分；打字帧已另出朝左/朝右素材，直接选帧不翻转。
_MIRROR_EXCLUDED_KEYS: frozenset[str] = frozenset((
    "fly_r", "fly_l",
    "type_rest", "type_r", "type_l", "mouse",
))

# 打字帧左右朝向变体：基础 key -> 朝左(_l) / 朝右(_r) 素材后缀。
# 贴屏幕右缘用朝左帧（脸朝内），贴屏幕左缘用朝右帧（脸朝内），中间用原正脸帧。
_TYPING_FACING_SUFFIX: dict[str, str] = {
    "type_rest": "type_rest",
    "type_r": "type_r",
    "type_l": "type_l",
    "mouse": "mouse",
}


def _screen_third(window_x: int, window_w: int, screen_left: int, screen_width: int) -> str:
    """返回窗口中心所在屏幕分区：left / center / right。"""
    if screen_width <= 0:
        return "center"
    center_x = window_x + window_w / 2.0
    third = screen_width / 3.0
    if center_x < screen_left + third:
        return "left"
    if center_x >= screen_left + third * 2.0:
        return "right"
    return "center"


def _typing_variant(key: str, third: str) -> str | None:
    """打字帧按分区返回朝左/朝右变体 key；非打字帧返回 None。"""
    base = _TYPING_FACING_SUFFIX.get(key)
    if base is None:
        return None
    if third == "right":
        return f"{base}_l"
    if third == "left":
        return f"{base}_r"
    return key


def _resolve_facing_key(key: str, third: str) -> str:
    """按屏幕分区给打字帧拼朝左/朝右素材 key；非打字帧或中间分区原样返回。"""
    variant = _typing_variant(key, third)
    return variant if variant is not None else key


def _should_mirror_frame(key: str, window_x: int, window_w: int, screen_left: int, screen_width: int) -> bool:
    """窗口中心落在屏幕左 1/3 时返回 True（贴左缘朝屏幕内翻转）；其余位置不翻。

    待机、表情与小动作原画默认朝左：右 1/3 原样就是朝内，左 1/3 才需要镜像成朝右。
    飞行/打字帧在 ``_MIRROR_EXCLUDED_KEYS`` 中直接排除，避免翻转后方向错乱。
    """
    if not isinstance(key, str) or key in _MIRROR_EXCLUDED_KEYS:
        return False
    if screen_width <= 0:
        return False
    center_x = window_x + window_w / 2.0
    left_third = screen_left + screen_width / 3.0
    return center_x < left_third


def main():
    return PetApp().run()


def _self_test() -> None:
    """独立自测（offscreen）：透明 PNG 立绘启动、无 AI 卡片、图标读取 assets 白狼 PNG。"""
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
    old_data_dir = os.environ.get("PET_DATA_DIR")
    with tempfile.TemporaryDirectory(prefix="pet_ui_") as tmp:
        os.environ["PET_DATA_DIR"] = tmp
        try:
            pet = PetApp()
            pet.app.processEvents()
            assert pet.window.isVisible() and pet.panel.isVisible()
            assert pet._sprite_form == DEFAULT_FORM
            assert pet.view.sprite() is not None and not pet.view.sprite().isNull()
            grabbed = pet.view.grab()
            assert not grabbed.isNull()
            assert grabbed.toImage().pixelColor(0, 0).alpha() == 0
            pet.frame_timer.stop()
            pet.sprite_animator.stop()
            pet.quit()
        finally:
            if old_data_dir is None:
                os.environ.pop("PET_DATA_DIR", None)
            else:
                os.environ["PET_DATA_DIR"] = old_data_dir
    print("ui.main self-test ok")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        _self_test()
    else:
        sys.exit(main())
