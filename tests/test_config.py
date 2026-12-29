import json
import tempfile
import unittest
from pathlib import Path

from app.config import (
    MONGODB_DATABASE,
    AppConfig,
    default_config,
    load_config,
    mongodb_database_error,
    save_config,
    validate_config_form,
)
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
            mongodb_uri="  mongodb+srv://user:pass@cluster.example.net/  ",
            mongodb_database="  facegate_prod  ",
            backup_dir="  /backups/facegate  ",
        ).normalized()
        self.assertEqual(cfg.camera_index, 0)
        self.assertEqual(cfg.recognition_window_sec, 3.0)
        self.assertEqual(cfg.match_threshold, 0.95)
        self.assertEqual(cfg.mongodb_uri, "mongodb+srv://user:pass@cluster.example.net/")
        self.assertEqual(cfg.mongodb_database, "facegate_prod")
        self.assertEqual(cfg.backup_dir, "/backups/facegate")
        self.assertEqual(AppConfig(mongodb_uri=None).normalized().mongodb_uri, "")
        self.assertEqual(AppConfig(backup_dir=None).normalized().backup_dir, "")
        self.assertEqual(
            AppConfig(mongodb_database="bad/name").normalized().mongodb_database,
            MONGODB_DATABASE,
        )
        # Không còn tùy chọn thư mục lưu dữ liệu cục bộ / SQLite.
        self.assertFalse(hasattr(cfg, "storage_dir"))
        self.assertNotIn("storage_dir", cfg.to_dict())
        # Màn hình phụ đã bị loại bỏ khỏi cấu hình.
        self.assertFalse(hasattr(cfg, "secondary_screen"))
        # Auth API luôn tự dò cổng: không còn cấu hình URL/header/timeout thủ công.
        for removed in ("api_url", "api_headers", "api_timeout_sec"):
            self.assertFalse(hasattr(cfg, removed))
            self.assertNotIn(removed, cfg.to_dict())

    def test_invalid_types_fall_back_to_defaults(self):
        cfg = AppConfig(
            camera_index="abc",
            recognition_window_sec=None,
            match_threshold="xyz",
        ).normalized()
        self.assertEqual(cfg, default_config())

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg = AppConfig(
                camera_index=1,
                recognition_window_sec=12.0,
                match_threshold=0.42,
                mongodb_uri="mongodb+srv://user:secret@cluster0.example.net/?retryWrites=true",
                mongodb_database="facegate_prod",
                backup_dir="D:\\FaceGateBackups",
            )
            save_config(path, cfg)
            loaded = load_config(path)
            self.assertEqual(loaded, cfg.normalized())
            self.assertEqual(loaded.mongodb_database, "facegate_prod")
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                set(raw.keys()),
                {
                    "camera_index",
                    "recognition_window_sec",
                    "match_threshold",
                    "mongodb_uri",
                    "mongodb_database",
                    "backup_dir",
                },
            )
            self.assertEqual(raw["camera_index"], 1)
            self.assertEqual(raw["recognition_window_sec"], 12.0)
            self.assertEqual(raw["match_threshold"], 0.42)
            self.assertEqual(raw["backup_dir"], "D:\\FaceGateBackups")

    def test_legacy_api_secondary_and_storage_fields_are_ignored_and_removed_on_save(self):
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
                        "storage_dir": "D:\\FaceGateData",
                    }
                ),
                encoding="utf-8",
            )
            loaded = load_config(path)
            self.assertEqual(loaded.camera_index, 2)
            self.assertEqual(loaded.recognition_window_sec, 8.0)
            self.assertEqual(loaded.match_threshold, 0.5)
            self.assertFalse(hasattr(loaded, "secondary_screen"))
            self.assertFalse(hasattr(loaded, "storage_dir"))
            self.assertNotIn("storage_dir", loaded.to_dict())
            self.assertNotIn("api_url", loaded.to_dict())
            self.assertNotIn("secondary_screen", loaded.to_dict())

            save_config(path, loaded)
            raw = json.loads(path.read_text(encoding="utf-8"))
            for removed in (
                "api_url",
                "api_timeout_sec",
                "api_headers",
                "secondary_screen",
                "storage_dir",
            ):
                self.assertNotIn(removed, raw)
            self.assertEqual(raw["camera_index"], 2)
            self.assertEqual(raw["mongodb_database"], "facegate")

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
            1,
            12,
            0.42,
            "  mongodb+srv://user:pass@cluster.example.net/  ",
            "  facegate_prod  ",
            "  /backups  ",
        )
        self.assertIsNone(err)
        self.assertEqual(cfg.camera_index, 1)
        self.assertEqual(cfg.recognition_window_sec, 12.0)
        self.assertEqual(cfg.match_threshold, 0.42)
        self.assertEqual(cfg.mongodb_uri, "mongodb+srv://user:pass@cluster.example.net/")
        self.assertEqual(cfg.mongodb_database, "facegate_prod")
        self.assertEqual(cfg.backup_dir, "/backups")

        # Giá trị ngoài khoảng được kẹp về giới hạn hợp lệ.
        cfg, err = validate_config_form(-5, 1, 5.0)
        self.assertIsNone(err)
        self.assertEqual(cfg.camera_index, 0)
        self.assertEqual(cfg.recognition_window_sec, 3.0)
        self.assertEqual(cfg.match_threshold, 0.95)

        for args in (("abc", 10, 0.363), (0, "abc", 0.363), (0, 10, "abc")):
            with self.subTest(args=args):
                cfg, err = validate_config_form(*args)
                self.assertIsNone(cfg)
                self.assertIn("không hợp lệ", err or "")

        for bad_db in ("", "bad/name", "has space", "a.b"):
            with self.subTest(bad_db=bad_db):
                cfg, err = validate_config_form(0, 10, 0.363, "mongodb://x", bad_db, "")
                self.assertIsNone(cfg)
                self.assertIn("Tên cơ sở dữ liệu", err or "")


class MongoDBNameTests(unittest.TestCase):
    def test_database_name_validation(self):
        self.assertIsNone(mongodb_database_error("facegate"))
        self.assertIsNone(mongodb_database_error("facegate_prod_2026"))
        for bad in ("", "   ", "a/b", "a\\b", "a b", "a.b", 'a"b', "a$b", "x" * 64):
            with self.subTest(bad=bad):
                self.assertIsNotNone(mongodb_database_error(bad))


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
