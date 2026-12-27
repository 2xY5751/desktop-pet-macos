# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""接口硬约束、初始化、纯代码绘制扩展与离线导入边界。"""
from __future__ import annotations

import ast
import inspect
import json
import sys
import unittest
from pathlib import Path

from tests._support import ROOT, isolated_pet_data
from core import pet_interface
from core.emotion import EMOTIONS
from core.life import STATUS_HEALTHY
from core.storage import default_pet_save


FRAME_KEYS = {
    "image_path", "offset_x", "offset_y", "show_bubble", "bubble_text", "emotion",
}


class InterfaceTests(unittest.TestCase):
    def test_five_public_signatures_unchanged(self):
        expected = {
            "pet_init": ["screen_width", "screen_height"],
            "pet_update": ["delta_time"],
            "pet_input": ["event_type", "param"],
            "pet_set_skin": ["skin_name"],
            "pet_get_skin_list": [],
        }
        for name, params in expected.items():
            self.assertEqual(list(inspect.signature(getattr(pet_interface, name)).parameters), params, name)

    def test_init_and_update_fields(self):
        with isolated_pet_data():
            config = pet_interface.pet_init(800, 600)
            self.assertEqual(set(config), {"width", "height", "initial_state", "default_skin"})
            self.assertEqual((config["width"], config["height"]), (200, 200))
            self.assertIn(config["default_skin"], pet_interface.pet_get_skin_list())

            frame = pet_interface.pet_update(0.1)
            self.assertEqual(set(frame), FRAME_KEYS)
            self.assertEqual(frame["image_path"], "")
            self.assertEqual(frame["offset_x"], 0)
            self.assertEqual(frame["offset_y"], 0)
            self.assertIsInstance(frame["show_bubble"], bool)
            self.assertIsInstance(frame["bubble_text"], str)
            self.assertIn(frame["emotion"], EMOTIONS)

    def test_no_random_loop_bubbles(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            for _ in range(500):
                frame = pet_interface.pet_update(0.1)
                self.assertFalse(frame["show_bubble"], frame)
            self.assertEqual(pet_interface.pet_get_view_state()["emotion"], "normal")

    def test_pet_save_structure_and_anchor(self):
        with isolated_pet_data() as data:
            pet_interface.pet_init(800, 600)
            path = data / "pet_save.json"
            self.assertTrue(path.exists())
            save = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                set(save),
                {"save_version", "growth", "emotion", "intimacy", "intimacy_stats",
                 "life", "language", "appearance", "lease", "records", "rules",
                 "economy", "inventory", "purchases", "dialogue", "response", "keymouse"},
            )
            self.assertEqual(save["save_version"], 3)
            self.assertEqual(save["emotion"]["current"], "calm")
            self.assertGreater(save["life"]["last_check_time"], 0)
            self.assertEqual(save["life"]["status"], STATUS_HEALTHY)
            self.assertEqual(save["intimacy"], {"current": 30.0, "max_ever": 30.0})
            self.assertEqual(save["records"], {"mood": [], "speech": [], "trajectory": []})
            self.assertEqual(save["rules"], {"unlocked": []})
            self.assertEqual(save["economy"]["spirit_stones"], 0)
            self.assertEqual(save["dialogue"], {"messages": []})
            self.assertEqual(save["keymouse"], {"enabled": False, "privacy_mode": True})
            # 默认结构里的字段不缺失
            defaults = default_pet_save()
            for section, structure in defaults.items():
                if isinstance(structure, dict):
                    self.assertEqual(set(save[section]), set(structure), section)

    def test_scene_extension_is_point_geometry(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            scene = pet_interface.pet_get_scene()
            self.assertEqual(scene["canvas"], {"width": 200, "height": 200})
            self.assertTrue(scene["shapes"])
            for shape in scene["shapes"]:
                self.assertEqual(
                    set(shape),
                    {"points", "fill", "stroke", "stroke_width", "closed"},
                )
                self.assertTrue(shape["points"])
                for point in shape["points"]:
                    self.assertEqual(len(point), 2)

    def test_skins(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            skins = pet_interface.pet_get_skin_list()
            self.assertEqual(skins[0], "default")
            self.assertIn("pink", skins)
            self.assertTrue(pet_interface.pet_set_skin("pink"))
            self.assertEqual(pet_interface.pet_get_view_state()["appearance"]["skin"], "pink")
            self.assertFalse(pet_interface.pet_set_skin("不存在"))
            self.assertFalse(pet_interface.pet_set_skin(""))
            self.assertFalse(pet_interface.pet_set_skin(123))
            self.assertEqual(pet_interface.pet_get_view_state()["appearance"]["skin"], "pink")

    def test_unknown_events_are_ignored(self):
        with isolated_pet_data():
            pet_interface.pet_init(800, 600)
            before = pet_interface.pet_get_view_state()
            for event_type in ("unknown_event", "panel_unknown", "panel_auto"):
                pet_interface.pet_input(event_type, {"text": "x", "enabled": True})
            pet_interface.pet_input(None, None)
            after = pet_interface.pet_get_view_state()
            self.assertEqual(before, after)

    def test_uninitialized_fallbacks(self):
        with isolated_pet_data():
            pet_interface.pet_shutdown()
            self.assertEqual(set(pet_interface.pet_update(0.1)), FRAME_KEYS)
            self.assertEqual(pet_interface.pet_get_skin_list(), [])
            self.assertFalse(pet_interface.pet_set_skin("default"))
            pet_interface.pet_input("click_left", {"x": 1, "y": 1})
            self.assertEqual(pet_interface.pet_get_scene()["canvas"],
                             {"width": 200, "height": 200})

    def test_removed_ai_and_image_files_absent(self):
        self.assertFalse((ROOT / "core" / "ai_client.py").exists())
        self.assertFalse((ROOT / "config").exists())
        # 图标与角色立绘素材均位于 assets：图标 1 张 + 主形象 2 张 + 两形态立绘。
        # 旧挣扎键 struggle_01~03 已随素材一起废弃删除；白狼（生物形态）已下线整目录移除；
        # 旧走路键 walk_01/02 从未存在。
        # 旧的 skins 目录 / mock 图片等素材仍不存在。
        assets = ROOT / "assets"
        self.assertTrue((assets / "白狼透明底.png").is_file())
        self.assertFalse((assets / "skins").exists())
        all_files = sorted(path.relative_to(assets).as_posix() for path in assets.rglob("*") if path.is_file())
        self.assertTrue(all(name.endswith(".png") for name in all_files), all_files)
        for name in ("主形象_Q版.png", "主形象_人形态.png"):
            self.assertIn(name, all_files)
        # 每形态 38 张（含 held）；早期 30 张的旧快照也放过；打字帧左右朝内变体各 8 张。
        allowed_dirs = {"Q版": {30, 37, 38, 46}, "人形态": {30, 37, 38, 46}}
        for folder, allowed in allowed_dirs.items():
            names = sorted(path.name for path in (assets / folder).glob("*.png"))
            self.assertIn(len(names), allowed, folder)
            self.assertTrue(all(name.startswith(folder + "_") for name in names), folder)
            self.assertIn(folder + "_normal.png", names)
        # 图标 1 + 主形象 2 + 人形态 46（含 held 与打字左右变体）+ Q版 46 = 95。
        self.assertIn(len(all_files), {78, 79, 95})
        self.assertFalse((ROOT / "mock_core.py").exists())
        for py in list((ROOT / "core").glob("*.py")) + list((ROOT / "ui").glob("*.py")):
            text = py.read_text(encoding="utf-8")
            for forbidden in ("ai_config", "ai_client", "panel_ai_chat",
                              "panel_ai_web_search", "web_search"):
                self.assertNotIn(forbidden, text, "%s 含 %s" % (py.name, forbidden))

    def test_core_source_imports_no_gui_or_network(self):
        forbidden_roots = {
            "PySide6", "PyQt5", "PyQt6", "tkinter", "urllib", "http",
            "socket", "requests", "aiohttp", "PIL", "numpy",
        }
        for py in (ROOT / "core").glob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden_roots, py.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        continue
                    if node.module:
                        self.assertNotIn(node.module.split(".")[0], forbidden_roots, py.name)

    def test_core_exports_only_five_functions(self):
        import core

        self.assertEqual(
            set(core.__all__),
            {"pet_init", "pet_update", "pet_input", "pet_set_skin", "pet_get_skin_list"},
        )
        for name in core.__all__:
            self.assertTrue(callable(getattr(core, name)))


if __name__ == "__main__":
    unittest.main()
