# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""角色立绘资源层：形态表、开发/打包资源路径解析与 QPixmap 缓存。

只负责把 ``(形态, key)`` 解析成 ``assets/<文件夹>/<前缀>_<key>.png`` 并加载为
QPixmap；生命/互动/情绪到 key 的决策在 ``ui.main._resolve_sprite_key``。
角色显示不再依赖 core 的 scene 点列。
"""
from __future__ import annotations

import sys
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QImageReader, QPixmap

# 形态表：form -> (assets 下的子目录名, 文件名前缀)。集中定义，后续扩展形态只改这里。
# 白狼（生物形态）已下线：素材已从 assets 移除，这里不再登记，避免切到空形态。
FORM_SPECS: dict[str, tuple[str, str]] = {
    "human": ("人形态", "人形态"),
    "chibi": ("Q版", "Q版"),
}

# 形态在界面上显示的中文名（右键菜单 / 面板使用）。
FORM_LABELS: dict[str, str] = {
    "human": "人形态",
    "chibi": "Q版形态",
}
FORM_ORDER: tuple[str, ...] = ("human", "chibi")

# 当前默认形态（Q 版）。ui.main.PetApp 以实例变量 _sprite_form 保存当前形态，
# 后续接形态切换时只需改该变量，不必改资源层或 PetView。
DEFAULT_FORM = "chibi"

# 10 个核心情绪：素材 key 与情绪名一致。
CORE_EMOTION_KEYS: tuple[str, ...] = (
    "normal", "happy", "sad", "angry", "fear", "disgust",
    "surprised", "anticipation", "trust", "shy",
)

# 14 个复合情绪：没有独立立绘，按表回退到核心情绪。
COMPOSITE_EMOTION_FALLBACK: dict[str, str] = {
    "despair": "sad",
    "disappointed": "sad",
    "hurt": "sad",
    "guilty": "sad",
    "lonely": "sad",
    "embarrassed": "shy",
    "love": "shy",
    "confused": "surprised",
    "proud": "happy",
    "tender": "trust",
    "relieved": "trust",
    "bored": "normal",
    "contempt": "disgust",
    "anxious": "fear",
}

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 运行时缓存上限：按 LRU 淘汰不常用的立绘帧，避免把整组大图长期解码驻留。
DEFAULT_CACHE_LIMIT = 8
# 新的人形态立绘帧 key（帧映射集中在这里；旧 typing_01~03 循环已废弃）。
HUMAN_TYPING_KEYS: tuple[str, ...] = ("type_rest", "type_r", "type_l", "mouse")

# 本轮新行为素材键（只落 human / chibi；wolf 本轮不落库，运行时缺帧回退 normal）。
# 已弃用的走路键 walk_01/walk_02 从未存在于 assets（旧走路素材实际是 walk_side_01~04），
# 走路方案废弃后不再导出 WALK_KEYS，也不再有任何 walk clip。
FLY_KEYS: tuple[str, ...] = ("fly_r", "fly_l")
FALL_KEYS: tuple[str, ...] = ("fall_01", "fall_02", "fall_03")
PERCH_KEYS: tuple[str, ...] = ("perch",)
# 拖拽时使用的单帧「被揪住后颈」立绘（旧的 struggle_01~03 三帧挣扎已废弃并删除素材）。
HELD_KEYS: tuple[str, ...] = ("held",)
# 新增的行为素材键（与 _work/_stage_to_assets.py 的 *EXTRA 列表一致）。
NEW_AUTONOMY_KEYS: tuple[str, ...] = (
    ("jump_04",) + FALL_KEYS + PERCH_KEYS + FLY_KEYS
)


def _resource_bases() -> list[Path]:
    """返回资源根目录候选顺序：打包解包目录 / exe 目录，或开发态项目根。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) or meipass:
        bases: list[Path] = []
        if meipass:
            bases.append(Path(meipass))
        if getattr(sys, "frozen", False):
            executable = getattr(sys, "executable", None)
            if executable:
                exe_dir = Path(executable).resolve().parent
                if exe_dir not in bases:
                    bases.append(exe_dir)
        return bases or [_PROJECT_ROOT]
    return [_PROJECT_ROOT]


def resource_path(relative: str | Path = "") -> Path:
    """把项目相对路径解析为绝对路径，兼容开发态与 PyInstaller 打包态。

    - 开发态：``<项目根>/<relative>``；
    - 打包态：优先 ``sys._MEIPASS/<relative>``（onefile 解包目录），该处不存在时
      再尝试 exe 所在目录（onedir / 资源外置）；都不存在时返回首选路径，
      由调用方按“文件不存在”处理，不抛异常。
    """
    rel = Path(relative) if relative is not None else Path("")
    if rel.is_absolute():
        return rel
    bases = _resource_bases()
    for base in bases:
        candidate = base / rel
        if candidate.exists():
            return candidate
    return bases[0] / rel


