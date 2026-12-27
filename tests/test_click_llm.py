# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""点击即兴台词测试：点击 → 本地模型生成短句 → 气泡；不重复、降级、在途去重都覆盖。

全部离线：用 _FakeModel 假模型 + 同步/可挂起线程池，不拉起 llama-server、不联网。
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests._support import isolated_pet_data  # noqa: E402
from ui import core_adapter  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui import llm_client  # noqa: E402


class _FakeModel:
    available = True

    def __init__(self, replies=("……又戳我。", "干嘛呀。")):
        self.replies = list(replies)
        self.calls = []
        self.stopped = False

    def chat(self, messages, timeout=45.0, **kwargs):
        self.calls.append((messages, kwargs))
        return self.replies.pop(0) if self.replies else None

    def stop(self):
        self.stopped = True


class _SyncPool:
    """把线程池换成在主线程同步执行，便于确定性地验接收线。"""

    def __init__(self):
        self.tasks = []

    def start(self, runnable):
        self.tasks.append(runnable)
        runnable.run()

    def clear(self):
        self.tasks.clear()


class _HoldPool:
    """只收任务不执行，用来模拟“模型还在想”的在途状态。"""

    def __init__(self):
        self.tasks = []

    def start(self, runnable):
        self.tasks.append(runnable)

    def clear(self):
        self.tasks.clear()


class ClickLlmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_pet(self, replies=("……又戳我。", "干嘛呀。")):
        from ui.main import PetApp

        pet = PetApp()
        self.app.processEvents()
        pet.frame_timer.stop()
        pet.sprite_animator.stop()
        fake = _FakeModel(replies)
        pet._llm = fake
        pet._llm_enabled = True
        pet._llm_pool = _SyncPool()
        return pet, fake

    def _bubble_text(self, pet):
        return pet.window._bubble._label.text()

    def test_single_click_uses_local_model_line_instead_of_fixed_sentence(self):
        with isolated_pet_data():
            pet, fake = self._make_pet()
            try:
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                self.assertEqual(len(fake.calls), 1)
                messages, kwargs = fake.calls[0]
                self.assertEqual(messages[0]["role"], "system")
                self.assertIn("轻轻点", messages[0]["content"])
                self.assertIn("轻轻点", messages[1]["content"])
                # 每次随机给一个“反应角度”，避免模型总说几乎同样的话
                self.assertTrue(
                    any(angle in messages[0]["content"] for angle in llm_client.CLICK_REACTION_ANGLES)
                )
                # 变化更大：更高 temperature + 随机 seed + 限制 token
                self.assertEqual(kwargs.get("temperature"), llm_client.CLICK_REACTION_TEMPERATURE)
                self.assertGreater(kwargs.get("temperature", 0.0), 0.65)
                self.assertIn("seed", kwargs)
                self.assertEqual(kwargs.get("max_tokens"), llm_client.CLICK_REACTION_MAX_TOKENS)

                pet._on_frame(0.01)
                self.assertEqual(self._bubble_text(pet), "……又戳我。")
                # 仍然只是 happy 表情，不播动作 clip
                self.assertEqual(
                    pet.view.sprite().cacheKey(),
                    pet.sprite_store.get(pet._sprite_form, "happy").cacheKey(),
                )
                self.assertIsNone(pet.sprite_animator.active_clip_name)
            finally:
                pet.quit()

    def test_llm_toggle_is_persisted_to_settings_disk(self):
        with isolated_pet_data():
            pet, fake = self._make_pet()
            try:
                pet._set_llm_enabled(False)
                saved = core_adapter.load_settings(pet._settings_path)
                self.assertIs(saved.get("chat", {}).get("local_model"), False)
                self.assertTrue(fake.stopped)
                pet._set_llm_enabled(True)
                saved = core_adapter.load_settings(pet._settings_path)
                self.assertIs(saved.get("chat", {}).get("local_model"), True)
            finally:
                pet.quit()

    def test_consecutive_clicks_get_different_lines_and_recent_lines_are_in_prompt(self):
        with isolated_pet_data():
            pet, fake = self._make_pet()
            try:
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                pet._on_frame(0.01)
                first_text = self._bubble_text(pet)
                self.assertEqual(first_text, "……又戳我。")

                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                pet._on_frame(0.01)
                second_text = self._bubble_text(pet)
                self.assertEqual(second_text, "干嘛呀。")
                self.assertNotEqual(first_text, second_text)
                # 第二次请求的 system 里带着上一句，要求模型换一种说法
                system = fake.calls[1][0][0]["content"]
                self.assertIn(first_text, system)
                self.assertIn("不要重复", system)
                self.assertEqual(pet._click_recent_lines, [first_text, second_text])
            finally:
                pet.quit()

    def test_double_click_uses_double_click_prompt(self):
        with isolated_pet_data():
            pet, fake = self._make_pet(replies=("……点了两下。",))
            try:
                pet.dispatch_input(iface.EVENT_DOUBLE_CLICK, {"x": 100, "y": 100})
                self.app.processEvents()
                messages, _kwargs = fake.calls[0]
                self.assertIn("两下", messages[0]["content"])
                self.assertIn("两下", messages[1]["content"])
                pet._on_frame(0.01)
                self.assertEqual(self._bubble_text(pet), "……点了两下。")
            finally:
                pet.quit()

    def test_disabled_or_unavailable_model_keeps_core_default_bubble(self):
        with isolated_pet_data():
            pet, fake = self._make_pet()
            try:
                pet._llm_enabled = False
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                self.assertEqual(fake.calls, [])
                pet._on_frame(0.01)
                self.assertIn("我在呢", self._bubble_text(pet))

                pet._llm_enabled = True
                fake.available = False
                pet._on_frame(0.5)
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                self.assertEqual(fake.calls, [])
                pet._on_frame(0.01)
                self.assertIn("我在呢", self._bubble_text(pet))
            finally:
                pet.quit()

    def test_empty_model_reply_keeps_default_bubble(self):
        with isolated_pet_data():
            pet, fake = self._make_pet(replies=(None,))
            try:
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                self.assertEqual(len(fake.calls), 1)
                self.assertFalse(pet._click_llm_pending)
                pet._on_frame(0.01)
                self.assertIn("我在呢", self._bubble_text(pet))
                self.assertEqual(pet._click_recent_lines, [])
            finally:
                pet.quit()

    def test_duplicate_line_is_not_shown_again(self):
        with isolated_pet_data():
            pet, fake = self._make_pet(replies=("……又戳我。", "……又戳我。"))
            try:
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                pet._on_frame(0.01)
                self.assertEqual(self._bubble_text(pet), "……又戳我。")

                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.app.processEvents()
                pet._on_frame(0.01)
                # 模型复读 → 丢弃不改气泡，保留 core 刚设的默认句
                self.assertIn("我在呢", self._bubble_text(pet))
                self.assertEqual(pet._click_recent_lines, ["……又戳我。"])
            finally:
                pet.quit()

    def test_only_one_request_in_flight_and_stale_reply_is_dropped(self):
        with isolated_pet_data():
            pet, fake = self._make_pet(replies=("……又戳我。", "干嘛呀。"))
            try:
                pool = _HoldPool()
                pet._llm_pool = pool
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.assertTrue(pet._click_llm_pending)
                self.assertEqual(len(pool.tasks), 1)
                # 模型还没回来时再点：不排队第二条
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.assertEqual(len(pool.tasks), 1)

                # 超过等待上限的迟到回复被丢弃
                pet._click_llm_started -= 60.0
                pool.tasks[0].run()
                self.app.processEvents()
                self.assertFalse(pet._click_llm_pending)
                pet._on_frame(0.01)
                self.assertIn("我在呢", self._bubble_text(pet))
                self.assertEqual(pet._click_recent_lines, [])

                # 过期后新点击可以再次发起请求（第一条迟到回复已消费，第二条用队列里的下一句）
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.assertEqual(len(pool.tasks), 2)
                pool.tasks[1].run()
                self.app.processEvents()
                pet._on_frame(0.01)
                self.assertEqual(self._bubble_text(pet), "干嘛呀。")
            finally:
                pet.quit()

    def test_talking_cancels_pending_click_line(self):
        with isolated_pet_data():
            pet, fake = self._make_pet(replies=("……又戳我。",))
            try:
                pool = _HoldPool()
                pet._llm_pool = pool
                pet.dispatch_input(iface.EVENT_CLICK_LEFT, {"x": 100, "y": 100})
                self.assertTrue(pet._click_llm_pending)
                # 正式对话（带 reply 的完整一轮）优先：作废在半路的点击台词
                pet.dispatch_input(
                    iface.EVENT_PANEL_TALK,
                    {"text": "你好", "reply": "嗯，我在。"},
                )
                self.assertEqual(pet._click_llm_token, 2)
                self.assertFalse(pet._click_llm_pending)
                pool.tasks[0].run()
                self.app.processEvents()
                pet._on_frame(0.01)
                self.assertEqual(self._bubble_text(pet), "嗯，我在。")
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
