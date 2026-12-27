# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
# -*- coding: utf-8 -*-
"""虚生桌宠的个人归属信息。

OWNER_MARK 是根据本项目与日期生成的唯一指纹（UUID v5），不是随机密钥。
个人署名会出现在每个自研源文件头、关于窗口、README、使用说明和安装包发布者信息里，
用于表明归属和追溯来源；它不提供加密、防篡改或 DRM 能力。
"""

OWNER_HANDLE = "2xY"
OWNER_NAMES = "王＆李"
OWNER_EMAIL = "yanwu_5751@qq.com"
OWNER_DISPLAY = f"{OWNER_HANDLE} · {OWNER_NAMES} · {OWNER_EMAIL}"
OWNER_MARK = "XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39"
OWNER_COPYRIGHT = f"© 2026 {OWNER_HANDLE} · {OWNER_NAMES}"
OWNER_FOOTER = f"独有归属标记：{OWNER_DISPLAY} · {OWNER_MARK}"


def ownership_notice() -> str:
    """用于关于窗口/说明文档的统一个人归属文案。"""
    return f"{OWNER_COPYRIGHT}\n{OWNER_FOOTER}"


__all__ = [
    "OWNER_HANDLE",
    "OWNER_NAMES",
    "OWNER_EMAIL",
    "OWNER_DISPLAY",
    "OWNER_MARK",
    "OWNER_COPYRIGHT",
    "OWNER_FOOTER",
    "ownership_notice",
]
