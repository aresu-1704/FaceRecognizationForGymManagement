import json
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import mongomock
import numpy as np

from app.backup import (
    BACKUP_FORMAT,
    BACKUP_VERSION,
    decode_embedding,
    default_backup_filename,
    encode_embedding,
    export_backup,
    import_backup,
    import_data_file,
    import_legacy_database,
    next_backup_path,
    read_legacy_database,
    resolve_backup_dir,
)
from app.database import Database


def _new_db(name: str = "facegate_test") -> Database:
    return Database("mongodb://localhost", name, client=mongomock.MongoClient())


def _make_legacy_sqlite(path: Path) -> tuple[np.ndarray, np.ndarray]:
    vec_a = np.ones(128, dtype=np.float32) / np.sqrt(128)
    vec_b = np.zeros(128, dtype=np.float32)
    vec_b[2] = 1.0
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(
            """
            CREATE TABLE people (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name     TEXT NOT NULL,
                phone         TEXT NOT NULL UNIQUE,
                created_at    TEXT NOT NULL,
                embedding     BLOB NOT NULL,
                embedding_dim INTEGER NOT NULL
            );
            CREATE TABLE events (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at   TEXT NOT NULL,
                action       TEXT NOT NULL,
                result       TEXT NOT NULL,
                full_name    TEXT,
                phone        TEXT,
                confidence   REAL,
                api_status   TEXT,
                api_detail   TEXT,
                detail       TEXT
            );
            """
        )
        conn.execute(
            "INSERT INTO people (full_name, phone, created_at, embedding, embedding_dim) VALUES (?, ?, ?, ?, ?)",
            ("Nguyễn Văn An", "0912345678", "2025-01-01T08:00:00+07:00", vec_a.astype("<f4").tobytes(), 128),
        )
        conn.execute(
            "INSERT INTO people (full_name, phone, created_at, embedding, embedding_dim) VALUES (?, ?, ?, ?, ?)",
            ("Trần Thị Bích", "0987654321", "2025-01-02T09:30:00+07:00", vec_b.astype("<f4").tobytes(), 128),
        )
        conn.execute(
            "INSERT INTO events (created_at, action, result, full_name, phone, confidence, api_status, api_detail, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "2025-01-01T08:01:00+07:00",
                "register",
                "success",
                "Nguyễn Văn An",
                "0912345678",
                None,
                None,
                None,
                "Đăng ký khuôn mặt thành công",
            ),
        )
        conn.execute(
            "INSERT INTO events (created_at, action, result, full_name, phone, confidence, api_status, api_detail, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "2025-01-03T10:00:00+07:00",
                "recognize",
                "success",
                "Nguyễn Văn An",
                "0912345678",
                0.9123,
                "success",
                "127.0.0.1:5088 · HTTP 200 · true",
                "Xác thực thành công qua Auth API",
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return vec_a, vec_b


class BackupTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.vec_a = np.ones(128, dtype=np.float32) / np.sqrt(128)
        self.vec_b = np.zeros(128, dtype=np.float32)
        self.vec_b[0] = 1.0

    def tearDown(self):
        self._tmp.cleanup()

    def _seed_db(self) -> Database:
        db = _new_db("source_db")
        db.add_person(
            "Nguyễn Văn An", "0912345678", self.vec_a, created_at="2025-01-01T08:00:00+07:00"
        )
        db.add_person(
            "Trần Thị Bích", "0987654321", self.vec_b, created_at="2025-01-02T09:30:00+07:00"
        )
        db.add_event(
            "register", "success", "Nguyễn Văn An", "0912345678",
            created_at="2025-01-01T08:01:00+07:00", detail="Đăng ký khuôn mặt thành công",
        )
        db.add_event(
            "recognize", "success", "Nguyễn Văn An", "0912345678",
            confidence=0.9123, api_status="success",
            api_detail="127.0.0.1:5088 · HTTP 200 · true",
            detail="Xác thực thành công qua Auth API",
            created_at="2025-01-03T10:00:00+07:00",
        )
        db.add_event(
            "recognize", "error", detail="Không phát hiện khuôn mặt",
            created_at="2025-01-04T11:00:00+07:00",
        )
        return db

    def test_embedding_base64_roundtrip(self):
        encoded = encode_embedding(self.vec_a)
        self.assertIsInstance(encoded, str)
        decoded = decode_embedding(encoded)
        self.assertEqual(decoded.dtype, np.float32)
        np.testing.assert_allclose(decoded, self.vec_a, rtol=1e-6, atol=1e-6)

    def test_export_and_import_backup_roundtrip_and_idempotent(self):
        source = self._seed_db()
        target = self.tmp / "nested" / "backup.json"
        saved = export_backup(source, target)
        self.assertEqual(saved, target)
        self.assertTrue(target.is_file())
        raw = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(raw["format"], BACKUP_FORMAT)
        self.assertEqual(raw["version"], BACKUP_VERSION)
        self.assertEqual(raw["source"]["database"], "source_db")
        self.assertEqual(len(raw["people"]), 2)
        self.assertEqual(len(raw["events"]), 3)
        self.assertIsInstance(raw["people"][0]["embedding"], str)
        self.assertNotIn("path", raw)

        restored = _new_db("restored_db")
        stats = import_backup(restored, target)
        self.assertEqual(
            (stats.added_people, stats.skipped_people, stats.added_events, stats.skipped_events),
            (2, 0, 3, 0),
        )
        self.assertEqual(restored.count_people(), 2)
        person = restored.person_by_phone("0912345678")
        self.assertEqual(person.full_name, "Nguyễn Văn An")
        self.assertEqual(person.created_at, "2025-01-01T08:00:00+07:00")
        np.testing.assert_allclose(person.embedding, self.vec_a, rtol=1e-6, atol=1e-6)

        events = restored.list_events()
        self.assertEqual([e.action for e in events], ["recognize", "recognize", "register"])
        self.assertEqual(events[0].detail, "Không phát hiện khuôn mặt")
        self.assertEqual(events[1].api_status, "success")
        self.assertAlmostEqual(events[1].confidence, 0.9123, places=4)
        self.assertEqual(events[1].api_detail, "127.0.0.1:5088 · HTTP 200 · true")
        self.assertEqual(events[2].full_name, "Nguyễn Văn An")
        self.assertEqual([e.id for e in restored.list_api_events()], [events[1].id])

        # Nhập lại cùng tệp không tạo bản ghi trùng.
        again = import_backup(restored, target)
        self.assertEqual(
            (again.added_people, again.skipped_people, again.added_events, again.skipped_events),
            (0, 2, 0, 3),
        )
        self.assertEqual(restored.count_people(), 2)
        self.assertEqual(len(restored.list_events()), 3)

    def test_import_legacy_facegate_db(self):
        legacy = self.tmp / "facegate.db"
        vec_a, vec_b = _make_legacy_sqlite(legacy)
        people, events = read_legacy_database(legacy)
        self.assertEqual(len(people), 2)
        self.assertEqual(len(events), 2)
        np.testing.assert_allclose(people[0]["embedding"], vec_a, rtol=1e-6, atol=1e-6)

        target = _new_db("legacy_target")
        stats = import_legacy_database(target, legacy)
        self.assertEqual(
            (stats.added_people, stats.skipped_people, stats.added_events, stats.skipped_events),
            (2, 0, 2, 0),
        )
        self.assertEqual(target.count_people(), 2)
        self.assertEqual(target.person_by_phone("0912345678").created_at, "2025-01-01T08:00:00+07:00")
        self.assertEqual(target.person_by_phone("0987654321").full_name, "Trần Thị Bích")
        np.testing.assert_allclose(
            target.person_by_phone("0987654321").embedding, vec_b, rtol=1e-6, atol=1e-6
        )
        events_out = target.list_events()
        self.assertEqual(len(events_out), 2)
        self.assertEqual(events_out[0].api_status, "success")
        self.assertEqual(events_out[0].confidence, 0.9123)
        self.assertEqual(events_out[0].api_detail, "127.0.0.1:5088 · HTTP 200 · true")

        # Nhập lại vẫn an toàn (không nhân đôi dữ liệu).
        again = import_legacy_database(target, legacy)
        self.assertEqual(again.added_people, 0)
        self.assertEqual(again.skipped_people, 2)
        self.assertEqual(again.added_events, 0)
        self.assertEqual(again.skipped_events, 2)
        self.assertEqual(target.count_people(), 2)
        self.assertEqual(len(target.list_events()), 2)

    def test_import_legacy_handles_wal_and_skips_zero_dim(self):
        legacy = self.tmp / "wal.db"
        _make_legacy_sqlite(legacy)
        conn = sqlite3.connect(str(legacy))
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                "INSERT INTO people (full_name, phone, created_at, embedding, embedding_dim) VALUES (?, ?, ?, ?, ?)",
                ("Rỗng", "0900000000", "2025-01-05T00:00:00+07:00", b"", 0),
            )
            conn.commit()
        finally:
            conn.close()
        people, events = read_legacy_database(legacy)
        self.assertEqual(len(people), 2)
        self.assertEqual(len(events), 2)

    def test_import_data_file_detects_json_and_sqlite(self):
        source = self._seed_db()
        backup_file = export_backup(source, self.tmp / "backup.json")
        legacy = self.tmp / "facegate.db"
        _make_legacy_sqlite(legacy)

        db_backup = _new_db("backup_detect")
        stats = import_data_file(db_backup, backup_file)
        self.assertEqual(stats.added_people, 2)
        self.assertEqual(stats.added_events, 3)

        db_legacy = _new_db("legacy_detect")
        stats = import_data_file(db_legacy, legacy)
        self.assertEqual(stats.added_people, 2)
        self.assertEqual(stats.added_events, 2)

        junk = self.tmp / "junk.txt"
        junk.write_text("hello world", encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            import_data_file(db_legacy, junk)
        self.assertIn("không phải", str(ctx.exception).lower())

    def test_invalid_backup_is_rejected_before_writing(self):
        target = _new_db("invalid_target")
        valid_person = {
            "full_name": "Nguyễn Văn An",
            "phone": "0912345678",
            "created_at": "2025-01-01T08:00:00+07:00",
            "embedding": encode_embedding(self.vec_a),
        }
        cases = [
            {"format": "other", "version": 1, "people": [], "events": []},
            {"format": BACKUP_FORMAT, "version": 99, "people": [], "events": []},
            {"format": BACKUP_FORMAT, "version": 1, "people": [valid_person, {"full_name": "X"}], "events": []},
            {"format": BACKUP_FORMAT, "version": 1, "people": [], "events": [{"action": "x"}]},
        ]
        for index, payload in enumerate(cases):
            with self.subTest(index=index):
                path = self.tmp / f"bad-{index}.json"
                path.write_text(json.dumps(payload), encoding="utf-8")
                with self.assertRaises(ValueError):
                    import_backup(target, path)
                self.assertEqual(target.count_people(), 0)
                self.assertEqual(target.list_events(), [])

        bad_json = self.tmp / "bad.json"
        bad_json.write_text("{ nope", encoding="utf-8")
        with self.assertRaises(ValueError):
            import_backup(target, bad_json)
        with self.assertRaises(ValueError):
            import_backup(target, self.tmp / "missing.json")

    def test_legacy_invalid_file_is_rejected(self):
        bad = self.tmp / "not.db"
        bad.write_text("not sqlite", encoding="utf-8")
        with self.assertRaises(ValueError):
            read_legacy_database(bad)
        with self.assertRaises(ValueError):
            read_legacy_database(self.tmp / "missing.db")
        # SQLite hợp lệ nhưng thiếu bảng people.
        empty = self.tmp / "empty.db"
        conn = sqlite3.connect(str(empty))
        conn.execute("CREATE TABLE other (x INTEGER)")
        conn.commit()
        conn.close()
        with self.assertRaises(ValueError) as ctx:
            read_legacy_database(empty)
        self.assertIn("people", str(ctx.exception))

    def test_resolve_backup_dir_defaults_and_relative_paths(self):
        self.assertEqual(resolve_backup_dir("", self.tmp), self.tmp.absolute())
        self.assertEqual(resolve_backup_dir("  ", self.tmp), self.tmp.absolute())
        self.assertEqual(
            resolve_backup_dir("backups/usb", self.tmp), (self.tmp / "backups" / "usb").absolute()
        )
        absolute = self.tmp / "abs"
        self.assertEqual(resolve_backup_dir(str(absolute), self.tmp), absolute.absolute())

    def test_export_rejects_directory_and_names_unique_files(self):
        source = self._seed_db()
        with self.assertRaises(ValueError):
            export_backup(source, self.tmp)
        self.assertEqual(default_backup_filename(datetime(2026, 12, 30, 8, 5, 6)), "facegate-backup-20261230-080506.json")
        first = next_backup_path(self.tmp, datetime(2026, 12, 30, 8, 5, 6))
        self.assertEqual(first.name, "facegate-backup-20261230-080506.json")
        first.write_text("{}", encoding="utf-8")
        second = next_backup_path(self.tmp, datetime(2026, 12, 30, 8, 5, 6))
        self.assertEqual(second.name, "facegate-backup-20261230-080506-2.json")


if __name__ == "__main__":
    unittest.main()
