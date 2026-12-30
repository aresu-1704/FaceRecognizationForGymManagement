import unittest

import mongomock
import numpy as np

from app.database import Database, DatabaseUnavailableError, DuplicatePhoneError


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.client = mongomock.MongoClient()
        self.db = Database("mongodb://localhost:27017", "facegate_test", client=self.client)
        self.vec_a = np.ones(128, dtype=np.float32) / np.sqrt(128)
        self.vec_b = np.zeros(128, dtype=np.float32)
        self.vec_b[0] = 1.0

    def test_add_list_delete_person(self):
        self.assertEqual(self.db.count_people(), 0)
        person = self.db.add_person("Nguyễn Văn An", "0912345678", self.vec_a)
        self.assertRegex(person.id, r"^[0-9a-f]{24}$")
        self.assertEqual(self.db.count_people(), 1)
        # MongoDB tự quản _id (ObjectId), không lưu trường id số nguyên/bộ đếm.
        raw_doc = self.client["facegate_test"]["people"].find_one({"phone": "0912345678"})
        self.assertEqual(str(raw_doc["_id"]), person.id)
        self.assertNotIn("id", raw_doc)
        self.assertNotIn("counters", self.client["facegate_test"].list_collection_names())

        loaded = self.db.person_by_phone("0912345678")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.full_name, "Nguyễn Văn An")
        self.assertEqual(loaded.embedding.shape, (128,))
        np.testing.assert_allclose(loaded.embedding, self.vec_a, rtol=1e-6, atol=1e-6)

        second = self.db.add_person("Trần Thị Bích", "0987654321", self.vec_b)
        people = self.db.list_people()
        self.assertEqual([p.id for p in people], [second.id, person.id])

        self.assertTrue(self.db.delete_person(person.id))
        self.assertFalse(self.db.delete_person("0" * 24))
        self.assertFalse(self.db.delete_person("không-phải-object-id"))
        self.assertEqual(self.db.count_people(), 1)
        self.assertIsNone(self.db.person_by_phone("0912345678"))

    def test_add_person_preserves_created_at_for_import(self):
        person = self.db.add_person(
            "Nguyễn Văn An", "0912345678", self.vec_a, created_at="2025-01-02T03:04:05+07:00"
        )
        self.assertEqual(person.created_at, "2025-01-02T03:04:05+07:00")
        self.assertEqual(
            self.db.person_by_phone("0912345678").created_at,
            "2025-01-02T03:04:05+07:00",
        )

    def test_duplicate_phone_raises_helpful_error(self):
        self.db.add_person("Nguyễn Văn An", "0912345678", self.vec_a)
        with self.assertRaises(DuplicatePhoneError) as ctx:
            self.db.add_person("Người Khác", "0912345678", self.vec_b)
        self.assertIn("Nguyễn Văn An", str(ctx.exception))
        self.assertEqual(self.db.count_people(), 1)

    def test_events_lifecycle(self):
        self.assertEqual(self.db.list_events(), [])
        reg_id = self.db.add_event("register", "success", "Nguyễn Văn An", "0912345678", detail="Đăng ký")
        rec_id = self.db.add_event(
            "recognize",
            "error",
            api_status="pending",
            detail="Không thấy mặt",
        )
        self.assertRegex(reg_id, r"^[0-9a-f]{24}$")
        self.assertRegex(rec_id, r"^[0-9a-f]{24}$")
        self.assertNotEqual(rec_id, reg_id)

        events = self.db.list_events()
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0].id, rec_id)
        self.assertEqual(events[0].action, "recognize")
        self.assertEqual(events[0].result, "error")
        self.assertIsNone(events[0].full_name)
        self.assertEqual(events[0].api_status, "pending")

        self.db.update_event_api(rec_id, "failed", "HTTP 500")
        updated = self.db.list_events()[0]
        self.assertEqual(updated.api_status, "failed")
        self.assertEqual(updated.api_detail, "HTTP 500")
        self.assertEqual(updated.result, "error")
        self.assertEqual(updated.detail, "Không thấy mặt")

        # Cập nhật kèm kết quả/chi tiết cuối cùng của lần xác thực.
        self.db.update_event_api(
            rec_id,
            "rejected",
            "127.0.0.1:5088 · HTTP 200 · false",
            result="error",
            event_detail="Không tìm thấy học viên hoặc gói đăng ký đã hết hạn.",
        )
        updated = self.db.list_events()[0]
        self.assertEqual(updated.api_status, "rejected")
        self.assertEqual(updated.api_detail, "127.0.0.1:5088 · HTTP 200 · false")
        self.assertEqual(updated.result, "error")
        self.assertIn("Không tìm thấy học viên", updated.detail)

        self.assertEqual(len(self.db.list_events(limit=1)), 1)
        self.assertEqual(self.db.list_events(limit=0), [])
        self.db.clear_events()
        self.assertEqual(self.db.list_events(), [])
        # Xóa cứng: tài liệu bị xóa hẳn khỏi collection events.
        self.assertEqual(
            self.client["facegate_test"]["events"].count_documents({}), 0
        )
        # ObjectId mới không trùng sự kiện cũ sau khi xóa nhật ký.
        next_id = self.db.add_event("recognize", "error", detail="Mới")
        self.assertRegex(next_id, r"^[0-9a-f]{24}$")
        self.assertNotEqual(next_id, rec_id)

    def test_list_api_events_only_returns_events_that_called_api(self):
        self.db.add_event("register", "success", "Nguyễn Văn An", "0912345678", detail="Đăng ký")
        self.db.add_event("recognize", "error", detail="Không phát hiện khuôn mặt")  # không gọi API
        self.db.add_event("recognize", "error", detail="Bỏ qua", api_status="skipped", api_detail="Không gọi")
        pending_id = self.db.add_event(
            "recognize", "success", "Nguyễn Văn An", "0912345678", api_status="pending", api_detail="Đang gọi…"
        )
        ok_id = self.db.add_event(
            "recognize", "success", "Nguyễn Văn An", "0912345678", api_status="success", api_detail="HTTP 200 · true"
        )
        rejected_id = self.db.add_event(
            "recognize", "error", "Nguyễn Văn An", "0912345678", api_status="rejected", api_detail="HTTP 200 · false"
        )
        failed_id = self.db.add_event(
            "recognize", "error", "Nguyễn Văn An", "0912345678", api_status="failed", api_detail="HTTP 500"
        )

        api_events = self.db.list_api_events()
        self.assertEqual(
            [event.id for event in api_events],
            [failed_id, rejected_id, ok_id, pending_id],
        )
        for event_id in (failed_id, rejected_id, ok_id, pending_id):
            self.assertRegex(event_id, r"^[0-9a-f]{24}$")
        self.assertTrue(all(event.api_status in ("pending", "success", "rejected", "failed") for event in api_events))
        self.assertEqual(len(self.db.list_api_events(limit=2)), 2)
        self.assertEqual(len(self.db.list_events()), 7)
        # Không làm thay đổi dữ liệu của các sự kiện khác
        self.assertEqual(self.db.list_api_events()[-1].api_detail, "Đang gọi…")

    def test_data_persists_across_instances_and_is_isolated_by_database_name(self):
        db1 = Database("mongodb://localhost", "persist_db", client=self.client)
        db1.add_person("Nguyễn Văn An", "0912345678", self.vec_a)
        db2 = Database("mongodb://localhost", "persist_db", client=self.client)
        self.assertEqual(db2.count_people(), 1)
        other = Database("mongodb://localhost", "other_db", client=self.client)
        self.assertEqual(other.count_people(), 0)

    def test_dedupe_key_detects_existing_event(self):
        self.assertFalse(self.db.event_exists("key-1"))
        self.db.add_event("recognize", "error", detail="X", dedupe_key="key-1")
        self.assertTrue(self.db.event_exists("key-1"))
        self.assertFalse(self.db.event_exists("key-2"))

    def test_unconfigured_and_invalid_database_raise_unavailable(self):
        unconfigured = Database("", "facegate")
        self.assertFalse(hasattr(unconfigured, "path"))
        for action in (
            lambda: unconfigured.list_people(),
            lambda: unconfigured.add_event("recognize", "error"),
            lambda: unconfigured.ping(),
        ):
            with self.assertRaises(DatabaseUnavailableError) as ctx:
                action()
            self.assertIn("Chưa cấu hình MongoDB Atlas", str(ctx.exception))

        bad_name = Database("mongodb://localhost", "bad/name")
        with self.assertRaises(DatabaseUnavailableError):
            bad_name.ping()


if __name__ == "__main__":
    unittest.main()
