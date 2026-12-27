# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""角色 PNG 素材层测试：形态表、资源路径、SpriteStore 缓存/回退、状态映射与 PetView。"""
from __future__ import annotations

import os
import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tests._support import ROOT  # noqa: E402
from ui import interface as iface  # noqa: E402
from ui.main import _resolve_sprite_key  # noqa: E402
from ui.pet_view import PetView, sprite_target_rect  # noqa: E402
from ui.pet_view import CROSSFADE_SECONDS  # noqa: E402
from ui.sprite_assets import (  # noqa: E402
    COMPOSITE_EMOTION_FALLBACK,
    CORE_EMOTION_KEYS,
    DEFAULT_FORM,
    FALL_KEYS,
    FLY_KEYS,
    FORM_ORDER,
    FORM_SPECS,
    HUMAN_TYPING_KEYS,
    NEW_AUTONOMY_KEYS,
    PERCH_KEYS,
    SpriteStore,
    get_sprite_store,
    reset_sprite_store,
    resource_path,
)


def _make_app():
    return QApplication.instance() or QApplication([])


class ResourcePathTests(unittest.TestCase):
    def test_form_table_and_default(self):
        # 白狼（生物形态）已下线，素材移除后不再登记形态。
        self.assertEqual(
            FORM_SPECS,
            {
                "human": ("人形态", "人形态"),
                "chibi": ("Q版", "Q版"),
            },
        )
        self.assertEqual(FORM_ORDER, ("human", "chibi"))
        self.assertEqual(DEFAULT_FORM, "chibi")

    def test_resource_path_dev_uses_project_root(self):
        path = resource_path("assets/Q版/Q版_normal.png")
        self.assertTrue(path.is_file())
        self.assertEqual(path.resolve(), (ROOT / "assets" / "Q版" / "Q版_normal.png").resolve())
        self.assertEqual(resource_path().resolve(), ROOT.resolve())

    def test_resource_path_prefers_meipass_when_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "assets" / "Q版" / "Q版_normal.png"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"placeholder")
            exe_dir = root / "exe_dir"
            exe_dir.mkdir()
            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", str(root), create=True),
                mock.patch.object(sys, "executable", str(exe_dir / "DesktopPet.exe")),
            ):
                self.assertEqual(resource_path("assets/Q版/Q版_normal.png").resolve(), target.resolve())

    def test_resource_path_falls_back_to_exe_dir_then_first_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            meipass = base / "meipass"
            meipass.mkdir()
            exe_dir = base / "app"
            target = exe_dir / "assets" / "人形态" / "人形态_happy.png"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"placeholder")
            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", str(meipass), create=True),
                mock.patch.object(sys, "executable", str(exe_dir / "DesktopPet.exe")),
            ):
                # _MEIPASS 里没有资源时尝试 exe 所在目录（onedir/外置 assets）。
                self.assertEqual(resource_path("assets/人形态/人形态_happy.png").resolve(), target.resolve())
                # 两处都不存在时返回首选路径，不抛异常，由 SpriteStore 按缺文件回退。
                missing = resource_path("assets/人形态/人形态_missing.png")
                self.assertEqual(missing, meipass / "assets" / "人形态" / "人形态_missing.png")

    def test_resource_path_frozen_without_meipass_uses_exe_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe_dir = Path(tmp) / "app"
            target = exe_dir / "assets" / "Q版" / "Q版_normal.png"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"placeholder")
            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", None, create=True),
                mock.patch.object(sys, "executable", str(exe_dir / "DesktopPet.exe")),
            ):
                self.assertEqual(resource_path("assets/Q版/Q版_normal.png").resolve(), target.resolve())


class SpriteStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    def test_get_normal_for_every_form_is_transparent_and_cached(self):
        store = SpriteStore()
        for form in FORM_ORDER:
            with self.subTest(form=form):
                self.assertNotIn((form, "normal"), store._cache)
                pixmap = store.get(form, "normal")
                self.assertIsNotNone(pixmap)
                self.assertFalse(pixmap.isNull())
                self.assertEqual((pixmap.width(), pixmap.height()), (1024, 1024))
                self.assertTrue(pixmap.hasAlphaChannel())
                image = pixmap.toImage()
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
                # 同一 (form,key) 命中缓存返回同一对象，不重复读盘。
                self.assertIs(store.get(form, "normal"), pixmap)
                self.assertIn((form, "normal"), store._cache)

    def test_missing_key_returns_none_and_falls_back_to_normal(self):
        store = SpriteStore()
        normal = store.get("chibi", "normal")
        self.assertIsNone(store.get("chibi", "no_such_key"))
        fallback = store.get_or_fallback("chibi", "no_such_key")
        self.assertIsNotNone(fallback)
        self.assertEqual(fallback.cacheKey(), normal.cacheKey())
        self.assertNotIn(("chibi", "no_such_key"), store._cache)

    def test_invalid_inputs_never_raise(self):
        store = SpriteStore()
        normal = store.get("chibi", "normal")
        cases = [
            ("chibi", None),
            ("chibi", ""),
            ("chibi", "../normal"),
            ("chibi", "dir/normal"),
            ("chibi", 123),
            ("unknown_form", "normal"),
            (None, "normal"),
            (None, None),
            (["chibi"], "normal"),
        ]
        for form, key in cases:
            with self.subTest(form=form, key=key):
                self.assertIsNone(store.get(form, key))
                # get_or_fallback 不抛异常；形态有效时回退到 normal，形态无效则 None。
                result = store.get_or_fallback(form, key)
                if form == "chibi":
                    self.assertIsNotNone(result)
                    self.assertEqual(result.cacheKey(), normal.cacheKey())
                else:
                    self.assertIsNone(result)

    def test_missing_target_file_falls_back_and_missing_normal_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            assets_dir = Path(tmp) / "assets"
            form_dir = assets_dir / "Q版"
            form_dir.mkdir(parents=True)
            shutil.copyfile(
                ROOT / "assets" / "Q版" / "Q版_normal.png",
                form_dir / "Q版_normal.png",
            )
            store = SpriteStore(assets_dir=assets_dir)
            normal = store.get("chibi", "normal")
            self.assertIsNotNone(normal)
            self.assertIsNone(store.get("chibi", "happy"))
            self.assertEqual(store.get_or_fallback("chibi", "happy").cacheKey(), normal.cacheKey())
            # 其它形态连 normal 都没有：安全返回 None，不抛异常。
            self.assertIsNone(store.get_or_fallback("human", "happy"))

        with tempfile.TemporaryDirectory() as tmp:
            store = SpriteStore(assets_dir=Path(tmp) / "assets")
            self.assertIsNone(store.get("chibi", "normal"))
            self.assertIsNone(store.get_or_fallback("chibi", "happy"))

    def test_corrupt_target_file_falls_back_to_normal(self):
        with tempfile.TemporaryDirectory() as tmp:
            assets_dir = Path(tmp) / "assets"
            form_dir = assets_dir / "Q版"
            form_dir.mkdir(parents=True)
            shutil.copyfile(
                ROOT / "assets" / "Q版" / "Q版_normal.png",
                form_dir / "Q版_normal.png",
            )
            (form_dir / "Q版_happy.png").write_bytes(b"not a png at all")
            store = SpriteStore(assets_dir=assets_dir)
            normal = store.get("chibi", "normal")
            self.assertIsNone(store.get("chibi", "happy"))
            fallback = store.get_or_fallback("chibi", "happy")
            self.assertIsNotNone(fallback)
            self.assertEqual(fallback.cacheKey(), normal.cacheKey())

    def test_get_or_fallback_swallows_unexpected_errors(self):
        store = SpriteStore()
        broken = mock.Mock(side_effect=RuntimeError("boom"))
        with mock.patch.object(store, "get", broken):
            self.assertIsNone(store.get_or_fallback("chibi", "normal"))
        self.assertTrue(broken.called)

    def test_global_singleton_and_reset(self):
        reset_sprite_store()
        try:
            first = get_sprite_store()
            self.assertIs(first, get_sprite_store())
            self.assertIsInstance(first, SpriteStore)
        finally:
            reset_sprite_store()
        second = get_sprite_store()
        self.assertIsNot(first, second)
        reset_sprite_store()

    def test_display_size_decode_and_lru_cache_limit(self):
        store = SpriteStore(display_size=128, cache_limit=3)
        normal = store.get("chibi", "normal")
        self.assertIsNotNone(normal)
        self.assertEqual((normal.width(), normal.height()), (128, 128))
        self.assertEqual(store.cache_keys(), [("chibi", "normal")])
        for key in ("happy", "sad", "sit"):
            pix = store.get("chibi", key)
            self.assertIsNotNone(pix)
            self.assertEqual((pix.width(), pix.height()), (128, 128))
        self.assertEqual(store.cache_keys(), [("chibi", k) for k in ("happy", "sad", "sit")])
        self.assertNotIn(("chibi", "normal"), store._cache)
        self.assertLessEqual(len(store._cache), 3)
        # 命中最久使用之前的帧会刷新为最近使用，不会马上淘汰它。
        self.assertIs(store.get("chibi", "happy"), store.get("chibi", "happy"))
        self.assertEqual(store.cache_keys()[-1], ("chibi", "happy"))
        store.get("chibi", "angry")
        self.assertEqual(len(store.cache_keys()), 3)
        self.assertNotIn(("chibi", "sad"), store._cache)
        self.assertIn(("chibi", "happy"), store._cache)

    def test_retain_form_and_display_size_change_release_caches(self):
        store = SpriteStore(display_size=64, cache_limit=8)
        for form in ("chibi", "human"):
            self.assertIsNotNone(store.get(form, "normal"))
        self.assertEqual(len(store.cache_keys()), 2)
        store.retain_form("human")
        self.assertEqual(store.cache_keys(), [("human", "normal")])
        first = store.get("human", "normal")
        # 尺寸不变时不清缓存；改变显示尺寸会释放旧的 64px 解码结果。
        store.set_display_size(64)
        self.assertIs(store.get("human", "normal"), first)
        store.set_display_size(96)
        self.assertEqual(store.cache_keys(), [])
        resized = store.get("human", "normal")
        self.assertEqual((resized.width(), resized.height()), (96, 96))
        # 默认构造仍按源尺寸，兼容既有离屏/工具调用。
        self.assertIsNone(SpriteStore().display_size)


