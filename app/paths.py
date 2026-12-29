"""Đường dẫn tài nguyên (model, icon) và thư mục cấu hình người dùng.

- Khi chạy từ source: tài nguyên nằm trong <project>/assets.
- Khi chạy bản PyInstaller onefile: tài nguyên được giải nén vào sys._MEIPASS.
- ``config.json`` (và log lỗi) luôn nằm ngoài thư mục cài đặt để không bị mất
  khi cập nhật ứng dụng:

    Windows : %LOCALAPPDATA%\\FaceGate
    macOS   : ~/Library/Application Support/FaceGate
    Linux   : ~/.local/share/FaceGate

Có thể ghi đè bằng biến môi trường FACEGATE_DATA_DIR (dùng khi test/dev).
Dữ liệu sinh trắc và nhật ký không còn lưu cục bộ trong thư mục này mà nằm
trên MongoDB Atlas; thư mục dữ liệu chỉ chứa cấu hình, log và bản sao lưu nếu
admin chọn để trống đường dẫn sao lưu.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "FaceGate"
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
    """Thư mục ghi được cho cấu hình người dùng; tự tạo nếu chưa có."""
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


def config_path() -> Path:
    return data_dir() / CONFIG_FILENAME
