# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""对外接口层：虚生桌宠核心模块的唯一对外暴露入口。

硬约束：
- 5 个对外接口签名保持不变：pet_init / pet_update / pet_input /
  pet_set_skin / pet_get_skin_list；
- pet_update 返回字段不增删：image_path / offset_x / offset_y /
  show_bubble / bubble_text / emotion；
- 纯代码，不 import 任何 GUI 库、不联网。

纯代码绘制后的扩展只读接口（不属于 5 个固定接口）：
- pet_get_scene()：返回绘图指令（点列 + 填充/描边）；
- pet_get_view_state()：控制面板只读状态快照；
- pet_flush()：立即把宠物存档原子落盘；
- pet_shutdown()：落盘并释放引擎（退出/测试用）。
"""
from __future__ import annotations

import copy
import os
import sys
import time
from pathlib import Path

# 允许 `python core/pet_interface.py` 直接运行
_PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from core import appearance  # noqa: E402
from core import paths as platform_paths  # noqa: E402
from core import items, phrases, revive_coin, rules as rule_catalog  # noqa: E402
from core.dialogue import DialogueHistory  # noqa: E402
from core.chat import ChatBrain  # noqa: E402
from core.emotion import EmotionEngine  # noqa: E402
from core.interactions import (  # noqa: E402
    INTENSITY_MEDIUM,
    MicroInteractionController,
)
from core.intimacy import IntimacySystem, default_intimacy_stats  # noqa: E402
from core.keymouse import KeyMouseSync  # noqa: E402
from core.life import (  # noqa: E402
    INITIAL_HEALTH_MAX,
    LifeSystem,
    STATUS_FAKEDEAD,
    STATUS_GRAVE,
    STATUS_DYING,
    STATUS_HEALTHY,
)
from core.records import PetRecords  # noqa: E402
from core.response_engine import ResponseEngine  # noqa: E402
from core.rules import RuleBook  # noqa: E402
from core.shop import ShopSystem  # noqa: E402
from core.storage import (  # noqa: E402
    DEFAULT_INTERACTION_LEVEL,
    PET_SAVE_FILENAME,
    SETTINGS_FILENAME,
    default_pet_save,
    load_pet_save,
    load_settings,
    save_pet_save,
)

# ---- 对外常量（基本类型，界面层可参考） ----
PET_WIDTH: int = 200
PET_HEIGHT: int = 200
DEFAULT_SKIN: str = appearance.DEFAULT_SKIN
DEFAULT_SCREEN_WIDTH: int = 1920
DEFAULT_SCREEN_HEIGHT: int = 1080


class _PetEngine:
    """把存档、生命、情绪、微互动、外观串起来的私有引擎。"""

    SAVE_INTERVAL: float = 60.0
    DEFAULT_BUBBLE_DURATION: float = 3.0

    def __init__(self, screen_width: int, screen_height: int, data_dir: Path, clock=None):
        self._screen_width = int(screen_width)
        self._screen_height = int(screen_height)
        self._data_dir = Path(data_dir)
        self._pet_save_path = self._data_dir / PET_SAVE_FILENAME
        self._settings_path = self._data_dir / SETTINGS_FILENAME
        self._clock = clock if callable(clock) else time.time
        self._save_accumulator = 0.0

        now = self._now()
        settings = load_settings(self._settings_path)
        save = load_pet_save(self._pet_save_path)

        self._settings = settings
        self._save = save
        # v3 子系统先规范化各自的数据段，再让外观从库存装备槽读取，两个来源保持一致。
        self.shop = ShopSystem(save)
        self.dialogue = DialogueHistory(save)
        self.response = ResponseEngine(save["response"])
        # 日常对话先走本地对话大脑（记得称呼、话题、不重复），接不上再交给旧模板引擎。
        self.chat = ChatBrain()
        keyboard_setting = settings.get("keyboard")
        saved_keyboard_visible = (
            keyboard_setting.get("visible")
            if isinstance(keyboard_setting, dict)
            and isinstance(keyboard_setting.get("visible"), bool)
            else None
        )
        self.keymouse = KeyMouseSync(
            save["keymouse"], show_keyboard=saved_keyboard_visible
        )
        self.skin = appearance.resolve_skin(self.shop.equipped().get("skin"))
        self._save["appearance"]["skin"] = self.skin

        self.emotion = EmotionEngine()
        self.emotion.restore(save["emotion"].get("current"))
        self.rules = RuleBook(save)
        self.records = PetRecords(save)
        self._last_recorded_emotion = self.emotion.current()
        self.intimacy = IntimacySystem(save, self.rules)
        self.intimacy.normalize(now)
        self.life = LifeSystem(save)
        self.life.normalize(now)

        intensity = settings.get("interaction", {}).get(
            "intensity", DEFAULT_INTERACTION_LEVEL
        )
        self.interactions = MicroInteractionController(intensity)
        self._save["appearance"]["mode"] = self.interactions.mode

        self._bubble_text = ""
        self._bubble_remaining = 0.0
        self._pet_position: dict[str, int] | None = None
        self._shop_notice = ""
        self._shop_notice_kind = ""

        self._input_handlers = {
            "click_left": self._on_click,
            "click_right": self._on_click,
            "double_click": self._on_click,
            "drag_start": self._on_drag_start,
            "drag_end": self._on_drag_end,
            "hover_enter": self._on_hover,
            "hover_move": self._on_hover,
            "hover_leave": self._on_hover_leave,
            "typing_fast": self._on_typing_fast,
            "night_idle": self._on_night_idle,
            "window_return": self._on_window_return,
            "panel_say": self._on_panel_say,
            "panel_say_random": self._on_panel_say_random,
            "panel_talk": self._on_panel_talk,
            "panel_clear_chat": self._on_panel_clear_chat,
            "panel_delete_chat_messages": self._on_panel_delete_chat_messages,
            "panel_revive": self._on_panel_revive,
            "panel_claim_free_coin": self._on_panel_claim_free_coin,
            "panel_set_intensity": self._on_panel_set_intensity,
            "window_position": self._on_window_position,
            "panel_item_accelerate": self._on_panel_item_accelerate,
        "panel_shop_buy": self._on_panel_shop_buy,
        "panel_shop_use": self._on_panel_shop_use,
        "panel_shop_unequip": self._on_panel_shop_unequip,
        "panel_set_keymouse": self._on_panel_set_keymouse,
            "keymouse_key": self._on_keymouse_key,
            "keymouse_key_up": self._on_keymouse_key_up,
            "keymouse_mouse": self._on_keymouse_mouse,
        }

        self._settle_time(now)
        # 首次初始化时立即落盘，写入 last_check_time 锚点等默认值。
        self._save_now(now)

    # ---------------- 基础 ----------------
    def _now(self) -> int:
        return int(self._clock())

    def _is_grave(self) -> bool:
        return self.life.status() == STATUS_GRAVE

    def _set_bubble(self, text, duration=None) -> None:
        if not isinstance(text, str) or not text.strip():
            return
        try:
            value = float(duration)
        except (TypeError, ValueError):
            value = self.DEFAULT_BUBBLE_DURATION
        if value != value or value <= 0:
            value = self.DEFAULT_BUBBLE_DURATION
        self._bubble_text = text.strip()
        self._bubble_remaining = value
        self.records.add_speech(self._now(), self._bubble_text)

    def _save_now(self, now: int, force: bool = False) -> bool:
        """同步情绪/外观到存档并原子写入；force 保留给未来强制写。"""
        self._sync_emotion_record(now)
        save = self._save
        save["emotion"]["current"] = self.emotion.storage_name()
        save["appearance"]["skin"] = self.skin
        save["appearance"]["mode"] = self.interactions.mode
        ok = save_pet_save(self._pet_save_path, save)
        self._save_accumulator = 0.0
        return bool(ok)

    def _sync_emotion_record(self, now: int) -> bool:
        """情绪变化时写入“心情历史”（时间 + 情绪），返回是否新增记录。"""
        current = self.emotion.current()
        if current == self._last_recorded_emotion:
            return False
        self.records.add_mood(now, current)
        self._last_recorded_emotion = current
        return True

    def _settle_time(self, now: int) -> None:
        """按现实时间结算亲密度与健康；处理离线跨到 0 的精确时间点。"""
        self.intimacy.settle(now)
        zero_time = self.intimacy.last_zero_time
        if zero_time is not None:
            self.life.after_intimacy_change(zero_time)
        self.life.after_intimacy_change(now)
        self.shop.prune(now)
        recovery_multiplier = self.shop.recovery_multiplier(now)
        self.life.settle(
            now,
            consume_ward=lambda: self.shop.consume_ward(now),
            recovery_multiplier=recovery_multiplier,
        )
        self._sync_life_rules(now)
        self.shop.sync_rule_rewards()

    def _sync_life_rules(self, now: int) -> None:
        status = self.life.status()
        if status in (STATUS_DYING, STATUS_FAKEDEAD, STATUS_GRAVE):
            self.rules.unlock("life_dying")
        if status in (STATUS_FAKEDEAD, STATUS_GRAVE):
            self.rules.unlock("life_fakedead")
        if self.life.revive_count() > 0 or self.life.health_max() < INITIAL_HEALTH_MAX:
            self.rules.unlock("life_revive")
        if self.life.status() == STATUS_HEALTHY and self.life.health() < self.life.health_max():
            self.rules.unlock("life_recover_hourly")
        if int(self._save.get("life", {}).get("last_late_night_day", 0) or 0) > 0:
            self.rules.unlock("life_late_night")
        if status == STATUS_GRAVE:
            self.rules.unlock("life_grave")
        if status == STATUS_FAKEDEAD and self.life.revive_coins() <= 0:
            self.rules.unlock("revive_coin_free")

    def _after_intimacy_event(self, now: int) -> None:
        self.life.after_intimacy_change(now)
        self._sync_life_rules(now)
        self.shop.sync_rule_rewards()

    def _count_interaction(self) -> None:
        growth = self._save["growth"]
        growth["interaction_count"] = int(growth.get("interaction_count", 0)) + 1

    def _apply_interaction(self, now: int) -> None:
        """记一次有效互动；若有时限玩具效果，则额外计入互动次数并结算灵石。"""
        self.intimacy.record_interaction(now)
        extra = self.shop.interaction_extra_counts(now)
        for _ in range(max(0, int(extra))):
            self.intimacy.record_interaction(now)
        self._after_intimacy_event(now)
        self._count_interaction()
        self.shop.on_interaction(now)

    def _respond_to_user(self, now: int, emotion_name: str, text: str) -> str:
        hour = time.localtime(now).tm_hour
        # 旧模板引擎仍跑一遍：它维护 last_intent/末轮上下文/去重队列，
        # 这些会被存档与成就逻辑读取；只是回复文本优先用对话大脑的。
        result = self.response.respond(
            text,
            emotion=emotion_name,
            intimacy=self.intimacy.current,
            tone_weights=self._save["language"].get("tone_weights"),
            hour=hour,
            interaction_count=int(self._save["growth"].get("interaction_count", 0)),
        )
        fallback = result.get("text", "")
        try:
            local_reply = self.chat.reply(text, emotion=emotion_name, hour=hour)
        except Exception:
            local_reply = ""
        if isinstance(local_reply, str) and local_reply.strip():
            return local_reply.strip()
        return fallback

    def available_skins(self) -> list[str]:
        """免费皮肤 + 已购买/装备的商店皮肤（保持稳定顺序）。"""
        result = appearance.list_free_skins()
        for item in items.ITEM_CATALOG:
            effect = item.get("effect", {})
            if effect.get("type") != "equip" or effect.get("slot") != "skin":
                continue
            value = str(effect.get("value", ""))
            if value and value not in result and self.shop.owned(item["id"]) > 0:
                result.append(value)
        return result

    # ---------------- 每帧更新 ----------------
    def update(self, delta_time: float) -> dict:
        delta_time = _safe_delta(delta_time)
        now = self._now()

        before = (
            self.life.health(),
            self.life.health_max(),
            self.life.status(),
            self.life.revive_coins(),
            self.intimacy.current,
            tuple(self.rules.unlocked_ids()),
            int(self.shop.balance()),
            tuple(sorted(self.shop.owned_snapshot().items())),
            copy.deepcopy(self._save["inventory"].get("active_effects", [])),
        )
        self._settle_time(now)
        after = (
            self.life.health(),
            self.life.health_max(),
            self.life.status(),
            self.life.revive_coins(),
            self.intimacy.current,
            tuple(self.rules.unlocked_ids()),
            int(self.shop.balance()),
            tuple(sorted(self.shop.owned_snapshot().items())),
            copy.deepcopy(self._save["inventory"].get("active_effects", [])),
        )
        if before != after:
            self._save_now(now)

        self.keymouse.tick(delta_time)
        triggered = self.interactions.tick(delta_time)
        if triggered == "look":
            self.emotion.set_emotion("shy", 2.5, "instinct")
            self._set_bubble("嗯？我在这里呀。", self.DEFAULT_BUBBLE_DURATION)
            self._save_now(now)

        self.emotion.tick(delta_time)
        if self._sync_emotion_record(now):
            self._save_now(now)
        if self._bubble_remaining > 0:
            self._bubble_remaining = max(0.0, self._bubble_remaining - delta_time)
            if self._bubble_remaining <= 0:
                self._bubble_text = ""

        self._save_accumulator += delta_time
        if self._save_accumulator >= self.SAVE_INTERVAL:
            self._save_now(now)

        return {
            "image_path": "",
            "offset_x": 0,
            "offset_y": 0,
            "show_bubble": bool(self._bubble_text and self._bubble_remaining > 0),
            "bubble_text": self._bubble_text if self._bubble_remaining > 0 else "",
            "emotion": self.emotion.current(),
        }

    def scene(self) -> dict:
        snapshot = self.interactions.snapshot()
        equipped = self.shop.equipped()
        gaze_x, gaze_y = self.keymouse.gaze
        return appearance.build_scene(
            skin=self.skin,
            emotion=self.emotion.current(),
            mode=snapshot["mode"],
            status=self.life.status(),
            blink=snapshot["blink"],
            breath_phase=snapshot["breath_phase"],
            mode_progress=snapshot["mode_progress"],
            headwear=equipped.get("headwear", "none"),
            accessory=equipped.get("accessory", "none"),
            gaze_x=gaze_x,
            gaze_y=gaze_y,
            hop=self.keymouse.bounce_offset,
            show_keyboard=self.keymouse.show_keyboard,
            pressed_keys=self.keymouse.pressed_keys,
            overall_press=self.keymouse.overall_feedback,
            privacy_mode=self.keymouse.privacy_mode,
        )

    def view_state(self) -> dict:
        save = self._save
        return {
            "emotion": self.emotion.current(),
            "emotion_remaining": float(self.emotion.remaining()),
            "emotion_source": self.emotion.source(),
            "intimacy": {
                "current": self.intimacy.current,
                "max_ever": self.intimacy.max_ever,
            },
            "intimacy_stats": self.intimacy.stats_snapshot(),
            "life": {
                "health": self.life.health(),
                "health_max": self.life.health_max(),
                "revive_coins": self.life.revive_coins(),
                "revive_count": self.life.revive_count(),
                "status": self.life.status(),
                "last_check_time": int(save["life"].get("last_check_time", 0)),
            },
            "growth": copy.deepcopy(save["growth"]),
            "appearance": {
                "skin": self.skin,
                "label": appearance.skin_label(self.skin),
                "mode": self.interactions.mode,
                "headwear": self.shop.equipped().get("headwear", "none"),
                "accessory": self.shop.equipped().get("accessory", "none"),
                "species": self._save["appearance"].get("species", "cat"),
            },
            "intensity": self.interactions.intensity,
            "interaction_mode": self.interactions.mode,
            "pet_id": str(save["lease"].get("pet_id", "")),
            "save_version": int(save.get("save_version", 1)),
            "rules": self.rules.display_rules(),
            "records": self.records.snapshot(),
            "dialogue": {"messages": self.dialogue.messages()},
            "response": self.response.snapshot(),
            "keymouse": self.keymouse.snapshot(),
            "shop": self.shop.view_snapshot(
                notice=self._shop_notice, notice_kind=self._shop_notice_kind
            ),
            "inventory": self.shop.inventory_snapshot(),
            "economy": self.shop.economy_snapshot(),
            "purchases": self.shop.purchases(),
        }

    def flush(self) -> bool:
        now = self._now()
        self._settle_time(now)
        return self._save_now(now, force=True)

    # ---------------- 用户输入 ----------------
    def handle_input(self, event_type: str, param: dict) -> None:
        handler = self._input_handlers.get(event_type)
        if handler is None:
            return
        if not isinstance(param, dict):
            param = {}
        else:
            param = dict(param)
        param.setdefault("_event_type", event_type)
        try:
            self._settle_time(self._now())
            handler(param)
        except Exception:
            # 界面传了脏参数也不能把异常抛回 UI 线程
            return

    def _on_click(self, param: dict) -> None:
        if self._is_grave():
            return
        event_type = str(param.get("_event_type", "click_left"))
        now = self._now()
        self.emotion.on_interaction(event_type)
        self._apply_interaction(now)
        self.interactions.trigger_approach()
        if event_type == "double_click":
            self._set_bubble("哇，你点了我两下。", self.DEFAULT_BUBBLE_DURATION)
        else:
            self._set_bubble("嗯？我在呢。", self.DEFAULT_BUBBLE_DURATION)
        self._save_now(now, force=True)

    def _on_drag_start(self, param: dict) -> None:
        if self._is_grave():
            return
        self.emotion.on_interaction("drag_start")
        self._set_bubble("诶？要带我去哪儿？", self.DEFAULT_BUBBLE_DURATION)
        self._save_now(self._now(), force=True)

    def _on_drag_end(self, param: dict) -> None:
        if self._is_grave():
            return
        now = self._now()
        self.emotion.on_interaction("drag_end")
        self._apply_interaction(now)
        x, y = param.get("x"), param.get("y")
        if x is not None and y is not None:
            self.records.add_trajectory(now, x, y)
        self._set_bubble("放我下来啦。", self.DEFAULT_BUBBLE_DURATION)
        self._save_now(now, force=True)

    def _on_hover(self, param: dict) -> None:
        if self._is_grave():
            self.interactions.set_hover_face(False)
            return
        x, y = param.get("x"), param.get("y")
        self.interactions.set_hover_face(appearance.face_contains(x, y))

    def _on_hover_leave(self, param: dict) -> None:
        self.interactions.set_hover_face(False)

    def _on_window_position(self, param: dict) -> None:
        x, y = param.get("x"), param.get("y")
        if x is None or y is None:
            return
        now = self._now()
        try:
            self._pet_position = {"x": int(x), "y": int(y)}
        except (TypeError, ValueError, OverflowError):
            self._pet_position = None
        self.records.add_trajectory(now, x, y)
        self._save_now(now)

    def _on_typing_fast(self, param: dict) -> None:
        if self._is_grave():
            return
        rate = param.get("rate") if isinstance(param, dict) else None
        if self.interactions.on_typing(rate):
            self.emotion.set_emotion("normal", 0.0)
            self._set_bubble("我安静趴着，你慢慢打字。", self.DEFAULT_BUBBLE_DURATION)
            self._save_now(self._now(), force=True)

    def _on_night_idle(self, param: dict) -> None:
        if self._is_grave():
            return
        idle_seconds = param.get("idle_seconds")
        hour = param.get("hour")
        if self.interactions.on_night_idle(idle_seconds, hour):
            self.emotion.set_emotion("tender", 6.0, "internal")
            self._set_bubble("夜深了，我轻轻陪着你。", 5.0)
            self._save_now(self._now(), force=True)

    def _on_window_return(self, param: dict) -> None:
        if self._is_grave():
            return
        self.emotion.on_interaction("window_return")
        self._set_bubble("你回来啦，我一直在这儿。", self.DEFAULT_BUBBLE_DURATION)
        self._save_now(self._now(), force=True)

    def _on_panel_say(self, param: dict) -> None:
        text = param.get("text")
        duration = param.get("duration")
        if not isinstance(text, str) or not text.strip():
            return
        try:
            duration_value = float(duration)
        except (TypeError, ValueError):
            return
        if duration_value <= 0 or duration_value != duration_value:
            return
        self._set_bubble(text.strip(), duration_value)
        self._save_now(self._now())

    def _on_panel_say_random(self, param: dict) -> None:
        text = phrases.random_phrase()
        if text:
            self._set_bubble(text, self.DEFAULT_BUBBLE_DURATION)
            self._save_now(self._now())

    def _on_panel_talk(self, param: dict) -> None:
        if self._is_grave():
            return
        text = param.get("text")
        if not isinstance(text, str) or not text.strip():
            return
        now = self._now()
        sentence = text.strip()
        self.dialogue.append("user", sentence, now)
        self.intimacy.record_dialogue(now, sentence)
        self._after_intimacy_event(now)
        # 可选 reply：界面层（本地小模型）已经拿到回复时直接用它，规则引擎只负责情绪与存档。
        # 不带该字段时行为与旧版完全一致。
        forced = param.get("reply")
        forced_text = forced.strip() if isinstance(forced, str) else ""

        def compose(emotion_name, user_text):
            local_reply = self._respond_to_user(now, emotion_name, user_text)
            return forced_text or local_reply

        # on_text 先更新原有 24 情绪状态机，再用本引擎的上下文响应器生成回复。
        _emotion, reply = self.emotion.on_text(sentence, responder=compose)
        if reply:
            self.dialogue.append("pet", reply, now)
            # 句子越长，气泡停留越久，免得还没读完就消失。
            duration = max(3.0, min(9.0, 1.8 + 0.13 * len(reply)))
            self._set_bubble(reply, duration)
            # 气泡挂多久，表情就撑多久：避免 4 秒表情配 8 秒气泡，后半段变回普通脸。
            if self.emotion.current() != "normal":
                self.emotion.extend(min(duration, 9.0))
        self.shop.on_dialogue(now)
        self._save_now(now, force=True)

    def _on_panel_clear_chat(self, param: dict) -> None:
        """从聊天面板删除本机聊天记录，并清掉会继续引用旧内容的上下文。

        只清对话气泡、说过的话、响应引擎的上一轮上下文和内存里的 ChatBrain；
        亲密度统计、规则解锁、健康、灵石、库存、外观、心情/轨迹记录保持不变。
        """
        now = self._now()
        self.dialogue.clear()
        self.records.clear_speech()
        self.response.clear_context()
        self.chat = ChatBrain()
        # 当前聊天气泡也属于本地聊天内容；顺带收掉，避免屏幕上还挂着旧回复。
        self._bubble_text = ""
        self._bubble_remaining = 0.0
        self._save_now(now, force=True)

    def _on_panel_delete_chat_messages(self, param: dict) -> None:
        """只删除选中的聊天记录，保留其它聊天内容和全部养成进度。"""
        now = self._now()
        removed = self.dialogue.remove_indices(param.get("indices"))
        if not removed:
            return
        self.records.remove_speech_for_messages(removed)
        # 旧上下文可能引用已删除内容：清掉短期承接/去重/命名记忆，但不动亲密度与统计。
        self.response.clear_context()
        self.chat = ChatBrain()
        removed_pet_texts = {
            str(message.get("text", ""))
            for message in removed
            if message.get("role") == "pet"
        }
        if self._bubble_text and self._bubble_text in removed_pet_texts:
            self._bubble_text = ""
            self._bubble_remaining = 0.0
        self._save_now(now, force=True)

    def _on_panel_revive(self, param: dict) -> None:
        now = self._now()
        status_before = self.life.status()
        if self.life.revive(now):
            if self.life.status() == STATUS_GRAVE:
                self._set_bubble("……这里变得很安静。", 4.0)
            else:
                self.emotion.set_emotion("tender", 4.0, "internal")
                self._set_bubble("我又回到你身边啦。", 4.0)
            self._sync_life_rules(now)
            self._save_now(now, force=True)
            return
        if status_before != STATUS_FAKEDEAD:
            self._set_bubble("现在还不需要复活币哦。", self.DEFAULT_BUBBLE_DURATION)
        elif self.life.revive_coins() <= 0:
            self._sync_life_rules(now)
            self._set_bubble("复活币用完了……这是我最后一次机会了。", self.DEFAULT_BUBBLE_DURATION)
        else:
            self._set_bubble("现在还醒不过来呢。", self.DEFAULT_BUBBLE_DURATION)
        self._save_now(now)

    def _on_panel_claim_free_coin(self, param: dict) -> None:
        now = self._now()
        self._sync_life_rules(now)
        self._shop_notice = "复活币不会再补充了，省着点用。"
        self._shop_notice_kind = "hint"
        self._set_bubble("复活币就这 5 个，用完就没有了，我也不会再收到新的。", self.DEFAULT_BUBBLE_DURATION)
        self._save_now(now)

    def _on_panel_item_accelerate(self, param: dict) -> None:
        """旧占位入口：旧商品（含暖棉窝）已下架，商店现在只卖装饰，这里只做提示。"""
        now = self._now()
        self._set_bubble("商店现在只卖装饰了，已经没有加速恢复的道具啦。", self.DEFAULT_BUBBLE_DURATION)
        self._save_now(now)

    def _on_panel_set_intensity(self, param: dict) -> None:
        level = param.get("level")
        if self.interactions.set_intensity(level):
            self._settings.setdefault("interaction", {})["intensity"] = level

    # ---------------- 商店 / 道具 ----------------
    @staticmethod
    def _shop_reason_text(result: dict) -> str:
        reason = result.get("reason") if isinstance(result, dict) else ""
        if reason == "insufficient_stones":
            shortage = result.get("shortage", 0)
            return "灵石不足，还差 %d 枚。先多陪陪伙伴吧。" % int(shortage or 0)
        if reason == "already_owned":
            return "这件装扮已经拥有了，不用重复购买。"
        if reason == "inventory_full":
            return "背包里这类道具已经很多了，先用掉一些再来吧。"
        if reason == "species_mismatch":
            return "这是其他形态的专属道具，当前伙伴用不上。"
        if reason == "no_restock":
            return "复活币一共就 5 个，用完不会再补充了。"
        if reason == "placeholder":
            return "这个入口的规则还在准备中，先保留位置。"
        if reason == "unavailable":
            return "现在暂时用不上这件道具。"
        if reason == "no_inventory":
            return "库存不足，先购买一个吧。"
        if reason == "not_equipped":
            return "这件装扮现在没有佩戴。"
        if reason == "not_removable":
            return "这件装扮不能卸下。"
        if reason == "not_equippable":
            return "这件道具不能作为装扮佩戴。"
        if reason == "full":
            return "现在状态很好，暂时不需要使用它。"
        if reason == "maxed":
            return "亲密度已经满满的了，把心意留到以后吧。"
        if reason == "not_for_sale":
            return "这件道具当前不出售。"
        return "没有完成操作，请稍后再试。"

    def _on_panel_shop_buy(self, param: dict) -> None:
        now = self._now()
        result = self.shop.buy(param.get("item_id"), now)
        if result.get("ok"):
            self._shop_notice = "已购入「%s」，已放入背包。" % result.get("name", "道具")
            self._shop_notice_kind = "success"
            self._save_now(now, force=True)
        else:
            self._shop_notice = self._shop_reason_text(result)
            self._shop_notice_kind = "error"

    def _on_panel_shop_use(self, param: dict) -> None:
        now = self._now()
        result = self.shop.use(param.get("item_id"), now)
        if result.get("ok"):
            effect_type = result.get("effect_type")
            name = result.get("name", "道具")
            if effect_type == "heal":
                self._shop_notice = "「%s」吃下啦，健康恢复了 %d 点。" % (
                    name, int(result.get("healed", 0))
                )
            elif effect_type == "regen_boost":
                self._shop_notice = "「%s」生效啦，限时恢复加速中。" % name
            elif effect_type == "interaction_bonus":
                self._shop_notice = "「%s」生效啦，限时互动额外计数中。" % name
            elif effect_type == "intimacy_flat":
                self._after_intimacy_event(now)
                self._shop_notice = "「%s」生效啦，彼此又亲近了一点。" % name
            elif effect_type == "ward":
                self._shop_notice = "「%s」已经生效，会在需要时保护伙伴。" % name
            elif effect_type == "equip":
                if result.get("slot") == "skin":
                    self.skin = appearance.resolve_skin(result.get("value"))
                    self._save["appearance"]["skin"] = self.skin
                self._shop_notice = "已为伙伴换上「%s」。" % name
            else:
                self._shop_notice = "「%s」已经生效。" % name
            self._shop_notice_kind = "success"
            self._save_now(now, force=True)
        else:
            self._shop_notice = self._shop_reason_text(result)
            self._shop_notice_kind = "error"

    def _on_panel_shop_unequip(self, param: dict) -> None:
        now = self._now()
        result = self.shop.unequip(param.get("item_id"))
        if result.get("ok"):
            self._shop_notice = "已取下「%s」，需要时可以再装备。" % result.get("name", "装扮")
            self._shop_notice_kind = "success"
            self._save_now(now, force=True)
        else:
            self._shop_notice = self._shop_reason_text(result)
            self._shop_notice_kind = "error"

    # ---------------- 键鼠同步 ----------------
    def _on_panel_set_keymouse(self, param: dict) -> None:
        now = self._now()
        kwargs = {}
        if "enabled" in param:
            kwargs["enabled"] = param.get("enabled")
        if "privacy_mode" in param:
            kwargs["privacy_mode"] = param.get("privacy_mode")
        if "show_keyboard" in param:
            kwargs["show_keyboard"] = param.get("show_keyboard")
        if not kwargs:
            return
        self.keymouse.configure(**kwargs)
        self._save_now(now, force=True)

    def _on_keymouse_key(self, param: dict) -> None:
        """按键联动：只产生内存中的弹跳、键帽反馈与浮动键名，不产生对话气泡，绝不写入存档或档案记录。"""
        if self._is_grave():
            return
        self.keymouse.on_key(param.get("key"), param.get("strength", 1.0))

    def _on_keymouse_key_up(self, param: dict) -> None:
        """松开按键：对应键位回弹；纯运行时状态，不写存档。"""
        if self._is_grave():
            return
        self.keymouse.on_key_up(param.get("key"))

    def _on_keymouse_mouse(self, param: dict) -> None:
        if self._is_grave():
            return
        if "normalized_x" in param and "normalized_y" in param:
            self.keymouse.on_mouse(
                normalized_x=param.get("normalized_x"),
                normalized_y=param.get("normalized_y"),
            )
            return
        if "x" not in param or "y" not in param:
            return
        position = self._pet_position or {}
        self.keymouse.on_mouse(
            param.get("x"), param.get("y"),
            screen_width=param.get("screen_width", self._screen_width),
            screen_height=param.get("screen_height", self._screen_height),
            pet_x=position.get("x"),
            pet_y=position.get("y"),
            pet_width=PET_WIDTH,
            pet_height=PET_HEIGHT + 70,
        )

    # ---------------- 皮肤 ----------------
    def set_skin(self, skin_name: str) -> bool:
        if not appearance.skin_exists(skin_name):
            return False
        if appearance.is_premium_skin(skin_name) and skin_name not in self.available_skins():
            return False
        if not self.shop.mark_equipped("skin", skin_name):
            return False
        self.skin = skin_name
        self._save["appearance"]["skin"] = skin_name
        self._save_now(self._now(), force=True)
        return True


# 模块级私有引擎：初始为 None，pet_init 时创建
_engine: _PetEngine | None = None


def _empty_frame() -> dict:
    """未初始化或异常时的空帧返回值，字段与正常帧完全一致。"""
    return {
        "image_path": "",
        "offset_x": 0,
        "offset_y": 0,
        "show_bubble": False,
        "bubble_text": "",
        "emotion": "normal",
    }


def _safe_delta(delta_time) -> float:
    try:
        value = float(delta_time)
    except (TypeError, ValueError):
        return 0.0
    if value != value:  # NaN
        return 0.0
    return max(0.0, value)


def _positive_int(value, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def _resolve_data_dir() -> Path:
    """存档目录：见 core.paths.resolve_data_dir（macOS 打包态写用户目录）。"""
    return platform_paths.resolve_data_dir(_PROJECT_ROOT)


# ---------------- 5 个固定对外接口 ----------------
def pet_init(
    screen_width: int = DEFAULT_SCREEN_WIDTH,
    screen_height: int = DEFAULT_SCREEN_HEIGHT,
) -> dict:
    """初始化核心引擎；返回默认窗口配置（字段保持旧约定）。"""
    global _engine

    width = _positive_int(screen_width, DEFAULT_SCREEN_WIDTH)
    height = _positive_int(screen_height, DEFAULT_SCREEN_HEIGHT)

    try:
        engine = _PetEngine(width, height, _resolve_data_dir())
    except Exception:
        _engine = None
        return {
            "width": PET_WIDTH,
            "height": PET_HEIGHT,
            "initial_state": "idle",
            "default_skin": DEFAULT_SKIN,
        }

    _engine = engine
    return {
        "width": PET_WIDTH,
        "height": PET_HEIGHT,
        "initial_state": "idle",
        "default_skin": engine.skin,
    }


def pet_update(delta_time: float) -> dict:
    """每帧更新；返回字段严格为 6 个，不增删。"""
    if _engine is None:
        return _empty_frame()
    return _engine.update(delta_time)


def pet_input(event_type: str, param: dict) -> None:
    """接收用户输入事件；未知事件/非法参数静默忽略。"""
    if _engine is None:
        return
    if not isinstance(event_type, str):
        return
    if not isinstance(param, dict):
        param = {}
    else:
        param = dict(param)
    # 让同一 handler 能区分 click_left / click_right / double_click。
    param.setdefault("_event_type", event_type)
    _engine.handle_input(event_type, param)


def pet_set_skin(skin_name: str) -> bool:
    """切换纯代码皮肤；成功 True，失败 False 且保持原皮肤不变。"""
    if _engine is None or not isinstance(skin_name, str):
        return False
    name = skin_name.strip()
    if not name:
        return False
    return _engine.set_skin(name)


def pet_get_skin_list() -> list[str]:
    """可用皮肤名列表（纯代码皮肤，无图片文件）。"""
    if _engine is None:
        return []
    return _engine.available_skins()


# ---------------- 只读/生命周期扩展（不属于 5 个固定接口） ----------------
def pet_get_scene() -> dict:
    """返回当前帧绘图指令；未初始化时返回默认待机场景。"""
    if _engine is None:
        return appearance.build_scene()
    return _engine.scene()


def pet_get_view_state() -> dict:
    """控制面板只读状态快照；未初始化时返回安全默认值。"""
    if _engine is None:
        return _default_view_state()
    return _engine.view_state()


def _default_view_state() -> dict:
    """未初始化时的只读默认快照（结构与正常引擎一致）。"""
    save = default_pet_save()
    shop = ShopSystem(save)
    return {
        "emotion": "normal",
        "emotion_remaining": 0.0,
        "emotion_source": "system",
        "intimacy": {"current": 30.0, "max_ever": 30.0},
        "intimacy_stats": default_intimacy_stats(),
        "life": {
            "health": 100,
            "health_max": 100,
            "revive_coins": 5,
            "revive_count": 0,
            "status": "healthy",
            "last_check_time": 0,
            "last_late_night_day": 0,
        },
        "growth": {
            "age": 0.0,
            "stage": "young",
            "birth_time": 0,
            "interaction_count": 0,
        },
        "appearance": {
            "skin": DEFAULT_SKIN,
            "label": appearance.skin_label(DEFAULT_SKIN),
            "mode": "idle",
            "headwear": "none",
            "accessory": "none",
            "species": save["appearance"].get("species", "cat"),
        },
        "intensity": INTENSITY_MEDIUM,
        "interaction_mode": "idle",
        "pet_id": "",
        "save_version": int(save.get("save_version", 3)),
        "rules": [
            {"id": rule["id"], "text": "", "unlocked": False}
            for rule in rule_catalog.RULES
        ],
        "records": {"mood": [], "speech": [], "trajectory": []},
        "dialogue": {"messages": []},
        "response": ResponseEngine(save["response"]).snapshot(),
        "keymouse": KeyMouseSync(save["keymouse"]).snapshot(),
        "shop": shop.view_snapshot(),
        "inventory": shop.inventory_snapshot(),
        "economy": shop.economy_snapshot(),
        "purchases": [],
    }


def pet_flush() -> None:
    """立即结算并原子落盘宠物存档。"""
    if _engine is not None:
        _engine.flush()


def pet_shutdown() -> None:
    """落盘并释放引擎；供退出与测试隔离使用。"""
    global _engine
    if _engine is not None:
        try:
            _engine.flush()
        except Exception:
            pass
    _engine = None


def _self_test() -> None:
    """引擎级最小自测（公开接口由 tests/ 覆盖）。"""
    import tempfile

    with tempfile.TemporaryDirectory(prefix="pet_engine_") as tmp:
        clock_value = [1_700_000_000]

        def clock():
            return clock_value[0]

        engine = _PetEngine(800, 600, Path(tmp), clock=clock)
        assert engine.skin in appearance.list_skins()
        frame = engine.update(0.1)
        assert set(frame) == {
            "image_path", "offset_x", "offset_y",
            "show_bubble", "bubble_text", "emotion",
        }
        assert frame["image_path"] == ""
        assert engine.scene()["canvas"] == {"width": 200, "height": 200}

        engine.handle_input("click_left", {"x": 100, "y": 100})
        # 新版亲密度由“有效对话/有效互动计数 + 区间规则”结算，单次点击不再直接 +1。
        assert engine._save["intimacy"]["current"] == 0.0
        assert engine._save["intimacy_stats"]["interaction_total"] == 1
        assert engine.interactions.mode == "approach"
        assert engine._save["records"]["speech"]
        assert engine._save["records"]["mood"]
        engine.handle_input("panel_set_intensity", {"level": "high"})
        assert engine.interactions.intensity == "high"
        engine.handle_input("panel_revive", {})
        engine.flush()

        # 文件落盘后可重新加载
        reloaded = _PetEngine(800, 600, Path(tmp), clock=clock)
        assert reloaded._save["intimacy"]["current"] == 0.0
        assert reloaded._save["intimacy_stats"]["interaction_total"] == 1
        assert reloaded._save["save_version"] == 3
        assert reloaded._save["life"]["last_check_time"] == 1_700_000_000
        assert reloaded.skin == engine.skin

    gui_modules = [name for name in sys.modules if name.split(".")[0] in
                   ("PySide6", "PyQt5", "PyQt6", "tkinter")]
    assert gui_modules == []
    print("pet_interface self-test ok")


if __name__ == "__main__":
    _self_test()
