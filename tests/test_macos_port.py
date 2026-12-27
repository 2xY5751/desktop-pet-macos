# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""macOS 适配的离线回归：数据目录、包内资源定位、原生 llama-server 与 Metal 参数。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import paths as platform_paths  # noqa: E402
from ui import llm_client  # noqa: E402


def _fake_model_files(root, name="qwen2.5-0.5b-instruct-q4_k_m.gguf", size=2 * 1024 * 1024):
    base = Path(root)
    model = base / "models" / name
    model.parent.mkdir(parents=True, exist_ok=True)
    with open(model, "wb") as handle:
        handle.seek(size - 1)
        handle.write(b"\0")
    server = base / "tools" / "llama" / "llama-server"
    server.parent.mkdir(parents=True, exist_ok=True)
    server.write_bytes(b"#!/bin/sh\n")
    return model, server


class DataDirTests(unittest.TestCase):
    def test_macos_frozen_writes_application_support(self):
        with tempfile.TemporaryDirectory() as home:
            got = platform_paths.resolve_data_dir(
                platform="darwin", frozen=True, env={}, home=home,
                executable="/Applications/虚生桌宠.app/Contents/MacOS/DesktopPet",
            )
            self.assertEqual(got, Path(home) / "Library" / "Application Support" / "虚生桌宠")

    def test_env_override_wins_on_macos(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as custom:
            got = platform_paths.resolve_data_dir(
                platform="darwin", frozen=True, env={"PET_DATA_DIR": custom}, home=home,
            )
            self.assertEqual(got, Path(custom))

    def test_windows_frozen_keeps_exe_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "DesktopPet.exe"
            got = platform_paths.resolve_data_dir(
                platform="win32", frozen=True, env={}, executable=str(exe), home=tmp,
            )
            self.assertEqual(got, Path(tmp).resolve())

    def test_source_run_uses_project_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            got = platform_paths.resolve_data_dir(tmp, platform="darwin", frozen=False, env={})
            self.assertEqual(got, Path(tmp))


class ResourceBaseDirTests(unittest.TestCase):
    def test_macos_prefers_meipass_that_contains_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "虚生桌宠.app" / "Contents"
            meipass = app / "Frameworks"
            (meipass / "models").mkdir(parents=True)
            got = platform_paths.resolve_resource_base_dir(
                platform="darwin", frozen=True, env={},
                executable=str(app / "MacOS" / "DesktopPet"), meipass=str(meipass),
            )
            self.assertEqual(got, meipass)

    def test_macos_falls_back_to_contents_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "虚生桌宠.app" / "Contents"
            resources = app / "Resources"
            (resources / "tools").mkdir(parents=True)
            got = platform_paths.resolve_resource_base_dir(
                platform="darwin", frozen=True, env={},
                executable=str(app / "MacOS" / "DesktopPet"), meipass=str(app / "Frameworks"),
            )
            self.assertEqual(got, resources)

    def test_model_base_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            got = platform_paths.resolve_resource_base_dir(
                platform="darwin", frozen=True, env={"PET_MODEL_BASE": tmp},
                executable="/Applications/x.app/Contents/MacOS/DesktopPet", meipass="/nope",
            )
            self.assertEqual(got, Path(tmp))

    def test_windows_still_uses_external_exe_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "dist" / "DesktopPet.exe"
            got = platform_paths.resolve_resource_base_dir(
                platform="win32", frozen=True, env={}, executable=str(exe), meipass=str(Path(tmp) / "internal"),
            )
            self.assertEqual(got, exe.parent.resolve())


class MacLlamaTests(unittest.TestCase):
    def test_find_server_accepts_extensionless_binary_on_macos(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, server = _fake_model_files(tmp)
            with mock.patch.object(llm_client.sys, "platform", "darwin"):
                self.assertEqual(llm_client.find_server_exe(tmp), server)

    def test_find_server_still_requires_exe_on_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fake_model_files(tmp)  # 只有无后缀 llama-server
            with mock.patch.object(llm_client.sys, "platform", "win32"):
                self.assertIsNone(llm_client.find_server_exe(tmp))

    def test_metal_device_is_recognized(self):
        output = "Available devices:\n  Metal: Apple M3 (16384 MiB, 12000 MiB free)\n"
        self.assertEqual(llm_client.pick_gpu_device(output), "Metal")

    def test_macos_small_model_command_uses_cpu_without_device_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            model, server = _fake_model_files(tmp)
            local = llm_client.LocalChatModel(tmp, model_path=model, server_exe=server, port=12345)
            with mock.patch.object(llm_client.sys, "platform", "darwin"), \
                    mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PET_LLM_BACKEND", None)
                os.environ.pop("PET_LLM_UB", None)
                with mock.patch.object(local, "_detect_device", side_effect=AssertionError("macOS 不应探测 Vulkan")):
                    cmd = local._build_command()
            self.assertEqual(cmd[cmd.index("-ngl") + 1], "0")
            self.assertNotIn("--device", cmd)
            self.assertEqual(cmd[cmd.index("-ub") + 1], "512")

    def test_macos_large_model_command_uses_metal_offload_without_vulkan(self):
        with tempfile.TemporaryDirectory() as tmp:
            model, server = _fake_model_files(
                tmp, "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf", 2 * 1024 * 1024 * 1024
            )
            local = llm_client.LocalChatModel(tmp, model_path=model, server_exe=server, port=12345)
            with mock.patch.object(llm_client.sys, "platform", "darwin"), \
                    mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PET_LLM_BACKEND", None)
                os.environ.pop("PET_LLM_UB", None)
                with mock.patch.object(local, "_detect_device", side_effect=AssertionError("Metal 不需要 --list-devices")):
                    cmd = local._build_command()
            self.assertEqual(cmd[cmd.index("-ngl") + 1], "99")
            self.assertNotIn("--device", cmd)
            self.assertEqual(cmd[cmd.index("-ub") + 1], "512")

    def test_macos_resolve_base_dir_uses_meipass(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "虚生桌宠.app" / "Contents"
            meipass = app / "Frameworks"
            (meipass / "models").mkdir(parents=True)
            exe = app / "MacOS" / "DesktopPet"
            with mock.patch.object(llm_client.sys, "platform", "darwin"), \
                    mock.patch.object(llm_client.sys, "frozen", True, create=True), \
                    mock.patch.object(llm_client.sys, "_MEIPASS", str(meipass), create=True), \
                    mock.patch.object(llm_client.sys, "executable", str(exe), create=True):
                os.environ.pop("PET_MODEL_BASE", None)
                self.assertEqual(llm_client.resolve_base_dir(), meipass)


class MacWindowAttributeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_pet_window_stays_visible_when_app_is_inactive(self):
        from PySide6.QtCore import Qt
        from ui.pet_window import PetWindow

        attr = getattr(Qt, "WA_MacAlwaysShowToolWindow", None)
        if attr is None:
            self.skipTest("Qt build without WA_MacAlwaysShowToolWindow")
        with mock.patch("ui.pet_window.sys.platform", "darwin"):
            window = PetWindow()
        try:
            self.assertTrue(window.testAttribute(attr))
        finally:
            window.deleteLater()


if __name__ == "__main__":
    unittest.main()
