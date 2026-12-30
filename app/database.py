"""Lưu trữ trên MongoDB Atlas (thay thế hoàn toàn SQLite cục bộ).

Collection `people` : hồ sơ người dùng + vector đặc trưng khuôn mặt SFace
                      (128 chiều, float32, đã chuẩn hoá L2) lưu dạng BSON
                      binary. KHÔNG lưu ảnh gốc.
Collection `events` : nhật ký đăng ký / nhận diện / kết quả gửi API.

Mỗi bản ghi dùng khóa chính `_id` kiểu ObjectId do MongoDB tự sinh (không dùng
bộ đếm số nguyên thủ công). Ứng dụng chỉ giữ dạng chuỗi hex 24 ký tự của
ObjectId để hiển thị/xóa/cập nhật.

Client pymongo an toàn khi gọi từ nhiều thread (worker camera, worker gửi API,
UI thread). Nếu chưa cấu hình hoặc không kết nối được Atlas, các thao tác ném
``DatabaseUnavailableError`` để giao diện hiển thị thông báo thay vì làm sập
ứng dụng.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from app.config import MONGODB_DATABASE, mongodb_database_error
from app.utils import iso_now

API_EVENT_STATUSES = ("pending", "success", "rejected", "failed")


class DuplicatePhoneError(Exception):
    """Số điện thoại đã được đăng ký."""

    def __init__(self, existing_name: str):
        self.existing_name = existing_name
        super().__init__(f"Số điện thoại này đã được đăng ký cho {existing_name}.")


class DatabaseUnavailableError(Exception):
    """Chưa cấu hình hoặc không kết nối được MongoDB Atlas."""


@dataclass
class Person:
    id: str  # ObjectId dạng chuỗi hex 24 ký tự
    full_name: str
    phone: str
    created_at: str
    embedding: np.ndarray  # shape (128,), float32, L2-normalized


@dataclass
class Event:
    id: str  # ObjectId dạng chuỗi hex 24 ký tự
    created_at: str
    action: str            # "register" | "recognize"
    result: str            # "success" | "error"
    full_name: str | None
    phone: str | None
    confidence: float | None
    api_status: str | None     # "pending" | "success" | "rejected" | "failed" | "skipped" | None
    api_detail: str | None
    detail: str | None


def _encode_embedding(embedding: np.ndarray) -> bytes:
    vector = np.asarray(embedding, dtype="<f4").reshape(-1).copy()
    return vector.tobytes()


def _decode_embedding(value: Any) -> np.ndarray:
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if not raw or len(raw) % 4 != 0:
            raise ValueError("Dữ liệu vector đặc trưng không hợp lệ.")
        return np.frombuffer(raw, dtype="<f4").astype(np.float32, copy=True)
    if isinstance(value, (list, tuple)):
        return np.asarray(value, dtype=np.float32).reshape(-1).copy()
    raise ValueError("Dữ liệu vector đặc trưng không hợp lệ.")


class Database:
    """Truy cập dữ liệu FaceGate trên MongoDB Atlas."""

    def __init__(
        self,
        uri: str = "",
        database: str = MONGODB_DATABASE,
        *,
        client: Any | None = None,
    ):
        self.uri = str(uri or "").strip()
        self.database_name = str(database or "").strip() or MONGODB_DATABASE
        self._client = None
        self._owns_client = client is None
        self._config_error: str | None = None
        self._indexes_ready = False
        self._index_lock = threading.Lock()

        db_error = mongodb_database_error(self.database_name)
        if db_error is not None:
            self._config_error = db_error
            return

        if client is not None:
            self._client = client
            return

        if not self.uri:
            self._config_error = (
                "Chưa cấu hình MongoDB Atlas. Vui lòng đăng nhập admin, mở Cài đặt, "
                "nhập chuỗi kết nối MongoDB Atlas rồi bấm Lưu cài đặt."
            )
            return

        try:
            from pymongo import MongoClient

            self._client = MongoClient(
                self.uri,
                serverSelectionTimeoutMS=4000,
                connectTimeoutMS=4000,
                socketTimeoutMS=10000,
                appname="FaceGate",
            )
        except Exception as exc:  # noqa: BLE001 - URI sai không được làm sập ứng dụng
            self._config_error = f"Chuỗi kết nối MongoDB không hợp lệ: {exc}"

    # ------------------------------------------------------------ connection
    def _require_client(self):
        if self._config_error is not None:
            raise DatabaseUnavailableError(self._config_error)
        if self._client is None:
            raise DatabaseUnavailableError("Chưa cấu hình MongoDB Atlas.")
        return self._client

    def _ensure_indexes(self) -> None:
        if self._indexes_ready:
            return
        with self._index_lock:
            if self._indexes_ready:
                return
            client = self._require_client()
            db = client[self.database_name]
            db["people"].create_index("phone", unique=True, name="uniq_phone")
            db["events"].create_index("dedupe_key", name="idx_events_dedupe", sparse=True)
            self._indexes_ready = True

    def _db(self):
        client = self._require_client()
        self._ensure_indexes()
        return client[self.database_name]

    def ping(self) -> bool:
        """Kiểm tra kết nối tới MongoDB Atlas; ném DatabaseUnavailableError nếu lỗi."""
        client = self._require_client()
        try:
            client.admin.command("ping")
        except Exception as exc:  # noqa: BLE001
            raise DatabaseUnavailableError(
                f"Không kết nối được MongoDB Atlas: {exc}"
            ) from exc
        return True

    def close(self) -> None:
        client = self._client
        self._client = None
        self._indexes_ready = False
        if self._owns_client and client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _object_id(value: Any) -> ObjectId | None:
        """Chuyển id dạng chuỗi/ObjectId sang ObjectId; trả None nếu không hợp lệ."""
        if isinstance(value, ObjectId):
            return value
        if isinstance(value, str) and ObjectId.is_valid(value):
            return ObjectId(value)
        return None

    # ------------------------------------------------------------------ people
    def add_person(
        self,
        full_name: str,
        phone: str,
        embedding: np.ndarray,
        *,
        created_at: str | None = None,
    ) -> Person:
        vector = np.asarray(embedding, dtype=np.float32).reshape(-1).copy()
        if vector.size == 0:
            raise ValueError("Embedding rỗng.")
        db = self._db()
        created = created_at or iso_now()
        doc = {
            "full_name": full_name,
            "phone": phone,
            "created_at": created,
            "embedding": _encode_embedding(vector),
            "embedding_dim": int(vector.size),
        }
        try:
            result = db["people"].insert_one(doc)
        except DuplicateKeyError as exc:
            existing = db["people"].find_one({"phone": phone}, {"full_name": 1})
            existing_name = (existing or {}).get("full_name") or "người khác"
            raise DuplicatePhoneError(existing_name) from exc
        return Person(str(result.inserted_id), full_name, phone, created, vector)

    @staticmethod
    def _doc_to_person(doc: dict[str, Any]) -> Person:
        return Person(
            id=str(doc["_id"]),
            full_name=str(doc["full_name"]),
            phone=str(doc["phone"]),
            created_at=str(doc.get("created_at") or ""),
            embedding=_decode_embedding(doc.get("embedding")),
        )

    def person_by_phone(self, phone: str) -> Person | None:
        db = self._db()
        doc = db["people"].find_one({"phone": phone})
        return self._doc_to_person(doc) if doc else None

    def list_people(self) -> list[Person]:
        db = self._db()
        cursor = db["people"].find({"embedding_dim": {"$gt": 0}}).sort("_id", DESCENDING)
        return [self._doc_to_person(doc) for doc in cursor]

    def count_people(self) -> int:
        db = self._db()
        return int(db["people"].count_documents({}))

    def delete_person(self, person_id: str) -> bool:
        oid = self._object_id(person_id)
        if oid is None:
            return False
        db = self._db()
        result = db["people"].delete_one({"_id": oid})
        return bool(result.deleted_count > 0)

    # ------------------------------------------------------------------ events
    def add_event(
        self,
        action: str,
        result: str,
        full_name: str | None = None,
        phone: str | None = None,
        confidence: float | None = None,
        api_status: str | None = None,
        api_detail: str | None = None,
        detail: str | None = None,
        created_at: str | None = None,
        *,
        dedupe_key: str | None = None,
    ) -> str:
        db = self._db()
        doc: dict[str, Any] = {
            "created_at": created_at or iso_now(),
            "action": action,
            "result": result,
            "full_name": full_name,
            "phone": phone,
            "confidence": None if confidence is None else float(confidence),
            "api_status": api_status,
            "api_detail": api_detail,
            "detail": detail,
        }
        if dedupe_key:
            doc["dedupe_key"] = dedupe_key
        result_obj = db["events"].insert_one(doc)
        return str(result_obj.inserted_id)

    def event_exists(self, dedupe_key: str) -> bool:
        db = self._db()
        return db["events"].find_one({"dedupe_key": dedupe_key}, {"_id": 1}) is not None

    def update_event_api(
        self,
        event_id: str,
        status: str,
        detail: str | None = None,
        *,
        result: str | None = None,
        event_detail: str | None = None,
    ) -> None:
        """Cập nhật kết quả gọi Auth API; có thể cập nhật luôn kết quả/chi tiết sự kiện."""
        oid = self._object_id(event_id)
        if oid is None:
            return
        fields: dict[str, Any] = {"api_status": status, "api_detail": detail}
        if result is not None:
            fields["result"] = result
        if event_detail is not None:
            fields["detail"] = event_detail
        db = self._db()
        db["events"].update_one({"_id": oid}, {"$set": fields})

    @staticmethod
    def _doc_to_event(doc: dict[str, Any]) -> Event:
        return Event(
            id=str(doc["_id"]),
            created_at=str(doc.get("created_at") or ""),
            action=str(doc.get("action") or ""),
            result=str(doc.get("result") or ""),
            full_name=doc.get("full_name"),
            phone=doc.get("phone"),
            confidence=doc.get("confidence"),
            api_status=doc.get("api_status"),
            api_detail=doc.get("api_detail"),
            detail=doc.get("detail"),
        )

    def _events_query(self, query: dict[str, Any], limit: int | None) -> list[Event]:
        if limit is not None and int(limit) <= 0:
            return []
        db = self._db()
        cursor = db["events"].find(query).sort("_id", DESCENDING)
        if limit is not None:
            cursor = cursor.limit(int(limit))
        return [self._doc_to_event(doc) for doc in cursor]

    def list_events(self, limit: int | None = 200) -> list[Event]:
        return self._events_query({}, limit)

    def list_api_events(self, limit: int | None = 200) -> list[Event]:
        """Các sự kiện có gọi Auth API (bỏ qua sự kiện không gọi API)."""
        return self._events_query({"api_status": {"$in": list(API_EVENT_STATUSES)}}, limit)

    def clear_events(self) -> None:
        """Xóa cứng (vĩnh viễn) toàn bộ sự kiện khỏi collection ``events``."""
        db = self._db()
        db["events"].delete_many({})