class SpriteStore:
    """角色 PNG 的加载与缓存（键为 ``(form, key)``）。

    ``get`` 只做精确加载，缺失/非法输入返回 ``None``；``get_or_fallback``
    在目标缺失时回退同形态的 ``normal``，再缺失返回 ``None``，绝不抛异常。
    """

    def __init__(
        self,
        assets_dir: str | Path | None = None,
        *,
        display_size: int | None = None,
        cache_limit: int = DEFAULT_CACHE_LIMIT,
    ):
        # assets_dir 为空时每次按 resource_path("assets") 解析（便于打包态/测试替换）；
        # 传入时可指向任意 assets 目录（测试缺文件回退用）。
        self._explicit_assets_dir = Path(assets_dir) if assets_dir is not None else None
        # OrderedDict 作为 LRU：命中后 move_to_end，插入超出上限时淘汰最久未使用的帧。
        self._cache: "OrderedDict[tuple[str, str], QPixmap]" = OrderedDict()
        try:
            self._cache_limit = max(1, int(cache_limit))
        except (TypeError, ValueError):
            self._cache_limit = DEFAULT_CACHE_LIMIT
        self._display_size: int | None = None
        self.set_display_size(display_size)

    def assets_dir(self) -> Path:
        if self._explicit_assets_dir is not None:
            return self._explicit_assets_dir
        return resource_path("assets")

    @property
    def display_size(self) -> int | None:
        """运行时按此长边像素解码立绘；None 表示按源图原始尺寸。"""
        return self._display_size

    @property
    def cache_limit(self) -> int:
        return self._cache_limit

    def set_display_size(self, size) -> None:
        """设置实际显示长边尺寸并按新尺寸重新加载缓存（尺寸不变时不清空）。"""
        value: int | None
        if size is None:
            value = None
        else:
            try:
                value = int(size)
            except (TypeError, ValueError, OverflowError):
                value = None
            if value is not None and value <= 0:
                value = None
        if value != self._display_size:
            self._display_size = value
            self.clear_cache()

    def set_cache_limit(self, limit) -> None:
        try:
            value = max(1, int(limit))
        except (TypeError, ValueError, OverflowError):
            value = DEFAULT_CACHE_LIMIT
        self._cache_limit = value
        self._trim_cache()

    def retain_form(self, form) -> None:
        """切换形态后释放其它形态的缓存帧，仅保留当前形态。"""
        if not isinstance(form, str) or form not in FORM_SPECS:
            return
        for slot in [slot for slot in self._cache if slot[0] != form]:
            self._cache.pop(slot, None)

    def _trim_cache(self) -> None:
        while len(self._cache) > self._cache_limit:
            self._cache.popitem(last=False)

    def cache_keys(self) -> list[tuple[str, str]]:
        """当前缓存中的 (form, key)，按最久未使用 → 最近使用排序（调试/测试用）。"""
        return list(self._cache.keys())

    def clear_cache(self) -> None:
        self._cache.clear()

    def _pixmap_path(self, form, key) -> Path | None:
        if not isinstance(form, str) or form not in FORM_SPECS:
            return None
        if not isinstance(key, str) or not key or key in (".", ".."):
            return None
        # 只允许简单 key，避免把外部脏字符串拼成目录穿越路径。
        if any(sep in key for sep in ("/", "\\", "\x00")):
            return None
        folder, prefix = FORM_SPECS[form]
        return self.assets_dir() / folder / f"{prefix}_{key}.png"

    def get(self, form, key) -> QPixmap | None:
        """按显示尺寸加载 ``assets/<文件夹>/<前缀>_<key>.png``（LRU 缓存）；失败返回 None。"""
        try:
            path = self._pixmap_path(form, key)
            if path is None:
                return None
            slot = (form, key)
            cached = self._cache.get(slot)
            if cached is not None and not cached.isNull():
                self._cache.move_to_end(slot)
                return cached
            if cached is not None:
                self._cache.pop(slot, None)
            if QGuiApplication.instance() is None:
                return None
            if not path.is_file():
                return None
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            target = self._display_size
            if target:
                source_size = reader.size()
                if (
                    source_size.isValid()
                    and (source_size.width() > target or source_size.height() > target)
                ):
                    reader.setScaledSize(
                        source_size.scaled(
                            QSize(int(target), int(target)), Qt.AspectRatioMode.KeepAspectRatio
                        )
                    )
            image = reader.read()
            if image.isNull():
                return None
            pixmap = QPixmap.fromImage(image)
            if pixmap.isNull():
                return None
            self._cache[slot] = pixmap
            self._cache.move_to_end(slot)
            self._trim_cache()
            return pixmap
        except Exception:
            return None

    def has(self, form, key) -> bool:
        """该 (form, key) 素材文件是否真实存在（只查盘，不加载、不建缓存）。"""
        try:
            path = self._pixmap_path(form, key)
            return bool(path is not None and path.is_file())
        except Exception:
            return False

    def get_or_fallback(self, form, key) -> QPixmap | None:
        """先取目标 key，取不到回退同形态 ``normal``，仍取不到返回 None，绝不抛异常。"""
        try:
            pixmap = self.get(form, key)
            if pixmap is not None and not pixmap.isNull():
                return pixmap
            pixmap = self.get(form, "normal")
            if pixmap is not None and not pixmap.isNull():
                return pixmap
        except Exception:
            pass
        return None


_STORE: SpriteStore | None = None


def get_sprite_store() -> SpriteStore:
    """全局单例（首次使用时创建；QPixmap 构造延后到 get 时）。"""
    global _STORE
    if _STORE is None:
        _STORE = SpriteStore()
    return _STORE


def reset_sprite_store() -> None:
    """丢弃全局实例（测试或切换资源根目录时使用）。"""
    global _STORE
    _STORE = None


__all__ = [
    "FORM_SPECS",
    "FORM_LABELS",
    "FORM_ORDER",
    "DEFAULT_FORM",
    "DEFAULT_CACHE_LIMIT",
    "HUMAN_TYPING_KEYS",
    "FLY_KEYS",
    "FALL_KEYS",
    "HELD_KEYS",
    "PERCH_KEYS",
    "NEW_AUTONOMY_KEYS",
    "CORE_EMOTION_KEYS",
    "COMPOSITE_EMOTION_FALLBACK",
    "resource_path",
    "SpriteStore",
    "get_sprite_store",
    "reset_sprite_store",
]
