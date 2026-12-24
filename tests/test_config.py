import json
import tempfile
import unittest
from pathlib import Path

from app.config import (
    AppConfig,
    default_config,
    load_config,
    save_config,
    validate_config_form,
)
from app.paths import DB_FILENAME, resolve_storage_dir
from app.utils import (
    api_status_state,
    api_status_text,
    fold_text,
    format_percent,
    format_timestamp,
    initials,
)


class ConfigTests(unittest.TestCase):
    def test_normalized_clamps_values(self):
        cfg = AppConfig(
            camera_index=-3,
            recognition_window_sec=1,
            match_threshold=2.0,
            secondary_screen="  \\\\.\\DISPLAY2  ",
            storage_dir="  D:\\FaceGateData  ",
        ).normalized()
        self.assertEqual(cfg.camera_index, 0)
        self.assertEqual(cfg.recognition_window_sec, 3.0)
        self.assertEqual(cfg.match_threshold, 0.95)
        self.assertEqual(cfg.secondary_screen, "\\\\.\\DISPLAY2")
        self.assertEqual(cfg.storage_dir, "D:\\FaceGateData")
        self.assertEqual(AppConfig(secondary_screen=None).normalized().secondary_screen, "")
        self.assertEqual(AppConfig(storage_dir=None).normalized().storage_dir, "")
        # Auth API luôn tự dò cổng: không còn cấu hình URL/header/timeout thủ công.
        for removed in ("api_url", "api_headers", "api_timeout_sec"):
            self.assertFalse(hasattr(cfg, removed))
            self.assertNotIn(removed, cfg.to_dict())

    def test_invalid_types_fall_back_to_defaults(self):
        cfg = AppConfig(
            camera_index="abc",
            recognition_window_sec=None,
            match_threshold="xyz",
            secondary_screen=None,
        ).normalized()
        self.assertEqual(cfg, default_config())

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg = AppConfig(
                camera_index=1,
                recognition_window_sec=12.0,
                match_threshold=0.42,
                secondary_screen="screen:1",
                storage_dir="/var/lib/facegate-data",
            )
            save_config(path, cfg)
            loaded = load_config(path)
            self.assertEqual(loaded, cfg.normalized())
            self.assertEqual(loaded.secondary_screen, "screen:1")
            self.assertEqual(loaded.storage_dir, "/var/lib/facegate-data")
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                set(raw.keys()),
                {
                    "camera_index",
                    "recognition_window_sec",
                    "match_threshold",
                    "secondary_screen",
                    "storage_dir",
                },
            )
            self.assertEqual(raw["camera_index"], 1)
            self.assertEqual(raw["recognition_window_sec"], 12.0)
            self.assertEqual(raw["match_threshold"], 0.42)
            self.assertEqual(raw["secondary_screen"], "screen:1")
            self.assertEqual(raw["storage_dir"], "/var/lib/facegate-data")

    def test_legacy_api_fields_are_ignored_and_removed_on_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "api_url": "https://old.example.com/face-events",
                        "api_timeout_sec": 7.0,
                        "api_headers": {"Authorization": "Bearer old"},
                        "camera_index": 2,
                        "recognition_window_sec": 8.0,
                        "match_threshold": 0.5,
                        "secondary_screen": "screen:1",
                    }
                ),
                encoding="utf-8",
            )
            loaded = load_config(path)
            self.assertEqual(loaded.camera_index, 2)
            self.assertEqual(loaded.recognition_window_sec, 8.0)
            self.assertEqual(loaded.match_threshold, 0.5)
            self.assertEqual(loaded.secondary_screen, "screen:1")
            self.assertNotIn("api_url", loaded.to_dict())

            save_config(path, loaded)
            raw = json.loads(path.read_text(encoding="utf-8"))
            for removed in ("api_url", "api_timeout_sec", "api_headers"):
                self.assertNotIn(removed, raw)
            self.assertEqual(raw["camera_index"], 2)
            self.assertEqual(raw["secondary_screen"], "screen:1")

    def test_missing_or_corrupt_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.json"
            self.assertEqual(load_config(missing), default_config())
            corrupt = Path(tmp) / "bad.json"
            corrupt.write_text("{ not json", encoding="utf-8")
            self.assertEqual(load_config(corrupt), default_config())
            wrong_shape = Path(tmp) / "list.json"
            wrong_shape.write_text('["api_url", "http://x"]', encoding="utf-8")
            self.assertEqual(load_config(wrong_shape), default_config())

    def test_validate_form(self):
        cfg, err = validate_config_form(0, 10, 0.363)
        self.assertIsNone(err)
        self.assertEqual(cfg, default_config())

        cfg, err = validate_config_form(
            1, 12, 0.42, "  \\\\.\\DISPLAY2 ", "  /data/facegate  "
        )
        self.assertIsNone(err)
        self.assertEqual(cfg.camera_index, 1)
        self.assertEqual(cfg.recognition_window_sec, 12.0)
        self.assertEqual(cfg.match_threshold, 0.42)
        self.assertEqual(cfg.secondary_screen, "\\\\.\\DISPLAY2")
        self.assertEqual(cfg.storage_dir, "/data/facegate")

        # Giá trị ngoài khoảng được kẹp về giới hạn hợp lệ.
        cfg, err = validate_config_form(-5, 1, 5.0, "")
        self.assertIsNone(err)
        self.assertEqual(cfg.camera_index, 0)
        self.assertEqual(cfg.recognition_window_sec, 3.0)
        self.assertEqual(cfg.match_threshold, 0.95)

        for args in (("abc", 10, 0.363), (0, "abc", 0.363), (0, 10, "abc")):
            with self.subTest(args=args):
                cfg, err = validate_config_form(*args)
                self.assertIsNone(cfg)
                self.assertIn("không hợp lệ", err or "")


