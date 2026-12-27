# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""为 GitHub 精简构建仓库下载 macOS 包所需的四个超大模型文件。

文件放在本仓库 Releases（model-assets-v1），下载后校验大小与 SHA-256，防止半截/串包。
本地完整构建包里文件已存在时直接跳过。
"""
from __future__ import annotations

import hashlib
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE = "https://github.com/2xY5751/desktop-pet-macos/releases/download/model-assets-v1"

ASSETS = (
    (
        "asr-model.int8.onnx",
        "models/asr/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/model.int8.onnx",
        239233841,
        "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51",
    ),
    (
        "zipvoice-decoder.int8.onnx",
        "models/tts/sherpa-onnx-zipvoice-distill-int8-zh-en-emilia/decoder.int8.onnx",
        124657100,
        "3cc2e08a96610d7ea1b227398e97cdbbe0414499741d3aec0b8113db2a2ab251",
    ),
    (
        "vocos_24khz.onnx",
        "models/tts/vocos_24khz.onnx",
        54157409,
        "bcb3b970e384161c4d634f0bb9e999ff1c471b34c9bc0b1049a5014065ed3cc0",
    ),
)

QWEN_REL = "models/qwen2.5-0.5b-instruct-q4_k_m.gguf"
QWEN_SIZE = 491400032
QWEN_SHA = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
QWEN_PARTS = (
    ("qwen2.5-0.5b-instruct-q4_k_m.gguf.part01", 122850008, "e4fd94fc27d0c77a04a1936bf6c6df17df0d5e075d2b69936b1f896f370c9d8f"),
    ("qwen2.5-0.5b-instruct-q4_k_m.gguf.part02", 122850008, "ceb681135119ff2209aaff9f9237260ba0e192b78538bb15d6c15b4c034cfd38"),
    ("qwen2.5-0.5b-instruct-q4_k_m.gguf.part03", 122850008, "507ca094aab8e646edd658a3820f67c4616cc6f23ddfdcf424c9090458679e0e"),
    ("qwen2.5-0.5b-instruct-q4_k_m.gguf.part04", 122850008, "5e5672c2efc9ba992f3088d052e66d0714b79044a70ac7349ebedab485948de3"),
)


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _valid(path, size, sha):
    try:
        return path.is_file() and path.stat().st_size == size and _sha256(path) == sha
    except OSError:
        return False


def download(name, dest, size, sha, base_url, attempts=5):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if _valid(dest, size, sha):
        print("[skip] %s 已存在且校验通过" % dest, flush=True)
        return
    tmp = dest.with_name(dest.name + ".download")
    url = base_url.rstrip("/") + "/" + urllib.parse.quote(name)
    for attempt in range(1, attempts + 1):
        try:
            have = tmp.stat().st_size if tmp.is_file() else 0
            if have > size:
                tmp.unlink()
                have = 0
            headers = {"User-Agent": "xspet-macos-fetch/1.1"}
            if have:
                headers["Range"] = "bytes=%d-" % have
            print("[fetch] %s -> %s (%d/%d bytes, try %d)" % (name, dest, have, size, attempt), flush=True)
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=120) as response:
                append = have > 0 and getattr(response, "status", 200) == 206
                mode = "ab" if append else "wb"
                if not append:
                    have = 0
                last = time.monotonic()
                with open(tmp, mode) as out:
                    while True:
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        out.write(block)
                        have += len(block)
                        if time.monotonic() - last > 10:
                            print("  %s %.0f%% (%d MiB)" % (name, have * 100.0 / size, have // 1048576), flush=True)
                            last = time.monotonic()
            if tmp.stat().st_size != size or _sha256(tmp) != sha:
                print("[warn] %s 大小或哈希不符，重下" % name, flush=True)
                tmp.unlink(missing_ok=True)
                continue
            os.replace(tmp, dest)
            print("[ok] %s" % dest, flush=True)
            return
        except Exception as exc:
            print("[retry] %s 第 %d 次失败：%s: %s" % (name, attempt, type(exc).__name__, str(exc)[:160]), flush=True)
            time.sleep(min(20, attempt * 3))
    raise SystemExit("下载校验失败: " + name)


def main():
    base_url = os.environ.get("PET_MACOS_MODEL_BASE_URL", DEFAULT_BASE)
    for name, rel, size, sha in ASSETS:
        download(name, ROOT / rel, size, sha, base_url)
    qwen = ROOT / QWEN_REL
    if not _valid(qwen, QWEN_SIZE, QWEN_SHA):
        parts = []
        for name, size, sha in QWEN_PARTS:
            part_path = qwen.with_name(name)
            download(name, part_path, size, sha, base_url)
            parts.append(part_path)
        assembled = qwen.with_name(qwen.name + ".assembled")
        with open(assembled, "wb") as out:
            for part_path in parts:
                with open(part_path, "rb") as src:
                    for block in iter(lambda: src.read(1024 * 1024), b""):
                        out.write(block)
        if not _valid(assembled, QWEN_SIZE, QWEN_SHA):
            assembled.unlink(missing_ok=True)
            raise SystemExit("0.5B 模型分片合并后校验失败")
        os.replace(assembled, qwen)
        for part_path in parts:
            part_path.unlink(missing_ok=True)
        print("[ok] 0.5B 模型由四个分片合并并校验通过", flush=True)
    else:
        print("[skip] 0.5B 模型完整存在且校验通过", flush=True)
    print("macOS 大模型文件已就绪", flush=True)


if __name__ == "__main__":
    main()
