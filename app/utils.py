"""Hàm tiện ích dùng chung (thời gian, hiển thị, chuỗi)."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime


def iso_now() -> str:
    """Thời điểm hiện tại dạng ISO 8601 kèm múi giờ địa phương."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def format_timestamp(iso_text: str | None) -> str:
    """Đổi chuỗi ISO thành 'dd/mm/YYYY HH:MM:SS' để hiển thị."""
    if not iso_text:
        return ""
    try:
        dt = datetime.fromisoformat(iso_text)
        return dt.strftime("%d/%m/%Y %H:%M:%S")
    except (ValueError, TypeError):
        return str(iso_text)


def format_percent(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def initials(full_name: str) -> str:
    """Chữ cái đại diện cho avatar: 'Nguyễn Văn An' -> 'VA'."""
    words = [w for w in re.split(r"\s+", full_name.strip()) if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:1].upper()
    return (words[-2][:1] + words[-1][:1]).upper()


def fold_text(text: str) -> str:
    """Bỏ dấu tiếng Việt + lower để tìm kiếm không phân biệt dấu."""
    normalized = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    stripped = stripped.replace("đ", "d").replace("Đ", "D")
    return stripped.casefold()


def api_status_text(status: str | None, detail: str | None = None) -> str:
    """Chuỗi hiển thị cho trạng thái gọi Auth API trong Nhật ký."""
    if not status:
        return "—"
    if status == "pending":
        return "Đang gọi…"
    if status == "success":
        return detail or "Hợp lệ"
    if status == "rejected":
        return f"Không hợp lệ: {detail}" if detail else "Không hợp lệ"
    if status == "failed":
        return f"Lỗi API: {detail}" if detail else "Lỗi API"
    if status == "skipped":
        return "Bỏ qua"
    return detail or status


def api_status_state(status: str | None) -> str:
    """Ánh xạ trạng thái API sang 'ok' / 'error' / 'warn' / 'muted' cho Pill."""
    if status == "success":
        return "ok"
    if status in ("failed", "rejected"):
        return "error"
    if status == "pending":
        return "warn"
    return "muted"
