"""Kiểm tra và chuẩn hoá dữ liệu nhập (họ tên, số điện thoại)."""

from __future__ import annotations

import re

MAX_NAME_LENGTH = 100
_PHONE_RE = re.compile(r"^\+?\d{8,15}$")
_PHONE_STRIP = set(" \t.-()\u00a0")


class ValidationError(ValueError):
    """Lỗi dữ liệu nhập; message là tiếng Việt hiển thị trực tiếp cho người dùng."""


def clean_name(raw: str) -> str:
    return " ".join(str(raw or "").split())


def normalize_phone(raw: str) -> str:
    text = str(raw or "").strip()
    return "".join(ch for ch in text if ch not in _PHONE_STRIP)


def validate_person_input(name_raw: str, phone_raw: str) -> tuple[str, str]:
    """Trả về (họ tên, sđt) đã chuẩn hoá, hoặc raise ValidationError."""
    name = clean_name(name_raw)
    phone = normalize_phone(phone_raw)
    if not name:
        raise ValidationError("Vui lòng nhập họ và tên.")
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(f"Họ và tên tối đa {MAX_NAME_LENGTH} ký tự.")
    if not phone:
        raise ValidationError("Vui lòng nhập số điện thoại.")
    if not _PHONE_RE.match(phone):
        raise ValidationError("Số điện thoại không hợp lệ (8–15 chữ số, có thể bắt đầu bằng +).")
    return name, phone
