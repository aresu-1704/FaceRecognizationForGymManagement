"""Lưu trữ cục bộ bằng SQLite (1 file duy nhất, không cần cài đặt gì thêm).

Bảng `people`  : hồ sơ người dùng + vector đặc trưng khuôn mặt SFace (128 chiều,
                 float32, đã chuẩn hoá L2) lưu dạng BLOB. KHÔNG lưu ảnh gốc.
Bảng `events`  : nhật ký đăng ký / nhận diện / kết quả gửi API.

Mỗi thao tác mở một kết nối riêng nên có thể gọi an toàn từ nhiều thread
(worker camera, worker gửi API, UI thread).
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np

from app.utils import iso_now


class DuplicatePhoneError(Exception):
    """Số điện thoại đã được đăng ký."""

    def __init__(self, existing_name: str):
        self.existing_name = existing_name
        super().__init__(f"Số điện thoại này đã được đăng ký cho {existing_name}.")


@dataclass
class Person:
    id: int
    full_name: str
    phone: str
    created_at: str
    embedding: np.ndarray  # shape (128,), float32, L2-normalized


@dataclass
class Event:
    id: int
    created_at: str
    action: str            # "register" | "recognize"
    result: str            # "success" | "error"
    full_name: str | None
    phone: str | None
    confidence: float | None
    api_status: str | None     # "pending" | "success" | "rejected" | "failed" | "skipped" | None
    api_detail: str | None
    detail: str | None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    phone         TEXT NOT NULL UNIQUE,
    created_at    TEXT NOT NULL,
    embedding     BLOB NOT NULL,
    embedding_dim INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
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

CREATE INDEX IF NOT EXISTS idx_events_created_at ON events (created_at);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Mở kết nối, tự commit/rollback và **luôn đóng** sau khi dùng.

        Đóng ngay là bắt buộc trên Windows để file CSDL không bị giữ khóa khi
        ứng dụng/test cần sao chép, đổi thư mục hoặc dọn file tạm.
        """
        conn = sqlite3.connect(self.path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------ people
    def add_person(self, full_name: str, phone: str, embedding: np.ndarray) -> Person:
        vector = np.asarray(embedding, dtype=np.float32).reshape(-1).copy()
        if vector.size == 0:
            raise ValueError("Embedding rỗng.")
        blob = vector.tobytes()
        created_at = iso_now()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO people (full_name, phone, created_at, embedding, embedding_dim) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (full_name, phone, created_at, blob, int(vector.size)),
                )
                person_id = int(cur.lastrowid)
        except sqlite3.IntegrityError as exc:
            with self._connect() as conn:
                row = conn.execute("SELECT full_name FROM people WHERE phone = ?", (phone,)).fetchone()
            existing = row["full_name"] if row else "người khác"
            raise DuplicatePhoneError(existing) from exc
        return Person(person_id, full_name, phone, created_at, vector)

    @staticmethod
    def _row_to_person(row: sqlite3.Row) -> Person:
        vector = np.frombuffer(row["embedding"], dtype=np.float32).copy()
        return Person(
            id=int(row["id"]),
            full_name=row["full_name"],
            phone=row["phone"],
            created_at=row["created_at"],
            embedding=vector,
        )

    def person_by_phone(self, phone: str) -> Person | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM people WHERE phone = ?", (phone,)).fetchone()
        return self._row_to_person(row) if row else None

    def list_people(self) -> list[Person]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM people ORDER BY id DESC").fetchall()
        return [self._row_to_person(row) for row in rows if row["embedding_dim"] > 0]

    def count_people(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM people").fetchone()
        return int(row["n"])

    def delete_person(self, person_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM people WHERE id = ?", (int(person_id),))
            return cur.rowcount > 0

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
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO events (created_at, action, result, full_name, phone, confidence, "
                "api_status, api_detail, detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    created_at or iso_now(),
                    action,
                    result,
                    full_name,
                    phone,
                    None if confidence is None else float(confidence),
                    api_status,
                    api_detail,
                    detail,
                ),
            )
            return int(cur.lastrowid)

    def update_event_api(
        self,
        event_id: int,
        status: str,
        detail: str | None = None,
        *,
        result: str | None = None,
        event_detail: str | None = None,
    ) -> None:
        """Cập nhật kết quả gọi Auth API; có thể cập nhật luôn kết quả/chi tiết sự kiện."""
        columns = ["api_status = ?", "api_detail = ?"]
        params: list[object] = [status, detail]
        if result is not None:
            columns.append("result = ?")
            params.append(result)
        if event_detail is not None:
            columns.append("detail = ?")
            params.append(event_detail)
        params.append(int(event_id))
        with self._connect() as conn:
            conn.execute(
                f"UPDATE events SET {', '.join(columns)} WHERE id = ?",
                params,
            )

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> Event:
        return Event(
            id=int(row["id"]),
            created_at=row["created_at"],
            action=row["action"],
            result=row["result"],
            full_name=row["full_name"],
            phone=row["phone"],
            confidence=row["confidence"],
            api_status=row["api_status"],
            api_detail=row["api_detail"],
            detail=row["detail"],
        )

    def list_events(self, limit: int = 200) -> list[Event]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [self._row_to_event(row) for row in rows]

    def list_api_events(self, limit: int = 200) -> list[Event]:
        """Các sự kiện có gọi Auth API (bỏ qua sự kiện không gọi API)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE api_status IN ('pending', 'success', 'rejected', 'failed') "
                "ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [self._row_to_event(row) for row in rows]

    def clear_events(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM events")


def copy_database(source: Path | str, target: Path | str) -> None:
    """Sao chép toàn bộ CSDL (kể cả dữ liệu đang nằm trong WAL) sang file mới.

    Dùng khi đổi thư mục lưu dữ liệu sinh trắc: dữ liệu hiện tại được mang
    theo sang thư mục mới thay vì bắt đầu lại từ CSDL trống.
    """
    target_path = Path(target)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(source))
    try:
        dst_conn = sqlite3.connect(str(target_path))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()
