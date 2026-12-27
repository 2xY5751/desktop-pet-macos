# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
# -*- coding: utf-8 -*-
"""个人独有归属标记的一致性测试。"""
from __future__ import annotations

import unittest
from pathlib import Path

from core import ownership

ROOT = Path(__file__).resolve().parent.parent


class OwnershipMarkerTests(unittest.TestCase):
    def test_owner_identity_and_unique_fingerprint(self):
        self.assertEqual(ownership.OWNER_HANDLE, "2xY")
        self.assertEqual(ownership.OWNER_NAMES, "王＆李")
        self.assertEqual(ownership.OWNER_EMAIL, "yanwu_5751@qq.com")
        self.assertEqual(
            ownership.OWNER_MARK,
            "XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39",
        )
        notice = ownership.ownership_notice()
        for text in ("2xY", "王＆李", "yanwu_5751@qq.com", ownership.OWNER_MARK, "© 2026"):
            self.assertIn(text, notice)

    def test_all_first_party_sources_and_shipped_texts_carry_marker(self):
        paths = [ROOT / "main.py", ROOT / "run.py", ROOT / "pack.py"]
        for scope in ("core", "ui", "tests"):
            paths += sorted((ROOT / scope).rglob("*.py"))
        paths += sorted((ROOT / "tools").glob("*.py"))
        paths += [
            ROOT / "DesktopPet.spec",
            ROOT / "_work" / "installer" / "虚生桌宠.iss",
            ROOT / "README.md",
            ROOT / "使用说明.txt",
        ]
        for path in paths:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertTrue(path.is_file(), str(path))
                text = path.read_text(encoding="utf-8-sig", errors="ignore")
                for marker in ("2xY", "王＆李", "yanwu_5751@qq.com", ownership.OWNER_MARK):
                    self.assertIn(marker, text)

    def test_about_uses_shared_ownership_notice(self):
        source = (ROOT / "ui" / "main.py").read_text(encoding="utf-8")
        self.assertIn("from core import ownership", source)
        self.assertIn("ownership.ownership_notice()", source)

    def test_panel_does_not_claim_voice_reply_uses_the_users_voice(self):
        for rel in ("ui/main.py", "ui/control_panel.py", "ui/guide_dialog.py", "使用说明.txt", "录制我的声音.bat"):
            with self.subTest(path=rel):
                text = (ROOT / rel).read_text(encoding="utf-8-sig")
                for forbidden in ("使用你的音色", "用你的音色", "用你自己的音色", "用本人音色"):
                    self.assertNotIn(forbidden, text)
        self.assertIn("她会用离线音色念出回复", (ROOT / "ui" / "main.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
