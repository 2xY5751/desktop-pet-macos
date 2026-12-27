# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本地小模型对话客户端：随包带的 llama-server + 本机 GGUF 模型，全程离线。

设计约束（与项目既有约定保持一致）：
- 只放在 ui 层。core 不 import 本模块，也不 import 任何网络库，纯逻辑单测不受影响；
- 模型文件与推理引擎都在本地磁盘，请求只发到 127.0.0.1 上由本模块拉起的子进程；
- 任何一步失败（没模型 / 起不来 / 超时 / 回复不可用）都返回 None，由调用方回退本地规则对话。

对外可用的纯函数（便于离线单测）：
- `find_model_file` / `find_server_exe`：定位模型与推理引擎
- `build_messages`：拼 system + 历史 + 本轮用户输入
- `clean_reply`：清洗模型输出，过滤掉“作为 AI 我无法…”这类出戏回复
- `pick_gpu_device`：从 `--list-devices` 输出里挑独立显卡
"""
from __future__ import annotations

import atexit
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from core.paths import resolve_resource_base_dir

# ---------------- 常量的中文说明 ----------------
MODELS_DIRNAME = "models"
# 随包的 Vulkan 推理引擎目录。
LLAMA_DIRNAMES = (os.path.join("tools", "llama"),)

# 子进程生命周期兜底：正常退出走 stop()；父进程被强杀/崩溃时由 Windows 的
# kill-on-close Job Object 或 atexit 收尾，避免残留多个 llama-server 抢显存。
_ACTIVE_PROCESSES: set = set()
_ACTIVE_PROCESSES_LOCK = threading.Lock()
_LIFECYCLE_HOOKS_READY = False
_KILL_ON_CLOSE_JOB = None


def _ensure_kill_on_close_job():
    """返回一个 KILL_ON_JOB_CLOSE 的 Windows Job 句柄；非 Windows/失败返回 None。"""
    global _KILL_ON_CLOSE_JOB
    if os.name != "nt":
        return None
    if _KILL_ON_CLOSE_JOB is not None:
        return _KILL_ON_CLOSE_JOB
    try:
        import ctypes
        from ctypes import wintypes

        class _IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class _BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32),
            ]

        class _ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _BasicLimits),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return None
        info = _ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        )
        if not ok:
            kernel32.CloseHandle(handle)
            return None
        _KILL_ON_CLOSE_JOB = int(handle)
        return _KILL_ON_CLOSE_JOB
    except Exception:
        return None


def _assign_to_kill_job(process) -> None:
    job = _ensure_kill_on_close_job()
    if job is None or os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        child_handle = getattr(process, "_handle", None)
        if child_handle is not None:
            kernel32.AssignProcessToJobObject(
                wintypes.HANDLE(job), wintypes.HANDLE(int(child_handle))
            )
    except Exception:
        # 作业对象只是额外兜底；失败不影响正常 start/stop。
        pass


def _terminate_process_tree(process, timeout=3.0) -> None:
    """尽量停掉一个 Popen 子进程；幂等，不抛异常。"""
    if process is None:
        return
    try:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=timeout)
        except Exception:
            if process.poll() is None:
                process.kill()
                try:
                    process.wait(timeout=1.0)
                except Exception:
                    pass
    except Exception:
        pass


def _kill_active_processes() -> None:
    """解释器退出兜底：清理本进程登记过、仍在运行的推理子进程。"""
    with _ACTIVE_PROCESSES_LOCK:
        processes = list(_ACTIVE_PROCESSES)
    for process in processes:
        _terminate_process_tree(process, timeout=1.5)
    with _ACTIVE_PROCESSES_LOCK:
        _ACTIVE_PROCESSES.difference_update(processes)


def _register_process(process) -> None:
    global _LIFECYCLE_HOOKS_READY
    if not _LIFECYCLE_HOOKS_READY:
        atexit.register(_kill_active_processes)
        _LIFECYCLE_HOOKS_READY = True
    with _ACTIVE_PROCESSES_LOCK:
        _ACTIVE_PROCESSES.add(process)
    _assign_to_kill_job(process)


def _unregister_process(process) -> None:
    if process is None:
        return
    with _ACTIVE_PROCESSES_LOCK:
        _ACTIVE_PROCESSES.discard(process)

# 优先级从高到低：先找 7B，再退到更小的模型；分片模型只认第一片。
MODEL_CANDIDATES = (
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m.gguf",
    "qwen2.5-3b-instruct-q4_k_m.gguf",
    "qwen2.5-0.5b-instruct-q4_k_m.gguf",
)

# 每个模型“算下载完成”的最小体积：低于它就当没下完，避免半截文件被拿去加载。
MODEL_MIN_BYTES = {
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf": 3_600_000_000,
    "qwen2.5-7b-instruct-q4_k_m.gguf": 4_000_000_000,
    "qwen2.5-3b-instruct-q4_k_m.gguf": 1_600_000_000,
    "qwen2.5-0.5b-instruct-q4_k_m.gguf": 300_000_000,
}
# 小模型（随安装包分发的是 0.5B）优先纯 CPU：不依赖 Vulkan/显卡驱动，冷启动也更快。
# 只有较大的 7B 模型才自动尝试显卡；可用环境变量 PET_LLM_BACKEND=cpu|gpu 强制覆盖。
LARGE_MODEL_GPU_MIN_BYTES = 2_000_000_000
CHAT_STARTUP_TIMEOUT_SECONDS = 15.0
# 分片模型必须两片齐全，只认第一片时也检查第二片。
SPLIT_PARTS = {
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf": (
        "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
        300_000_000,
    ),
}

PERSONA = (
    "你在扮演「月言」，一只住在电脑桌面上的白狼耳少女，是用户的桌宠伙伴。"
    "规则："
    "1) 你只在对话里说一句回应用户的话，第一人称，25 个字以内，说完就停；"
    "2) 绝不写场景描写、旁白、心理活动、小说续写，绝不编号、不加小标题；"
    "3) 语气偏冷淡、嘴硬，但会用别扭的关心回应；像真人朋友一样口语聊天，不说机械设定、客服腔或空泛鸡汤；"
    "4) 不用表情符号、颜文字、括号动作，不用引号把整句包起来；"
    "5) 绝不自称 AI、助手、语言模型，也不提训练、模型、参数；"
    "6) 不知道就说不知道，不编造；不承诺联网、查资料这类你做不到的事。"
)

# 出现这些字样说明模型在“客服腔”/拒答，直接丢弃，交给本地规则对话兜底。
_BAD_MARKERS = (
    "作为ai", "作为 ai", "作为人工智能", "语言模型", "我是一个ai",
    "无法提供帮助", "无法协助", "不能提供帮助", "抱歉，我不能",
    "as an ai", "language model",
    # 实测 7B/0.5B 会冒出机械设定说明或客服腔；命中就丢弃，让规则对话兜底。
    "虚拟生物", "无饮食需求", "有什么需要帮忙", "有什么可以帮",
    "很高兴为您", "很高兴为你", "希望对你有所帮助", "时间会冲淡一切",
)

MAX_REPLY_CHARS = 60
MAX_HISTORY_MESSAGES = 12


def _norm(text: str) -> str:
    return str(text).lower().replace(" ", "")


def find_model_file(base_dir, candidates=MODEL_CANDIDATES):
    """在 base_dir/models 下按优先级找“下载完整”的模型；返回 Path 或 None。"""
    root = Path(str(base_dir)) / MODELS_DIRNAME
    for name in candidates:
        path = root / name
        minimum = int(MODEL_MIN_BYTES.get(name, 1024 * 1024))
        try:
            if not path.is_file() or path.stat().st_size < minimum:
                continue
        except OSError:
            continue
        extra = SPLIT_PARTS.get(name)
        if extra is not None:
            sibling, sibling_min = extra
            try:
                if (root / sibling).stat().st_size < sibling_min:
                    continue  # 第二片还没下完，别拿半截模型去加载
            except OSError:
                continue
        return path
    return None


def find_server_exe(base_dir):
    """找随包的 llama-server：Windows 认 .exe，macOS 认原生无后缀二进制。"""
    root = Path(str(base_dir))
    names = ("llama-server",) if sys.platform == "darwin" else ("llama-server.exe",)
    for dirname in LLAMA_DIRNAMES:
        for name in names:
            exe = root / dirname / name
            try:
                if exe.is_file():
                    return exe
            except OSError:
                continue
    return None


def pick_gpu_device(list_devices_output: str):
    """从 `llama-server --list-devices` 的输出里优先挑独显，返回设备名（如 CUDA0）。

    找不到独显就返回第一个可用设备；什么设备都没有返回 None，调用方不再传 --device。
    """
    if not isinstance(list_devices_output, str):
        return None
    fallback = None
    for raw in list_devices_output.splitlines():
        line = raw.strip()
        if not line or ":" not in line:
            continue
        name, _, rest = line.partition(":")
        name = name.strip()
        lowered_name = name.lower()
        # CUDA / Vulkan / Metal 设备名都认；Windows 上仍优先独显。
        if not (
            lowered_name.startswith("vulkan")
            or lowered_name.startswith("cuda")
            or lowered_name.startswith("metal")
            or lowered_name.startswith("mtl")
        ):
            continue
        if fallback is None:
            fallback = name
        lowered = rest.lower()
        if "nvidia" in lowered or "geforce" in lowered or "radeon" in lowered:
            return name
        if "arc" in lowered and "intel" not in lowered:
            return name
    return fallback


def pick_port():
    """找一个本机空闲端口，供 llama-server 监听。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def build_messages(user_text, history=None, extra_context=""):
    """拼 chat 请求：system（人设 + 现场信息）+ 最近若干轮历史 + 本轮输入。

    history 是 [(role, content), ...]，role 只接受 user/assistant；
    只保留最近 MAX_HISTORY_MESSAGES 条，避免长上下文拖慢推理。
    """
    system = PERSONA
    context = str(extra_context).strip()
    if context:
        system = system + "\n【当前情况】" + context
    messages = [{"role": "system", "content": system}]
    items = []
    if isinstance(history, (list, tuple)):
        for item in history:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            role, content = item[0], item[1]
            if role not in ("user", "assistant"):
                continue
            text = str(content).strip()
            if text:
                items.append({"role": role, "content": text})
    messages.extend(items[-MAX_HISTORY_MESSAGES:])
    messages.append({"role": "user", "content": str(user_text).strip()})
    return messages


