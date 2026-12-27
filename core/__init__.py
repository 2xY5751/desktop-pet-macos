# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""
core模块对外导出
仅暴露5个标准对外接口函数，隐藏所有内部实现细节，保证模块完全解耦。
"""
from .pet_interface import pet_init, pet_update, pet_input, pet_set_skin, pet_get_skin_list

__all__ = [
    "pet_init",
    "pet_update",
    "pet_input",
    "pet_set_skin",
    "pet_get_skin_list"
]
