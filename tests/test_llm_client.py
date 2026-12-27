# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本地小模型接入的离线单测：不联网、不起子进程，只用假传输验证拼装与兜底。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ui import llm_client  # noqa: E402


def _fake_model_file(directory, name):
    """造一个体积够大的占位模型文件（稀疏写，不真占磁盘）。"""
    path = Path(directory) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as handle:
        handle.seek(2 * 1024 * 1024 - 1)
        handle.write(b"\0")
    return path


class _SizeOverrideMixin:
    """把“完整下载”的体积门槛降到 1KB，让单测能用几十字节的占位文件。"""

    def setUp(self):
        self._old_min = dict(llm_client.MODEL_MIN_BYTES)
        self._old_split = dict(llm_client.SPLIT_PARTS)
        llm_client.MODEL_MIN_BYTES = {name: 1024 for name in self._old_min}
        llm_client.SPLIT_PARTS = {
            name: (sibling, 1024) for name, (sibling, _size) in self._old_split.items()
        }

    def tearDown(self):
        llm_client.MODEL_MIN_BYTES = self._old_min
        llm_client.SPLIT_PARTS = self._old_split


class ModelLocateTests(_SizeOverrideMixin, unittest.TestCase):
    def test_prefers_7b_split_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fake_model_file(tmp + "/models", "qwen2.5-0.5b-instruct-q4_k_m.gguf")
            want = _fake_model_file(
                tmp + "/models", "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
            )
            _fake_model_file(tmp + "/models", "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf")
            self.assertEqual(llm_client.find_model_file(tmp), want)

    def test_split_model_needs_second_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fake_model_file(tmp + "/models", "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf")
            fallback = _fake_model_file(
                tmp + "/models", "qwen2.5-0.5b-instruct-q4_k_m.gguf"
            )
            self.assertEqual(llm_client.find_model_file(tmp), fallback)

    def test_returns_none_without_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(llm_client.find_model_file(tmp))

    def test_ignores_tiny_or_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "models" / "qwen2.5-7b-instruct-q4_k_m.gguf"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")  # 下载到一半的残片
            self.assertIsNone(llm_client.find_model_file(tmp))

    def test_finds_server_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "tools" / "llama" / "llama-server.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"MZ")
            self.assertEqual(llm_client.find_server_exe(tmp), exe)
            self.assertIsNone(llm_client.find_server_exe(tmp + "/nope"))


class GpuPickTests(unittest.TestCase):
    OUTPUT = (
        "Available devices:\n"
        "  Vulkan0: Intel(R) RaptorLake-S Mobile Graphics Controller (12149 MiB, 11381 MiB free)\n"
        "  Vulkan1: NVIDIA GeForce RTX 4060 Laptop GPU (7957 MiB, 7189 MiB free)\n"
    )

    def test_prefers_discrete_gpu(self):
        self.assertEqual(llm_client.pick_gpu_device(self.OUTPUT), "Vulkan1")

    def test_falls_back_to_first_vulkan(self):
        only_intel = "  Vulkan0: Intel(R) UHD Graphics (2048 MiB, 1024 MiB free)\n"
        self.assertEqual(llm_client.pick_gpu_device(only_intel), "Vulkan0")

    def test_none_when_no_devices(self):
        self.assertIsNone(llm_client.pick_gpu_device(""))
        self.assertIsNone(llm_client.pick_gpu_device(None))


class MessageBuildTests(unittest.TestCase):
    def test_system_then_history_then_user(self):
        messages = llm_client.build_messages(
            "在干嘛", [("user", "我好累"), ("assistant", "那就躺会儿。")], "现在是晚上（22点）。"
        )
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("月言", messages[0]["content"])
        self.assertIn("22点", messages[0]["content"])
        self.assertEqual([m["role"] for m in messages[1:]],
                         ["user", "assistant", "user"])
        self.assertEqual(messages[-1]["content"], "在干嘛")

    def test_history_trimmed_to_recent(self):
        history = [("user", "第%d句" % i) for i in range(30)]
        messages = llm_client.build_messages("新问题", history)
        # system + 最近 12 条 + 本轮
        self.assertEqual(len(messages), 1 + llm_client.MAX_HISTORY_MESSAGES + 1)
        self.assertEqual(messages[-2]["content"], "第29句")

    def test_bad_history_entries_ignored(self):
        messages = llm_client.build_messages("hi", [None, ("system", "x"), ("user", "")])
        self.assertEqual(len(messages), 2)


