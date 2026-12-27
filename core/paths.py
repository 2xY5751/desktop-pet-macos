# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""跨平台数据目录与模型根目录解析（纯逻辑，不依赖 Qt）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DATA_DIRNAME = "虚生桌宠"


def resolve_data_dir(
    project_root=None,
    *,
    platform=None,
    frozen=None,
    executable=None,
    env=None,
    home=None,
):
    """定位可写的 settings / pet_save / logs 目录。

    优先级：PET_DATA_DIR > macOS 打包态的 Application Support > 其它打包态的
    可执行文件目录 > 源码项目根。macOS 的 .app 可能位于只读的 /Applications，
    不能把存档写回包内；因此打包态固定放到用户目录。
    """
    platform = sys.platform if platform is None else str(platform)
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    env = os.environ if env is None else env
    override = env.get("PET_DATA_DIR")
    if override:
        return Path(str(override)).expanduser()
    if platform == "darwin" and frozen:
        home_dir = Path(home).expanduser() if home is not None else Path.home()
        return home_dir / "Library" / "Application Support" / APP_DATA_DIRNAME
    if frozen:
        exe = executable if executable is not None else sys.executable
        return Path(str(exe)).resolve().parent
    if project_root is not None:
        return Path(project_root)
    return Path(__file__).resolve().parent.parent


def resolve_resource_base_dir(
    project_root=None,
    *,
    platform=None,
    frozen=None,
    executable=None,
    meipass=None,
    env=None,
):
    """定位 models/ 与 tools/llama/ 的基础目录。

    - PET_MODEL_BASE 永远最优先，便于开发和外置模型；
    - macOS .app 打包态依次检查 sys._MEIPASS、可执行文件目录以及
      Contents/Resources、Contents/Frameworks，兼容 PyInstaller 的包布局；
    - Windows/Linux 打包态保持旧约定：exe 所在目录（外置 models/）。
    """
    platform = sys.platform if platform is None else str(platform)
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    env = os.environ if env is None else env
    override = env.get("PET_MODEL_BASE")
    if override:
        return Path(str(override))
    if frozen:
        exe = executable if executable is not None else sys.executable
        exe_dir = Path(str(exe)).resolve().parent
        if platform == "darwin":
            candidates = []
            if meipass:
                candidates.append(Path(str(meipass)))
            candidates.extend(
                [exe_dir, exe_dir.parent / "Resources", exe_dir.parent / "Frameworks"]
            )
            seen = set()
            unique = []
            for candidate in candidates:
                key = str(candidate)
                if key not in seen:
                    seen.add(key)
                    unique.append(candidate)
            for candidate in unique:
                try:
                    if (candidate / "models").is_dir() or (candidate / "tools").is_dir():
                        return candidate
                except OSError:
                    continue
            return unique[0]
        return exe_dir
    if project_root is not None:
        return Path(project_root)
    return Path(__file__).resolve().parent.parent
