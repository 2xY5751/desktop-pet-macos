# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""语音输入：麦克风录音 + 本地离线识别（sherpa-onnx / SenseVoice）。

分工：
- ``VoiceRecorder`` 只负责“按住说话”这段录音，产出 16bit 单声道 PCM；
- ``SpeechRecognizer`` 懒加载随包模型，把 PCM 转成文字，全程不联网；
- 两者都不碰窗口、不碰 core，由 ``ui.main`` 调度。

设计约束：
- 找不到模型 / 没有麦克风 / 平台不支持时，``available`` 为 False，调用方静默降级，
  绝不影响桌宠其它功能；
- 录音格式优先 16kHz（模型要求）；设备不支持时按设备默认采样率录，再线性重采样；
- 识别是纯 CPU 推理，放在调用方给定的线程池里跑，不阻塞 30fps 帧循环。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 模型要求的采样率（SenseVoice 固定 16k）。
TARGET_SAMPLE_RATE = 16000
# 单次录音上限（秒）：按住不放也不会无限占内存。
MAX_RECORD_SECONDS = 15.0
# 太短的录音（误碰）直接丢弃，避免把噪声送去识别。
MIN_RECORD_SECONDS = 0.35
# 模型文件名：官方包里 int8 量化版体积最小、CPU 速度最快。
MODEL_FILENAMES: tuple[str, ...] = ("model.int8.onnx", "model.onnx")
TOKENS_FILENAME = "tokens.txt"
ASR_DIRNAME = "asr"


# ---------------------------------------------------------------------------
# 模型定位
# ---------------------------------------------------------------------------
def _iter_bases(base_dir):
    """把 base_dir 归一化成目录列表：支持单路径、或 [开发态根, 打包解包目录]。"""
    items = base_dir if isinstance(base_dir, (list, tuple, set)) else [base_dir]
    seen: set[str] = set()
    for item in items:
        if item is None:
            continue
        try:
            path = Path(str(item))
        except (TypeError, ValueError, OSError):
            continue
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        yield path


def _find_in_base(base: Path) -> Path | None:
    try:
        root = base / "models" / ASR_DIRNAME
    except (TypeError, ValueError, OSError):
        return None
    if not root.is_dir():
        return None
    candidates: list[Path] = [root]
    try:
        candidates.extend(sorted(p for p in root.iterdir() if p.is_dir()))
    except OSError:
        pass
    for folder in candidates:
        try:
            if not (folder / TOKENS_FILENAME).is_file():
                continue
            if any((folder / name).is_file() for name in MODEL_FILENAMES):
                return folder
        except OSError:
            continue
    return None


def find_asr_model(base_dir) -> Path | None:
    """在 ``<base>/models/asr`` 下找可用的离线模型目录。

    ``base_dir`` 可以是单一路径，也可以是多个候选根（开发态项目根 + 打包解包目录）；
    返回第一个包含模型与 tokens.txt 的目录，找不到返回 None。
    """
    for base in _iter_bases(base_dir):
        folder = _find_in_base(base)
        if folder is not None:
            return folder
    return None


def _resample(samples, src_rate: int, dst_rate: int = TARGET_SAMPLE_RATE) -> list[float]:
    """线性插值重采样（纯 Python）：设备不给 16k 时兜底。"""
    if not samples:
        return []
    if src_rate == dst_rate or src_rate <= 0 or dst_rate <= 0:
        return list(samples)
    ratio = dst_rate / float(src_rate)
    out_len = max(1, int(len(samples) * ratio))
    last = len(samples) - 1
    out: list[float] = []
    for i in range(out_len):
        pos = i / ratio
        idx = int(pos)
        if idx >= last:
            out.append(float(samples[last]))
            continue
        frac = pos - idx
        a = float(samples[idx])
        b = float(samples[idx + 1])
        out.append(a + (b - a) * frac)
    return out


def pcm16_to_float(pcm, channels: int = 1) -> list[float]:
    """把 little-endian 16bit PCM 字节转成 [-1, 1] 的浮点序列；多声道只取第一路。"""
    if not pcm:
        return []
    count = len(pcm) // 2
    import array

    data = array.array("h")
    data.frombytes(bytes(pcm[: count * 2]))
    if sys.byteorder == "big":
        data.byteswap()
    step = max(1, int(channels))
    if step == 1:
        return [v / 32768.0 for v in data]
    return [data[i] / 32768.0 for i in range(0, len(data), step)]


