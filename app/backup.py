"""Sao lưu / nhập dữ liệu FaceGate.

- Bản sao lưu: tệp JSON (``facegate-backup-*.json``) chứa toàn bộ người dùng
  (kèm vector đặc trưng SFace dạng base64 float32 little-endian) và nhật ký.
- Nhập bản sao lưu: gộp vào MongoDB Atlas, bỏ qua người trùng SĐT và sự kiện
  đã có (theo khóa chống trùng) nên có thể nhập lại nhiều lần an toàn.
- Nhập từ máy cũ: đọc trực tiếp tệp SQLite ``facegate.db`` của bản FaceGate
  cũ (chỉ đọc, không sửa tệp cũ) rồi ghi vào MongoDB Atlas.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.database import Database, DuplicatePhoneError, Event, Person
from app.utils import iso_now

BACKUP_FORMAT = "facegate-backup"
BACKUP_VERSION = 1
BACKUP_SUFFIX = ".json"
SQLITE_HEADER = b"SQLite format 3\x00"


@dataclass
class ImportStats:
    added_people: int = 0
    skipped_people: int = 0
    added_events: int = 0
    skipped_events: int = 0

    def summary(self) -> str:
        parts = [f"Đã nhập {self.added_people} người dùng mới"]
        if self.skipped_people:
            parts.append(f"bỏ qua {self.skipped_people} người đã có")
        parts.append(f"thêm {self.added_events} sự kiện")
        if self.skipped_events:
            parts.append(f"bỏ qua {self.skipped_events} sự kiện đã có")
        return ", ".join(parts) + "."


def encode_embedding(embedding: np.ndarray) -> str:
    vector = np.asarray(embedding, dtype="<f4").reshape(-1)
    return base64.b64encode(vector.tobytes()).decode("ascii")


def decode_embedding(value: Any) -> np.ndarray:
    if isinstance(value, str):
        try:
            raw = base64.b64decode(value.encode("ascii"), validate=True)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("vector đặc trưng không phải base64 hợp lệ") from exc
        if not raw or len(raw) % 4 != 0:
            raise ValueError("vector đặc trưng rỗng hoặc sai kích thước")
        return np.frombuffer(raw, dtype="<f4").astype(np.float32, copy=True)
    if isinstance(value, (list, tuple)):
        if not value:
            raise ValueError("vector đặc trưng rỗng")
        try:
            return np.asarray(value, dtype=np.float32).reshape(-1).copy()
        except (TypeError, ValueError) as exc:
            raise ValueError("vector đặc trưng không hợp lệ") from exc
    raise ValueError("thiếu vector đặc trưng")


def _person_to_dict(person: Person) -> dict[str, Any]:
    return {
        "id": str(person.id),
        "full_name": person.full_name,
        "phone": person.phone,
        "created_at": person.created_at,
        "embedding": encode_embedding(person.embedding),
    }


def _event_to_dict(event: Event) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "created_at": event.created_at,
        "action": event.action,
        "result": event.result,
        "full_name": event.full_name,
        "phone": event.phone,
        "confidence": event.confidence,
        "api_status": event.api_status,
        "api_detail": event.api_detail,
        "detail": event.detail,
    }


def export_backup(db: Database, target: Path | str) -> Path:
    """Xuất toàn bộ người dùng + nhật ký từ MongoDB ra tệp JSON."""
    path = Path(target).expanduser()
    if path.exists() and path.is_dir():
        raise ValueError("Đường dẫn sao lưu phải là tệp, không phải thư mục.")
    people = sorted(db.list_people(), key=lambda item: item.id)
    events = sorted(db.list_events(limit=None), key=lambda item: item.id)
    payload = {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "exported_at": iso_now(),
        "source": {"storage": "mongodb", "database": db.database_name},
        "people": [_person_to_dict(person) for person in people],
        "events": [_event_to_dict(event) for event in events],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


def default_backup_filename(now: datetime | None = None) -> str:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"facegate-backup-{stamp}{BACKUP_SUFFIX}"


def resolve_backup_dir(configured: str, fallback: Path | str) -> Path:
    """Thư mục lưu bản sao lưu theo cấu hình (rỗng = thư mục dữ liệu mặc định).

    Đường dẫn tương đối được tính từ ``fallback``; không tạo thư mục ở đây.
    """
    text = str(configured or "").strip()
    base = Path(fallback).expanduser()
    if not text:
        return base.absolute()
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.absolute()


def next_backup_path(directory: Path | str, now: datetime | None = None) -> Path:
    """Tạo đường dẫn tệp sao lưu mới (không ghi đè tệp đã có)."""
    folder = Path(directory).expanduser()
    name = default_backup_filename(now)
    candidate = folder / name
    if not candidate.exists():
        return candidate
    stem = Path(name).stem
    index = 2
    while True:
        candidate = folder / f"{stem}-{index}{BACKUP_SUFFIX}"
        if not candidate.exists():
            return candidate
        index += 1


# ----------------------------------------------------------------- validation
def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} không hợp lệ")
    return value.strip()


def _optional_text(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{label} không hợp lệ")
    return value


def _parse_person_record(raw: Any, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"Người dùng thứ {index} không phải đối tượng hợp lệ")
    try:
        full_name = _require_text(raw.get("full_name"), "họ tên")
        phone = _require_text(raw.get("phone"), "số điện thoại")
        created_at = _require_text(raw.get("created_at"), "thời điểm tạo")
        embedding = decode_embedding(raw.get("embedding"))
        if embedding.size == 0:
            raise ValueError("vector đặc trưng rỗng")
    except ValueError as exc:
        raise ValueError(f"Người dùng thứ {index}: {exc}") from exc
    return {
        "full_name": full_name,
        "phone": phone,
        "created_at": created_at,
        "embedding": embedding,
    }


def _parse_event_record(raw: Any, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"Sự kiện thứ {index} không phải đối tượng hợp lệ")
    try:
        created_at = _require_text(raw.get("created_at"), "thời gian")
        action = _require_text(raw.get("action"), "hoạt động")
        result = _require_text(raw.get("result"), "kết quả")
        full_name = _optional_text(raw.get("full_name"), "họ tên")
        phone = _optional_text(raw.get("phone"), "số điện thoại")
        api_status = _optional_text(raw.get("api_status"), "trạng thái API")
        api_detail = _optional_text(raw.get("api_detail"), "chi tiết API")
        detail = _optional_text(raw.get("detail"), "chi tiết")
        confidence_raw = raw.get("confidence")
        if confidence_raw is None:
            confidence = None
        elif isinstance(confidence_raw, bool):
            raise ValueError("độ khớp không hợp lệ")
        else:
            confidence = float(confidence_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Sự kiện thứ {index}: {exc}") from exc
    return {
        "created_at": created_at,
        "action": action,
        "result": result,
        "full_name": full_name,
        "phone": phone,
        "confidence": confidence,
        "api_status": api_status,
        "api_detail": api_detail,
        "detail": detail,
    }


def _event_dedupe_key(record: dict[str, Any]) -> str:
    canonical = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_backup_payload(data: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(data, dict) or data.get("format") != BACKUP_FORMAT:
        raise ValueError("Tệp không phải bản sao lưu FaceGate hợp lệ.")
    version = data.get("version")
    if version != BACKUP_VERSION:
        raise ValueError(f"Phiên bản bản sao lưu không được hỗ trợ: {version!r}.")
    people_raw = data.get("people")
    events_raw = data.get("events")
    if not isinstance(people_raw, list) or not isinstance(events_raw, list):
        raise ValueError("Bản sao lưu thiếu danh sách người dùng hoặc nhật ký.")
    people = [_parse_person_record(item, i + 1) for i, item in enumerate(people_raw)]
    events = [_parse_event_record(item, i + 1) for i, item in enumerate(events_raw)]
    return people, events


def _import_payload(
    db: Database,
    people: list[dict[str, Any]],
    events: list[dict[str, Any]],
) -> ImportStats:
    stats = ImportStats()
    for record in people:
        if db.person_by_phone(record["phone"]) is not None:
            stats.skipped_people += 1
            continue
        try:
            db.add_person(
                record["full_name"],
                record["phone"],
                record["embedding"],
                created_at=record["created_at"],
            )
        except DuplicatePhoneError:
            stats.skipped_people += 1
        else:
            stats.added_people += 1
    for record in events:
        key = _event_dedupe_key(record)
        if db.event_exists(key):
            stats.skipped_events += 1
            continue
        db.add_event(
            action=record["action"],
            result=record["result"],
            full_name=record["full_name"],
            phone=record["phone"],
            confidence=record["confidence"],
            api_status=record["api_status"],
            api_detail=record["api_detail"],
            detail=record["detail"],
            created_at=record["created_at"],
            dedupe_key=key,
        )
        stats.added_events += 1
    return stats


# -------------------------------------------------------------- backup import
def import_backup(db: Database, path: Path | str) -> ImportStats:
    """Nhập tệp sao lưu JSON vào MongoDB Atlas (gộp, không ghi đè người đã có)."""
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"Không tìm thấy tệp sao lưu: {source}")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"Không đọc được tệp sao lưu JSON: {exc}") from exc
    people, events = _parse_backup_payload(data)
    return _import_payload(db, people, events)


# --------------------------------------------------------------- legacy SQLite
def _read_legacy_sqlite(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        with path.open("rb") as handle:
            header = handle.read(len(SQLITE_HEADER))
    except OSError as exc:
        raise ValueError(f"Không đọc được tệp CSDL cũ: {exc}") from exc
    if header != SQLITE_HEADER:
        raise ValueError("Tệp không phải CSDL SQLite facegate.db của FaceGate cũ.")

    conn = sqlite3.connect(str(path))
    try:
        conn.row_factory = sqlite3.Row
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "people" not in tables:
            raise ValueError("CSDL cũ không có bảng people.")

        person_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(people)")
        }
        required_people = {"id", "full_name", "phone", "created_at", "embedding"}
        missing = sorted(required_people - person_columns)
        if missing:
            raise ValueError(
                "CSDL cũ thiếu cột trong bảng people: " + ", ".join(missing)
            )

        people: list[dict[str, Any]] = []
        for row in conn.execute("SELECT * FROM people ORDER BY id ASC"):
            if "embedding_dim" in row.keys():
                dim = row["embedding_dim"]
                if dim is not None and int(dim) <= 0:
                    continue
            embedding_raw = row["embedding"]
            if not isinstance(embedding_raw, (bytes, bytearray, memoryview)):
                raise ValueError(
                    f"Dữ liệu người dùng id={row['id']} thiếu vector đặc trưng."
                )
            raw_bytes = bytes(embedding_raw)
            if not raw_bytes or len(raw_bytes) % 4 != 0:
                raise ValueError(
                    f"Dữ liệu người dùng id={row['id']} có vector đặc trưng không hợp lệ."
                )
            embedding = np.frombuffer(raw_bytes, dtype="<f4").astype(np.float32, copy=True)
            people.append(
                {
                    "full_name": _require_text(row["full_name"], "họ tên"),
                    "phone": _require_text(row["phone"], "số điện thoại"),
                    "created_at": _require_text(row["created_at"], "thời điểm tạo"),
                    "embedding": embedding,
                }
            )

        events: list[dict[str, Any]] = []
        if "events" in tables:
            event_columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(events)")
            }
            required_events = {"created_at", "action", "result"}
            missing_events = sorted(required_events - event_columns)
            if missing_events:
                raise ValueError(
                    "CSDL cũ thiếu cột trong bảng events: "
                    + ", ".join(missing_events)
                )

            def value(row: sqlite3.Row, name: str) -> Any:
                return row[name] if name in row.keys() else None

            for row in conn.execute("SELECT * FROM events ORDER BY id ASC"):
                confidence_raw = value(row, "confidence")
                record = {
                    "created_at": _require_text(row["created_at"], "thời gian"),
                    "action": _require_text(row["action"], "hoạt động"),
                    "result": _require_text(row["result"], "kết quả"),
                    "full_name": value(row, "full_name"),
                    "phone": value(row, "phone"),
                    "confidence": (
                        None if confidence_raw is None else float(confidence_raw)
                    ),
                    "api_status": value(row, "api_status"),
                    "api_detail": value(row, "api_detail"),
                    "detail": value(row, "detail"),
                }
                events.append(record)
        return people, events
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Không đọc được CSDL cũ: {exc}") from exc
    finally:
        conn.close()


def read_legacy_database(path: Path | str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Đọc trước dữ liệu từ ``facegate.db`` cũ (dùng cho kiểm tra/test)."""
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"Không tìm thấy tệp CSDL cũ: {source}")
    return _read_legacy_sqlite(source)


def import_legacy_database(db: Database, path: Path | str) -> ImportStats:
    """Nhập người dùng + nhật ký từ ``facegate.db`` của FaceGate bản cũ."""
    people, events = read_legacy_database(path)
    return _import_payload(db, people, events)


def import_data_file(db: Database, path: Path | str) -> ImportStats:
    """Tự nhận dạng tệp sao lưu JSON hoặc CSDL SQLite facegate.db cũ."""
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"Không tìm thấy tệp: {source}")
    try:
        with source.open("rb") as handle:
            head = handle.read(64)
    except OSError as exc:
        raise ValueError(f"Không đọc được tệp: {exc}") from exc
    if head.startswith(SQLITE_HEADER):
        return import_legacy_database(db, source)
    if head.lstrip().startswith(b"{"):
        return import_backup(db, source)
    raise ValueError(
        "Tệp không phải bản sao lưu JSON hoặc CSDL facegate.db hợp lệ."
    )
