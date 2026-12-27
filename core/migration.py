# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""【设计】跨端迁移：本版只保留接口占位，不实现同步/联网代码。

设计要点见 docs/跨端迁移设计.md：
- 手机和电脑不能同时存在宠物，是“迁移”不是“复制”；
- pet_save.json 的 lease 字段保存 pet_id / device_id / expire_at；
- 正常迁移先释放再接管；异常断线用 expire_at 租约到期兜底。

本文件不包含任何网络请求、设备发现、文件传输或实际接管逻辑。
"""
from __future__ import annotations

MIGRATION_IMPLEMENTED: bool = False
LEASE_FIELDS: tuple[str, ...] = ("pet_id", "device_id", "expire_at")


class MigrationNotImplemented(NotImplementedError):
    """跨端迁移尚未实现。"""


def heartbeat(save: dict, device_id: str, now: int, ttl_seconds: int) -> bool:
    """租约心跳续期；本版不实现。"""
    raise MigrationNotImplemented("跨端迁移本版只设计，不实现")


def release_lease(save: dict, device_id: str, now: int) -> bool:
    """释放租约（正常迁移第一步）；本版不实现。"""
    raise MigrationNotImplemented("跨端迁移本版只设计，不实现")


def take_over(save: dict, device_id: str, now: int, ttl_seconds: int) -> bool:
    """接管租约（校验释放/过期后）；本版不实现。"""
    raise MigrationNotImplemented("跨端迁移本版只设计，不实现")


def can_take_over(save: dict, device_id: str, now: int) -> bool:
    """是否可接管；本版不实现，恒返回 False。"""
    return False
