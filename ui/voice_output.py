# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""语音输出：本地离线 TTS（sherpa-onnx / ZipVoice 零样本克隆）+ 播放。

分工：
- ``SpeechSynthesizer`` 懒加载 ZipVoice 与声码器，把一句话合成为 PCM；
参考音色取自 ``models/tts/my_voice/reference.wav|txt``（随包参考录音，离线克隆）；
- ``VoicePlayer`` 只负责把 PCM 写成临时 wav 并交给 QtMultimedia 播放；
- 两者都不碰窗口、不碰 core，由 ``ui.main`` 调度。

设计约束：
- 找不到模型 / 没装 sherpa-onnx / 平台不支持时 ``available`` 为 False，
  调用方静默降级为纯文字气泡，绝不影响桌宠其它功能；
- 合成是纯 CPU 推理（每句约 1~4 秒），必须放在调用方给定的线程池里跑；
- 后处理链（谱减去噪 → 静音门 → 低通 → 压缩 → 响度对齐）依赖 numpy；
  numpy 缺失时降级为“不处理后处理”，仍能出声。
"""
from __future__ import annotations

import hashlib
import os
import wave
from pathlib import Path

TTS_DIRNAME = "tts"
ZIPVOICE_DIRNAME = "sherpa-onnx-zipvoice-distill-int8-zh-en-emilia"
VOCODER_FILENAME = "vocos_24khz.onnx"
PROFILE_DIRNAME = "my_voice"
PROFILE_WAV = "reference.wav"
PROFILE_TXT = "reference.txt"

# 音色显示名：目前只有本人克隆这一套，留出列表结构方便以后加。
DEFAULT_PROFILE_NAME = "序列1-阳子"

# 试听定稿的合成参数：guidance 2.5 + t_shift 0.5 + 4 步蒸馏，CPU 实时率约 1.0~1.3。
GUIDANCE_SCALE = 2.5
T_SHIFT = 0.5
NUM_STEPS = 4

# 单句上限：太长的句子合成慢、气泡也念不完，超长按标点切分由调用方处理。
MAX_TEXT_CHARS = 120

# 合成结果缓存：同一句话念过就存成 wav，下次文字一出现就能直接出声（0 延迟）。
# 参数改动后要把 CACHE_VERSION 往上推，避免读到旧音色/旧后处理的音频。
CACHE_VERSION = "v1"
MAX_CACHE_FILES = 400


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


def find_tts_dir(base_dir) -> Path | None:
    """找 ``<base>/models/tts`` 下同时具备 ZipVoice 模型与声码器的目录。"""
    for base in _iter_bases(base_dir):
        try:
            root = base / "models" / TTS_DIRNAME
        except (TypeError, ValueError, OSError):
            continue
        if not root.is_dir():
            continue
        try:
            model = root / ZIPVOICE_DIRNAME
            ok = (
                (model / "encoder.int8.onnx").is_file()
                or (model / "encoder.onnx").is_file()
            ) and (model / "tokens.txt").is_file()
            if ok and (root / VOCODER_FILENAME).is_file():
                return root
        except OSError:
            continue
    return None


def find_profile(base_dir) -> Path | None:
    """找离线参考音色目录（reference.wav + reference.txt 必须同时存在）。"""
    tts = find_tts_dir(base_dir)
    if tts is None:
        return None
    profile = tts / PROFILE_DIRNAME
    try:
        if (profile / PROFILE_WAV).is_file() and (profile / PROFILE_TXT).is_file():
            return profile
    except OSError:
        pass
    return None


# ---------------------------------------------------------------------------
# 后处理（numpy）：去噪 + 裁尾 + 压缩 + 响度对齐
# ---------------------------------------------------------------------------
def _frames_of(np, x, frame, hop):
    if len(x) < frame:
        x = np.concatenate([x, np.zeros(frame - len(x), dtype=np.float32)])
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    return x[idx]


def _spectral_subtract(np, x, rate, frame=512, hop=256, over=1.2, floor=0.12):
    window = np.hanning(frame).astype(np.float32)
    fr = _frames_of(np, x, frame, hop)
    spec = np.fft.rfft(fr * window, axis=1)
    mag, phase = np.abs(spec), np.angle(spec)
    energies = np.mean(fr ** 2, axis=1)
    quiet = np.argsort(energies)[: max(1, int(len(energies) * 0.12))]
    noise = np.mean(mag[quiet], axis=0, keepdims=True)
    noise = np.convolve(noise[0], np.array([0.25, 0.5, 0.25]), mode="same")[None, :]
    gain = np.clip((mag - over * noise) / np.maximum(mag, 1e-9), floor, 1.0)
    padded = np.pad(gain, ((0, 0), (1, 1)), mode="edge")
    gain = 0.25 * padded[:, :-2] + 0.5 * padded[:, 1:-1] + 0.25 * padded[:, 2:]
    rec = np.fft.irfft(mag * gain * np.exp(1j * phase), n=frame, axis=1) * window
    out = np.zeros(len(x), dtype=np.float32)
    weight = np.zeros(len(x), dtype=np.float32)
    for i in range(rec.shape[0]):
        a = i * hop
        b = min(len(x), a + frame)
        out[a:b] += rec[i, : b - a]
        weight[a:b] += window[: b - a] ** 2
    return out / np.maximum(weight, 1e-3)


def _noise_gate(np, x, rate, frame=320, hop=160, active_ratio=0.012, smooth=9):
    """只清真正的静音与残留底噪，起音/擦音一律保留。

    判定基准是“本句语音峰值的 1.2%”（约 -38dB），低于它的帧才被压掉；
    平滑窗只有 smooth 帧（约 60ms），不会把增益包络涂成长坡。

    旧版本用的是「噪声 6 倍阈值 + 97 点（约 650ms）平滑」，结果每个句首的
    清辅音起音（“好”的 h、“去”的 q、“是”的 sh）被压掉近 30dB，再花 100ms
    慢慢放开——听感就是“说话前先有一段沙沙的杂音”，必须改掉。
    """
    fr = _frames_of(np, x, frame, hop)
    rms = np.sqrt(np.mean(fr ** 2, axis=1))
    speech = float(np.percentile(rms, 95))
    thr = max(speech * active_ratio, 1e-6)
    gain = np.clip((rms - thr) / (thr + 1e-9), 0.0, 1.0)
    acc = np.zeros(len(x), dtype=np.float32)
    cnt = np.zeros(len(x), dtype=np.float32)
    for i, g in enumerate(gain):
        a = i * hop
        b = min(len(x), a + frame)
        acc[a:b] += g
        cnt[a:b] += 1.0
    env = acc / np.maximum(cnt, 1.0)
    env = np.convolve(env, np.ones(smooth) / float(smooth), mode="same")
    return x * env


def _lowpass(np, x, rate, cutoff=7000.0, qf=0.7071):
    w0 = 2.0 * np.pi * cutoff / rate
    cos_w0, sin_w0 = np.cos(w0), np.sin(w0)
    alpha = sin_w0 / (2.0 * qf)
    b0 = (1.0 - cos_w0) / 2.0
    b = np.array([b0, 1.0 - cos_w0, b0]) / (1.0 + alpha)
    a = np.array([1.0, (-2.0 * cos_w0) / (1.0 + alpha), (1.0 - alpha) / (1.0 + alpha)])
    y = np.zeros_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i, xi in enumerate(x):
        yi = b[0] * xi + b[1] * x1 + b[2] * x2 - a[1] * y1 - a[2] * y2
        y[i] = yi
        x2, x1 = x1, xi
        y2, y1 = y1, yi
    return y


def _trim_tail(np, x, rate, keep_tail=0.35, fade=0.006):
    """只裁尾部多余静音：开头一律不裁，避免削掉「好」「去」这类弱起字。

    开头只做 6ms 淡入，纯粹防爆音，不改变起音强弱。
    """
    frame, hop = 640, 160
    fr = _frames_of(np, x, frame, hop)
    rms = np.sqrt(np.mean(fr ** 2, axis=1))
    speech = float(np.percentile(rms, 95))
    audible = rms >= speech * 0.05
    last = None
    for i in range(len(rms) - 1, -1, -1):
        if audible[i]:
            last = i + 1
            break
    end = len(x) if last is None else min(len(x), last * hop + int(keep_tail * rate))
    if end < int(0.15 * rate):
        return x
    y = x[:end].copy()
    f = max(1, int(fade * rate))
    if len(y) > 2 * f:
        y[:f] *= np.linspace(0.0, 1.0, f)
    return y


def _compress(np, x, rate, thresh_db=-26.0, ratio=2.4, attack=0.006, release=0.15):
    hop = 240
    n = len(x) // hop
    if n < 4:
        return x
    fr = x[: n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(fr ** 2, axis=1))
    rdb = 20.0 * np.log10(np.maximum(rms, 1e-9))
    over = np.maximum(rdb - thresh_db, 0.0)
    target_db = -over * (1.0 - 1.0 / ratio)
    a = float(np.exp(-(hop / rate) / attack))
    r = float(np.exp(-(hop / rate) / release))
    g = np.zeros(n)
    prev = 0.0
    for i in range(n):
        t = float(target_db[i])
        coeff = a if t < prev else r
        prev = coeff * prev + (1.0 - coeff) * t
        g[i] = prev
    gs = np.interp(np.arange(len(x)), np.arange(n) * hop + hop / 2.0, g)
    return (x * (10.0 ** (gs / 20.0))).astype(np.float32)


def _match_loudness(np, x, rate, target_db=-16.5, peak=0.89):
    x = x - float(np.mean(x))
    hop = 240
    n = len(x) // hop
    if n >= 4:
        fr = x[: n * hop].reshape(n, hop)
        rms = np.sqrt(np.mean(fr ** 2, axis=1))
        sel = rms[rms >= np.percentile(rms, 60)]
        cur = 20.0 * np.log10(max(float(np.sqrt(np.mean(sel ** 2))), 1e-9))
        x = x * (10.0 ** ((target_db - cur) / 20.0))
    m = float(np.max(np.abs(x)))
    if m > peak:
        x = x * (peak / m)
    return x.astype(np.float32)


def polish(samples, rate, np=None):
    """统一后处理链：裁尾 → 谱减 → 静音门 → 低通 → 压缩 → 响度对齐 → 前导静音。

    末尾补 40ms 纯静音，是为了让播放设备在静音里完成启动，避免每次开口
    前先听到一声设备切换的“噗”。
    """
    if np is None:
        try:
            import numpy as np  # noqa: F811
        except Exception:
            return samples
    x = np.asarray(samples, dtype=np.float32)
    if x.size < int(0.1 * rate):
        return samples
    try:
        y = _spectral_subtract(np, _trim_tail(np, x, rate), rate)
        y = _noise_gate(np, y, rate)
        y = _lowpass(np, y, rate)
        y = _compress(np, y, rate)
        y = _match_loudness(np, y, rate)
    except Exception:
        return samples
    lead = np.zeros(int(0.04 * rate), dtype=np.float32)
    return np.concatenate([lead, y])


# ---------------------------------------------------------------------------
# 合成器
# ---------------------------------------------------------------------------
class SpeechSynthesizer:
    """ZipVoice 零样本克隆封装；缺模型/缺库时 ``available`` 为 False。"""

    def __init__(self, base_dir=None, *, num_threads: int = 0, cache_dir=None):
        # 合成延迟主要吃 CPU：默认吃满一半的核心（上限 8），比固定 4 线程快不少，
        # 语音能更早接上气泡文字。
        if not num_threads:
            try:
                import os as _os

                num_threads = max(2, min(8, (_os.cpu_count() or 4) // 2))
            except Exception:
                num_threads = 4
        self._base_dir = base_dir
        self._num_threads = max(1, int(num_threads))
        self._cache_dir = Path(cache_dir) if cache_dir else None
        self._tts = None
        self._loaded = False
        self._error = ""
        self._tts_dir: Path | None = None
        self._profile_dir: Path | None = None
        self._prompt = None
        self._prompt_text = ""
        self._prompt_rate = 0
        self._np = None

    # ---------------- 状态 ----------------
    @property
    def available(self) -> bool:
        return find_profile(self._base_dir) is not None

    @property
    def loaded(self) -> bool:
        return self._loaded and self._tts is not None

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def profile_name(self) -> str:
        profile = self._profile_dir or find_profile(self._base_dir)
        return profile.parent.name if profile else ""

    def voices(self) -> list[str]:
        """可选音色名列表（目前只有本人克隆这一套）。"""
        return [DEFAULT_PROFILE_NAME] if self.available else []

    # ---------------- 加载 ----------------
    def load(self) -> bool:
        if self._loaded:
            return self._tts is not None
        self._loaded = True
        tts_dir = find_tts_dir(self._base_dir)
        profile = find_profile(self._base_dir)
        if tts_dir is None:
            self._error = "没有找到语音合成模型（models/tts）"
            return False
        if profile is None:
            self._error = "没有找到参考音色（models/tts/my_voice）"
            return False
        try:
            import numpy as np
        except Exception as exc:
            self._error = "未安装 numpy：%s" % exc
            return False
        try:
            import sherpa_onnx
        except Exception as exc:
            self._error = "未安装 sherpa-onnx：%s" % exc
            return False

        try:
            prompt, prompt_rate = read_wav(profile / PROFILE_WAV)
            prompt_text = (profile / PROFILE_TXT).read_text(encoding="utf-8").strip()
        except Exception as exc:
            self._error = "参考音色读取失败：%s" % exc
            return False
        if prompt is None or len(prompt) == 0 or not prompt_text:
            self._error = "参考音色为空"
            return False

        model = tts_dir / ZIPVOICE_DIRNAME
        encoder = model / "encoder.int8.onnx"
        if not encoder.is_file():
            encoder = model / "encoder.onnx"
        decoder = model / "decoder.int8.onnx"
        if not decoder.is_file():
            decoder = model / "decoder.onnx"

        def _p(p):
            return str(p).replace("\\", "/")

        try:
            cfg = sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(
                    zipvoice=sherpa_onnx.OfflineTtsZipvoiceModelConfig(
                        tokens=_p(model / "tokens.txt"),
                        encoder=_p(encoder),
                        decoder=_p(decoder),
                        vocoder=_p(tts_dir / VOCODER_FILENAME),
                        data_dir=_p(model / "espeak-ng-data"),
                        lexicon=_p(model / "lexicon.txt"),
                        guidance_scale=GUIDANCE_SCALE,
                        t_shift=T_SHIFT,
                    ),
                    num_threads=self._num_threads,
                    provider="cpu",
                ),
                max_num_sentences=1,
            )
            self._tts = sherpa_onnx.OfflineTts(cfg)
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            self._tts = None
            return False

        self._np = np
        self._tts_dir = tts_dir
        self._profile_dir = profile
        self._prompt = prompt
        self._prompt_text = prompt_text
        self._prompt_rate = prompt_rate
        self._error = ""
        return True

    # ---------------- 合成 ----------------
    def _cache_path(self, text: str):
        """这句话的缓存文件名；没配缓存目录时返回 None。"""
        if self._cache_dir is None:
            return None
        raw = "%s|%s|%s|%s|%s|%s" % (
            CACHE_VERSION,
            self.profile_name,
            text,
            GUIDANCE_SCALE,
            T_SHIFT,
            NUM_STEPS,
        )
        return self._cache_dir / (hashlib.sha1(raw.encode("utf-8")).hexdigest() + ".wav")

    def _read_cache(self, path):
        try:
            if path is None or not path.is_file():
                return None
            os.utime(path, None)  # 刷新时间戳，供 LRU 清理时排在后面
            data, rate = read_wav(path)
            if data is None or len(data) == 0:
                return None
            return data, int(rate)
        except Exception:
            return None

    def _write_cache(self, path, samples, rate: int) -> None:
        """把念好的这句存成 wav：下次同一句就是 0 延迟，文字一出来就能出声。"""
        if path is None:
            return
        try:
            import numpy as np

            path.parent.mkdir(parents=True, exist_ok=True)
            pcm = (
                np.asarray(samples, dtype=np.float32).clip(-1.0, 1.0) * 32767.0
            ).astype("<i2").tobytes()
            tmp = path.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(int(rate))
                w.writeframes(pcm)
            tmp.replace(path)
            self._trim_cache()
        except Exception:
            pass

    def _trim_cache(self) -> None:
        """缓存只留最近用过的 MAX_CACHE_FILES 句，避免一直长胖。"""
        if self._cache_dir is None:
            return
        try:
            files = sorted(
                self._cache_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime
            )
            for old in files[:-MAX_CACHE_FILES]:
                try:
                    old.unlink()
                except Exception:
                    pass
        except Exception:
            pass

    def synthesize(self, text, speed: float = 1.0):
        """合成一句话，返回 (numpy float32 采样, 采样率)；失败返回 None。"""
        text = str(text or "").strip()
        if not text:
            return None
        if len(text) > MAX_TEXT_CHARS:
            text = text[:MAX_TEXT_CHARS]
        if abs(float(speed) - 1.0) < 1e-6:
            cached = self._read_cache(self._cache_path(text))
            if cached is not None:
                return cached
        if not self._loaded and not self.load():
            return None
        if self._tts is None or self._prompt is None:
            return None
        try:
            audio = self._tts.generate(
                text,
                self._prompt_text,
                list(self._prompt),
                self._prompt_rate,
                float(speed),
                NUM_STEPS,
            )
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            return None
        np = self._np
        if np is None:
            return None
        samples = np.array(audio.samples, dtype=np.float32)
        if samples.size == 0:
            return None
        rate = int(audio.sample_rate) or 24000
        polished = polish(samples, rate, np)
        if abs(float(speed) - 1.0) < 1e-6:
            self._write_cache(self._cache_path(text), polished, rate)
        return polished, rate


# ---------------------------------------------------------------------------
# 播放
# ---------------------------------------------------------------------------
class VoicePlayer:
    """把 PCM 直接推进一条**常驻** QAudioSink；不可用时静默失败。

    为什么不用 QMediaPlayer：它每次 ``setSource`` + ``play`` 都要重新打开一条
    音频流，Windows 上流启动的瞬态就会变成“每次开口前一声闷响”。这里改成
    一条流只启动一次，之后所有句子都往同一条流里写，并用静音保活让设备
    不进入休眠，从根上避免重复启动的噪声。

    每次播放仍会在音频前垫 80ms 静音、音量从 0 渐入 70ms，第一句（或程序
    刚启动时）的那一次流启动瞬态也落在这段静音里。
    """

    HEAD_SILENCE = 0.08
    TAIL_SILENCE = 0.10
    WARMUP_SILENCE = 0.20
    FADE_IN_MS = 70
    KEEPALIVE_MS = 100
    VOLUME = 0.9

    def __init__(self):
        self._sink = None
        self._stream = None
        self._device = None
        self._rate = 0
        self._error = ""
        self._busy_until = 0.0
        self._silence = b""
        self._keep_timer = None
        self._fade_timer = None
        self._fade_step = 0
        self._np = None
        self._pending = b""
        self._pending_off = 0

    # ---------------- 状态 ----------------
    @staticmethod
    def available() -> bool:
        try:
            from PySide6.QtMultimedia import QMediaDevices  # noqa: F401

            return not QMediaDevices.defaultAudioOutput().isNull()
        except Exception:
            return False

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def playing(self) -> bool:
        try:
            import time

            return time.monotonic() < self._busy_until
        except Exception:
            return False

    # ---------------- 内部 ----------------
    @staticmethod
    def _chunk_silence(rate: int, seconds: float) -> bytes:
        return b"\x00\x00" * max(1, int(rate * seconds))

    def _resample(self, samples, src_rate: int, dst_rate: int):
        """线性重采样；只在设备不支持 24kHz 时才用得上。"""
        if src_rate == dst_rate:
            return samples
        np = self._np
        if np is None:
            return samples
        x = np.asarray(samples, dtype=np.float32)
        if x.size == 0:
            return x
        n = int(round(x.size * dst_rate / float(src_rate)))
        src = np.linspace(0.0, 1.0, x.size, endpoint=False)
        dst = np.linspace(0.0, 1.0, n, endpoint=False)
        return np.interp(dst, src, x).astype(np.float32)

    def _pick_format(self, rate: int):
        """返回 (QAudioFormat, 实际采样率)；设备不支持时退回首选格式。"""
        from PySide6.QtMultimedia import QAudioFormat, QMediaDevices

        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            return None, 0, device
        fmt = QAudioFormat()
        fmt.setChannelCount(1)
        fmt.setSampleRate(int(rate))
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if device.isFormatSupported(fmt):
            return fmt, int(rate), device
        pref = device.preferredFormat()
        fallback = QAudioFormat()
        fallback.setChannelCount(1)
        fallback.setSampleRate(int(pref.sampleRate()) or 48000)
        fallback.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        return fallback, int(fallback.sampleRate()), device

    def warmup(self, rate: int = 24000) -> bool:
        """提前把音频流建好，让唯一的启动瞬态落在程序刚启动的静音里。

        音频设备第一次开流时会有一次硬件层面的起振瞬态（与音量无关），
        如果等到第一次说话才开流，这一下就会变成"开口前的一声闷响"。
        所以在开语音回复/程序启动时先静音建流，之后所有句子复用同一条流。
        """
        if not self.available():
            return False
        ok = self._ensure(int(rate) or 24000)
        self._busy_until = 0.0
        return ok

    def _ensure(self, rate: int) -> bool:
        # 已经有一条活着的流就直接复用（采样率不一致时由 play_samples 重采样），
        # 绝不为了一句话再重开一条流——那正是"开头一声闷响"的来源。
        if self._sink is not None:
            alive = True
            try:
                from PySide6.QtMultimedia import QAudio

                alive = self._sink.state() != QAudio.State.StoppedState
            except Exception:
                alive = True
            if alive:
                return True
            self._teardown_sink()
        try:
            from PySide6.QtCore import QTimer
            from PySide6.QtMultimedia import QAudioSink
        except Exception as exc:
            self._error = "QtMultimedia 不可用：%s" % exc
            return False
        fmt, actual_rate, device = self._pick_format(rate)
        if fmt is None:
            self._error = "没有可用的音频输出设备"
            return False
        try:
            sink = QAudioSink(device, fmt)
            sink.setBufferSize(int(actual_rate * 2 * 0.25))
            sink.setVolume(0.0)
            stream = sink.start()
            if stream is None:
                self._error = "音频流启动失败"
                return False
            self._sink = sink
            self._stream = stream
            self._device = device
            self._rate = actual_rate
            self._silence = self._chunk_silence(actual_rate, 0.1)
            self._pending = b""
            self._pending_off = 0
            # 流启动的瞬态落在音量 0 的热身静音里
            self._pending = self._chunk_silence(actual_rate, self.WARMUP_SILENCE)
            self._pending_off = 0
            self._pump()
            self._fade_in(actual_rate)

            keep = QTimer()
            keep.setInterval(self.KEEPALIVE_MS)
            keep.timeout.connect(self._pump)
            keep.start()
            self._keep_timer = keep
            return True
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            self._teardown_sink()
            return False

    def _pump(self) -> None:
        """把待播数据按缓冲区剩余空间分批写进去，绝不阻塞 UI 线程。

        QAudioSink 的 push 模式在缓冲满时 write 会阻塞；长句会在主线程卡住
        好几秒，所以这里只写 ``bytesFree()`` 允许的量，剩下的下一拍继续。
        没有待播数据时补一点静音保活，让设备不进入休眠（避免下次的启动噪声）。
        """
        sink, stream = self._sink, self._stream
        if sink is None or stream is None:
            return
        try:
            free = int(sink.bytesFree())
            if free <= 0:
                return
            if self._pending_off < len(self._pending):
                chunk = self._pending[self._pending_off:self._pending_off + free]
                written = stream.write(chunk)
                if isinstance(written, int) and written > 0:
                    self._pending_off += written
                return
            # 没有语音要写了：只补少量静音，留出缓冲给下一句
            if free >= len(self._silence) * 2 and self._silence:
                stream.write(self._silence)
        except Exception:
            pass

    def _fade_in(self, rate: int) -> None:
        from PySide6.QtCore import QTimer

        if self._fade_timer is not None:
            try:
                self._fade_timer.stop()
            except Exception:
                pass
        steps = max(1, int(self.FADE_IN_MS / 12))
        self._fade_step = 0
        timer = QTimer()
        timer.setInterval(max(8, int(self.FADE_IN_MS / steps)))

        def _tick():
            if self._sink is None:
                timer.stop()
                return
            self._fade_step += 1
            level = min(1.0, self._fade_step / float(steps))
            try:
                self._sink.setVolume(self.VOLUME * level)
            except Exception:
                pass
            if self._fade_step >= steps:
                timer.stop()

        timer.timeout.connect(_tick)
        timer.start()
        self._fade_timer = timer

    def _teardown_sink(self) -> None:
        for timer in (self._keep_timer, self._fade_timer):
            if timer is not None:
                try:
                    timer.stop()
                    timer.deleteLater()
                except Exception:
                    pass
        self._keep_timer = None
        self._fade_timer = None
        if self._sink is not None:
            try:
                self._sink.stop()
            except Exception:
                pass
            try:
                self._sink.deleteLater()
            except Exception:
                pass
        self._sink = None
        self._stream = None
        self._device = None
        self._rate = 0

    # ---------------- 对外 ----------------
    def play_samples(self, samples, rate: int) -> bool:
        """播放一段浮点 PCM；成功返回 True。"""
        if samples is None:
            return False
        try:
            import numpy as np

            self._np = np
            arr = np.asarray(samples, dtype=np.float32)
        except Exception:
            arr = None
        if arr is None or arr.size == 0:
            return False
        if not self._ensure(int(rate)):
            return False
        try:
            if self._rate != int(rate):
                arr = self._resample(arr, int(rate), self._rate)
            pcm = (np.asarray(arr) * 32767.0).clip(-32768, 32767).astype("<i2").tobytes()
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            return False

        import time

        head = self._chunk_silence(self._rate, self.HEAD_SILENCE)
        tail = self._chunk_silence(self._rate, self.TAIL_SILENCE)
        self._pending = head + pcm + tail
        self._pending_off = 0
        try:
            if self._sink is not None:
                self._sink.setVolume(0.0)
            self._fade_in(self._rate)
            self._pump()
        except Exception as exc:
            self._error = "%s: %s" % (type(exc).__name__, exc)
            return False
        seconds = len(self._pending) / float(self._rate * 2)
        self._busy_until = time.monotonic() + seconds
        return True

    def stop(self) -> None:
        """打断当前这句：清掉缓冲，但保留流本身（下次继续用同一条流）。"""
        self._busy_until = 0.0
        self._pending = b""
        self._pending_off = 0
        if self._sink is None:
            return
        try:
            self._sink.setVolume(0.0)
            self._sink.reset()
            self._stream = self._sink.start()
            if self._stream is not None:
                self._pending = self._chunk_silence(self._rate, self.WARMUP_SILENCE)
                self._pending_off = 0
                self._pump()
            self._fade_in(self._rate)
        except Exception:
            pass

    def close(self) -> None:
        self._busy_until = 0.0
        self._teardown_sink()


def read_wav(path):
    """读 16bit 单声道 wav，返回 (numpy float32, 采样率)。"""
    import numpy as np

    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        channels = w.getnchannels()
        width = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError("只支持 16bit PCM 参考音频")
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels)[:, 0]
    return data, int(rate)


__all__ = [
    "DEFAULT_PROFILE_NAME",
    "MAX_TEXT_CHARS",
    "find_tts_dir",
    "find_profile",
    "polish",
    "read_wav",
    "SpeechSynthesizer",
    "VoicePlayer",
]
