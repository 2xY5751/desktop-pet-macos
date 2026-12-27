# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""纯代码几何：点列指令、皮肤、脸部判定、姿态与状态。"""
from __future__ import annotations

import unittest

from tests._support import ROOT  # noqa: F401
from core import appearance, geometry


SHAPE_KEYS = {"points", "fill", "stroke", "stroke_width", "closed"}


class SceneTests(unittest.TestCase):
    def test_scene_is_base_canvas_point_commands(self):
        scene = appearance.build_scene()
        self.assertEqual(scene["canvas"], {"width": 200, "height": 200})
        self.assertTrue(scene["shapes"])
        for shape in scene["shapes"]:
            self.assertEqual(set(shape), SHAPE_KEYS)
            self.assertTrue(shape["points"])
            for x, y in shape["points"]:
                self.assertGreaterEqual(x, 0)
                self.assertLessEqual(x, 200)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(y, 200)
            self.assertTrue(shape["fill"] is not None or shape["stroke"] is not None)

    def test_geometry_does_not_depend_on_display_size(self):
        a = appearance.build_scene(skin="default", emotion="normal")
        b = appearance.build_scene(skin="pink", emotion="normal")
        self.assertEqual(a["canvas"], b["canvas"])
        # 换皮肤只换颜色，不改点列
        self.assertEqual(
            [shape["points"] for shape in a["shapes"]],
            [shape["points"] for shape in b["shapes"]],
        )
        # 构建函数不接受尺寸参数；基准画布恒为 200×200
        self.assertEqual(appearance.BASE_WIDTH, 200)
        self.assertEqual(appearance.BASE_HEIGHT, 200)

    def test_skins_and_face_zone(self):
        skins = appearance.list_skins()
        self.assertEqual(skins[0], "default")
        self.assertIn("pink", skins)
        self.assertEqual(appearance.resolve_skin("nope"), "default")
        self.assertEqual(appearance.skin_label("blue"), "蓝色")
        self.assertTrue(appearance.face_contains(100, 116))
        self.assertFalse(appearance.face_contains(0, 0))
        self.assertFalse(appearance.face_contains("bad", "bad"))

    def test_modes_and_life_states(self):
        for mode in ("idle", "look", "approach", "quiet", "company"):
            scene = appearance.build_scene(mode=mode, mode_progress=0.5, breath_phase=0.7)
            self.assertTrue(scene["shapes"], mode)
        for status in ("healthy", "dying", "fakedead", "grave"):
            scene = appearance.build_scene(status=status)
            self.assertTrue(scene["shapes"], status)
        self.assertEqual(appearance.build_scene(status="grave")["canvas"],
                         {"width": 200, "height": 200})

    def test_expressions_produce_different_geometry(self):
        normal = appearance.build_scene(emotion="normal", blink=False)
        happy = appearance.build_scene(emotion="happy", blink=False)
        surprised = appearance.build_scene(emotion="surprised", blink=False)
        self.assertNotEqual(normal["shapes"], happy["shapes"])
        self.assertNotEqual(normal["shapes"], surprised["shapes"])
        blinky = appearance.build_scene(emotion="normal", blink=True)
        self.assertNotEqual(normal["shapes"], blinky["shapes"])

    def test_geometry_primitives(self):
        circle = geometry.ellipse_points(100, 100, 10, 10, segments=8)
        self.assertEqual(len(circle), 8)
        shape = geometry.polygon(circle, fill="#ffffff", stroke="#000000", stroke_width=2)
        self.assertEqual(set(shape), SHAPE_KEYS)
        moved = geometry.transform_points(circle, scale_x=2.0, scale_y=0.5,
                                          dx=5, dy=-3, pivot=(100, 100))
        self.assertEqual(moved[0], [125.0, 97.0])
        self.assertEqual(geometry.mirror_points([[20, 30]], 100), [[180.0, 30.0]])
        line = geometry.polyline([[0, 0], [10, 5]], "#000000", 3)
        self.assertFalse(line["closed"])
        self.assertIsNone(line["fill"])

    def test_all_24_emotions_stay_in_base_canvas(self):
        from core.emotion import EMOTIONS

        self.assertEqual(len(EMOTIONS), 24)
        for emotion in EMOTIONS:
            scene = appearance.build_scene(emotion=emotion)
            self.assertTrue(scene["shapes"], emotion)
            for shape in scene["shapes"]:
                for x, y in shape["points"]:
                    self.assertGreaterEqual(x, 0, emotion)
                    self.assertLessEqual(x, 200, emotion)
                    self.assertGreaterEqual(y, 0, emotion)
                    self.assertLessEqual(y, 200, emotion)

    def test_pure_code_headwear_accessory_gaze_and_hop(self):
        plain = appearance.build_scene(emotion="normal")
        bow = appearance.build_scene(emotion="normal", headwear="bow")
        stars = appearance.build_scene(emotion="normal", accessory="stars")
        both = appearance.build_scene(emotion="normal", headwear="bow", accessory="stars")
        self.assertNotEqual(plain["shapes"], bow["shapes"])
        self.assertNotEqual(plain["shapes"], stars["shapes"])
        self.assertNotEqual(bow["shapes"], both["shapes"])
        # 非法/已删除的装扮名回退 none，不影响原几何
        self.assertEqual(
            appearance.build_scene(headwear="dragon", accessory="unknown")["shapes"],
            plain["shapes"],
        )
        self.assertEqual(
            appearance.build_scene(headwear="sprout", accessory="cloud")["shapes"],
            plain["shapes"],
        )
        # 眼睛/视线与按键弹跳只变换几何点列，不改变 200×200 画布尺寸
        gazing = appearance.build_scene(gaze_x=1.0, gaze_y=-0.6, hop=3.0)
        self.assertEqual(gazing["canvas"], {"width": 200, "height": 200})
        self.assertNotEqual(plain["shapes"], gazing["shapes"])
        self.assertNotEqual(
            appearance.build_scene(gaze_x=-1.0)["shapes"],
            appearance.build_scene(gaze_x=1.0)["shapes"],
        )
        self.assertNotEqual(
            appearance.build_scene(hop=0.0)["shapes"],
            appearance.build_scene(hop=4.0)["shapes"],
        )
        for scene in (bow, stars, both, gazing):
            for shape in scene["shapes"]:
                for x, y in shape["points"]:
                    self.assertGreaterEqual(x, 0)
                    self.assertLessEqual(x, 200)
                    self.assertGreaterEqual(y, 0)
                    self.assertLessEqual(y, 200)

    def test_removed_starlight_skin_falls_back_to_default(self):
        # 旧的星辉皮肤已随旧商店外观一起删除：不再有任何付费皮肤，旧名字回退默认
        self.assertNotIn("starlight", appearance.list_all_skins())
        self.assertEqual(appearance.PREMIUM_SKINS, ())
        self.assertNotIn("starlight", appearance.list_free_skins())
        self.assertFalse(appearance.skin_exists("starlight"))
        self.assertFalse(appearance.is_premium_skin("starlight"))
        default_scene = appearance.build_scene(skin="default")
        star_scene = appearance.build_scene(skin="starlight")
        self.assertEqual(appearance.skin_label("starlight"), "默认")
        self.assertEqual(star_scene["shapes"], default_scene["shapes"])


if __name__ == "__main__":
    unittest.main()
