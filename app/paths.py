"""Đường dẫn tài nguyên (model, icon) và thư mục dữ liệu người dùng.

- Khi chạy từ source: tài nguyên nằm trong <project>/assets.
- Khi chạy bản PyInstaller onefile: tài nguyên được giải nén vào sys._MEIPASS.
- Dữ liệu người dùng (SQLite, config.json) luôn nằm ngoài thư mục cài đặt để
  không bị mất khi cập nhật ứng dụng:

    Windows : %LOCALAPPDATA%\\FaceGate
    macOS   : ~/Library/Application Support/FaceGate
    Linux   : ~/.local/share/FaceGate

Có thể ghi đè bằng biến môi trường FACEGATE_DATA_DIR (dùng khi test/dev).
Thư mục lưu dữ liệu sinh trắc (file facegate.db) có thể đổi trong tab Cài đặt;
khi đó config.json vẫn nằm ở thư mục mặc định để luôn tìm thấy cấu hình.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "FaceGate"
DB_FILENAME = "facegate.db"
CONFIG_FILENAME = "config.json"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Thư mục gốc chứa tài nguyên chỉ đọc (assets/...)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Thư mục ghi được cho dữ liệu người dùng; tự tạo nếu chưa có."""
    override = os.environ.get("FACEGATE_DATA_DIR", "").strip()
    if override:
        path = Path(override).expanduser()
    elif sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
        path = Path(base) / APP_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
        path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path(base: Path | None = None) -> Path:
    """Đường dẫn CSDL sinh trắc. ``base`` là thư mục lưu dữ liệu (mặc định: data_dir())."""
    folder = base if base is not None else data_dir()
    return folder / DB_FILENAME


def config_path() -> Path:
    return data_dir() / CONFIG_FILENAME


def resolve_storage_dir(configured: str, fallback: Path) -> Path:
    """Thư mục lưu dữ liệu sinh trắc theo cấu hình (rỗng = thư mục mặc định).

    Đường dẫn tương đối được tính từ ``fallback``. Không tạo thư mục ở đây.
    """
    text = (configured or "").strip()
    if not text:
        return Path(fallback).expanduser().absolute()
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = Path(fallback).expanduser() / path
    return path.absolute()