# ---------------------------------------------------------------------------
# 离线识别（懒加载）
# ---------------------------------------------------------------------------
class SpeechRecognizer:
    """sherpa-onnx 离线识别封装；未装库或没模型时 ``available`` 为 False。"""

    def __init__(self, base_dir=None, *, num_threads: int = 2):
        self._base_dir = base_dir
        self._num_threads = max(1, int(num_threads))
        self._recognizer = None
        self._loaded = False
        self._error = ""
        self._model_dir: Path | None = None

    # ---------------- 状态 ----------------
    @property
    def available(self) -> bool:
        """有没有可用的模型目录（不触发加载，启动时调用很快）。"""
        return find_asr_model(self._base_dir) is not None

    @property
    def loaded(self) -> bool:
        return self._loaded

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def model_name(self) -> str:
        return self._model_dir.name if self._model_dir else ""

    def load(self) -> bool:
        """加载模型（首次约 0.3~2 秒）；失败返回 False，不抛异常。"""
        if self._loaded:
            return self._recognizer is not None
        self._loaded = True
        folder = find_asr_model(self._base_dir)
        if folder is None:
            self._error = "没有找到语音模型（models/asr）"
            return False
        try:
            import sherpa_onnx  # 延迟导入：没装库也不影响程序启动
        except Exception as exc:
            self._error = "未安装 sherpa-onnx：%s" % exc
            return False

        model_path = ""
        for name in MODEL_FILENAMES:
            candidate = folder / name
            if candidate.is_file():
                model_path = str(candidate)
                break
        tokens_path = str(folder / TOKENS_FILENAME)
        try:
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=model_path,
                tokens=tokens_path,
                num_threads=self._num_threads,
                use_itn=True,
                debug=False,
            )
            self._model_dir = folder
            self._error = ""
            return True
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            self._recognizer = None
            return False

    def transcribe(self, samples, sample_rate=TARGET_SAMPLE_RATE) -> str:
        """识别一段浮点音频（[-1,1]），返回识别文本；失败返回空串。"""
        if not samples:
            return ""
        if not self._loaded and not self.load():
            return ""
        if self._recognizer is None:
            return ""
        audio = _resample(list(samples), int(sample_rate))
        if not audio:
            return ""
        try:
            stream = self._recognizer.create_stream()
            stream.accept_waveform(TARGET_SAMPLE_RATE, audio)
            self._recognizer.decode_stream(stream)
            text = getattr(stream.result, "text", "") or ""
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            return ""
        return clean_transcript(text)


def clean_transcript(text) -> str:
    """清掉识别结果里的空白/标点尾巴，保留中文、字母和数字。"""
    if not isinstance(text, str):
        return ""
    text = text.strip()
    # SenseVoice 会输出 <|zh|><|NEUTRAL|> 这类标签
    while "<|" in text and "|>" in text:
        start = text.find("<|")
        end = text.find("|>", start)
        if end < 0:
            break
        text = (text[:start] + text[end + 2:]).strip()
    return text.strip(" \t\r\n，。、,.!！?？;；:：")


