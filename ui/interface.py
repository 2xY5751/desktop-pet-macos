# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""接口契约常量 —— ui 与 core 对齐的【唯一事实来源】。

5 个固定接口、事件类型、返回字段名全部集中在这里定义。
本版已移除全部 AI/联网事件；新增的事件都通过同一个 pet_input 通道传递，
不改变 5 个固定接口的签名，也不改变 pet_update 的返回字段。
"""
from __future__ import annotations

# ---- pet_input 的鼠标事件（原有 7 个） ----
EVENT_CLICK_LEFT = "click_left"
EVENT_CLICK_RIGHT = "click_right"
EVENT_DRAG_START = "drag_start"
EVENT_DRAG_END = "drag_end"
EVENT_DOUBLE_CLICK = "double_click"
EVENT_HOVER_ENTER = "hover_enter"
EVENT_HOVER_LEAVE = "hover_leave"

# ---- 本机活动/安全基地事件（通过 pet_input 传入） ----
EVENT_HOVER_MOVE = "hover_move"            # {"x": float, "y": float} 基准画布坐标
EVENT_TYPING_FAST = "typing_fast"          # {"rate": float} 每秒按键数
EVENT_NIGHT_IDLE = "night_idle"            # {"idle_seconds": float, "hour": int}
EVENT_WINDOW_RETURN = "window_return"      # {} 关闭/隐藏后回来
EVENT_WINDOW_POSITION = "window_position"  # {"x": int, "y": int} 停靠位置（行动轨迹）

# ---- 控制面板扩展事件（仍走 pet_input） ----
EVENT_PANEL_SAY = "panel_say"                    # {"text": str, "duration": float}
EVENT_PANEL_SAY_RANDOM = "panel_say_random"      # {}
EVENT_PANEL_TALK = "panel_talk"                  # {"text": str} 本地关键词陪聊
EVENT_PANEL_REVIVE = "panel_revive"              # {} 使用 1 个复活币
EVENT_PANEL_CLAIM_FREE_COIN = "panel_claim_free_coin"  # {} 免费复活币占位入口
EVENT_PANEL_SET_INTENSITY = "panel_set_intensity"      # {"level": quiet/medium/high}
EVENT_PANEL_ITEM_ACCELERATE = "panel_item_accelerate"  # {} 道具加速入口（规则待定）
EVENT_PANEL_SHOP_BUY = "panel_shop_buy"                # {"item_id": str}
EVENT_PANEL_SHOP_USE = "panel_shop_use"                # {"item_id": str}
EVENT_PANEL_SHOP_UNEQUIP = "panel_shop_unequip"        # {"item_id": str}
EVENT_PANEL_SET_KEYMOUSE = "panel_set_keymouse"        # {"enabled": bool, "privacy_mode": bool, "show_keyboard": bool}
EVENT_PANEL_CLEAR_CHAT = "panel_clear_chat"            # {} 删除本机保存的聊天记录
EVENT_PANEL_DELETE_CHAT_MESSAGES = "panel_delete_chat_messages"  # {"indices": [int, ...]} 删除选中的聊天记录

# ---- 独立原创的键鼠同步联动（仅实时驱动动画；设置落盘，键名/坐标不落盘） ----
EVENT_KEYMOUSE_KEY = "keymouse_key"                    # {"key": str, "strength": float}
EVENT_KEYMOUSE_KEY_UP = "keymouse_key_up"              # {"key": str} 松开回弹
EVENT_KEYMOUSE_MOUSE = "keymouse_mouse"                # {"x","y","screen_width","screen_height"} 或归一化
PARAM_ITEM_ID = "item_id"
PARAM_KEY = "key"
PARAM_ENABLED = "enabled"
PARAM_PRIVACY_MODE = "privacy_mode"
PARAM_SHOW_KEYBOARD = "show_keyboard"

# ---- pet_input 的 param 字段 ----
PARAM_X = "x"
PARAM_Y = "y"
PARAM_TEXT = "text"
PARAM_DURATION = "duration"
PARAM_LEVEL = "level"
PARAM_RATE = "rate"
PARAM_IDLE_SECONDS = "idle_seconds"
PARAM_HOUR = "hour"
PARAM_INDICES = "indices"

# ---- pet_update 返回字段（不增删） ----
KEY_IMAGE_PATH = "image_path"    # str ：纯代码绘制后固定为 ""
KEY_OFFSET_X = "offset_x"        # int ：X 方向坐标偏移（保留字段）
KEY_OFFSET_Y = "offset_y"        # int ：Y 方向坐标偏移（保留字段）
KEY_SHOW_BUBBLE = "show_bubble"  # bool：是否显示气泡
KEY_BUBBLE_TEXT = "bubble_text"  # str ：气泡文字
KEY_EMOTION = "emotion"          # str ：当前情绪名

# ---- 情绪枚举（emotion 字段取值，共 24 种；core 自主决定，UI 只读） ----
EMOTION_NORMAL = "normal"
EMOTION_HAPPY = "happy"
EMOTION_SAD = "sad"
EMOTION_ANGRY = "angry"
EMOTION_FEAR = "fear"
EMOTION_DISGUST = "disgust"
EMOTION_SURPRISED = "surprised"
EMOTION_ANTICIPATION = "anticipation"
EMOTION_TRUST = "trust"
EMOTION_SHY = "shy"
EMOTION_DESPAIR = "despair"
EMOTION_DISAPPOINTED = "disappointed"
EMOTION_CONFUSED = "confused"
EMOTION_HURT = "hurt"
EMOTION_EMBARRASSED = "embarrassed"
EMOTION_GUILTY = "guilty"
EMOTION_PROUD = "proud"
EMOTION_TENDER = "tender"
EMOTION_RELIEVED = "relieved"
EMOTION_BORED = "bored"
EMOTION_LOVE = "love"
EMOTION_CONTEMPT = "contempt"
EMOTION_ANXIOUS = "anxious"
EMOTION_LONELY = "lonely"

EMOTIONS = (
    EMOTION_NORMAL, EMOTION_HAPPY, EMOTION_SAD, EMOTION_ANGRY, EMOTION_FEAR,
    EMOTION_DISGUST, EMOTION_SURPRISED, EMOTION_ANTICIPATION, EMOTION_TRUST, EMOTION_SHY,
    EMOTION_DESPAIR, EMOTION_DISAPPOINTED, EMOTION_CONFUSED, EMOTION_HURT,
    EMOTION_EMBARRASSED, EMOTION_GUILTY, EMOTION_PROUD, EMOTION_TENDER,
    EMOTION_RELIEVED, EMOTION_BORED, EMOTION_LOVE, EMOTION_CONTEMPT,
    EMOTION_ANXIOUS, EMOTION_LONELY,
)

# ---- 生命状态 / 互动强度（与 core 枚举一致） ----
STATUS_HEALTHY = "healthy"
STATUS_DYING = "dying"
STATUS_FAKEDEAD = "fakedead"
STATUS_GRAVE = "grave"
STATUSES = (STATUS_HEALTHY, STATUS_DYING, STATUS_FAKEDEAD, STATUS_GRAVE)

INTENSITY_QUIET = "quiet"
INTENSITY_MEDIUM = "medium"
INTENSITY_HIGH = "high"
INTENSITY_LEVELS = (INTENSITY_QUIET, INTENSITY_MEDIUM, INTENSITY_HIGH)

# ---- 几何基准画布 ----
BASE_SCENE_WIDTH = 200
BASE_SCENE_HEIGHT = 200

# ---- pet_init 返回字段 ----
KEY_WIDTH = "width"
KEY_HEIGHT = "height"

# ---- core 必须导出的 5 个接口名 ----
REQUIRED_FUNCS = (
    "pet_init",
    "pet_update",
    "pet_input",
    "pet_set_skin",
    "pet_get_skin_list",
)
