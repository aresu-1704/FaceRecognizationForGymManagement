"""Cấu hình ứng dụng (``config.json`` trong thư mục dữ liệu).

Auth API cùng máy (GymManagement Auth API) được tự động dò cổng
``127.0.0.1:5088`` → ``5089..5098`` trong ``app/api_client.py``; không có cấu
hình URL/header/timeout thủ công. Các giá trị dưới đây là mặc định khi chưa có
``config.json`` hoặc khi file thiếu trường; tab **Cài đặt** (chỉ admin) có thể
đổi camera, thời gian mở camera, ngưỡng khớp, màn hình phụ và thư mục lưu dữ
liệu sinh trắc (``storage_dir``).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
#  Camera & nhận diện (có thể chỉnh trong tab Cài đặt)
# ---------------------------------------------------------------------------
CAMERA_INDEX = 0                  # 0 = webcam mặc định, 1, 2... nếu có nhiều camera
RECOGNITION_WINDOW_SEC = 10.0     # Mở camera tối đa bao nhiêu giây khi có tín hiệu
MATCH_THRESHOLD = 0.363           # Ngưỡng cosine SFace (khuyến nghị của model: 0.363)
SECONDARY_SCREEN = ""             # Tên màn hình phụ hiển thị camera ("" = tắt); chọn trong tab Cài đặt
STORAGE_DIR = ""                  # "" = thư mục dữ liệu mặc định; đặt trong tab Cài đặt

# ---------------------------------------------------------------------------
#  Tham số kỹ thuật (thường không cần đổi)
# ---------------------------------------------------------------------------
DETECT_SCORE_THRESHOLD = 0.85     # Ngưỡng tin cậy của YuNet
DETECT_NMS_THRESHOLD = 0.3
DETECT_TOP_K = 5000
REGISTER_MIN_FACE_WIDTH = 120     # Khuôn mặt phải rộng tối thiểu (px) mới cho đăng ký
REGISTER_STABLE_FRAMES = 6        # Số frame liên tiếp ổn định mới chốt đăng ký
RECOGNITION_CONFIRM_FRAMES = 2    # Số frame liên tiếp khớp cùng 1 người mới xác nhận
CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720
DISPLAY_MAX_WIDTH = 960           # Giảm kích thước ảnh gửi lên UI cho mượt

YUNET_MODEL = "face_detection_yunet_2023mar.onnx"
SFACE_MODEL = "face_recognition_sface_2021dec.onnx"


@dataclass
class AppConfig:
    camera_index: int = CAMERA_INDEX
    recognition_window_sec: float = RECOGNITION_WINDOW_SEC
    match_threshold: float = MATCH_THRESHOLD
    secondary_screen: str = SECONDARY_SCREEN
    storage_dir: str = STORAGE_DIR

    def normalized(self) -> "AppConfig":
        """Trả về bản sao đã chuẩn hoá kiểu dữ liệu và giới hạn hợp lệ.

        Các trường cũ (``api_url``, ``api_headers``, ``api_timeout_sec``) trong
        ``config.json`` được bỏ qua; lần ghi kế tiếp sẽ tự loại bỏ chúng.
        """
        try:
            window = float(self.recognition_window_sec)
        except (TypeError, ValueError):
            window = RECOGNITION_WINDOW_SEC
        try:
            threshold = float(self.match_threshold)
        except (TypeError, ValueError):
            threshold = MATCH_THRESHOLD
        try:
            camera_index = int(self.camera_index)
        except (TypeError, ValueError):
            camera_index = CAMERA_INDEX
        return AppConfig(
            camera_index=min(10, max(0, camera_index)),
            recognition_window_sec=min(60.0, max(3.0, window)),
            match_threshold=min(0.95, max(0.10, threshold)),
            secondary_screen=str(self.secondary_screen or "").strip(),
            storage_dir=str(self.storage_dir or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: Any) -> "AppConfig":
        cfg = cls()
        if not isinstance(data, dict):
            return cfg.normalized()
        for f in fields(cls):
            if f.name in data:
                setattr(cfg, f.name, data[f.name])
        return cfg.normalized()


def default_config() -> AppConfig:
    return AppConfig().normalized()


def load_config(path: Path) -> AppConfig:
    """Đọc config.json; nếu chưa có hoặc lỗi thì dùng giá trị mặc định trong code."""
    if not path.exists():
        return default_config()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default_config()
    return AppConfig.from_dict(data)


def save_config(path: Path, config: AppConfig) -> None:
    """Ghi config.json an toàn (ghi file tạm rồi thay thế)."""
    cfg = config.normalized()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def validate_config_form(
    camera_index: int,
    window_sec: float,
    threshold: float,
    secondary_screen: str = "",
    storage_dir: str = "",
) -> tuple[AppConfig | None, str | None]:
    """Kiểm tra dữ liệu từ form Cài đặt. Trả về (config, lỗi)."""
    try:
        cfg = AppConfig(
            camera_index=int(camera_index),
            recognition_window_sec=float(window_sec),
            match_threshold=float(threshold),
            secondary_screen=secondary_screen or "",
            storage_dir=storage_dir or "",
        ).normalized()
    except (TypeError, ValueError):
        return None, "Giá trị cài đặt không hợp lệ."
    return cfg, None