class CleanReplyTests(unittest.TestCase):
    def test_strips_wrapping_quotes_and_space(self):
        self.assertEqual(llm_client.clean_reply("  “在呢，说。” "), "在呢，说。")

    def test_rejects_out_of_character(self):
        for raw in (
            "作为AI，我无法提供帮助。",
            "抱歉，我不能这么做。",
            "我是一个语言模型。",
            "虚拟生物无饮食需求。",
            "嗨，有什么需要帮忙的吗？",
            "别伤心，时间会冲淡一切。",
        ):
            self.assertIsNone(llm_client.clean_reply(raw), raw)

    def test_takes_first_paragraph_only(self):
        self.assertEqual(llm_client.clean_reply("嗯。\n用户：再问一句"), "嗯。")

    def test_truncates_long_reply(self):
        text = "好" * 200
        cleaned = llm_client.clean_reply(text)
        self.assertLessEqual(len(cleaned), llm_client.MAX_REPLY_CHARS + 1)

    def test_empty_is_none(self):
        for raw in ("", "   ", None, 123):
            self.assertIsNone(llm_client.clean_reply(raw))


class _AliveProcess:
    """假装推理进程还活着，避免单测真的去启动 exe。"""

    def poll(self):
        return None


class _StoppableProcess(_AliveProcess):
    def __init__(self):
        self.returncode = None
        self.terminated = False

    def terminate(self):
        self.terminated = True
        self.returncode = 1

    def wait(self, timeout=None):
        return self.returncode


