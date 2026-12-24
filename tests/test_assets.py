"""Kiểm tra icon ứng dụng (đặc biệt cho shortcut Windows)."""

from __future__ import annotations

import struct
import unittest
from pathlib import Path

from tests._qt import ensure_app

from app.assets import app_icon

ROOT = Path(__file__).resolve().parent.parent


class IconAssetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ensure_app()

    def test_ico_has_bmp_small_sizes_and_png_256(self):
        data = (ROOT / "assets" / "icons" / "app.ico").read_bytes()
        reserved, kind, count = struct.unpack_from("<HHH", data, 0)
        self.assertEqual((reserved, kind), (0, 1))
        self.assertEqual(count, 7)
        sizes = []
        for index in range(count):
            w, h, _colors, _reserved, planes, bpp, size, offset = struct.unpack_from(
                "<BBBBHHII", data, 6 + 16 * index
            )
            w, h = w or 256, h or 256
            sizes.append((w, h))
            self.assertEqual((planes, bpp), (1, 32))
            blob = data[offset : offset + size]
            if w < 256:
                # Kích thước nhỏ dùng BMP DIB 32-bit (ổn định trên Explorer/shortcut).
                self.assertEqual(struct.unpack_from("<I", blob, 0)[0], 40)
                bi_w, bi_h = struct.unpack_from("<ii", blob, 4)
                self.assertEqual((bi_w, bi_h), (w, h * 2))
                self.assertEqual(len(blob), 40 + w * h * 4 + ((w + 31) // 32) * 4 * h)
            else:
                # 256x256 dùng PNG theo chuẩn Windows Vista+.
                self.assertEqual(blob[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(sizes, [(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])

    def test_app_icon_has_multiple_sizes(self):
        icon = app_icon()
        self.assertFalse(icon.isNull())
        sizes = {(s.width(), s.height()) for s in icon.availableSizes()}
        for size in (16, 32, 48, 256):
            self.assertIn((size, size), sizes)
        self.assertFalse(icon.pixmap(32, 32).isNull())

    def test_windows_packaging_and_shortcut_scripts(self):
        spec = (ROOT / "FaceGate.spec").read_text(encoding="utf-8")
        self.assertIn("app.ico", spec)
        self.assertIn("icon=str(ICON_FILE)", spec)
        shortcut = (ROOT / "tools" / "create_windows_shortcut.ps1").read_text(encoding="utf-8")
        self.assertIn("IconLocation", shortcut)
        self.assertIn("FaceGate.lnk", shortcut)
        install = (ROOT / "install_windows.bat").read_text(encoding="utf-8")
        self.assertIn("create_windows_shortcut.ps1", install)


if __name__ == "__main__":
    unittest.main()
