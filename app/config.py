"""Cấu hình ứng dụng (``config.json`` trong thư mục dữ liệu).

Auth API cùng máy (GymManagement Auth API) được tự động dò cổng
``127.0.0.1:5088`` → ``5089..5098`` trong ``app/api_client.py``; không có cấu
hình URL/header/timeout thủ công. Dữ liệu sinh trắc và nhật ký được lưu trên
MongoDB Atlas; các giá trị dưới đây là mặc định khi chưa có ``config.json``
hoặc khi file thiếu trường. Tab **Cài đặt** (chỉ admin) có thể đổi camera,
thời gian chờ khuôn mặt lạ, ngưỡng khớp, kết nối MongoDB Atlas và thư mục lưu
bản sao lưu.

Không còn tùy chọn thư mục lưu dữ liệu cục bộ (``storage_dir``); khóa cũ trong
``config.json`` được bỏ qua và tự loại bỏ khi ghi lại.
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
RECOGNITION_WINDOW_SEC = 10.0     # Thời gian chờ tối đa khi thấy khuôn mặt nhưng chưa khớp
MATCH_THRESHOLD = 0.363           # Ngưỡng cosine SFace (khuyến nghị của model: 0.363)

# ---------------------------------------------------------------------------
#  Lưu trữ MongoDB Atlas + sao lưu (có thể chỉnh trong tab Cài đặt)
# ---------------------------------------------------------------------------
MONGODB_URI = ""                  # Chuỗi kết nối Atlas, ví dụ mongodb+srv://...
MONGODB_DATABASE = "facegate"     # Tên cơ sở dữ liệu trên Atlas
BACKUP_DIR = ""                   # "" = thư mục dữ liệu mặc định của FaceGate

# ---------------------------------------------------------------------------
#  Tham số kỹ thuật (thường không cần đổi)
# ---------------------------------------------------------------------------
DETECT_SCORE_THRESHOLD = 0.85     # Ngưỡng tin cậy của YuNet
DETECT_NMS_THRESHOLD = 0.3
DETECT_TOP_K = 5000
REGISTER_MIN_FACE_WIDTH = 120     # Khuôn mặt phải rộng tối thiểu (px) mới cho đăng ký
REGISTER_STABLE_FRAMES = 6        # Số frame liên tiếp ổn định mới chốt đăng ký
RECOGNITION_CONFIRM_FRAMES = 2    # Số frame liên tiếp khớp cùng 1 người mới xác nhận
CAMERA_WIDTH = 640                # Đủ rõ để nhận diện, nhẹ hơn nhiều so với 1280×720
CAMERA_HEIGHT = 480
CAMERA_FPS = 15
DISPLAY_MAX_WIDTH = 640           # Giảm kích thước ảnh gửi lên UI cho mượt

# Chế độ tự động đánh thức theo chuyển động (máy cấu hình thấp như i5 thế hệ 4)
AUTO_MONITOR_FPS = 3.0            # Chỉ đọc ~3 frame/giây khi đang giám sát
MOTION_SAMPLE_WIDTH = 160         # Ảnh thu nhỏ để so sánh chuyển động
MOTION_SAMPLE_HEIGHT = 120
MOTION_PIXEL_DELTA = 18           # Chênh lệch mức xám tối thiểu giữa 2 frame
MOTION_CHANGED_RATIO = 0.005      # Tỉ lệ điểm ảnh thay đổi để coi là có chuyển động
AUTO_COOLDOWN_SEC = 2.0           # Nghỉ ngắn sau kết quả để không quét lặp cùng người
AUTO_NO_FACE_GRACE_SEC = 1.5      # Bóng đèn/tiếng động gây chuyển động: dừng quét nhanh nếu không có mặt

PREVIEW_FPS = 10.0                # Trang xem trước / đăng ký: không cần 30 fps
REGISTER_FPS = 10.0
RECOGNIZE_FPS = 8.0               # Chỉ detect tối đa ~8 lần/giây khi đã thức
OPENCV_THREADS = 2                # Tránh OpenCV chiếm hết nhân CPU trên i5 2 nhân/4 luồng

YUNET_MODEL = "face_detection_yunet_2023mar.onnx"
SFACE_MODEL = "face_recognition_sface_2021dec.onnx"

_INVALID_DATABASE_CHARS = set('/\\. "$*<>:|?')


def mongodb_database_error(name: str) -> str | None:
    """Trả về thông báo lỗi nếu tên cơ sở dữ liệu MongoDB không hợp lệ."""
    text = str(name or "").strip()
    if not text:
        return "Tên cơ sở dữ liệu MongoDB không được để trống."
    if len(text.encode("utf-8")) > 63:
        return "Tên cơ sở dữ liệu MongoDB tối đa 63 byte."
    if "\x00" in text or any(ch in _INVALID_DATABASE_CHARS for ch in text):
        return "Tên cơ sở dữ liệu MongoDB chứa ký tự không hợp lệ."
    return None


@dataclass
class AppConfig:
    camera_index: int = CAMERA_INDEX
    recognition_window_sec: float = RECOGNITION_WINDOW_SEC
    match_threshold: float = MATCH_THRESHOLD
    mongodb_uri: str = MONGODB_URI
    mongodb_database: str = MONGODB_DATABASE
    backup_dir: str = BACKUP_DIR

    def normalized(self) -> "AppConfig":
        """Trả về bản sao đã chuẩn hoá kiểu dữ liệu và giới hạn hợp lệ.

        Các trường cũ (``api_url``, ``api_headers``, ``api_timeout_sec``,
        ``secondary_screen``, ``storage_dir``) trong ``config.json`` được bỏ
        qua; lần ghi kế tiếp sẽ tự loại bỏ chúng.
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
        database = str(self.mongodb_database or "").strip()
        if mongodb_database_error(database) is not None:
            database = MONGODB_DATABASE
        return AppConfig(
            camera_index=min(10, max(0, camera_index)),
            recognition_window_sec=min(60.0, max(3.0, window)),
            match_threshold=min(0.95, max(0.10, threshold)),
            mongodb_uri=str(self.mongodb_uri or "").strip(),
            mongodb_database=database,
            backup_dir=str(self.backup_dir or "").strip(),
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
    mongodb_uri: str = "",
    mongodb_database: str = MONGODB_DATABASE,
    backup_dir: str = "",
) -> tuple[AppConfig | None, str | None]:
    """Kiểm tra dữ liệu từ form Cài đặt. Trả về (config, lỗi)."""
    try:
        camera = int(camera_index)
        window = float(window_sec)
        match = float(threshold)
    except (TypeError, ValueError):
        return None, "Giá trị cài đặt không hợp lệ."
    database = str(mongodb_database or "").strip()
    db_error = mongodb_database_error(database)
    if db_error is not None:
        return None, db_error
    cfg = AppConfig(
        camera_index=camera,
        recognition_window_sec=window,
        match_threshold=match,
        mongodb_uri=str(mongodb_uri or "").strip(),
        mongodb_database=database,
        backup_dir=str(backup_dir or "").strip(),
    ).normalized()
    return cfg, None