CLICK_RECENT_LINES_LIMIT = 8
CLICK_REACTION_MAX_TOKENS = 48
CLICK_REACTION_TEMPERATURE = 0.95
CLICK_REACTION_TOP_P = 0.95
# 每次点击随机给模型一个“反应角度”，否则 7B 模型容易连着说几乎一样的话。
CLICK_REACTION_ANGLES: tuple[str, ...] = (
    "假装没注意到，只淡淡“嗯？”一声",
    "嘴上嫌弃，让对方把手拿开",
    "有点不耐烦地反问对方有什么事",
    "装作自己正忙，让对方别打扰",
    "嘴硬地提醒对方别随便戳",
    "小声抱怨一句，但不要用“又戳我”开头",
    "别扭地关心一句对方怎么了",
    "拿现在的时间或场合说一句",
    "无奈地叹口气",
    "像被戳到耳朵一样小小炸毛",
)


def build_click_messages(click_kind="single", recent_lines=None, extra_context="", angle=None):
    """拼「被鼠标点了一下 / 双击」的即时短反应提示词。

    与 ``build_messages`` 不同：不带对话历史（点击不是一轮对话），
    只带人设 + 现场信息 + 最近已经说过的点击台词（要求模型换一种说法，别重复）。
    ``angle`` 是这次随机指定的“反应角度”，实测能明显减少 7B 模型复读相似句。
    """
    kind = str(click_kind or "").lower()
    doubled = kind in ("double", "double_click", "dblclick")
    action = "连着点了你两下（双击）" if doubled else "轻轻点（戳）了你一下"
    system = (
        PERSONA
        + "\n【这次不是聊天，是你被鼠标点到时的即时反应】"
        + "用户没有输入任何文字，只是用鼠标" + action + "。"
        + "请用一句很短的口语回应，8~20 个字以内，只输出这一句话。"
        + "保持月言的口吻：冷淡、嘴硬、有点不情愿，但看得出来在意。"
    )
    angle_text = str(angle or "").strip()
    if angle_text:
        system += "这次请用这样的反应角度：" + angle_text + "。"
    system += (
        "完全不要用“又戳我…”这类重复句式；不要和下面列出的最近台词相同、相似，"
        "或者只换一两个语气字；不要总用同一个句式，不要每次都反问。"
        "不要解释自己是被点了，不要写括号动作、表情符号、引号或旁白。"
    )
    context = str(extra_context or "").strip()
    if context:
        system += "\n【当前情况】" + context
    recent = []
    if isinstance(recent_lines, (list, tuple)):
        for item in recent_lines[-CLICK_RECENT_LINES_LIMIT:]:
            if not isinstance(item, str):
                continue
            text = item.strip()
            if text:
                recent.append(text)
    if recent:
        system += (
            "\n【你最近被点到时已经说过的话——必须换完全不同的说法，不要重复或只改一两个语气字】\n- "
            + "\n- ".join(recent)
        )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "（用户用鼠标" + action + "，没有说话）"},
    ]


