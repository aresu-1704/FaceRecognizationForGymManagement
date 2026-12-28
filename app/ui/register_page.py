"""Trang "Thêm người": nhập họ tên + SĐT, quét khuôn mặt 1 lần rồi lưu cục bộ."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import ACCENT, DANGER, MUTED, SUCCESS, WARNING
from app.ui.widgets import CameraView, Card, StatusDot, make_label, page_header


class RegisterPage(QWidget):
    start_requested = Signal(str, str)
    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(18)
        outer.addWidget(page_header("Thêm người mới"))

        root = QHBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(20)
        outer.addLayout(root, 1)

        # Cột trái: camera
        left = QVBoxLayout()
        left.setSpacing(10)
        self.camera = CameraView()
        self.camera.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._reset_camera_placeholder()

        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self.status_dot = StatusDot(MUTED)
        self.status_label = make_label("Đang mở camera…", "cameraStatus", wrap=True)
        status_row.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.status_label, 1)

        left.addWidget(self.camera, 1)
        left.addLayout(status_row)

        # Cột phải: form
        right_wrap = QWidget()
        right_wrap.setFixedWidth(360)
        right = QVBoxLayout(right_wrap)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(14)

        # Banner kết quả (thành công / lỗi)
        self.banner = QFrame()
        self.banner.setVisible(False)
        b_lay = QVBoxLayout(self.banner)
        b_lay.setContentsMargins(14, 11, 14, 11)
        self.banner_label = make_label("", "successText", wrap=True)
        self.banner_label.setStyleSheet("font-size: 12px; color: #6EE7B7;")
        b_lay.addWidget(self.banner_label)

        # Card form
        form_card = Card()
        f_lay = QVBoxLayout(form_card)
        f_lay.setContentsMargins(18, 16, 18, 18)
        f_lay.setSpacing(8)

        f_lay.addWidget(make_label("THÔNG TIN NGƯỜI MỚI", "section"))
        f_lay.addSpacing(4)

        f_lay.addWidget(make_label("HỌ VÀ TÊN", "fieldLabel"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Ví dụ: Nguyễn Văn An")
        self.name_edit.setMaxLength(100)
        self.name_edit.setClearButtonEnabled(True)
        f_lay.addWidget(self.name_edit)

        f_lay.addSpacing(4)
        f_lay.addWidget(make_label("SỐ ĐIỆN THOẠI", "fieldLabel"))
        self.phone_edit = QLineEdit()
        self.phone_edit.setPlaceholderText("Ví dụ: 0912345678")
        self.phone_edit.setMaxLength(20)
        self.phone_edit.setClearButtonEnabled(True)
        f_lay.addWidget(self.phone_edit)

        self.form_error = make_label("", "fieldError", wrap=True)
        self.form_error.setVisible(False)
        f_lay.addWidget(self.form_error)

        f_lay.addSpacing(4)
        self.start_btn = QPushButton("Bắt đầu quét khuôn mặt")
        self.start_btn.setObjectName("primary")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.setMinimumHeight(46)

        self.cancel_btn = QPushButton("Hủy quét")
        self.cancel_btn.setObjectName("dangerGhost")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setVisible(False)

        f_lay.addWidget(self.start_btn)
        f_lay.addWidget(self.cancel_btn)

        right.addWidget(self.banner)
        right.addWidget(form_card)
        right.addStretch(1)

        root.addLayout(left, 1)
        root.addWidget(right_wrap)

        # Sự kiện
        self.start_btn.clicked.connect(self._on_start)
        self.cancel_btn.clicked.connect(lambda: self.cancel_requested.emit())
        self.phone_edit.returnPressed.connect(self._on_start)
        self.name_edit.returnPressed.connect(lambda: self.phone_edit.setFocus())
        self.name_edit.textChanged.connect(self._on_text_changed)
        self.phone_edit.textChanged.connect(self._on_text_changed)

    # ---------------------------------------------------------------- internals
    def _on_start(self) -> None:
        if self.start_btn.isEnabled():
            self.clear_error()
            self.start_requested.emit(self.name_edit.text(), self.phone_edit.text())

    def _on_text_changed(self, _text: str) -> None:
        self.clear_error()

    def _reset_camera_placeholder(self) -> None:
        self.camera.clear(
            "Đang mở camera…",
            "Camera luôn bật sẵn sàng; nhập thông tin và bấm “Bắt đầu quét khuôn mặt”.",
        )

    def _set_status(self, text: str, color: str, dot_color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"font-size: 13px; color: {color};")
        self.status_dot.set_color(dot_color)

    # ------------------------------------------------------------------ banner
    def show_banner(self, text: str, kind: str = "success") -> None:
        if kind == "success":
            self.banner.setStyleSheet(
                "QFrame { background-color: rgba(52, 211, 153, 26); "
                "border: 1px solid rgba(52, 211, 153, 89); border-radius: 12px; }"
            )
            self.banner_label.setStyleSheet("font-size: 12px; color: #6EE7B7;")
            self.banner_label.setText(f"✓  {text}")
        else:
            self.banner.setStyleSheet(
                "QFrame { background-color: rgba(251, 113, 133, 26); "
                "border: 1px solid rgba(251, 113, 133, 89); border-radius: 12px; }"
            )
            self.banner_label.setStyleSheet("font-size: 12px; color: #FDA4AF;")
            self.banner_label.setText(text)
        self.banner.setVisible(True)

    def hide_banner(self) -> None:
        self.banner.setVisible(False)

    # ------------------------------------------------------------------ errors
    def set_error(self, message: str) -> None:
        self.form_error.setText(message)
        self.form_error.setVisible(True)

    def clear_error(self) -> None:
        self.form_error.setVisible(False)

    # --------------------------------------------------------------- form state
    def values(self) -> tuple[str, str]:
        return self.name_edit.text(), self.phone_edit.text()

    def set_scanning(self) -> None:
        self.hide_banner()
        self.clear_error()
        self.name_edit.setEnabled(False)
        self.phone_edit.setEnabled(False)
        self.start_btn.setEnabled(False)
        self.start_btn.setText("Đang quét khuôn mặt…")
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.camera.set_badge("Đang quét khuôn mặt", WARNING)
        self._set_status("Đang quét khuôn mặt…", "#C7D2E5", WARNING)

    def set_stopping(self) -> None:
        self.cancel_btn.setEnabled(False)
        self.camera.set_badge("Đang hủy quét…", MUTED)
        self._set_status("Đang hủy quét…", "#C7D2E5", MUTED)

    def set_status(self, text: str) -> None:
        self._set_status(text, "#E8EEF9", ACCENT)

    def _restore_controls(self) -> None:
        self.name_edit.setEnabled(True)
        self.phone_edit.setEnabled(True)
        self.start_btn.setEnabled(True)
        self.start_btn.setText("Bắt đầu quét khuôn mặt")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        self.camera.set_badge(None)

    def set_idle(self) -> None:
        self._restore_controls()
        self._set_status(
            "Camera đang hoạt động. Nhập thông tin và bấm “Bắt đầu quét khuôn mặt”.",
            "#C7D2E5",
            SUCCESS,
        )

    def set_preview_ready(self) -> None:
        """Camera xem trước đã sẵn sàng (chưa bắt đầu quét đăng ký)."""
        self.set_idle()

    def set_camera_error(self, message: str) -> None:
        """Camera không mở được trong lúc chỉ xem trước."""
        self._restore_controls()
        self.camera.set_badge("Lỗi camera", DANGER)
        self._set_status(message, "#FDA4AF", DANGER)

    def set_scan_success(self, full_name: str, phone: str) -> None:
        self._restore_controls()
        self.name_edit.clear()
        self.phone_edit.clear()
        self._set_status(
            "Camera đang hoạt động. Có thể nhập người tiếp theo.",
            "#C7D2E5",
            SUCCESS,
        )
        self.show_banner(f"Đã thêm {full_name} ({phone}) vào cơ sở dữ liệu.", "success")

    def set_scan_cancelled(self) -> None:
        self._restore_controls()
        self._set_status(
            "Đã hủy quét. Chưa có dữ liệu nào được lưu. Camera vẫn đang bật.",
            "#C7D2E5",
            SUCCESS,
        )

    def set_scan_error(self, message: str) -> None:
        self._restore_controls()
        self._set_status("Camera đang hoạt động.", "#C7D2E5", SUCCESS)
        self.show_banner(message, "error")
