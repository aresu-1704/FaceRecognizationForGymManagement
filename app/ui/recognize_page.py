"""Trang "Nhận diện": camera luôn mở liên tục, kết quả xác thực hiển thị bên dưới."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import ACCENT, DANGER, MUTED, SUCCESS
from app.ui.widgets import (
    Avatar,
    CameraView,
    Card,
    Pill,
    StatusDot,
    make_label,
    page_header,
)
from app.utils import format_percent, initials


class RecognizePage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._window_sec = 10.0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        outer.addWidget(page_header("Nhận diện khuôn mặt"))

        # --------------------------------------------------- Phía trên: camera
        self.camera = CameraView()
        self.camera.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.camera.setMinimumHeight(320)
        self._reset_camera_placeholder()

        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self.status_dot = StatusDot(MUTED)
        self.status_label = make_label("Đang mở camera…", "cameraStatus", wrap=True)
        self.mode_pill = Pill("Đang mở camera", "warn")
        status_row.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.mode_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        outer.addWidget(self.camera, 1)
        outer.addLayout(status_row)

        # ----------------------------------------------- Phía dưới: kết quả
        self.result_card = Card()
        self.result_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        r_lay = QVBoxLayout(self.result_card)
        r_lay.setContentsMargins(18, 14, 18, 14)
        r_lay.setSpacing(10)

        r_head = QHBoxLayout()
        r_head.addWidget(make_label("KẾT QUẢ", "section"))
        r_head.addStretch(1)
        self.result_pill = Pill("Chưa có", "muted")
        r_head.addWidget(self.result_pill)

        r_body = QHBoxLayout()
        r_body.setSpacing(12)
        self.result_avatar = Avatar(52)
        self.result_avatar.set("–", "idle")
        r_text = QVBoxLayout()
        r_text.setSpacing(3)
        self.result_title = make_label("Chưa có kết quả", "strong", wrap=True)
        self.result_sub = make_label("", "hint", wrap=True)
        self.result_meta = make_label("", "hintDim", wrap=True)
        r_text.addWidget(self.result_title)
        r_text.addWidget(self.result_sub)
        r_text.addWidget(self.result_meta)
        r_body.addWidget(self.result_avatar, 0, Qt.AlignmentFlag.AlignTop)
        r_body.addLayout(r_text, 1)

        r_lay.addLayout(r_head)
        r_lay.addLayout(r_body)
        r_lay.addStretch(1)
        outer.addWidget(self.result_card)

        self.set_window_seconds(self._window_sec)
        self.set_idle()

    # -------------------------------------------------------------- cấu hình
    def set_window_seconds(self, seconds: float) -> None:
        self._window_sec = float(seconds)
        self._reset_camera_placeholder()

    def _reset_camera_placeholder(self) -> None:
        self.camera.clear(
            "Đang mở camera…",
            "Camera luôn bật. Tự động nhận diện khi có người; nhấn F9 để quét ngay.",
        )

    # --------------------------------------------------------- trạng thái chung
    def _set_result_style(self, state: str) -> None:
        if state == "success":
            self.result_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #E8EEF9;")
        elif state == "error":
            self.result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #E8EEF9;")
        else:
            self.result_title.setStyleSheet("font-size: 15px; font-weight: 600; color: #C7D2E5;")

    def _set_status(self, text: str, color: str, dot_color: str = MUTED) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"font-size: 13px; color: {color};")
        self.status_dot.set_color(dot_color)

    def set_idle(self) -> None:
        """Camera đang giám sát chuyển động nhẹ, chưa chạy detect khuôn mặt."""
        self.mode_pill.set_state("Sẵn sàng", "muted")
        self.camera.set_badge("Camera đang hoạt động", ACCENT)
        self._set_status(
            "Camera đang hoạt động. Tự động nhận diện khi có người.",
            "#C7D2E5",
            MUTED,
        )

    def set_running(self) -> None:
        """Đang quét do phát hiện chuyển động hoặc người dùng nhấn F9."""
        self.mode_pill.set_state("Đang quét", "ok")
        self.camera.set_badge("Đang quét khuôn mặt", ACCENT)
        self._set_status("Đang quét khuôn mặt…", "#E8EEF9", SUCCESS)

    def set_camera_error(self, message: str) -> None:
        self.mode_pill.set_state("Lỗi camera", "error")
        self.camera.set_badge("Lỗi camera", DANGER)
        self._set_status(message, "#FDA4AF", DANGER)

    # -------------------------------------------------------------- nhận từ worker
    def set_status(self, text: str) -> None:
        if "Tự động nhận diện" in text or "Nhấn F9" in text:
            self._set_status(text, "#C7D2E5", MUTED)
        else:
            self._set_status(text, "#E8EEF9", ACCENT)

    def update_progress(self, remaining: float, window_sec: float) -> None:
        # Camera luôn mở nên không còn đếm ngược phiên quét; giữ hàm để tương thích.
        pass

    def set_result_pending(self, full_name: str, phone: str, confidence: float) -> None:
        """Đã nhận diện được khuôn mặt, đang chờ API xác thực."""
        self.camera.set_badge(None)
        self.result_avatar.set("…", "warn")
        self.result_title.setText("Đang xác thực…")
        self._set_result_style("idle")
        self.result_sub.setText(f"{full_name} · {phone}")
        self.result_sub.setStyleSheet("font-size: 13px; color: #C7D2E5;")
        self.result_meta.setText(f"Độ khớp khuôn mặt: {format_percent(confidence)}")
        self.result_pill.set_state("Đang xác thực", "warn")

    def set_result_success(self, full_name: str, phone: str, confidence: float) -> None:
        self.camera.set_badge("Camera đang hoạt động", ACCENT)
        self.result_avatar.set(initials(full_name), "ok")
        self.result_title.setText(full_name)
        self._set_result_style("success")
        self.result_sub.setText(phone)
        self.result_sub.setStyleSheet("font-size: 13px; color: #E8EEF9;")
        self.result_meta.setText(f"Độ khớp khuôn mặt: {format_percent(confidence)}")
        self.result_pill.set_state("Xác thực thành công", "ok")

    def set_result_error(self, title: str, detail: str, pill_text: str = "Thất bại") -> None:
        self.camera.set_badge("Camera đang hoạt động", ACCENT)
        self.result_avatar.set("!", "error")
        self.result_title.setText(title)
        self._set_result_style("error")
        self.result_sub.setText(detail)
        self.result_sub.setStyleSheet("font-size: 13px; color: #C7D2E5;")
        self.result_meta.setText("")
        self.result_pill.set_state(pill_text, "error")

    def set_result_unverified(self) -> None:
        """Auth API trả về ``false``: xác thực thất bại."""
        self.set_result_error("Xác thực thất bại", "", pill_text="Không hợp lệ")

    def set_result_api_error(self, detail: str) -> None:
        """Không gọi được Auth API / lỗi HTTP / phản hồi sai định dạng."""
        self.set_result_error("Không xác thực được", detail, pill_text="Lỗi")
