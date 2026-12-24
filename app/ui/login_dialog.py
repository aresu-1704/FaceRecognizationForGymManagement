"""Hộp thoại đăng nhập quản trị viên."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.auth import verify_admin_credentials


class AdminLoginDialog(QDialog):
    """Yêu cầu đăng nhập admin để mở Danh sách / Cài đặt API.

    Hộp thoại tự kiểm tra tài khoản: đúng thì `accept()`, sai thì báo lỗi
    và giữ nguyên hộp thoại để nhập lại.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("adminLoginDialog")
        self.setWindowTitle("Đăng nhập quản trị – FaceGate")
        self.setModal(True)
        self.setFixedWidth(400)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        title = QLabel("Đăng nhập quản trị")
        title.setObjectName("dialogTitle")
        subtitle = QLabel("Cần tài khoản quản trị để xem Danh sách và Cài đặt.")
        subtitle.setProperty("role", "hint")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        layout.addWidget(self._field_label("TÀI KHOẢN"))
        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("admin")
        self.username_edit.setClearButtonEnabled(True)
        layout.addWidget(self.username_edit)

        layout.addWidget(self._field_label("MẬT KHẨU"))
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("••••••")
        layout.addWidget(self.password_edit)

        self.error_label = QLabel("")
        self.error_label.setProperty("role", "fieldError")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.cancel_btn = QPushButton("Hủy")
        self.cancel_btn.setObjectName("ghost")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setAutoDefault(False)
        self.login_btn = QPushButton("Đăng nhập")
        self.login_btn.setObjectName("primary")
        self.login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.login_btn.setDefault(True)
        self.login_btn.setAutoDefault(True)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.login_btn)
        layout.addSpacing(4)
        layout.addLayout(buttons)

        self.login_btn.clicked.connect(self.try_login)
        self.cancel_btn.clicked.connect(self.reject)
        self.username_edit.returnPressed.connect(self.try_login)
        self.password_edit.returnPressed.connect(self.try_login)
        self.username_edit.textChanged.connect(self._clear_error)
        self.password_edit.textChanged.connect(self._clear_error)

    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", "fieldLabel")
        return label

    def _clear_error(self, *_args) -> None:
        if self.error_label.isVisible() or self.error_label.text():
            self.error_label.setText("")
            self.error_label.setVisible(False)

    def try_login(self) -> bool:
        """Kiểm tra tài khoản; đúng thì đóng hộp thoại (Accepted)."""
        if verify_admin_credentials(self.username_edit.text(), self.password_edit.text()):
            self.error_label.setText("")
            self.error_label.setVisible(False)
            self.accept()
            return True
        self.error_label.setText("Sai tên đăng nhập hoặc mật khẩu.")
        self.error_label.setVisible(True)
        self.password_edit.selectAll()
        self.password_edit.setFocus()
        return False