def clean_reply(raw):
    """清洗模型输出：去包裹引号、压空白、限制长度、过滤出戏回复。返回 str 或 None。"""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    # 只取第一段：模型偶尔会自己接话、续写多轮
    for cutter in ("\n", "用户", "User:"):
        idx = text.find(cutter)
        if idx > 0:
            text = text[:idx]
    text = " ".join(text.split()).strip()
    text = text.strip("\"'“”‘’「」『』")
    text = text.lstrip("：:，,")
    # 去掉编号/项目符号（模型偶尔会写成列表）
    text = re.sub(r"^[\-\*·•]?\s*\d{0,2}\s*[）).、:：]\s*", "", text).strip()
    if not text:
        return None
    # 第三人称写自己 = 写起了旁白/小说，直接判废
    if "月言正" in text or "月言看" in text or "月言坐" in text:
        return None
    lowered = _norm(text)
    for marker in _BAD_MARKERS:
        if _norm(marker) in lowered:
            return None
    if len(text) > MAX_REPLY_CHARS:
        head = text[:MAX_REPLY_CHARS]
        cut = max(head.rfind(mark) for mark in "。！？!?…")
        text = head[: cut + 1] if cut >= 12 else head.rstrip("，,、") + "…"
    return text.strip() or None


def _post_json(url, payload, timeout):
    """POST 一个 JSON 并返回解析后的 dict；失败抛异常（由调用方吞掉）。"""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _get(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.status, response.read().decode("utf-8", "ignore")


class LocalChatModel:
    """管理 llama-server 子进程并对外提供 chat()；不可用时一律返回 None。"""

    def __init__(self, base_dir, model_path=None, server_exe=None, log_dir=None, port=None):
        self.base_dir = Path(str(base_dir))
        self.model_path = Path(str(model_path)) if model_path else find_model_file(self.base_dir)
        self.server_exe = Path(str(server_exe)) if server_exe else find_server_exe(self.base_dir)
        self.log_dir = Path(str(log_dir)) if log_dir else None
        self.port = int(port or 0)
        self._process = None
        self._device = ""
        self._last_error = ""
        # 启动失败一次后本会话不再反复拉起（避免每条消息都卡着等 120 秒）。
        self._disabled = False

    # ---------- 状态 ----------
    @property
    def available(self):
        """模型和引擎都在本地，才认为可以尝试。"""
        return self.model_path is not None and self.server_exe is not None

    @property
    def last_error(self):
        return self._last_error

    def model_label(self):
        if self.model_path is None:
            return ""
        return self.model_path.name

    # ---------- 进程 ----------
    def _detect_device(self):
        if not self.prefer_gpu():
            return ""
        if self._device:
            return self._device
        try:
            result = subprocess.run(
                [str(self.server_exe), "--list-devices"],
                cwd=str(self.server_exe.parent),
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._device = pick_gpu_device((result.stdout or "") + (result.stderr or "")) or ""
        except Exception:
            self._device = ""
        return self._device

    def prefer_gpu(self):
        """是否尝试 GPU：小模型默认不用，显式 PET_LLM_BACKEND=cpu|gpu 优先。"""
        mode = os.environ.get("PET_LLM_BACKEND", "").strip().lower()
        if mode in ("cpu", "gpu"):
            return mode == "gpu"
        try:
            size = int(self.model_path.stat().st_size) if self.model_path else 0
        except (OSError, TypeError, ValueError):
            size = 0
        return size >= LARGE_MODEL_GPU_MIN_BYTES

    def _build_command(self):
        want_gpu = self.prefer_gpu()
        darwin = sys.platform == "darwin"
        # macOS 的 llama.cpp 用 Metal，不需要也不传 Windows 的 --device 名称。
        device = "" if darwin else (self._detect_device() if want_gpu else "")
        gpu_active = want_gpu and (darwin or bool(device))
        threads = max(2, min(8, os.cpu_count() or 4))
        cmd = [
            str(self.server_exe.resolve()),
            "-m", str(self.model_path.resolve()),
            "-c", "3072",
            "-ngl", "99" if gpu_active else "0",
            "-fa", "auto",
            "--host", "127.0.0.1",
            "--port", str(self.port),
            "-np", "1",
            "-t", str(threads),
            "--no-webui",
        ]
        if gpu_active and device:
            cmd.extend(["--device", device])
        # Vulkan 后端每遇到新的批形状都要现场编译着色器，导致首字 20~40 秒。
        # 把批大小钉死成 1 之后形状恒定，卡顿消失（代价是长提示词慢一些）。
        ub = os.environ.get("PET_LLM_UB")
        if not ub and darwin:
            # Metal 没有 Vulkan 的着色器重编译问题，保持较大批大小给 7B 用。
            ub = "512"
        if ub:
            cmd.extend(["-b", "512", "-ub", ub])
        else:
            cmd.extend(["-b", "512", "-ub", "1"])
        return cmd

    def ensure_started(self, timeout=120.0):
        """确保服务在跑：已就绪直接返回 True；否则拉起子进程并等 /health。"""
        if not self.available:
            self._last_error = "缺少模型或推理引擎"
            return False
        if self._disabled:
            return False
        if self._process is not None:
            if self._process.poll() is None and self._healthy(0.5):
                return True
            # 旧子进程已经退出、卡死或 /health 不健康：先收干净再换新实例，
            # 否则直接覆盖 _process 会留下无人管理的推理进程占显存。
            _unregister_process(self._process)
            _terminate_process_tree(self._process)
            self._process = None
        if not self.port:
            self.port = pick_port()
        stdout = stderr = subprocess.DEVNULL
        if self.log_dir is not None:
            try:
                self.log_dir.mkdir(parents=True, exist_ok=True)
                stderr = open(self.log_dir / "llama-server.log", "ab")
                stdout = subprocess.DEVNULL
            except OSError:
                stderr = subprocess.DEVNULL
        try:
            self._process = subprocess.Popen(
                self._build_command(),
                cwd=str(self.server_exe.parent),
                stdout=stdout,
                stderr=stderr,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            _register_process(self._process)
        except Exception as exc:  # 引擎缺失/无权限
            self._last_error = f"启动失败: {exc}"
            self._process = None
            return False
        finally:
            # 子进程已继承句柄，父进程这份要及时关掉，否则日志文件被占用删不掉。
            if hasattr(stderr, "close") and stderr is not subprocess.DEVNULL:
                try:
                    stderr.close()
                except Exception:
                    pass
        deadline = time.time() + max(5.0, float(timeout))
        while time.time() < deadline:
            if self._process.poll() is not None:
                self._last_error = "推理引擎进程已退出"
                _unregister_process(self._process)
                self._process = None
                self._disabled = True
                return False
            if self._healthy(0.8):
                return True
            time.sleep(0.3)
        self._last_error = "推理引擎启动超时"
        # 超时也要收掉加载中的子进程；它可能稍后加载成功并一直常驻。
        _unregister_process(self._process)
        _terminate_process_tree(self._process)
        self._process = None
        self._disabled = True
        return False

    def _healthy(self, timeout=1.0):
        if not self.port:
            return False
        try:
            status, body = _get(f"http://127.0.0.1:{self.port}/health", timeout)
            return status == 200 and '"ok"' in body
        except Exception:
            return False

    def stop(self):
        process = self._process
        self._process = None
        # 用户重新打开开关时允许再试一次。
        self._disabled = False
        if process is None:
            return
        _unregister_process(process)
        _terminate_process_tree(process)

    # ---------- 推理 ----------
    def chat(
        self,
        messages,
        timeout=45.0,
        max_tokens=56,
        *,
        temperature=0.65,
        top_p=0.9,
        repeat_penalty=1.1,
        seed=None,
    ):
        """发一轮对话，返回清洗后的字符串；任何问题都返回 None。

        点击即兴台词会传入更高的 temperature 和随机 seed 来增加变化；
        普通对话沿用默认参数（与旧行为一致）。
        """
        # 启动等待必须有上限：预热失败/进程被杀后，不能把一轮聊天挂到 120 秒。
        startup_timeout = min(CHAT_STARTUP_TIMEOUT_SECONDS, max(5.0, float(timeout)))
        if not self.ensure_started(timeout=startup_timeout):
            return None
        payload = {
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "repeat_penalty": repeat_penalty,
            "max_tokens": int(max_tokens),
            "stream": False,
            # 一旦模型开始换行写第二段（旁白/小说腔），就地截断。
            "stop": ["\n", "用户：", "用户:", "User:"],
        }
        if seed is not None:
            try:
                payload["seed"] = int(seed)
            except (TypeError, ValueError, OverflowError):
                pass
        try:
            data = _post_json(
                f"http://127.0.0.1:{self.port}/v1/chat/completions", payload, timeout
            )
        except Exception as exc:
            self._last_error = f"请求失败: {exc}"
            return None
        try:
            content = data["choices"][0]["message"]["content"]
        except Exception:
            self._last_error = "返回结构异常"
            return None
        reply = clean_reply(content)
        if reply:
            self._last_error = ""
        return reply


def resolve_base_dir(project_root=None):
    """模型/引擎基础目录：macOS .app 找内嵌资源，Windows exe 仍找同目录。"""
    return resolve_resource_base_dir(
        project_root,
        platform=sys.platform,
        frozen=getattr(sys, "frozen", False),
        executable=sys.executable,
        meipass=getattr(sys, "_MEIPASS", None),
        env=os.environ,
    )
