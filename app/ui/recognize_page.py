"""Trang "Nhận diện": camera ở trên, kích hoạt + kết quả thành hàng ngang ở dưới."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.api_client import UNVERIFIED_MESSAGE
from app.ui.secondary_window import screen_key_display
from app.ui.theme import ACCENT, MUTED, WARNING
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
    trigger_requested = Signal()
    cancel_requested = Signal()
    secondary_screen_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._window_sec = 10.0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        # Tiêu đề + nút chọn màn hình phụ (luôn hiển thị, không cần đăng nhập admin)
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(12)
        header_row.addWidget(page_header("Nhận diện khuôn mặt"), 1)
        self.secondary_btn = QPushButton("Màn hình phụ: Tắt")
        self.secondary_btn.setObjectName("ghost")
        self.secondary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.secondary_btn.setToolTip("Chọn màn hình LCD để xuất khung camera và kết quả xác thực.")
        header_row.addWidget(self.secondary_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header_row)

        # --------------------------------------------------- Phía trên: camera
        self.camera = CameraView()
        self.camera.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.camera.setMinimumHeight(320)
        self._reset_camera_placeholder()

        self.progress = QProgressBar()
        self.progress.setObjectName("scanProgress")
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)

        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self.status_dot = StatusDot(MUTED)
        self.status_label = make_label("Sẵn sàng.", "cameraStatus", wrap=True)
        status_row.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.status_label, 1)

        outer.addWidget(self.camera, 1)
        outer.addWidget(self.progress)
        outer.addLayout(status_row)

        # ------------------------------ Phía dưới: kích hoạt + kết quả (hàng ngang)
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(16)

        # Card kích hoạt
        self.trigger_card = Card()
        self.trigger_card.setFixedWidth(320)
        t_lay = QVBoxLayout(self.trigger_card)
        t_lay.setContentsMargins(18, 14, 18, 14)
        t_lay.setSpacing(10)

        t_head = QHBoxLayout()
        t_head.addWidget(make_label("KÍCH HOẠT", "section"))
        t_head.addStretch(1)
        self.mode_pill = Pill("Sẵn sàng", "muted")
        t_head.addWidget(self.mode_pill)

        self.trigger_btn = QPushButton("Kích hoạt nhận diện")
        self.trigger_btn.setObjectName("primary")
        self.trigger_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.trigger_btn.setMinimumHeight(46)

        self.cancel_btn = QPushButton("Hủy phiên quét")
        self.cancel_btn.setObjectName("dangerGhost")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setVisible(False)

        t_lay.addLayout(t_head)
        t_lay.addWidget(self.trigger_btn)
        t_lay.addWidget(self.cancel_btn)
        t_lay.addStretch(1)

        # Card kết quả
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

        bottom_row.addWidget(self.trigger_card, 0)
        bottom_row.addWidget(self.result_card, 1)
        outer.addLayout(bottom_row)

        # ------------------------------------------------------------- tín hiệu
        self.trigger_btn.clicked.connect(lambda: self.trigger_requested.emit())
        self.cancel_btn.clicked.connect(lambda: self.cancel_requested.emit())
        self.secondary_btn.clicked.connect(lambda: self.secondary_screen_requested.emit())

        self.set_window_seconds(self._window_sec)
        self.set_secondary_screen_label("")

    # ----------------------------------------------------- màn hình phụ (nút)
    def set_secondary_screen_label(self, key: str) -> None:
        """Cập nhật nhãn nút màn hình phụ theo màn hình đang chọn."""
        name = screen_key_display(key)
        self.secondary_btn.setText(f"Màn hình phụ: {name}")
        if (key or "").strip():
            self.secondary_btn.setToolTip(
                f"Camera đang xuất ra {name}. Bấm để đổi hoặc tắt màn hình phụ."
            )
        else:
            self.secondary_btn.setToolTip(
                "Chưa bật màn hình phụ. Bấm để chọn màn hình LCD xuất camera."
            )

    # -------------------------------------------------------------- cấu hình
    def set_window_seconds(self, seconds: float) -> None:
        self._window_sec = float(seconds)
        self._reset_camera_placeholder()

    def _reset_camera_placeholder(self) -> None:
        self.camera.clear(
            "Camera đang tắt",
            f"Tối đa {self._window_sec:g} giây mỗi lần quét.",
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
        """Về trạng thái chờ (giữ nguyên kết quả gần nhất đang hiển thị)."""
        self.trigger_btn.setEnabled(True)
        self.trigger_btn.setText("Kích hoạt nhận diện")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        self.mode_pill.set_state("Sẵn sàng", "muted")
        self.progress.setVisible(False)
        self.progress.setValue(0)
        self.camera.set_badge(None)
        self._reset_camera_placeholder()
        self._set_status("Sẵn sàng.", "#C7D2E5", MUTED)

    def set_running(self) -> None:
        self.trigger_btn.setEnabled(False)
        self.trigger_btn.setText("Đang nhận diện…")
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.mode_pill.set_state("Đang quét", "warn")
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.camera.set_badge("Đang mở camera…", ACCENT)
        self._set_status("Đang mở camera…", "#C7D2E5", WARNING)

        # Kết quả: đang quét
        self.result_avatar.set("…", "warn")
        self.result_title.setText("Đang quét khuôn mặt…")
        self._set_result_style("idle")
        self.result_sub.setText("Giữ khuôn mặt trong khung hình.")
        self.result_sub.setStyleSheet("font-size: 13px; color: #C7D2E5;")
        self.result_meta.setText("")
        self.result_pill.set_state("Đang quét", "warn")

    def set_stopping(self) -> None:
        self.cancel_btn.setEnabled(False)
        self.camera.set_badge("Đang dừng camera…", MUTED)
        self._set_status("Đang dừng camera…", "#C7D2E5", MUTED)

    # -------------------------------------------------------------- nhận từ worker
    def set_status(self, text: str) -> None:
        self._set_status(text, "#E8EEF9", ACCENT)

    def update_progress(self, remaining: float, window_sec: float) -> None:
        window = max(0.1, float(window_sec))
        remaining = max(0.0, min(window, float(remaining)))
        elapsed = window - remaining
        self.progress.setValue(int(round(1000 * elapsed / window)))
        self.camera.set_badge(f"Đang nhận diện · {remaining:.1f}s", ACCENT)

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
        self.camera.set_badge(None)
        self.result_avatar.set(initials(full_name), "ok")
        self.result_title.setText(full_name)
        self._set_result_style("success")
        self.result_sub.setText(phone)
        self.result_sub.setStyleSheet("font-size: 13px; color: #E8EEF9;")
        self.result_meta.setText(f"Độ khớp khuôn mặt: {format_percent(confidence)}")
        self.result_pill.set_state("Xác thực thành công", "ok")

    def set_result_error(self, title: str, detail: str, pill_text: str = "Thất bại") -> None:
        self.camera.set_badge(None)
        self.result_avatar.set("!", "error")
        self.result_title.setText(title)
        self._set_result_style("error")
        self.result_sub.setText(detail)
        self.result_sub.setStyleSheet("font-size: 13px; color: #C7D2E5;")
        self.result_meta.setText("")
        self.result_pill.set_state(pill_text, "error")

    def set_result_unverified(self) -> None:
        """Auth API trả về ``false``: không tìm thấy học viên hoặc gói đã hết hạn."""
        self.set_result_error("Xác thực thất bại", UNVERIFIED_MESSAGE, pill_text="Không hợp lệ")

    def set_result_api_error(self, detail: str) -> None:
        """Không gọi được Auth API / lỗi HTTP / phản hồi sai định dạng."""
        self.set_result_error("Không xác thực được", detail, pill_text="Lỗi")

    def set_result_cancelled(self) -> None:
        self.camera.set_badge(None)
        self.result_avatar.set("–", "idle")
        self.result_title.setText("Đã hủy phiên quét")
        self._set_result_style("idle")
        self.result_sub.setText("Không có dữ liệu nào được gửi đi.")
        self.result_sub.setStyleSheet("font-size: 13px; color: #C7D2E5;")
        self.result_meta.setText("")
        self.result_pill.set_state("Đã hủy", "muted")
