# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""测试辅助：临时存档目录与全局引擎隔离。"""
from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@contextlib.contextmanager
def isolated_pet_data():
    """把 PET_DATA_DIR 指向临时目录，并在结束时清理引擎。"""
    from core import pet_interface

    if pet_interface._engine is not None:
        pet_interface.pet_shutdown()
    old = os.environ.get("PET_DATA_DIR")
    with tempfile.TemporaryDirectory(prefix="pet_test_") as tmp:
        os.environ["PET_DATA_DIR"] = tmp
        try:
            yield Path(tmp)
        finally:
            try:
                pet_interface.pet_shutdown()
            except Exception:
                pass
            if old is None:
                os.environ.pop("PET_DATA_DIR", None)
            else:
                os.environ["PET_DATA_DIR"] = old
