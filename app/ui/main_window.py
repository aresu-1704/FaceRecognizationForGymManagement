"""Cửa sổ chính: sidebar điều hướng + điều phối camera liên tục, CSDL, API và các trang."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.api_client import (
    OUTCOME_UNVERIFIED,
    OUTCOME_VERIFIED,
    UNVERIFIED_MESSAGE,
    AuthApiClient,
    AuthVerifyWorker,
)
from app.assets import app_icon, load_pixmap
from app.auth import verify_admin_credentials
from app.camera_worker import LiveCameraWorker
from app.config import AppConfig, load_config, save_config, validate_config_form
from app.backup import (
    export_backup,
    import_backup,
    import_legacy_database,
    next_backup_path,
    resolve_backup_dir,
)
from app.database import Database, DuplicatePhoneError, Person
from app.paths import config_path, data_dir
from app.ui.log_page import LogPage
from app.ui.login_dialog import AdminLoginDialog
from app.ui.people_page import PeoplePage
from app.ui.recognize_page import RecognizePage
from app.ui.register_page import RegisterPage
from app.ui.settings_page import SettingsPage
from app.ui.theme import DANGER, MUTED, SUCCESS, WARNING
from app.ui.widgets import NavButton, StatusDot
from app.utils import format_percent
from app.validation import ValidationError, validate_person_input

_NAV_ITEMS: list[tuple[str, str]] = [
    ("recognize", "Nhận diện"),
    ("register", "Thêm người"),
    ("people", "Danh sách"),
    ("log", "Nhật ký"),
    ("settings", "Cài đặt"),
]

_STATE_IDLE = "idle"
_STATE_REGISTERING = "registering"

# Chỉ quản trị viên đã đăng nhập mới được mở các trang này.
_ADMIN_ONLY_PAGES = frozenset({"people", "settings"})


class MainWindow(QMainWindow):
    def __init__(
        self,
        database: Database | None = None,
        config: AppConfig | None = None,
        config_file: Path | None = None,
        data_directory: Path | None = None,
        start_camera: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._config_file = config_file or config_path()
        self._data_dir = (
            Path(data_directory).expanduser() if data_directory is not None else data_dir()
        )
        self.config = (config or load_config(self._config_file)).normalized()
        if database is not None:
            self.db = database
            self._owns_db = False
        else:
            self.db = Database(self.config.mongodb_uri, self.config.mongodb_database)
            self._owns_db = True

        # Trạng thái runtime
        self._state = _STATE_IDLE
        self._recognizing = False
        self._camera_enabled = bool(start_camera)
        self._camera_worker: LiveCameraWorker | None = None
        self._closing = False
        self._cancel_requested = False
        self._pending_person: tuple[str, str] | None = None
        self._register_outcome: str | None = None
        self._camera_error_detail = ""
        self._latest_event_id: str | None = None
        self._latest_auth_info: tuple[str, str, float] | None = None
        self._auth_seq = 0
        self._last_frame = None
        self._api_workers: set[AuthVerifyWorker] = set()
        # Auth API cùng máy: tự dò cổng 5088 -> 5089..5098, không cần cấu hình.
        self._api_client = AuthApiClient()
        # Phiên đăng nhập quản trị chỉ lưu trong bộ nhớ (mặc định đã đăng xuất).
        self._admin = False
        self._current_key = "recognize"

        self.setWindowTitle("FaceGate – Nhận diện khuôn mặt")
        self.setWindowIcon(app_icon())
        self.resize(1220, 800)
        self.setMinimumSize(1120, 740)

        self._build_ui()
        self._wire_signals()
        self._refresh_people_data()
        self._refresh_log()
        self._apply_config_to_ui()
        self._update_auth_ui()
        self._goto("recognize")
        self._set_camera_indicator("off")

        # Esc = hủy quét đăng ký (camera vẫn mở liên tục)
        self._esc = QShortcut(QKeySequence("Escape"), self)
        self._esc.activated.connect(self._cancel_active)

        # F9 = quét thủ công ngay lập tức (bình thường ứng dụng tự đánh thức theo chuyển động).
        self._f9 = QShortcut(QKeySequence("F9"), self)
        self._f9.activated.connect(self.trigger_recognition)

        # Camera mở liên tục ngay khi ứng dụng khởi động.
        if self._camera_enabled:
            self._start_camera_worker()

    # ===================================================================== UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_sidebar())

        content_wrap = QWidget()
        content_layout = QVBoxLayout(content_wrap)
        content_layout.setContentsMargins(28, 22, 28, 20)
        content_layout.setSpacing(0)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack)
        root_layout.addWidget(content_wrap, 1)

        self.recognize_page = RecognizePage()
        self.register_page = RegisterPage()
        self.people_page = PeoplePage()
        self.log_page = LogPage()
        self.settings_page = SettingsPage()

        self._pages: dict[str, QWidget] = {
            "recognize": self.recognize_page,
            "register": self.register_page,
            "people": self.people_page,
            "log": self.log_page,
            "settings": self.settings_page,
        }
        for page in self._pages.values():
            self.stack.addWidget(page)

        self.setCentralWidget(root)

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(232)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 20, 16, 16)
        layout.setSpacing(6)

        # Logo + tên ứng dụng
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        pixmap = load_pixmap("app_256.png")
        if not pixmap.isNull():
            logo.setPixmap(
                pixmap.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        logo.setFixedSize(40, 40)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        name_label = QLabel("FaceGate")
        name_label.setObjectName("brandName")
        brand_text.addWidget(name_label, 0, Qt.AlignmentFlag.AlignVCenter)
        brand.addWidget(logo)
        brand.addLayout(brand_text, 1)
        layout.addLayout(brand)
        layout.addSpacing(20)

        # Nút điều hướng
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[str, NavButton] = {}
        for index, (key, text) in enumerate(_NAV_ITEMS):
            button = NavButton(text, key)
            self._nav_buttons[key] = button
            self._nav_group.addButton(button, index)
            layout.addWidget(button)
        self._nav_group.idClicked.connect(self._on_nav_clicked)

        layout.addStretch(1)

        # Thẻ đăng nhập quản trị (phân quyền Danh sách / Cài đặt)
        auth_card = QFrame()
        auth_card.setObjectName("authCard")
        auth_layout = QVBoxLayout(auth_card)
        auth_layout.setContentsMargins(12, 10, 12, 10)
        auth_layout.setSpacing(6)
        auth_caption = QLabel("QUẢN TRỊ")
        auth_caption.setObjectName("sideCaption")
        self.auth_status = QLabel("Chưa đăng nhập")
        self.auth_status.setObjectName("authStatus")
        self.auth_btn = QPushButton("Đăng nhập quản trị")
        self.auth_btn.setObjectName("ghost")
        self.auth_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        auth_layout.addWidget(auth_caption)
        auth_layout.addWidget(self.auth_status)
        auth_layout.addWidget(self.auth_btn)
        layout.addWidget(auth_card)
        layout.addSpacing(4)

        # Thẻ trạng thái cuối sidebar
        side_card = QFrame()
        side_card.setObjectName("sideCard")
        card_layout = QVBoxLayout(side_card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(4)

        caption = QLabel("CƠ SỞ DỮ LIỆU")
        caption.setObjectName("sideCaption")
        self.db_count_label = QLabel("0 người")
        self.db_count_label.setObjectName("sideStatValue")

        cam_row = QHBoxLayout()
        cam_row.setSpacing(4)
        self.cam_dot = StatusDot(MUTED, 8)
        self.cam_label = QLabel("Camera: Sẵn sàng")
        self.cam_label.setObjectName("sideStatHint")
        cam_row.addWidget(self.cam_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        cam_row.addWidget(self.cam_label, 1)

        card_layout.addWidget(caption)
        card_layout.addWidget(self.db_count_label)
        card_layout.addSpacing(6)
        card_layout.addLayout(cam_row)
        layout.addWidget(side_card)

        return sidebar

    def _wire_signals(self) -> None:
        self.register_page.start_requested.connect(self.start_registration)
        self.register_page.cancel_requested.connect(self._cancel_active)

        self.people_page.delete_requested.connect(self._on_delete_person)

        self.log_page.clear_requested.connect(self._on_clear_log)

        self.settings_page.save_requested.connect(self._on_save_settings)
        self.settings_page.test_connection_requested.connect(self._on_test_connection)
        self.settings_page.backup_requested.connect(self._on_backup)
        self.settings_page.legacy_import_requested.connect(self._on_import_legacy)
        self.settings_page.backup_import_requested.connect(self._on_import_backup)
        self.settings_page.refresh_api_log_requested.connect(self._refresh_log)

        self.auth_btn.clicked.connect(self._on_auth_clicked)

    # ============================================================ quản trị
    @property
    def is_admin(self) -> bool:
        return self._admin

    def login_admin(self, username: str, password: str) -> bool:
        """Đăng nhập quản trị (admin / 010605). Sai thì không đổi trạng thái."""
        if not verify_admin_credentials(username, password):
            return False
        self._admin = True
        self._update_auth_ui()
        return True

    def logout_admin(self) -> None:
        """Đăng xuất quản trị; nếu đang xem trang bảo vệ thì quay về Nhận diện."""
        if not self._admin:
            return
        self._admin = False
        self._update_auth_ui()
        try:
            # Bỏ mọi chỉnh sửa chưa lưu (camera, MongoDB, sao lưu) khỏi form Cài đặt.
            self.settings_page.load_config(self.config)
        except Exception:  # noqa: BLE001
            pass
        if self._current_key in _ADMIN_ONLY_PAGES:
            self._goto("recognize")

    def _update_auth_ui(self) -> None:
        if self._admin:
            self.auth_status.setText("Đã đăng nhập (admin)")
            self.auth_status.setStyleSheet("font-size: 12px; font-weight: 700; color: #6EE7B7;")
            self.auth_btn.setText("Đăng xuất")
        else:
            self.auth_status.setText("Chưa đăng nhập")
            self.auth_status.setStyleSheet("font-size: 12px; font-weight: 600; color: #8A9BB8;")
            self.auth_btn.setText("Đăng nhập quản trị")
        # Chưa đăng nhập thì ẩn hẳn các chức năng chỉ dành cho quản trị.
        for key in _ADMIN_ONLY_PAGES:
            button = self._nav_buttons[key]
            button.setVisible(self._admin)
            button.setToolTip("" if self._admin else "Yêu cầu đăng nhập quản trị.")
        self.log_page.set_admin(self._admin)

    def _prompt_admin_login(self) -> bool:
        dialog = AdminLoginDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        return self.login_admin(dialog.username_edit.text(), dialog.password_edit.text())

    def _ensure_admin(self) -> bool:
        if self._admin:
            return True
        return self._prompt_admin_login()

    def _on_auth_clicked(self) -> None:
        if self._admin:
            self.logout_admin()
        else:
            self._ensure_admin()

    def _sync_nav_checked(self) -> None:
        button = self._nav_buttons.get(self._current_key)
        if button is not None and not button.isChecked():
            button.setChecked(True)

    # ============================================================== điều hướng
    def _on_nav_clicked(self, index: int) -> None:
        if 0 <= index < len(_NAV_ITEMS):
            self._goto(_NAV_ITEMS[index][0])

    def _goto(self, key: str) -> None:
        if key not in self._pages:
            return
        if key in _ADMIN_ONLY_PAGES and not self._ensure_admin():
            self._sync_nav_checked()
            return
        if self._state == _STATE_REGISTERING and key != "register":
            self._cancel_active()
        self._current_key = key
        page = self._pages[key]
        self.stack.setCurrentWidget(page)
        button = self._nav_buttons[key]
        if not button.isChecked():
            button.setChecked(True)
        if key == "people":
            self._refresh_people_data()
        elif key == "log":
            self._refresh_log()
        elif key == "recognize":
            self.recognize_page.set_window_seconds(self.config.recognition_window_sec)
        elif key == "settings":
            self.settings_page.load_config(self.config)
            self._refresh_log()
        self._sync_worker_mode()

    # ================================================================ dữ liệu
    def _refresh_people_data(self) -> None:
        try:
            people = self.db.list_people()
        except Exception:  # noqa: BLE001 - không để lỗi CSDL làm sập UI
            people = []
        self._people_cache: list[Person] = people
        self.db_count_label.setText(f"{len(people)} người")
        self.people_page.set_people(people)
        worker = self._camera_worker
        if worker is not None:
            worker.update_recognition(
                people=people,
                match_threshold=self.config.match_threshold,
                window_sec=self.config.recognition_window_sec,
            )

    def _refresh_log(self) -> None:
        try:
            events = self.db.list_events(200)
        except Exception:  # noqa: BLE001
            events = []
        self.log_page.set_events(events)
        try:
            api_events = self.db.list_api_events(200)
        except Exception:  # noqa: BLE001
            api_events = []
        self.settings_page.set_api_events(api_events)

    def _apply_config_to_ui(self) -> None:
        cfg = self.config
        self.recognize_page.set_window_seconds(cfg.recognition_window_sec)
        self.settings_page.load_config(cfg)

    def _get_person(self, person_id: str) -> Person | None:
        for person in self._people_cache:
            if person.id == person_id:
                return person
        for person in self.db.list_people():
            if person.id == person_id:
                return person
        return None

    # ============================================================== camera UI
    def _set_camera_indicator(self, state: str) -> None:
        if state == "on":
            self.cam_dot.set_color(SUCCESS)
            self.cam_label.setText("Camera: Đang bật")
        elif state == "starting":
            self.cam_dot.set_color(WARNING)
            self.cam_label.setText("Camera: Đang mở…")
        elif state == "error":
            self.cam_dot.set_color(DANGER)
            self.cam_label.setText("Camera: Lỗi")
        else:
            self.cam_dot.set_color(MUTED)
            self.cam_label.setText("Camera: Sẵn sàng")

    # =========================================================== camera liên tục
    def _start_camera_worker(self) -> None:
        if self._camera_worker is not None:
            return
        cfg = self.config
        worker = LiveCameraWorker(
            camera_index=cfg.camera_index,
            match_threshold=cfg.match_threshold,
            window_sec=cfg.recognition_window_sec,
            known_people=list(getattr(self, "_people_cache", [])),
            parent=self,
        )
        worker.frame_ready.connect(self._on_frame)
        worker.status_changed.connect(self._on_status)
        worker.scanning_started.connect(self._on_scanning_started)
        worker.scanning_stopped.connect(self._on_scanning_stopped)
        worker.registered.connect(self._on_registered)
        worker.recognized.connect(self._on_recognized)
        worker.failed.connect(self._on_failed)
        worker.camera_ready.connect(self._on_camera_ready)
        worker.stopped.connect(self._on_camera_worker_stopped)
        self._camera_worker = worker
        self._set_camera_indicator("starting")
        self._sync_worker_mode()
        worker.start()

    def _restart_camera_worker(self) -> None:
        old = self._camera_worker
        self._camera_worker = None
        self._recognizing = False
        if old is not None:
            old.request_stop()
            old.wait(2500)
            old.deleteLater()
        if self._camera_enabled and not self._closing:
            self._start_camera_worker()

    def _sync_worker_mode(self) -> None:
        """Đồng bộ chế độ camera theo trang hiện tại.

        Ở trang Nhận diện, camera giám sát chuyển động ở ảnh nhỏ, tần suất thấp;
        chỉ detect khuôn mặt khi có người đi vào khung hình (hoặc khi nhấn F9).
        """
        worker = self._camera_worker
        if worker is None or self._state == _STATE_REGISTERING:
            return
        if self._current_key == "recognize":
            try:
                people = self.db.list_people()
            except Exception:  # noqa: BLE001
                people = list(getattr(self, "_people_cache", []))
            cfg = self.config
            self._recognizing = False
            worker.start_auto_recognition(
                people, cfg.match_threshold, cfg.recognition_window_sec
            )
            self.recognize_page.set_idle()
        elif self._current_key == "register":
            self._recognizing = False
            worker.show_preview()
            self.register_page.set_preview_ready()
        else:
            self._recognizing = False
            worker.show_preview()

    def _on_frame(self, image) -> None:
        self._last_frame = image
        self._set_camera_indicator("on")
        if self._current_key == "recognize":
            self.recognize_page.camera.set_frame(image)
        elif self._current_key == "register":
            self.register_page.camera.set_frame(image)

    def _on_status(self, text: str) -> None:
        if self._current_key == "recognize":
            self.recognize_page.set_status(text)
        elif self._current_key == "register" and self._state == _STATE_REGISTERING:
            self.register_page.set_status(text)

    def _on_scanning_started(self) -> None:
        """Worker tự chuyển sang quét do phát hiện chuyển động."""
        if self._current_key != "recognize" or self._state == _STATE_REGISTERING:
            return
        self._recognizing = True
        self.recognize_page.set_running()

    def _on_scanning_stopped(self) -> None:
        """Worker dừng quét tự động vì chuyển động không có khuôn mặt."""
        if self._current_key != "recognize" or self._state == _STATE_REGISTERING:
            return
        self._recognizing = False
        self.recognize_page.set_idle()

    def _on_camera_ready(self) -> None:
        self._set_camera_indicator("on")
        if self._current_key == "recognize":
            if self._recognizing:
                self.recognize_page.set_running()
            else:
                self.recognize_page.set_idle()
        elif self._current_key == "register" and self._state == _STATE_IDLE:
            self.register_page.set_preview_ready()

    def _on_camera_worker_stopped(self) -> None:
        worker = self.sender()
        if worker is not self._camera_worker:
            if isinstance(worker, LiveCameraWorker):
                worker.wait(1000)
                worker.deleteLater()
            return
        self._camera_worker = None
        self._recognizing = False
        if isinstance(worker, LiveCameraWorker):
            worker.wait(1000)
            worker.deleteLater()
        self._set_camera_indicator("off")

    # =============================================================== NHẬN DIỆN
    def trigger_recognition(self) -> None:
        """Kích hoạt thủ công một phiên nhận diện (phím F9 / tín hiệu vật lý).

        Bình thường ứng dụng tự nhận diện khi phát hiện chuyển động; F9 dùng để
        quét ngay lập tức. Sau khi có kết quả, camera trở lại chế độ giám sát nhẹ.
        """
        if self._state == _STATE_REGISTERING:
            return
        if self._current_key != "recognize":
            self._goto("recognize")
        if self._camera_worker is None and self._camera_enabled and not self._closing:
            self._start_camera_worker()
        worker = self._camera_worker
        if worker is None or self._current_key != "recognize":
            return
        try:
            people = self.db.list_people()
        except Exception:  # noqa: BLE001
            people = list(getattr(self, "_people_cache", []))
        cfg = self.config
        self._recognizing = True
        worker.start_recognition(people, cfg.match_threshold, cfg.recognition_window_sec)
        self.recognize_page.set_running()

    def on_physical_signal(self) -> None:
        """Điểm nối cho nút tín hiệu vật lý / phím F9."""
        self.trigger_recognition()

    def _on_recognized(self, person, confidence: float, reason: str) -> None:
        self._recognizing = False
        if self._current_key != "recognize" or self._state == _STATE_REGISTERING:
            return
        self.recognize_page.set_idle()
        self._handle_recognition_result(person, confidence, reason)

    def _handle_recognition_result(self, person: Person | None, confidence: float, reason: str) -> None:
        """Cập nhật UI, ghi Nhật ký và (nếu nhận diện được người) gọi Auth API.

        - Nhận diện được người: ghi sự kiện ở trạng thái đang gọi Auth API, gửi
          ``POST /api/verify`` ở thread nền; UI chỉ báo kết quả khi API trả lời.
        - Không nhận diện được:
          - ``no_match`` / ``empty_database``: báo "Người dùng không tồn tại"
            (không có trong dữ liệu sinh trắc của ứng dụng).
          - ``no_face`` / ``camera_error``: báo "Xác thực thất bại" + "Vui lòng thử lại."
          Cả hai đều KHÔNG gọi Auth API (API cần họ tên + SĐT mới xác thực được).
        """
        self._auth_seq += 1
        seq = self._auth_seq
        window = self.config.recognition_window_sec

        if person is None:
            title, detail = self._error_display(reason, confidence, self._camera_error_detail, window)
            if reason == "no_match":
                self.recognize_page.set_result_error(title, detail, pill_text="Không tồn tại")
            elif reason == "empty_database":
                self.recognize_page.set_result_error(title, detail, pill_text="Không tồn tại")
            else:
                self.recognize_page.set_result_error(title, detail)
            conf_value = round(float(confidence), 4) if confidence and confidence > 0 else None
            event_id = self._try_add_event(
                action="recognize",
                result="error",
                confidence=conf_value,
                detail=detail,
            )
            self._latest_event_id = event_id
            self._latest_auth_info = None
            self._refresh_log()
            return

        name, phone = person.full_name, person.phone
        confidence_value = float(confidence)
        self.recognize_page.set_result_pending(name, phone, confidence_value)
        event_id = self._try_add_event(
            action="recognize",
            result="success",
            full_name=name,
            phone=phone,
            confidence=round(confidence_value, 4),
            api_status="pending",
            api_detail="Đang gọi Auth API…",
            detail="Đã nhận diện khuôn mặt – chờ Auth API xác thực",
        )
        self._latest_event_id = event_id
        self._latest_auth_info = (name, phone, confidence_value)
        self._send_verify(event_id, name, phone, seq=seq)
        self._refresh_log()

    @staticmethod
    def _error_display(reason: str, confidence: float, camera_detail: str, window: float) -> tuple[str, str]:
        """Tiêu đề + mô tả khi thất bại tại ứng dụng (không phải do API)."""
        if reason == "no_face":
            return (
                "Xác thực thất bại",
                f"Không phát hiện khuôn mặt trong {window:g} giây. Vui lòng thử lại.",
            )
        if reason == "no_match":
            extra = (
                f" (độ khớp cao nhất {format_percent(confidence)})"
                if confidence and confidence > 0
                else ""
            )
            return (
                "Người dùng không tồn tại",
                f"Khuôn mặt không có trong dữ liệu sinh trắc{extra}. Vui lòng thử lại.",
            )
        if reason == "camera_error":
            base = camera_detail or "Không thể sử dụng camera."
            return ("Xác thực thất bại", f"{base} Vui lòng thử lại.")
        if reason == "empty_database":
            return (
                "Người dùng không tồn tại",
                "Chưa có dữ liệu sinh trắc trong ứng dụng. Vui lòng thử lại.",
            )
        base = camera_detail or "Đã xảy ra lỗi khi nhận diện."
        return ("Xác thực thất bại", f"{base} Vui lòng thử lại.")

    # ================================================================ ĐĂNG KÝ
    def start_registration(self, name_raw: str, phone_raw: str) -> None:
        if self._state != _STATE_IDLE:
            return
        try:
            name, phone = validate_person_input(name_raw, phone_raw)
        except ValidationError as exc:
            self.register_page.set_error(str(exc))
            return

        try:
            existing = self.db.person_by_phone(phone)
        except Exception as exc:  # noqa: BLE001
            self.register_page.show_banner(f"Không kiểm tra được dữ liệu: {exc}", "error")
            return
        if existing is not None:
            self.register_page.set_error(
                f"Số điện thoại này đã được đăng ký cho {existing.full_name}."
            )
            return

        # Phiên đăng ký không liên quan API xác thực: bỏ qua phản hồi API còn treo.
        self._auth_seq += 1
        self._state = _STATE_REGISTERING
        self._pending_person = (name, phone)
        self._register_outcome = None
        self._cancel_requested = False
        self._camera_error_detail = ""
        self.register_page.clear_error()
        self.register_page.set_scanning()

        worker = self._camera_worker
        if worker is not None:
            worker.start_registration()

    def _on_registered(self, embedding) -> None:
        if self._state != _STATE_REGISTERING or self._pending_person is None:
            return
        name, phone = self._pending_person
        if not name or not phone:
            return
        try:
            self.db.add_person(name, phone, embedding)
        except DuplicatePhoneError as exc:
            self._finish_registration()
            self.register_page.set_scan_error(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._finish_registration()
            self.register_page.set_scan_error(f"Không lưu được hồ sơ: {exc}")
            return

        self._finish_registration()
        self.register_page.set_scan_success(name, phone)
        self._try_add_event(
            action="register",
            result="success",
            full_name=name,
            phone=phone,
            detail="Đăng ký khuôn mặt thành công",
        )
        self._refresh_people_data()
        self._refresh_log()

    def _finish_registration(self) -> None:
        self._state = _STATE_IDLE
        self._pending_person = None
        self._register_outcome = None
        self._cancel_requested = False

    def _on_failed(self, message: str) -> None:
        self._recognizing = False
        if self._state == _STATE_REGISTERING:
            self._finish_registration()
            self.register_page.set_scan_error(message)
            worker = self._camera_worker
            if worker is not None:
                worker.show_preview()
            return
        self._camera_error_detail = message
        self._set_camera_indicator("error")
        if self._current_key == "recognize":
            self._handle_recognition_result(None, 0.0, "camera_error")
            self.recognize_page.set_camera_error(message)
        elif self._current_key == "register":
            self.register_page.set_camera_error(message)

    def _cancel_active(self) -> None:
        if self._state != _STATE_REGISTERING or self._cancel_requested:
            return
        self._cancel_requested = True
        self.register_page.set_stopping()
        worker = self._camera_worker
        if worker is not None:
            worker.show_preview()
        self._finish_registration()
        self.register_page.set_scan_cancelled()

    # ==================================================================== API
    def _try_add_event(self, **kwargs) -> str | None:
        try:
            return self.db.add_event(**kwargs)
        except Exception:  # noqa: BLE001 - lỗi ghi log không được chặn luồng chính
            return None

    def _send_verify(
        self,
        event_id: str | None,
        name: str,
        phone: str,
        seq: int | None = None,
    ) -> None:
        """Gọi Auth API (thread nền) để xác thực học viên theo họ tên + SĐT."""
        if seq is None:
            seq = self._auth_seq

        worker = AuthVerifyWorker(name=name, phone=phone, client=self._api_client, parent=self)
        self._api_workers.add(worker)

        def on_done(result, eid: str | None = event_id, s: int = seq) -> None:
            self._on_api_done(eid, result, s)

        worker.done.connect(on_done)
        worker.finished.connect(lambda w=worker: self._api_workers.discard(w))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _on_api_done(
        self,
        event_id: str | None,
        result,
        seq: int | None = None,
    ) -> None:
        """Nhận VerifyResult từ worker: cập nhật Nhật ký và UI (nếu còn là phiên mới nhất)."""
        if seq is None:
            seq = self._auth_seq
        outcome = getattr(result, "outcome", "error")
        detail = getattr(result, "detail", "") or ""
        if outcome == OUTCOME_VERIFIED:
            api_status = "success"
            event_result = "success"
            event_detail = "Xác thực thành công qua Auth API"
        elif outcome == OUTCOME_UNVERIFIED:
            api_status = "rejected"
            event_result = "error"
            event_detail = UNVERIFIED_MESSAGE
        else:
            outcome = "error"
            api_status = "failed"
            event_result = "error"
            event_detail = "Không xác thực được học viên qua Auth API."
        if event_id is not None:
            try:
                self.db.update_event_api(
                    event_id,
                    api_status,
                    detail,
                    result=event_result,
                    event_detail=event_detail,
                )
            except Exception:  # noqa: BLE001
                pass
        if seq == self._auth_seq:
            if outcome == OUTCOME_VERIFIED:
                if self._latest_auth_info is not None:
                    name, phone, confidence = self._latest_auth_info
                    self.recognize_page.set_result_success(name, phone, confidence)
            elif outcome == OUTCOME_UNVERIFIED:
                self.recognize_page.set_result_unverified()
            else:
                self.recognize_page.set_result_api_error(detail)
        if self.stack.currentWidget() in (self.log_page, self.settings_page):
            self._refresh_log()

    # ================================================================ CÀI ĐẶT
    def _on_save_settings(self, cfg: AppConfig) -> None:
        cfg = cfg.normalized()
        old_cfg = self.config
        mongo_changed = (
            cfg.mongodb_uri != old_cfg.mongodb_uri
            or cfg.mongodb_database != old_cfg.mongodb_database
        )
        new_db: Database | None = None
        if mongo_changed:
            if self._state != _STATE_IDLE or bool(self._api_workers):
                self.settings_page.set_feedback(
                    "Không thể đổi kết nối MongoDB Atlas khi camera đang quét đăng ký hoặc đang chờ "
                    "Auth API. Vui lòng thử lại sau.",
                    False,
                )
                return
            if not cfg.mongodb_uri:
                self.settings_page.set_feedback(
                    "Vui lòng nhập chuỗi kết nối MongoDB Atlas.", False
                )
                return
            new_db = Database(cfg.mongodb_uri, cfg.mongodb_database)
            try:
                new_db.ping()
            except Exception as exc:  # noqa: BLE001
                new_db.close()
                self.settings_page.set_feedback(
                    f"Không kết nối được MongoDB Atlas: {exc}", False
                )
                self.settings_page.set_connection_status(
                    f"Kết nối thất bại: {exc}", False
                )
                return

        old_camera_index = self.config.camera_index
        try:
            save_config(self._config_file, cfg)
        except OSError as exc:
            if new_db is not None:
                new_db.close()
            self.settings_page.set_feedback(f"Không ghi được config.json: {exc}", False)
            return

        self.config = cfg
        if mongo_changed and new_db is not None:
            old_db = self.db
            old_owned = self._owns_db
            self.db = new_db
            self._owns_db = True
            if old_owned and hasattr(old_db, "close"):
                try:
                    old_db.close()
                except Exception:  # noqa: BLE001
                    pass
            self._latest_event_id = None
            self._latest_auth_info = None
            self._refresh_people_data()
            self._refresh_log()
            self.settings_page.set_connection_status(
                f"Kết nối MongoDB Atlas thành công · cơ sở dữ liệu: {cfg.mongodb_database}.",
                True,
            )

        self.recognize_page.set_window_seconds(self.config.recognition_window_sec)
        camera_changed = self.config.camera_index != old_camera_index
        if camera_changed and self._camera_enabled and self._state == _STATE_IDLE:
            self._restart_camera_worker()
        elif self._camera_worker is not None:
            self._camera_worker.update_recognition(
                people=list(getattr(self, "_people_cache", [])),
                match_threshold=self.config.match_threshold,
                window_sec=self.config.recognition_window_sec,
            )
        if mongo_changed:
            self.settings_page.set_feedback(
                "Đã lưu cài đặt. Đã áp dụng kết nối MongoDB Atlas mới.", True
            )
        else:
            self.settings_page.set_feedback(
                "Đã lưu cài đặt. Cấu hình mới đã được áp dụng.", True
            )

    def _on_test_connection(self) -> None:
        page = self.settings_page
        cfg, error = validate_config_form(
            camera_index=int(page.camera_spin.value()),
            window_sec=float(page.window_spin.value()),
            threshold=float(page.threshold_spin.value()),
            mongodb_uri=page.mongodb_uri_edit.text().strip(),
            mongodb_database=page.mongodb_db_edit.text().strip(),
            backup_dir=page.backup_dir_text(),
        )
        if error or cfg is None:
            page.set_connection_status(error or "Thông tin MongoDB không hợp lệ.", False)
            return
        if not cfg.mongodb_uri:
            page.set_connection_status(
                "Vui lòng nhập chuỗi kết nối MongoDB Atlas trước khi kiểm tra.", False
            )
            return
        test_db = Database(cfg.mongodb_uri, cfg.mongodb_database)
        try:
            test_db.ping()
        except Exception as exc:  # noqa: BLE001
            page.set_connection_status(f"Kết nối thất bại: {exc}", False)
        else:
            page.set_connection_status(
                f"Kết nối thành công tới MongoDB Atlas · cơ sở dữ liệu: {cfg.mongodb_database}.",
                True,
            )
        finally:
            test_db.close()

    def _data_busy(self) -> bool:
        return self._state != _STATE_IDLE or bool(self._api_workers)

    def _on_backup(self) -> None:
        if self._data_busy():
            self.settings_page.set_data_feedback(
                "Không thể sao lưu khi camera đang quét đăng ký hoặc đang chờ Auth API. "
                "Vui lòng thử lại sau.",
                False,
            )
            return
        target_dir = resolve_backup_dir(
            self.settings_page.backup_dir_text(), self._data_dir
        )
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            if not target_dir.is_dir():
                raise OSError("Đường dẫn không phải là thư mục.")
            saved = export_backup(self.db, next_backup_path(target_dir))
        except Exception as exc:  # noqa: BLE001
            self.settings_page.set_data_feedback(f"Không sao lưu được: {exc}", False)
            return
        self.settings_page.set_data_feedback(f"Đã sao lưu dữ liệu vào: {saved}", True)

    def _on_import_legacy(self, path: str) -> None:
        self._import_data(path, "máy cũ", import_legacy_database)

    def _on_import_backup(self, path: str) -> None:
        self._import_data(path, "bản sao lưu", import_backup)

    def _import_data(self, path: str, label: str, importer) -> None:
        if self._data_busy():
            self.settings_page.set_data_feedback(
                "Không thể nhập dữ liệu khi camera đang quét đăng ký hoặc đang chờ Auth API. "
                "Vui lòng thử lại sau.",
                False,
            )
            return
        try:
            stats = importer(self.db, path)
        except Exception as exc:  # noqa: BLE001
            self.settings_page.set_data_feedback(
                f"Không nhập được dữ liệu từ {label}: {exc}", False
            )
            return
        self._refresh_people_data()
        self._refresh_log()
        self.settings_page.set_data_feedback(
            f"Đã nhập dữ liệu từ {label}: {stats.summary()}", True
        )

    # ============================================================ XÓA DỮ LIỆU
    def _confirm(self, title: str, text: str, action_text: str) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(text)
        action_btn = box.addButton(action_text, QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("Hủy", QMessageBox.ButtonRole.RejectRole)
        action_btn.setStyleSheet(
            "QPushButton { background-color: #BE123C; color: #FFFFFF; border: none; "
            "border-radius: 9px; padding: 8px 20px; font-weight: 700; min-width: 72px; }"
            "QPushButton:hover { background-color: #E11D48; }"
        )
        box.setDefaultButton(cancel_btn)
        box.exec()
        return box.clickedButton() is action_btn

    def _on_delete_person(self, person_id: str) -> None:
        if self._state != _STATE_IDLE:
            return
        person = self._get_person(person_id)
        if person is None:
            self._refresh_people_data()
            return
        confirmed = self._confirm(
            "Xóa người dùng",
            f"Xóa “{person.full_name}” ({person.phone}) khỏi cơ sở dữ liệu?\n\n"
            "Sau khi xóa, khuôn mặt này sẽ không còn được nhận diện.",
            "Xóa",
        )
        if not confirmed:
            return
        try:
            self.db.delete_person(person_id)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Lỗi", f"Không xóa được: {exc}")
        self._refresh_people_data()

    def _on_clear_log(self) -> None:
        """Xóa cứng toàn bộ nhật ký khỏi MongoDB Atlas (chỉ admin)."""
        if not self._ensure_admin():
            return
        confirmed = self._confirm(
            "Xóa vĩnh viễn nhật ký",
            "Xóa vĩnh viễn toàn bộ nhật ký đăng ký và nhận diện khỏi cơ sở dữ liệu?\n\n"
            "Thao tác này là xóa cứng, không thể hoàn tác. "
            "Hồ sơ người dùng và cài đặt không bị ảnh hưởng.",
            "Xóa vĩnh viễn",
        )
        if not confirmed:
            return
        try:
            self.db.clear_events()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Lỗi", f"Không xóa được nhật ký: {exc}")
        self._refresh_log()

    # ================================================================ SHUTDOWN
    def closeEvent(self, event) -> None:  # noqa: N802 - API Qt
        self._closing = True
        worker = self._camera_worker
        self._camera_worker = None
        if worker is not None:
            worker.request_stop()
            worker.wait(2500)
            worker.deleteLater()
        for api_worker in list(self._api_workers):
            try:
                api_worker.wait(400)
            except Exception:  # noqa: BLE001
                pass
        if self._owns_db and hasattr(self.db, "close"):
            try:
                self.db.close()
            except Exception:  # noqa: BLE001
                pass
        event.accept()