# ---------------------------------------------------------------------------
# 麦克风录音
# ---------------------------------------------------------------------------
class VoiceRecorder:
    """按住说话的录音器：开始/停止都很轻，只在停止时把 PCM 交出去。"""

    def __init__(self):
        self._source = None
        self._device = None
        self._format = None
        self._buffer = None
        self._recording = False
        self._error = ""
        self._sample_rate = TARGET_SAMPLE_RATE
        self._channels = 1

    # ---------------- 状态 ----------------
    @property
    def recording(self) -> bool:
        return self._recording

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @staticmethod
    def input_devices() -> list:
        """可用麦克风列表（QtMultimedia 不可用时返回空列表）。"""
        try:
            from PySide6.QtMultimedia import QMediaDevices

            return list(QMediaDevices.audioInputs())
        except Exception:
            return []

    @staticmethod
    def available() -> bool:
        return bool(VoiceRecorder.input_devices())

    # ---------------- 录音 ----------------
    def _build_format(self, device):
        """优先 16k/单声道/16bit；设备不支持时退回设备默认格式。"""
        from PySide6.QtMultimedia import QAudioFormat

        preferred = QAudioFormat()
        preferred.setSampleRate(TARGET_SAMPLE_RATE)
        preferred.setChannelCount(1)
        preferred.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        try:
            if device is not None and device.isFormatSupported(preferred):
                return preferred
        except Exception:
            pass
        try:
            fallback = device.preferredFormat() if device is not None else QAudioFormat()
            # 只用整数格式，浮点格式解析成本高且少见。
            if fallback.sampleFormat() not in (
                QAudioFormat.SampleFormat.Int16,
                QAudioFormat.SampleFormat.Int32,
                QAudioFormat.SampleFormat.UInt8,
            ):
                fallback.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            return fallback
        except Exception:
            return preferred

    def start(self) -> bool:
        """开始录音；失败返回 False（调用方提示“没有麦克风”即可）。"""
        if self._recording:
            return True
        self._error = ""
        try:
            from PySide6.QtCore import QBuffer, QIODevice
            from PySide6.QtMultimedia import QAudioSource, QMediaDevices
        except Exception as exc:
            self._error = "QtMultimedia 不可用：%s" % exc
            return False
        try:
            device = QMediaDevices.defaultAudioInput()
        except Exception:
            device = None
        if device is None or device.isNull():
            self._error = "没有可用的麦克风"
            return False
        fmt = self._build_format(device)
        try:
            source = QAudioSource(device, fmt)
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            source.start(buffer)
            # 只认“真的报错”：state 在刚启动的一瞬间可能是 IdleState（设备还在申请），
            # 强制要求 ActiveState 会把正常的首次录音误判成失败。
            # PySide6 里 QAudio.Error 在不同代理类之间不是同一个枚举对象，== 比较会失效，
            # 所以按枚举名判断 NoError。
            try:
                err = source.error()
                name = getattr(err, "name", "") or ""
                if name != "NoError" and "NoError" not in str(err):
                    self._error = "麦克风打开失败：%s" % err
                    return False
            except Exception:
                pass
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            return False

        self._source = source
        self._buffer = buffer
        self._device = device
        self._format = fmt
        self._sample_rate = int(fmt.sampleRate()) or TARGET_SAMPLE_RATE
        self._channels = max(1, int(fmt.channelCount()))
        self._recording = True
        # 安全阀：按住太久（>15s）自动停止收尾，避免内存和误操作。
        try:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(int(MAX_RECORD_SECONDS * 1000), self.stop_silently)
        except Exception:
            pass
        return True

    def stop(self):
        """停止录音，返回 (浮点采样, 采样率)；时长过短或失败返回 None。"""
        if not self._recording:
            return None
        self._recording = False
        source = self._source
        buffer = self._buffer
        rate = self._sample_rate
        channels = self._channels
        self._source = None
        self._buffer = None
        if source is None or buffer is None:
            return None
        try:
            source.stop()
        except Exception:
            pass
        try:
            buffer.close()
            pcm = bytes(buffer.data())
        except Exception:
            pcm = b""
        try:
            source.deleteLater()
            buffer.deleteLater()
        except Exception:
            pass

        seconds = len(pcm) / 2.0 / max(1, rate * channels)
        if seconds < MIN_RECORD_SECONDS:
            self._error = "说话太短"
            return None
        samples = pcm16_to_float(pcm, channels)
        if not samples:
            return None
        return samples, rate

    def stop_silently(self) -> None:
        """安全阀专用：丢弃这次录音（用户按太久）。"""
        if self._recording:
            self._recording = False
            try:
                if self._source is not None:
                    self._source.stop()
                if self._buffer is not None:
                    self._buffer.close()
            except Exception:
                pass
            self._source = None
            self._buffer = None
            self._error = "说话太久了"


__all__ = [
    "TARGET_SAMPLE_RATE",
    "MAX_RECORD_SECONDS",
    "MIN_RECORD_SECONDS",
    "find_asr_model",
    "pcm16_to_float",
    "clean_transcript",
    "SpeechRecognizer",
    "VoiceRecorder",
]
