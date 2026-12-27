# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""【待补】纯代码宠物模型（需求板块二）。

本板块规则尚未提供，因此这里只保留模块与接口占位，不实现任何具体逻辑。
当前版本的可见宠物几何由 ``core/appearance.py`` 的基础参数化绘制提供，
不等同于本模块将来要实现的“纯代码宠物模型”。

约定：
- 不 import 任何绘图库；
- 不读写存档、不联网；
- 具体字段、成长/形态规则等收到需求后再实现。
"""
from __future__ import annotations

PET_MODEL_PENDING: bool = True
PET_MODEL_NAME = "pending"


class PetModel:
    """纯代码宠物模型接口占位（本版不实现）。"""

    def build(self, state: dict) -> dict:
        """根据宠物状态构建模型输出；规则待补充。"""
        raise NotImplementedError("纯代码宠物模型规则待补充（需求板块二）")

    def update(self, state: dict, delta_time: float) -> dict:
        """推进模型；规则待补充。"""
        raise NotImplementedError("纯代码宠物模型规则待补充（需求板块二）")

    def describe(self) -> dict:
        """返回模型能力描述；当前明确标记为未实现。"""
        return {"implemented": False, "name": PET_MODEL_NAME}


def build_model(state: dict) -> dict:
    """模块级占位入口；尚未实现。"""
    return PetModel().build(state)