class SpriteKeyMappingTests(unittest.TestCase):
    def _state(self, emotion="normal", status="healthy", mode="idle"):
        return {
            "emotion": emotion,
            "life": {"status": status},
            "interaction_mode": mode,
        }

    def test_core_emotions_and_reference_table_match_core(self):
        self.assertEqual(len(CORE_EMOTION_KEYS), 10)
        self.assertEqual(set(CORE_EMOTION_KEYS), set(iface.EMOTIONS[:10]))
        self.assertEqual(len(COMPOSITE_EMOTION_FALLBACK), 14)
        self.assertEqual(set(COMPOSITE_EMOTION_FALLBACK), set(iface.EMOTIONS[10:]))
        for emotion in CORE_EMOTION_KEYS:
            with self.subTest(emotion=emotion):
                frame = {"emotion": emotion}
                self.assertEqual(_resolve_sprite_key(frame, self._state(emotion)), emotion)

    def test_all_composite_emotions_fall_back_per_table(self):
        expected = {
            "despair": "sad", "disappointed": "sad", "hurt": "sad",
            "guilty": "sad", "lonely": "sad",
            "embarrassed": "shy", "love": "shy",
            "confused": "surprised",
            "proud": "happy",
            "tender": "trust", "relieved": "trust",
            "bored": "normal",
            "contempt": "disgust",
            "anxious": "fear",
        }
        self.assertEqual(COMPOSITE_EMOTION_FALLBACK, expected)
        for emotion, core in expected.items():
            with self.subTest(emotion=emotion):
                self.assertEqual(_resolve_sprite_key({"emotion": emotion}, self._state(emotion)), core)

    def test_life_status_has_highest_priority(self):
        self.assertEqual(_resolve_sprite_key({"emotion": "happy"}, self._state("happy", "grave", "quiet")), "normal")
        self.assertEqual(_resolve_sprite_key({"emotion": "happy"}, self._state("happy", "fakedead", "quiet")), "sleep")
        self.assertEqual(_resolve_sprite_key({"emotion": "happy"}, self._state("happy", "dying", "quiet")), "sad")
        # healthy 继续走互动模式：quiet 覆盖情绪。
        self.assertEqual(_resolve_sprite_key({"emotion": "happy"}, self._state("happy", "healthy", "quiet")), "lie")
        for mode in ("look", "approach", "company", "idle"):
            with self.subTest(mode=mode):
                self.assertEqual(
                    _resolve_sprite_key({"emotion": "angry"}, self._state("angry", "healthy", mode)),
                    "angry",
                )

    def test_frame_emotion_fallback_and_unknown_values_are_safe(self):
        self.assertEqual(_resolve_sprite_key({"emotion": "love"}, {}), "shy")
        self.assertEqual(_resolve_sprite_key({"emotion": "angry"}, {"emotion": ""}), "angry")
        self.assertEqual(_resolve_sprite_key({"emotion": "calm"}, {}), "normal")
        self.assertEqual(_resolve_sprite_key({}, {"life": {"status": "fakedead"}}), "sleep")
        for bad in (None, "", "no_such_emotion", 123, ["happy"], {"x": 1}):
            with self.subTest(emotion=bad):
                self.assertEqual(
                    _resolve_sprite_key({"emotion": bad}, self._state(bad)),
                    "normal",
                )
        # 完全缺失/脏参数不抛异常。
        for frame, state in ((None, None), ("bad", "bad"), ([], []), ({}, None), (None, {})):
            with self.subTest(frame=frame, state=state):
                self.assertEqual(_resolve_sprite_key(frame, state), "normal")


class PetViewSpriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    def test_set_sprite_grab_is_nonempty_and_background_is_transparent(self):
        store = SpriteStore()
        normal = store.get(DEFAULT_FORM, "normal")
        view = PetView(size=137)
        view.set_sprite(normal)
        self.assertIs(view.sprite(), normal)
        grabbed = view.grab()
        self.assertFalse(grabbed.isNull())
        self.assertEqual((grabbed.width(), grabbed.height()), (137, 137))
        image = grabbed.toImage()
        for x, y in ((0, 0), (136, 0), (0, 136), (136, 136)):
            self.assertEqual(image.pixelColor(x, y).alpha(), 0, (x, y))
        self.assertGreater(image.pixelColor(137 // 2, 137 // 2).alpha(), 0)
        view.deleteLater()

    def test_set_sprite_scales_proportionally_and_centers(self):
        source = QPixmap(100, 50)
        source.fill(QColor("#ff0000"))
        view = PetView(size=(300, 100))
        view.set_sprite(source)
        image = view.grab().toImage()
        xs, ys = [], []
        for y in range(image.height()):
            for x in range(image.width()):
                if image.pixelColor(x, y).alpha() > 0:
                    xs.append(x)
                    ys.append(y)
        # 100×50 → 在 300×100 控件内等比放大为 200×100，水平居中 x=50..249。
        self.assertEqual((min(xs), max(xs)), (50, 249))
        self.assertEqual((min(ys), max(ys)), (0, 99))
        view.deleteLater()

    def test_target_rect_is_stable_for_animation_frames(self):
        rect_a = sprite_target_rect(200, 200, 1024, 1024)
        rect_b = sprite_target_rect(200, 200, 1024, 1024)
        self.assertEqual(rect_a, rect_b)
        self.assertEqual(rect_a, QRectF(0.0, 0.0, 200.0, 200.0))
        self.assertEqual(sprite_target_rect(300, 100, 1024, 1024), QRectF(100.0, 0.0, 100.0, 100.0))
        self.assertTrue(sprite_target_rect(0, 200, 1024, 1024).isEmpty())

    def test_empty_pixmap_draws_nothing_without_error(self):
        view = PetView(size=91)
        grabbed = view.grab()
        self.assertFalse(grabbed.isNull())
        image = grabbed.toImage()
        alphas = {
            image.pixelColor(x, y).alpha()
            for x in (0, 45, 90) for y in (0, 45, 90)
        }
        self.assertEqual(alphas, {0})
        view.set_sprite(None)
        self.assertIsNone(view.sprite())
        self.assertFalse(view.grab().isNull())
        view.set_sprite({"not": "a pixmap"})
        self.assertIsNone(view.sprite())
        self.assertFalse(view.grab().isNull())
        view.deleteLater()

    def test_set_scene_no_longer_drives_or_clears_the_sprite(self):
        store = SpriteStore()
        normal = store.get(DEFAULT_FORM, "normal")
        view = PetView(size=121)
        view.set_sprite(normal)
        before = view.grab().toImage()
        legacy_scene = {
            "canvas": {"width": 200, "height": 200},
            "shapes": [
                {"points": [[10, 10], [190, 10], [190, 190], [10, 190]],
                 "fill": "#000000", "stroke": None, "stroke_width": 0, "closed": True},
                {"type": "text", "text": "X", "x": 100, "y": 100, "font_size": 40, "color": "#ff0000"},
            ],
        }
        view.set_scene(legacy_scene)
        self.assertIs(view.sprite(), normal)
        self.assertEqual(view.scene()["shapes"], [])
        self.assertEqual(view.grab().toImage(), before)
        view.deleteLater()

    def test_mouse_frame_view_has_no_click_flash_or_sink_effect(self):
        # 用户要求点击鼠标时不忽闪：PetView 不再暴露 pointer_pressed 绘制开关，
        # 鼠标帧本身每次绘制都稳定一致（点击只由 TypingMotion 保持 mouse 帧）。
        store = SpriteStore(display_size=200)
        mouse_frame = store.get("human", "mouse")
        self.assertIsNotNone(mouse_frame)
        view = PetView(size=200)
        view.set_sprite(mouse_frame)
        baseline = view.grab().toImage()
        self.assertFalse(hasattr(view, "set_pointer_pressed"))
        self.assertFalse(hasattr(view, "pointer_pressed"))
        self.assertEqual(view.grab().toImage(), baseline)
        view.deleteLater()

    def test_crossfade_blends_old_to_new_with_dt_and_releases_previous(self):
        self.assertTrue(0.10 <= CROSSFADE_SECONDS <= 0.18)
        old = QPixmap(100, 100)
        old.fill(QColor("#ff0000"))
        new = QPixmap(100, 100)
        new.fill(QColor("#0000ff"))
        view = PetView(size=100)
        view.set_sprite(old)
        self.assertFalse(view.is_crossfading())
        self.assertEqual(view.crossfade_progress, 1.0)
        self.assertIsNone(view.previous_sprite())
        self.assertEqual(view.grab().toImage().pixelColor(50, 50).getRgb()[:3], (255, 0, 0))

        view.set_sprite(new)
        self.assertTrue(view.is_crossfading())
        self.assertEqual(view.crossfade_progress, 0.0)
        self.assertIs(view.previous_sprite(), old)
        self.assertIs(view.sprite(), new)
        # 重复设置同一帧不重启过渡
        view.tick_crossfade(CROSSFADE_SECONDS / 4)
        p = view.crossfade_progress
        view.set_sprite(new)
        self.assertEqual(view.crossfade_progress, p)

        view.tick_crossfade(CROSSFADE_SECONDS / 4)
        self.assertAlmostEqual(view.crossfade_progress, 0.5, places=2)
        mid = view.grab().toImage().pixelColor(50, 50)
        self.assertGreater(mid.red(), 50)
        self.assertGreater(mid.blue(), 50)
        self.assertLess(mid.red(), 220)
        self.assertLess(mid.blue(), 220)
        # 新帧作为不透明底层先画，旧帧在上层 1→0 渐隐：中点颜色半混合，
        # 但不透明区域 alpha 仍为 255，不整体透底变暗/发闪。
        self.assertEqual(mid.alpha(), 255)

        view.tick_crossfade(CROSSFADE_SECONDS)
        self.assertFalse(view.is_crossfading())
        self.assertEqual(view.crossfade_progress, 1.0)
        self.assertIsNone(view.previous_sprite())
        end = view.grab().toImage().pixelColor(50, 50)
        self.assertEqual(end.getRgb()[:3], (0, 0, 255))
        view.deleteLater()

    def test_crossfade_can_be_skipped_for_drag_and_clears_on_none(self):
        a = QPixmap(100, 100); a.fill(QColor("#ff0000"))
        b = QPixmap(100, 100); b.fill(QColor("#0000ff"))
        view = PetView(size=100)
        view.set_sprite(a)
        view.set_sprite(b, animate=False)
        self.assertFalse(view.is_crossfading())
        self.assertIsNone(view.previous_sprite())
        self.assertIs(view.sprite(), b)
        view.set_sprite(a)
        self.assertTrue(view.is_crossfading())
        view.set_sprite(None)
        self.assertFalse(view.is_crossfading())
        self.assertIsNone(view.previous_sprite())
        self.assertIsNone(view.sprite())
        view.deleteLater()


class HumanTypingAssetTests(unittest.TestCase):
    """四张新人形态帧：存在、透明、1024 对齐，且除手部/鼠标区外逐字节一致。"""

    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    @staticmethod
    def _region_bytes(image, x, y, w, h):
        region = image.copy(x, y, w, h).convertToFormat(QImage.Format.Format_RGBA8888)
        return hashlib.sha256(bytes(region.constBits())).hexdigest()

    def test_new_four_frames_exist_legacy_typing_frames_removed(self):
        self.assertEqual(HUMAN_TYPING_KEYS, ("type_rest", "type_r", "type_l", "mouse"))
        store = SpriteStore()
        human_dir = ROOT / "assets" / "人形态"
        for key in HUMAN_TYPING_KEYS:
            with self.subTest(key=key):
                path = human_dir / f"人形态_{key}.png"
                self.assertTrue(path.is_file(), path)
                pixmap = store.get("human", key)
                self.assertIsNotNone(pixmap)
                self.assertEqual((pixmap.width(), pixmap.height()), (1024, 1024))
                self.assertTrue(pixmap.hasAlphaChannel())
                image = pixmap.toImage()
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        for old in ("typing_01", "typing_02", "typing_03"):
            self.assertFalse((human_dir / f"人形态_{old}.png").exists(), old)
        # 同形态的普通立绘仍是 1024，保持规格一致。
        self.assertEqual(store.get("human", "normal").width(), 1024)

    def test_body_hair_coat_boots_tail_are_pixel_identical_across_frames(self):
        images = []
        for key in HUMAN_TYPING_KEYS:
            img = QImage(str(ROOT / "assets" / "人形态" / f"人形态_{key}.png"))
            img = img.convertToFormat(QImage.Format.Format_RGBA8888)
            self.assertFalse(img.isNull())
            images.append(img)
        width, height = images[0].width(), images[0].height()
        # 四帧唯一允许变化的区域：手 + 键盘 + 鼠标附近（新帧键盘朝向角色本人，
        # 手部活动范围随之更新；外围仍必须逐像素一致）。
        x0, y0, x1, y1 = 320, 200, 740, 600
        base = images[0]
        for img in images[1:]:
            for region in (
                (0, 0, width, y0),                     # 头、头发、肩
                (0, y1, width, height - y1),           # 腿、靴子、尾巴下段
                (0, y0, x0, y1 - y0),                  # 左侧衣摆/尾巴
                (x1, y0, width - x1, y1 - y0),         # 右侧衣摆
            ):
                args = region
                self.assertEqual(
                    self._region_bytes(base, *args),
                    self._region_bytes(img, *args),
                    region,
                )
            # 透明蒙版四帧完全一致（切帧不会抖轮廓）。
            base_alpha = base.convertToFormat(QImage.Format.Format_Alpha8)
            img_alpha = img.convertToFormat(QImage.Format.Format_Alpha8)
            self.assertEqual(
                hashlib.sha256(bytes(base_alpha.constBits())).hexdigest(),
                hashlib.sha256(bytes(img_alpha.constBits())).hexdigest(),
            )
        # 同时确认手部确实有变化，不是四张相同图凑数。
        self.assertNotEqual(
            self._region_bytes(base, x0, y0, x1 - x0, y1 - y0),
            self._region_bytes(images[1], x0, y0, x1 - x0, y1 - y0),
        )
        self.assertNotEqual(
            self._region_bytes(images[1], x0, y0, x1 - x0, y1 - y0),
            self._region_bytes(images[2], x0, y0, x1 - x0, y1 - y0),
        )


class AutonomyAssetTests(unittest.TestCase):
    """自主行为新素材：human/chibi 的 fly/fall/perch/jump_04 + Q版 type 帧。

    本轮素材先经暂存区验收：assets 里已落库的按 1024 透明底规格校验；
    尚未落库的新键必须能在 _work 暂存区找到 <key>_cut.png，且运行时缺帧回退 normal。
    """

    @classmethod
    def setUpClass(cls):
        cls.app = _make_app()

    @staticmethod
    def _staging_cut(form, key):
        stage = {"human": "redesign_human", "chibi": "redesign_q"}.get(form)
        if stage is None:
            return None
        frames = ROOT / "_work" / stage / "frames"
        plain = frames / f"{key}_cut.png"
        if plain.is_file():
            return plain
        matches = sorted(frames.glob(f"*_{key}_cut.png"))
        return matches[0] if matches else None

    def test_new_autonomy_keys_are_in_assets_or_ready_in_staging(self):
        # 新键表（走路键 walk_01/walk_02 与旧挣扎键 struggle_01~03 均已废弃，不再导出/断言）。
        self.assertEqual(FLY_KEYS, ("fly_r", "fly_l"))
        self.assertEqual(FALL_KEYS, ("fall_01", "fall_02", "fall_03"))
        self.assertEqual(PERCH_KEYS, ("perch",))
        self.assertEqual(len(NEW_AUTONOMY_KEYS), 7)
        self.assertEqual(len(set(NEW_AUTONOMY_KEYS)), 7)
        store = SpriteStore()
        for form, folder, prefix in (
            ("human", "人形态", "人形态"),
            ("chibi", "Q版", "Q版"),
        ):
            for key in NEW_AUTONOMY_KEYS:
                with self.subTest(form=form, key=key):
                    path = ROOT / "assets" / folder / f"{prefix}_{key}.png"
                    if path.is_file():
                        # 已验收落库：1024 透明底 RGBA（与既有帧同一规格）。
                        pixmap = store.get(form, key)
                        self.assertIsNotNone(pixmap)
                        self.assertEqual((pixmap.width(), pixmap.height()), (1024, 1024))
                        self.assertTrue(pixmap.hasAlphaChannel())
                        self.assertEqual(pixmap.toImage().pixelColor(0, 0).alpha(), 0)
                    else:
                        # 尚未验收落库：暂存区必须有 _cut.png；assets 不得提前写入，缺帧回退 normal。
                        cut = self._staging_cut(form, key)
                        self.assertIsNotNone(cut, (form, key))
                        self.assertFalse(path.exists())
                        self.assertIsNone(store.get(form, key))
                        fallback = store.get_or_fallback(form, key)
                        self.assertIsNotNone(fallback)
                        self.assertEqual(
                            fallback.cacheKey(), store.get(form, "normal").cacheKey()
                        )

    def test_wolf_form_retired_with_its_assets(self):
        # 白狼形态已下线：形态不登记、素材目录不存在、任何 key 都取不到图且不抛异常。
        store = SpriteStore()
        self.assertNotIn("wolf", FORM_SPECS)
        self.assertFalse((ROOT / "assets" / "生物形态").exists())
        self.assertFalse((ROOT / "assets" / "主形象_生物形态.png").exists())
        for key in ("normal",) + NEW_AUTONOMY_KEYS:
            with self.subTest(key=key):
                self.assertIsNone(store.get("wolf", key))
                self.assertIsNone(store.get_or_fallback("wolf", key))

    def test_q_version_type_frames_complete_autonomous_typing_assets(self):
        store = SpriteStore()
        for key in ("type_rest", "type_r", "type_l", "mouse"):
            with self.subTest(key=key):
                path = ROOT / "assets" / "Q版" / f"Q版_{key}.png"
                self.assertTrue(path.is_file(), path)
                pixmap = store.get("chibi", key)
                self.assertIsNotNone(pixmap)
                self.assertEqual((pixmap.width(), pixmap.height()), (1024, 1024))
                self.assertTrue(pixmap.hasAlphaChannel())
                self.assertEqual(pixmap.toImage().pixelColor(0, 0).alpha(), 0)
        # 白狼已下线，其 type 帧自然取不到；不会因此抛异常。
        for key in ("type_rest", "type_r", "type_l", "mouse"):
            self.assertIsNone(store.get("wolf", key))


class TypingFacingAlphaTests(unittest.TestCase):
    """朝向变体不能像旧版那样被抠图抠成半透明/全透人物。"""

    VARIANTS = {
        "type_rest_l": "type_rest", "type_rest_r": "type_rest",
        "type_r_l": "type_r", "type_r_r": "type_r",
        "type_l_l": "type_l", "type_l_r": "type_l",
        "mouse_l": "mouse", "mouse_r": "mouse",
    }

    @staticmethod
    def _mean_alpha(path):
        image = QImage(str(path)).convertToFormat(QImage.Format.Format_RGBA8888)
        alpha = bytes(image.constBits())[3::4]
        return sum(alpha) / float(len(alpha) * 255)

    def test_all_facing_variants_keep_body_coverage(self):
        for form in ("Q版", "人形态"):
            folder = ROOT / "assets" / form
            for variant, base in self.VARIANTS.items():
                with self.subTest(form=form, variant=variant):
                    vp = folder / f"{form}_{variant}.png"
                    bp = folder / f"{form}_{base}.png"
                    self.assertTrue(vp.is_file(), vp)
                    vmean = self._mean_alpha(vp)
                    bmean = self._mean_alpha(bp)
                    # 旧版白色头发/外套被 alpha 清零后，变体平均覆盖只有基础帧的 34~76%。
                    self.assertGreaterEqual(
                        vmean / bmean, 0.80,
                        f"{vp.name} 半透明/缺块：mean alpha {vmean:.3f} vs base {bmean:.3f}",
                    )
                    self.assertGreater(vmean, 0.20, vp.name)


class PackagingAssetTests(unittest.TestCase):
    def test_spec_and_pack_script_ship_whole_assets_directory(self):
        spec = (ROOT / "DesktopPet.spec").read_text(encoding="utf-8")
        self.assertIn("datas=[(str(_ASSETS_DIR), 'assets')]", spec)
        for folder in ("人形态", "Q版"):
            self.assertIn(folder, spec)
        # 生物形态（白狼）已下线，spec 里再要求它就是打包时 assert 直接失败。
        self.assertNotIn("生物形态", spec)
        # 语音识别库延迟导入，静态分析扫不到，spec 必须显式声明。
        self.assertIn('"sherpa_onnx"', spec)
        # 含中文的路径下 onefile 自解包会失败，spec 必须收集为可运行的 onedir。
        self.assertIn("exclude_binaries=True", spec)
        bat = (ROOT / "打包成exe.bat").read_text(encoding="utf-8")
        self.assertIn("DesktopPet.spec", bat)
        self.assertNotIn("--onefile", bat)
        # 模型不进 exe，靠打包后复制到 dist\models\asr 等外部目录。
        self.assertIn("models\\asr", bat)
        self.assertIn("models\\tts", bat)
        self.assertIn("tools\\llama", bat)
        pack = (ROOT / "pack.py").read_text(encoding="utf-8")
        self.assertIn("required_assets", pack)
        self.assertIn("assets 未完整打包", pack)


if __name__ == "__main__":
    unittest.main()