class LocalModelTests(_SizeOverrideMixin, unittest.TestCase):
    def test_unavailable_without_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = llm_client.LocalChatModel(tmp)
            self.assertFalse(model.available)
            self.assertFalse(model.ensure_started(timeout=5))
            self.assertIsNone(model.chat([{"role": "user", "content": "hi"}]))

    def test_chat_uses_transport_and_cleans(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fake_model_file(tmp + "/models", "qwen2.5-0.5b-instruct-q4_k_m.gguf")
            exe = Path(tmp) / "tools" / "llama" / "llama-server.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"MZ")
            model = llm_client.LocalChatModel(tmp, port=12345)
            model._process = _AliveProcess()
            model._process_poll_ok = True
            model._healthy = lambda timeout=1.0: True  # 假装服务已就绪
            calls = {}

            def fake_post(url, payload, timeout):
                calls["payload"] = payload
                return {"choices": [{"message": {"content": "“困了就睡。”"}}]}

            original_post = llm_client._post_json
            llm_client._post_json = fake_post
            try:
                reply = model.chat([{"role": "user", "content": "困了"}])
            finally:
                llm_client._post_json = original_post
            self.assertEqual(reply, "困了就睡。")
            self.assertEqual(calls["payload"]["messages"][0]["content"], "困了")
            self.assertFalse(calls["payload"]["stream"])

    def test_chat_returns_none_on_transport_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fake_model_file(tmp + "/models", "qwen2.5-0.5b-instruct-q4_k_m.gguf")
            exe = Path(tmp) / "tools" / "llama" / "llama-server.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"MZ")
            model = llm_client.LocalChatModel(tmp, port=12345)
            model._process = _AliveProcess()
            model._healthy = lambda timeout=1.0: True

            def boom(*_args, **_kwargs):
                raise OSError("连接被拒绝")

            original_post = llm_client._post_json
            llm_client._post_json = boom
            try:
                self.assertIsNone(model.chat([{"role": "user", "content": "hi"}]))
            finally:
                llm_client._post_json = original_post
            self.assertIn("请求失败", model.last_error)

    def test_port_is_usable(self):
        port = llm_client.pick_port()
        self.assertIsInstance(port, int)
        self.assertTrue(1024 <= port <= 65535)

    def test_stop_terminates_and_unregisters_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = llm_client.LocalChatModel(tmp)
            process = _StoppableProcess()
            model._process = process
            llm_client._register_process(process)
            self.assertIn(process, llm_client._ACTIVE_PROCESSES)
            model.stop()
            self.assertTrue(process.terminated)
            self.assertIsNone(model._process)
            self.assertNotIn(process, llm_client._ACTIVE_PROCESSES)


class ClickMessageBuildTests(unittest.TestCase):
    def test_single_click_prompt_is_a_short_reaction(self):
        msgs = llm_client.build_click_messages("single", [], "现在是晚上（23点）。")
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        system = msgs[0]["content"]
        self.assertIn("轻轻点", system)
        self.assertIn("现在是晚上（23点）。", system)
        self.assertIn("不要总用同一个句式", system)
        self.assertIn("不要和下面列出的最近台词相同", system)
        self.assertIn("轻轻点", msgs[1]["content"])
        self.assertNotIn("两下", system)  # 单击不混淆成双击

    def test_angle_is_injected_when_given(self):
        system = llm_client.build_click_messages("single", [], angle="无奈地叹口气")[0]["content"]
        self.assertIn("这次请用这样的反应角度：无奈地叹口气", system)

    def test_double_click_prompt_mentions_double_click(self):
        msgs = llm_client.build_click_messages("double_click")
        self.assertIn("两下", msgs[0]["content"])
        self.assertIn("两下", msgs[1]["content"])

    def test_recent_lines_are_listed_to_avoid_repeats_and_limited(self):
        lines = ["第%d句" % i for i in range(20)]
        system = llm_client.build_click_messages("single", lines)[0]["content"]
        self.assertIn("第19句", system)
        self.assertIn("第12句", system)  # 只带最近 CLICK_RECENT_LINES_LIMIT 条
        self.assertNotIn("第11句", system)
        self.assertIn("不要重复", system)

    def test_bad_recent_lines_are_ignored(self):
        system = llm_client.build_click_messages("single", [None, 3, "", "   "])[0]["content"]
        self.assertNotIn("最近被点到", system)


class ChatVarietyParamTests(_SizeOverrideMixin, unittest.TestCase):
    def test_chat_accepts_temperature_seed_and_max_tokens(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            _fake_model_file(tmp + "/models", "qwen2.5-0.5b-instruct-q4_k_m.gguf")
            exe = Path(tmp) / "tools" / "llama" / "llama-server.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"MZ")
            model = llm_client.LocalChatModel(tmp, port=12345)
            model._process = _AliveProcess()
            model._healthy = lambda timeout=1.0: True
            captured = {}

            def fake_post(url, payload, timeout):
                captured.update(payload)
                return {"choices": [{"message": {"content": "嗯。"}}]}

            with mock.patch.object(llm_client, "_post_json", fake_post):
                reply = model.chat(
                    [{"role": "user", "content": "x"}],
                    max_tokens=48,
                    temperature=0.95,
                    top_p=0.95,
                    seed=12345,
                )
            self.assertEqual(reply, "嗯。")
            self.assertEqual(captured["temperature"], 0.95)
            self.assertEqual(captured["top_p"], 0.95)
            self.assertEqual(captured["max_tokens"], 48)
            self.assertEqual(captured["seed"], 12345)

    def test_default_chat_payload_keeps_old_values(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            _fake_model_file(tmp + "/models", "qwen2.5-0.5b-instruct-q4_k_m.gguf")
            exe = Path(tmp) / "tools" / "llama" / "llama-server.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"MZ")
            model = llm_client.LocalChatModel(tmp, port=12345)
            model._process = _AliveProcess()
            model._healthy = lambda timeout=1.0: True
            captured = {}

            def fake_post(url, payload, timeout):
                captured.update(payload)
                return {"choices": [{"message": {"content": "嗯。"}}]}

            with mock.patch.object(llm_client, "_post_json", fake_post):
                model.chat([{"role": "user", "content": "x"}])
            self.assertEqual(captured["temperature"], 0.65)
            self.assertEqual(captured["top_p"], 0.9)
            self.assertNotIn("seed", captured)


if __name__ == "__main__":
    unittest.main()