class StoragePathTests(unittest.TestCase):
    def test_resolve_storage_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            fallback = Path(tmp) / "default"
            self.assertEqual(resolve_storage_dir("", fallback), fallback.absolute())
            self.assertEqual(resolve_storage_dir("   ", fallback), fallback.absolute())
            self.assertEqual(
                resolve_storage_dir("face-data", fallback),
                (fallback / "face-data").absolute(),
            )
            absolute = Path(tmp) / "elsewhere"
            self.assertEqual(resolve_storage_dir(str(absolute), fallback), absolute.absolute())
        self.assertEqual(DB_FILENAME, "facegate.db")


class UtilsTests(unittest.TestCase):
    def test_initials(self):
        self.assertEqual(initials("Nguyễn Văn An"), "VA")
        self.assertEqual(initials("An"), "A")
        self.assertEqual(initials("  "), "?")

    def test_fold_text(self):
        self.assertEqual(fold_text("Nguyễn Văn An"), "nguyen van an")
        self.assertEqual(fold_text("Đặng Thị Đào"), "dang thi dao")

    def test_percent_and_timestamp(self):
        self.assertEqual(format_percent(0.7321), "73.2%")
        self.assertEqual(format_percent(None), "—")
        self.assertEqual(format_timestamp("2026-12-24T10:00:05+07:00"), "24/12/2026 10:00:05")
        self.assertEqual(format_timestamp(""), "")
        self.assertEqual(format_timestamp("not-a-date"), "not-a-date")

    def test_api_status_text(self):
        self.assertEqual(api_status_text(None), "—")
        self.assertEqual(api_status_text("pending"), "Đang gọi…")
        self.assertEqual(api_status_text("success"), "Hợp lệ")
        self.assertEqual(
            api_status_text("success", "127.0.0.1:5088 · HTTP 200 · true"),
            "127.0.0.1:5088 · HTTP 200 · true",
        )
        self.assertEqual(api_status_text("rejected"), "Không hợp lệ")
        self.assertEqual(api_status_text("rejected", "HTTP 200 · false"), "Không hợp lệ: HTTP 200 · false")
        self.assertEqual(api_status_text("failed"), "Lỗi API")
        self.assertEqual(api_status_text("failed", "HTTP 500"), "Lỗi API: HTTP 500")
        self.assertEqual(api_status_text("skipped"), "Bỏ qua")
        self.assertEqual(api_status_state("success"), "ok")
        self.assertEqual(api_status_state("rejected"), "error")
        self.assertEqual(api_status_state("failed"), "error")
        self.assertEqual(api_status_state("pending"), "warn")
        self.assertEqual(api_status_state(None), "muted")


if __name__ == "__main__":
    unittest.main()
