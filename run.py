# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""便捷启动：在项目根目录执行 python run.py"""
import os
import sys

# PyInstaller --windowed 打包后没有控制台，print 会报错，这里兜底到空设备
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from ui.main import _self_test, main


if __name__ == "__main__":
    # 与 `python ui/main.py --self-test` 一致：离屏自检透明 PNG 立绘启动，便于打包后验证。
    if "--self-test" in sys.argv[1:]:
        _self_test()
    else:
        raise SystemExit(main())
