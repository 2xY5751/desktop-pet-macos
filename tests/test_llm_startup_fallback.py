# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本地模型启动兜底回归：小模型走 CPU、后台预热、未就绪时内置规则秒回。"""
from __future__ import annotations

import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PET_DISABLE_ACTIVITY_PROBE"] = "1"
os.environ["PET_DISABLE_KEYMOUSE_HOOK"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests._support import isolated_pet_data  # noqa: E402
from ui import core_adapter  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui import llm_client  # noqa: E402


def _fake_files(directory, size_bytes=2 * 1024 * 1024):
    root = Path(directory)
    model_path = root / "models" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    with open(model_path, "wb") as handle:
        if size_bytes > 1:
            handle.seek(size_bytes - 1)
            handle.write(b"\0")
    exe = root / "tools" / "llama" / "llama-server.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    return model_path, exe


@contextmanager
def _backend_env(value):
    old = os.environ.pop("PET_LLM_BACKEND", None)
    if value is not None:
        os.environ["PET_LLM_BACKEND"] = value
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("PET_LLM_BACKEND", None)
        else:
            os.environ["PET_LLM_BACKEND"] = old


class BackendSelectionTests(unittest.TestCase):
    def test_small_packaged_model_uses_cpu_without_gpu_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_path, exe = _fake_files(tmp)
            model = llm_client.LocalChatModel(tmp, model_path=model_path, server_exe=exe, port=12345)
            with _backend_env(None), mock.patch.object(
                model, "_detect_device", side_effect=AssertionError("小模型不应探测 Vulkan")
            ):
                cmd = model._build_command()
            self.assertEqual(cmd[cmd.index("-ngl") + 1], "0")
            self.assertNotIn("--device", cmd)
            self.assertLessEqual(int(cmd[cmd.index("-t") + 1]), 8)

    def test_explicit_gpu_backend_still_available_for_large_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_path, exe = _fake_files(tmp, 2 * 1024 * 1024 * 1024)
            model = llm_client.LocalChatModel(tmp, model_path=model_path, server_exe=exe, port=12345)
            model._device = "Vulkan1"
            with _backend_env("gpu"):
                cmd = model._build_command()
            self.assertEqual(cmd[cmd.index("-ngl") + 1], "99")
            self.assertEqual(cmd[cmd.index("--device") + 1], "Vulkan1")

    def test_explicit_cpu_override_even_for_large_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_path, exe = _fake_files(tmp, 2 * 1024 * 1024 * 1024)
            model = llm_client.LocalChatModel(tmp, model_path=model_path, server_exe=exe, port=12345)
            with _backend_env("cpu"), mock.patch.object(
                model, "_detect_device", side_effect=AssertionError("强制 CPU 不应探测 Vulkan")
            ):
                cmd = model._build_command()
            self.assertEqual(cmd[cmd.index("-ngl") + 1], "0")
            self.assertNotIn("--device", cmd)

    def test_chat_startup_wait_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_path, exe = _fake_files(tmp)
            model = llm_client.LocalChatModel(tmp, model_path=model_path, server_exe=exe, port=12345)
            seen = {}

            def not_ready(timeout=120.0):
                seen["timeout"] = timeout
                model._last_error = "引擎启动超时"
                return False

            model.ensure_started = not_ready
            with _backend_env("cpu"):
                self.assertIsNone(model.chat([{"role": "user", "content": "在吗"}], timeout=25.0))
            self.assertEqual(seen["timeout"], llm_client.CHAT_STARTUP_TIMEOUT_SECONDS)
            self.assertLessEqual(seen["timeout"], 15.0)


class _WarmFakeModel:
    available = True

    def __init__(self, start_result=True, reply="模型生成的回复。"):
        self.start_result = start_result
        self.reply = reply
        self.ensure_calls = []
        self.calls = []
        self.last_error = "" if start_result else "引擎进程已退出"
        self._disabled = not start_result
        self.stopped = False

    def model_label(self):
        return "fake-qwen-0.5b.gguf"

    def prefer_gpu(self):
        return False

    def ensure_started(self, timeout=120.0):
        self.ensure_calls.append(timeout)
        return bool(self.start_result)

    def chat(self, messages, timeout=45.0, **kwargs):
        self.calls.append((messages, timeout, kwargs))
        return self.reply if self.start_result else None

    def stop(self):
        self.stopped = True


class _SyncPool:
    """离线测试线程池：立刻在当前线程执行 worker，避免真的启动引擎。"""

    def __init__(self):
        self.tasks = []

    def start(self, runnable):
        self.tasks.append(runnable)
        runnable.run()


class ChatWarmupFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_pet(self, fake):
        from ui.main import PetApp

        with mock.patch.dict(
            os.environ,
            {"PET_DISABLE_LOCAL_MODEL": "1", "PET_FORCE_LOCAL_MODEL": "0"},
            clear=False,
        ):
            pet = PetApp()
        self.app.processEvents()
        pet.frame_timer.stop()
        pet.sprite_animator.stop()
        pet._llm = fake
        pet._llm_enabled = True
        pet._llm_ready = False
        pet._llm_pool = _SyncPool()
        return pet

    def test_rules_reply_immediately_while_model_warms_then_model_takes_over(self):
        fake = _WarmFakeModel()
        with isolated_pet_data():
            pet = self._make_pet(fake)
            try:
                self.assertTrue(pet._start_llm_warmup())
                self.assertTrue(pet._llm_warming)
                self.assertFalse(pet._llm_ready)

                # 预热还没完成：消息不能转异步占位，必须直接落到内置规则对话。
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {"text": "先聊一句"})
                messages = core_adapter.pet_get_ui_state()["dialogue"]["messages"]
                self.assertEqual([m["role"] for m in messages], ["user", "pet"])
                self.assertTrue(messages[1]["text"].strip())
                self.assertNotEqual(messages[1]["text"], "……")
                self.assertEqual(fake.calls, [])
                self.assertEqual(fake.ensure_calls, [25.0])

                # 预热完成信号回到主线程后，后续对话才启用本地模型。
                self.app.processEvents()
                self.assertTrue(pet._llm_ready)
                self.assertFalse(pet._llm_warming)
                pet.dispatch_input(iface.EVENT_PANEL_TALK, {"text": "再聊一句"})
                self.app.processEvents()
                messages = core_adapter.pet_get_ui_state()["dialogue"]["messages"]
                self.assertEqual(messages[-2]["text"], "再聊一句")
                self.assertEqual(messages[-1]["text"], "模型生成的回复。")
                self.assertEqual(len(fake.calls), 1)
                self.assertEqual(fake.calls[0][1], 15.0)
                self.assertEqual(pet._llm_history[-2:], [["user", "再聊一句"], ["assistant", "模型生成的回复。"]])
            finally:
                pet.quit()

    def test_failed_warmup_keeps_rule_chat_working_and_shows_status(self):
        fake = _WarmFakeModel(start_result=False)
        with isolated_pet_data():
            pet = self._make_pet(fake)
            try:
                self.assertTrue(pet._start_llm_warmup())
                self.app.processEvents()
                self.assertFalse(pet._llm_ready)
                self.assertFalse(pet._llm_warming)
                self.assertIn("内置对话", pet._llm_status_text())
                self.assertIn("内置对话", pet.panel._llm_hint.text())

                pet.dispatch_input(iface.EVENT_PANEL_TALK, {"text": "模型没准备好也得能聊"})
                messages = core_adapter.pet_get_ui_state()["dialogue"]["messages"]
                self.assertEqual([m["role"] for m in messages], ["user", "pet"])
                self.assertTrue(messages[1]["text"].strip())
                self.assertNotEqual(messages[1]["text"], "……")
                self.assertEqual(fake.calls, [])
            finally:
                pet.quit()


if __name__ == "__main__":
    unittest.main()
