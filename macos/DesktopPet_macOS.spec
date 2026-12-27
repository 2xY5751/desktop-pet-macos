# -*- mode: python ; coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""macOS .app 打包配置：资源、0.5B 模型与 macOS 版 llama-server 均内嵌在包内。

由 macos/build_macos.sh 调用。可用环境变量：
- PET_MACOS_STAGE：已整理的 models/ 与 tools/llama/ 暂存目录
- PET_MACOS_ICON：已生成的 .icns 路径
"""
from __future__ import annotations

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

_SPEC_DIR = Path(SPECPATH).resolve().parent
_STAGE = Path(os.environ.get("PET_MACOS_STAGE", str(_SPEC_DIR / "build_macos" / "bundle_data")))
_ICON = Path(os.environ.get("PET_MACOS_ICON", str(_SPEC_DIR / "build_macos" / "AppIcon.icns")))
_ASSETS_DIR = _SPEC_DIR / "assets"

assert (_ASSETS_DIR / "白狼透明底.png").is_file(), "缺少 assets/白狼透明底.png"
assert (_STAGE / "models" / "asr").is_dir(), "暂存目录缺少 models/asr"
assert (_STAGE / "models" / "tts").is_dir(), "暂存目录缺少 models/tts"
assert (_STAGE / "tools" / "llama" / "llama-server").is_file(), "缺少 macOS 版 llama-server"
assert _ICON.is_file(), f"缺少 macOS 图标 {_ICON}"

# sherpa-onnx 的 dylib（onnxruntime 等）必须随 .app 一起收集。
_SHERPA_BINARIES = collect_dynamic_libs("sherpa_onnx")

a = Analysis(
    [str(_SPEC_DIR / "run.py")],
    pathex=[str(_SPEC_DIR)],
    binaries=_SHERPA_BINARIES,
    datas=[
        (str(_ASSETS_DIR), "assets"),
        (str(_STAGE / "models"), "models"),
        (str(_STAGE / "tools" / "llama"), "tools/llama"),
    ],
    hiddenimports=["numpy", "sherpa_onnx", "sherpa_onnx.lib"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DesktopPet",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="DesktopPet",
)

app = BUNDLE(
    coll,
    name="虚生桌宠.app",
    icon=str(_ICON),
    bundle_identifier="com.xspet.desktoppet",
    version="1.1.0",
    info_plist={
        "CFBundleDisplayName": "虚生桌宠",
        "CFBundleName": "虚生桌宠",
        "CFBundleShortVersionString": "1.1.0",
        "CFBundleVersion": "1.1.0",
        "CFBundleDevelopmentRegion": "zh_CN",
        "LSApplicationCategoryType": "public.app-category.entertainment",
        "LSMinimumSystemVersion": "14.0",
        "LSMultipleInstancesProhibited": True,
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "用于按住说话和 F8 的本地语音输入；录音只在本机识别，不上传。",
        "NSHumanReadableCopyright": "© 2026 2xY · 王＆李",
    },
)
