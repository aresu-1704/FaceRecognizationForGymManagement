"""Cửa sổ màn hình phụ: chỉ gồm khung camera (kèm khung detect) và thanh kết quả xác thực.

Dùng cho màn hình LCD đặt cạnh camera. Cửa sổ chạy toàn màn hình trên màn hình
được chọn trong tab Cài đặt.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.assets import app_icon
from app.ui.widgets import Avatar, CameraView

_WINDOWS_DISPLAY_PREFIX = "\\\\.\\DISPLAY"


def _windows_display_number(name: str) -> int | None:
    """`\\\\.\\DISPLAY2` (tên thiết bị Windows) -> 2; tên khác -> None."""
    text = (name or "").strip()
    if text[: len(_WINDOWS_DISPLAY_PREFIX)].upper() != _WINDOWS_DISPLAY_PREFIX.upper():
        return None
    suffix = text[len(_WINDOWS_DISPLAY_PREFIX):]
    if suffix.isdigit():
        return int(suffix)
    return None


def _short_screen_name(screen: QScreen, index: int) -> str:
    raw = (screen.name() or "").strip()
    number = _windows_display_number(raw)
    if number is not None:
        return f"Màn hình {number}"
    if raw:
        return raw
    return f"Màn hình {index + 1}"


def screen_key(screen: QScreen | None) -> str:
    """Khoá ổn định để lưu màn hình vào config (tên màn hình, hoặc screen:<chỉ số>)."""
    if screen is None:
        return ""
    name = (screen.name() or "").strip()
    if name:
        return name
    screens = QGuiApplication.screens()
    for index, item in enumerate(screens):
        if item is screen:
            return f"screen:{index}"
    return ""


def find_screen(key: str) -> QScreen | None:
    """Tìm QScreen theo khoá đã lưu. Trả về None nếu không có / đã rút ra."""
    key = (key or "").strip()
    if not key:
        return None
    for screen in QGuiApplication.screens():
        if screen_key(screen) == key:
            return screen
    return None


def screen_label(screen: QScreen, index: int, primary: QScreen | None = None) -> str:
    """Nhãn thân thiện cho combobox: `Màn hình 2 (1920×1080) — màn hình chính`."""
    size = screen.size()
    text = f"{_short_screen_name(screen, index)} ({size.width()}×{size.height()})"
    if primary is not None and screen == primary:
        text += " — màn hình chính"
    return text


def screen_key_display(key: str) -> str:
    """Tên ngắn của màn hình theo khoá đã lưu (dùng cho nút Màn hình phụ)."""
    key = (key or "").strip()
    if not key:
        return "Tắt"
    for index, screen in enumerate(QGuiApplication.screens()):
        if screen_key(screen) == key:
            return _short_screen_name(screen, index)
    number = _windows_display_number(key)
    if number is not None:
        return f"Màn hình {number} (chưa kết nối)"
    if key.startswith("screen:") and key[7:].isdigit():
        return f"Màn hình {int(key[7:]) + 1} (chưa kết nối)"
    return f"{key} (chưa kết nối)"


def populate_screen_combo(combo: QComboBox, selected: str = "") -> None:
    """Đổ danh sách màn hình hiện có vào combobox; giữ lựa chọn `selected` nếu còn."""
    selected = (selected or "").strip()
    combo.blockSignals(True)
    try:
        combo.clear()
        combo.addItem("Tắt", "")
        primary = QGuiApplication.primaryScreen()
        for index, screen in enumerate(QGuiApplication.screens()):
            combo.addItem(screen_label(screen, index, primary), screen_key(screen))
        if selected and combo.findData(selected) < 0:
            combo.addItem(screen_key_display(selected), selected)
        position = combo.findData(selected)
        combo.setCurrentIndex(position if position >= 0 else 0)
    finally:
        combo.blockSignals(False)


class SecondaryScreenDialog(QDialog):
    """Hộp thoại chọn màn hình phụ (mở từ nút trên trang Nhận diện)."""

    def __init__(self, selected: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("secondaryScreenDialog")
        self.setWindowTitle("Màn hình phụ – FaceGate")
        self.setModal(True)
        self.setFixedWidth(470)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        title = QLabel("Màn hình phụ")
        title.setObjectName("dialogTitle")
        subtitle = QLabel(
            "Chọn màn hình LCD để xuất khung camera (kèm khung nhận diện) và kết quả xác thực. "
            "Lựa chọn được lưu ngay vào config.json."
        )
        subtitle.setProperty("role", "hint")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        label = QLabel("HIỂN THỊ CAMERA TRÊN MÀN HÌNH")
        label.setProperty("role", "fieldLabel")
        layout.addWidget(label)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.combo = QComboBox()
        self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.refresh_btn = QPushButton("Làm mới")
        self.refresh_btn.setObjectName("ghost")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.combo, 1)
        row.addWidget(self.refresh_btn, 0)
        layout.addLayout(row)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.cancel_btn = QPushButton("Hủy")
        self.cancel_btn.setObjectName("ghost")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setAutoDefault(False)
        self.apply_btn = QPushButton("Áp dụng")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setDefault(True)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.apply_btn)
        layout.addSpacing(4)
        layout.addLayout(buttons)

        populate_screen_combo(self.combo, selected)

        self.refresh_btn.clicked.connect(self.refresh_screens)
        self.apply_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)

    def refresh_screens(self) -> None:
        """Quét lại danh sách màn hình (khi vừa cắm/rút LCD)."""
        current = str(self.combo.currentData() or "")
        populate_screen_combo(self.combo, current)

    def selected_key(self) -> str:
        return str(self.combo.currentData() or "")


class SecondaryDisplayWindow(QWidget):
    """Màn hình phụ toàn màn hình: camera + khung kết quả xác thực ở dưới cùng."""

    _PANEL_STYLES: dict[str, tuple[str, str]] = {
        # kind: (style cho QFrame#authPanel, màu tiêu đề)
        "idle": (
            "QFrame#authPanel { background-color: #111A2E; border: 1px solid #1E2A44; border-radius: 18px; }",
            "#C7D2E5",
        ),
        "scanning": (
            "QFrame#authPanel { background-color: rgba(251, 191, 36, 22); border: 1px solid rgba(251, 191, 36, 100); border-radius: 18px; }",
            "#FDE68A",
        ),
        "success": (
            "QFrame#authPanel { background-color: rgba(52, 211, 153, 28); border: 1px solid rgba(52, 211, 153, 130); border-radius: 18px; }",
            "#6EE7B7",
        ),
        "failed": (
            "QFrame#authPanel { background-color: rgba(251, 113, 133, 26); border: 1px solid rgba(251, 113, 133, 120); border-radius: 18px; }",
            "#FDA4AF",
        ),
        "expired": (
            "QFrame#authPanel { background-color: rgba(251, 113, 133, 26); border: 1px solid rgba(251, 113, 133, 120); border-radius: 18px; }",
            "#FDA4AF",
        ),
    }

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setObjectName("secondaryRoot")
        self.setWindowTitle("FaceGate – Màn hình camera phụ")
        self.setWindowIcon(app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._screen: QScreen | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)

        # Khung camera (dùng đúng widget của giao diện chính để khung detect y hệt)
        self.camera = CameraView()
        self.camera.setMinimumSize(320, 180)
        self.camera.clear("Camera đang tắt", "")
        layout.addWidget(self.camera, 1)

        # Khung kết quả xác thực dưới cùng
        self.panel = QFrame()
        self.panel.setObjectName("authPanel")
        self.panel.setMinimumHeight(128)
        panel_layout = QHBoxLayout(self.panel)
        panel_layout.setContentsMargins(30, 20, 30, 20)
        panel_layout.setSpacing(22)

        self.avatar = Avatar(76)
        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        text_col.addStretch(1)
        self.title_label = QLabel("")
        self.title_label.setWordWrap(True)
        self.detail_label = QLabel("")
        self.detail_label.setWordWrap(True)
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.detail_label)
        text_col.addStretch(1)

        panel_layout.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        panel_layout.addLayout(text_col, 1)
        layout.addWidget(self.panel)

        self._set_state("idle", "–", "idle", "Sẵn sàng", "")

    # ------------------------------------------------------------- hiển thị
    @property
    def screen(self) -> QScreen | None:
        return self._screen

    def show_on_screen(self, screen: QScreen) -> None:
        """Hiển thị toàn màn hình trên màn hình được chọn."""
        self._screen = screen
        self.winId()  # đảm bảo đã có native window
        handle = self.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.showFullScreen()

    def detach(self) -> None:
        """Tắt màn hình phụ (khi chọn Tắt hoặc màn hình bị rút ra)."""
        self._screen = None
        self.hide()
        self.camera.clear("Camera đang tắt", "")
        self._set_state("idle", "–", "idle", "Sẵn sàng", "")

    # ---------------------------------------------------------- trạng thái dưới
    def _set_state(self, kind: str, glyph: str, avatar_state: str, title: str, detail: str) -> None:
        panel_style, title_color = self._PANEL_STYLES.get(kind, self._PANEL_STYLES["idle"])
        self.panel.setStyleSheet(panel_style)
        self.title_label.setStyleSheet(
            f"font-size: 34px; font-weight: 800; color: {title_color}; background: transparent;"
        )
        self.detail_label.setStyleSheet(
            "font-size: 18px; font-weight: 600; color: #C7D2E5; background: transparent;"
        )
        self.title_label.setText(title)
        self.detail_label.setText(detail or "")
        self.detail_label.setVisible(bool(detail))
        self.avatar.set(glyph, avatar_state)

    # ------------------------------------------------------- điều khiển phiên quét
    def begin_scan(self, title: str = "Đang xác thực…") -> None:
        """Bắt đầu phiên quét: xoá khung hình cũ, hiện trạng thái đang quét."""
        self.camera.clear("Đang mở camera…", "")
        self.set_scanning(title)

    def finish_idle(self) -> None:
        """Kết thúc phiên không có kết quả xác thực (vd. đăng ký, hủy quét)."""
        self.camera.clear("Camera đang tắt", "")
        self.set_idle()

    def set_frame(self, image) -> None:
        self.camera.set_frame(image)

    def set_idle(self) -> None:
        self._set_state("idle", "–", "idle", "Sẵn sàng", "")

    def set_scanning(self, title: str = "Đang xác thực…") -> None:
        self._set_state("scanning", "…", "warn", title, "")

    def set_success(self, full_name: str, phone: str) -> None:
        detail = f"{full_name} · {phone}" if phone else full_name
        self._set_state("success", "✓", "ok", "Xác thực thành công", detail)

    def set_failed(self, detail: str = "Vui lòng thử lại.") -> None:
        self._set_state("failed", "✕", "error", "Xác thực thất bại", detail)

    def set_not_found(self, detail: str = "Không có trong dữ liệu sinh trắc.") -> None:
        """Không tìm thấy khuôn mặt trong dữ liệu sinh trắc của ứng dụng."""
        self._set_state("failed", "✕", "error", "Người dùng không tồn tại", detail)

    def set_unverified(self) -> None:
        """Auth API trả về false: xác thực thất bại."""
        self._set_state("failed", "✕", "error", "Xác thực thất bại", "")

    def set_api_error(self, detail: str = "") -> None:
        """Không gọi được Auth API / lỗi HTTP / phản hồi sai định dạng."""
        self._set_state(
            "failed",
            "!",
            "error",
            "Không xác thực được",
            detail or "Không kết nối được Auth API. Vui lòng thử lại.",
        )
