"""Cửa sổ chính: sidebar điều hướng + điều phối camera, CSDL, API và các trang."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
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
from app.camera_worker import CameraWorker
from app.config import AppConfig, load_config, save_config
from app.database import Database, DuplicatePhoneError, Person, copy_database
from app.paths import DB_FILENAME, config_path, data_dir, resolve_storage_dir
from app.ui.log_page import LogPage
from app.ui.login_dialog import AdminLoginDialog
from app.ui.people_page import PeoplePage
from app.ui.recognize_page import RecognizePage
from app.ui.register_page import RegisterPage
from app.ui.secondary_window import (
    SecondaryDisplayWindow,
    SecondaryScreenDialog,
    find_screen,
)
from app.ui.settings_page import SettingsPage
from app.ui.theme import MUTED, SUCCESS, WARNING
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
_STATE_RECOGNIZING = "recognizing"

# Chỉ quản trị viên đã đăng nhập mới được mở các trang này.
_ADMIN_ONLY_PAGES = frozenset({"people", "settings"})


class MainWindow(QMainWindow):
    def __init__(
        self,
        database: Database | None = None,
        config: AppConfig | None = None,
        config_file: Path | None = None,
        data_directory: Path | None = None,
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
            self._storage_dir = (
                Path(database.path).expanduser().absolute().parent
            )
        else:
            # Thư mục lưu dữ liệu sinh trắc (facegate.db) có thể đổi trong Cài đặt.
            self._storage_dir = self._open_storage_dir(self.config.storage_dir)
            self.db = Database(self._storage_dir / DB_FILENAME)

        # Trạng thái runtime
        self._state = _STATE_IDLE
        self._worker: CameraWorker | None = None
        self._result_handled = False
        self._cancel_requested = False
        self._pending_person: tuple[str, str] | None = None
        self._register_outcome: str | None = None
        self._camera_error_detail = ""
        self._active_window_sec = self.config.recognition_window_sec
        self._latest_event_id: int | None = None
        self._latest_auth_info: tuple[str, str, float] | None = None
        self._auth_seq = 0
        self._last_frame = None
        self._applied_screen_key = ""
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

        self._secondary = SecondaryDisplayWindow()
        self._build_ui()
        self._wire_signals()
        self._refresh_people_data()
        self._refresh_log()
        self._apply_config_to_ui()
        self._update_auth_ui()
        self._goto("recognize")
        self._set_camera_indicator("off")

        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(self._on_screens_changed)
            app.screenRemoved.connect(self._on_screens_changed)

        # Phím tắt: F9 = tín hiệu nhận diện, Esc = hủy phiên đang chạy
        self._f9 = QShortcut(QKeySequence("F9"), self)
        self._f9.activated.connect(self.on_physical_signal)
        self._esc = QShortcut(QKeySequence("Escape"), self)
        self._esc.activated.connect(self._cancel_active)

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
        self.recognize_page.trigger_requested.connect(self.trigger_recognition)
        self.recognize_page.cancel_requested.connect(self._cancel_active)
        self.recognize_page.secondary_screen_requested.connect(self._choose_secondary_screen)

        self.register_page.start_requested.connect(self.start_registration)
        self.register_page.cancel_requested.connect(self._cancel_active)

        self.people_page.delete_requested.connect(self._on_delete_person)

        self.log_page.clear_requested.connect(self._on_clear_log)

        self.settings_page.save_requested.connect(self._on_save_settings)
        self.settings_page.open_data_dir_requested.connect(self._open_data_dir)
        self.settings_page.refresh_api_log_requested.connect(self._refresh_log)

        self.auth_btn.clicked.connect(self._on_auth_clicked)

    # ============================================================ quản trị
    @property
    def is_admin(self) -> bool:
        return self._admin

    @property
    def storage_dir(self) -> Path:
        """Thư mục hiện đang lưu dữ liệu sinh trắc (facegate.db)."""
        return self._storage_dir

    def _open_storage_dir(self, configured: str) -> Path:
        """Chuẩn bị thư mục lưu dữ liệu sinh trắc khi khởi động.

        Nếu thư mục đã cấu hình không dùng được (ổ rời chưa cắm, không có quyền…)
        thì quay về thư mục dữ liệu mặc định để ứng dụng vẫn chạy được.
        """
        target = resolve_storage_dir(configured, self._data_dir)
        try:
            target.mkdir(parents=True, exist_ok=True)
            if not target.is_dir():
                raise OSError("Đường dẫn không phải là thư mục.")
            return target
        except OSError:
            fallback = resolve_storage_dir("", self._data_dir)
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback

    @staticmethod
    def _same_path(a: Path, b: Path) -> bool:
        return os.path.normcase(os.path.realpath(str(a))) == os.path.normcase(
            os.path.realpath(str(b))
        )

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
            # Bỏ mọi chỉnh sửa chưa lưu (camera, màn hình phụ, thư mục dữ liệu) khỏi form Cài đặt.
            self.settings_page.load_config(self.config, self._storage_dir)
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
            self.settings_page.load_config(self.config, self._storage_dir)
            self._refresh_log()

    # ================================================================ dữ liệu
    def _refresh_people_data(self) -> None:
        try:
            people = self.db.list_people()
        except Exception:  # noqa: BLE001 - không để lỗi CSDL làm sập UI
            people = []
        self._people_cache: list[Person] = people
        self.db_count_label.setText(f"{len(people)} người")
        self.people_page.set_people(people)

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
        self.settings_page.load_config(cfg, self._storage_dir)
        self._apply_secondary_screen()

    # ============================================================ màn hình phụ
    def _apply_secondary_screen(self) -> None:
        """Bật/tắt cửa sổ màn hình phụ theo cấu hình hiện tại."""
        key = (self.config.secondary_screen or "").strip()
        self.recognize_page.set_secondary_screen_label(key)
        screen = find_screen(key)
        if screen is None:
            self._applied_screen_key = ""
            if self._secondary.isVisible() or self._secondary.screen is not None:
                self._secondary.detach()
            return
        if (
            self._secondary.isVisible()
            and self._secondary.screen == screen
            and self._applied_screen_key == key
        ):
            return
        self._applied_screen_key = key
        self._secondary.show_on_screen(screen)
        # Đồng bộ trạng thái hiện tại sang màn hình phụ (kể cả khi đang quét).
        if self._state == _STATE_RECOGNIZING:
            self._secondary.set_scanning("Đang xác thực…")
            if self._last_frame is not None:
                self._secondary.set_frame(self._last_frame)
        elif self._state == _STATE_REGISTERING:
            self._secondary.set_scanning("Đang quét khuôn mặt…")
            if self._last_frame is not None:
                self._secondary.set_frame(self._last_frame)
        else:
            self._secondary.set_idle()
            self._secondary.camera.clear("Camera đang tắt", "")

    def _choose_secondary_screen(self) -> None:
        """Mở hộp thoại chọn màn hình phụ (ai cũng bấm được, không cần admin)."""
        dialog = SecondaryScreenDialog(self.config.secondary_screen, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.set_secondary_screen(dialog.selected_key())

    def set_secondary_screen(self, key: str) -> bool:
        """Chọn màn hình phụ và lưu ngay vào config.json.

        Trả về False nếu màn hình không tồn tại (trừ khi giữ nguyên lựa chọn cũ)
        hoặc không ghi được config.json.
        """
        key = (key or "").strip()
        old = (self.config.secondary_screen or "").strip()
        if key and key != old and find_screen(key) is None:
            return False
        if key == old:
            self._apply_secondary_screen()
            return True
        self.config.secondary_screen = key
        try:
            save_config(self._config_file, self.config)
        except OSError as exc:
            self.config.secondary_screen = old
            QMessageBox.warning(self, "Màn hình phụ", f"Không ghi được config.json: {exc}")
            return False
        self._apply_secondary_screen()
        return True

    def _on_screens_changed(self, *_args) -> None:
        self._apply_secondary_screen()

    # --------------------------------------------------- tiện ích màn hình phụ
    def _secondary_attached(self) -> bool:
        return self._secondary.screen is not None

    def _secondary_begin_scan(self, title: str) -> None:
        if self._secondary_attached():
            self._secondary.begin_scan(title)

    def _secondary_finish_idle(self) -> None:
        if self._secondary_attached():
            self._secondary.finish_idle()

    def _secondary_success(self, full_name: str, phone: str) -> None:
        if self._secondary_attached():
            self._secondary.set_success(full_name, phone)

    def _secondary_failed(self) -> None:
        if self._secondary_attached():
            self._secondary.set_failed("Vui lòng thử lại.")

    def _secondary_not_found(self, detail: str = "Không có trong dữ liệu sinh trắc.") -> None:
        if self._secondary_attached():
            self._secondary.set_not_found(detail)

    def _secondary_unverified(self) -> None:
        if self._secondary_attached():
            self._secondary.set_unverified()

    def _secondary_api_error(self, detail: str) -> None:
        if self._secondary_attached():
            self._secondary.set_api_error(detail)

    def _get_person(self, person_id: int) -> Person | None:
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
        else:
            self.cam_dot.set_color(MUTED)
            self.cam_label.setText("Camera: Sẵn sàng")

    # =========================================================== tín hiệu ngoài
    def on_physical_signal(self) -> None:
        """Điểm nối cho nút tín hiệu vật lý trong tương lai.

        TODO: Khi có nút nhấn vật lý, gọi hàm này (hoặc gửi phím F9 tới cửa sổ
        ứng dụng). Ví dụ: listener serial/gamepad/USB-HID chạy nền, khi có tín
        hiệu thì gọi `window.on_physical_signal()` trên UI thread.
        """
        if self._state == _STATE_IDLE:
            self.trigger_recognition()

    # =============================================================== NHẬN DIỆN
    def trigger_recognition(self) -> None:
        """Mở camera quét tối đa `recognition_window_sec` giây rồi tự tắt."""
        if self._state != _STATE_IDLE:
            return
        # Vô hiệu hoá phản hồi API của phiên cũ để không ghi đè giao diện phiên mới.
        self._auth_seq += 1

        try:
            people = self.db.list_people()
        except Exception as exc:  # noqa: BLE001
            self.recognize_page.set_result_error(
                "Xác thực thất bại", f"Không đọc được cơ sở dữ liệu: {exc}. Vui lòng thử lại."
            )
            self._secondary_failed()
            return

        cfg = self.config
        self._active_window_sec = cfg.recognition_window_sec

        if not people:
            # Không có ai để đối chiếu: không cần mở camera, vẫn ghi nhật ký + báo lỗi API.
            self._result_handled = False
            self._handle_recognition_result(None, 0.0, "empty_database")
            return

        self._state = _STATE_RECOGNIZING
        self._result_handled = False
        self._cancel_requested = False
        self._camera_error_detail = ""
        self._set_camera_indicator("starting")
        self.recognize_page.set_running()
        self._secondary_begin_scan("Đang xác thực…")

        worker = CameraWorker(
            mode="recognize",
            camera_index=cfg.camera_index,
            window_sec=cfg.recognition_window_sec,
            known_people=people,
            match_threshold=cfg.match_threshold,
            parent=self,
        )
        self._start_worker(worker)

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
        cfg = self.config
        self._state = _STATE_REGISTERING
        self._pending_person = (name, phone)
        self._register_outcome = None
        self._cancel_requested = False
        self._camera_error_detail = ""
        self._set_camera_indicator("starting")
        self.register_page.clear_error()
        self.register_page.set_scanning()
        self._secondary_begin_scan("Đang quét khuôn mặt…")

        worker = CameraWorker(
            mode="register",
            camera_index=cfg.camera_index,
            parent=self,
        )
        self._start_worker(worker)

    # ============================================================ worker chung
    def _start_worker(self, worker: CameraWorker) -> None:
        worker.frame_ready.connect(self._on_frame)
        worker.status_changed.connect(self._on_status)
        worker.progress.connect(self._on_progress)
        worker.registered.connect(self._on_registered)
        worker.recognized.connect(self._on_recognized)
        worker.failed.connect(self._on_failed)
        worker.stopped.connect(self._on_worker_stopped)
        self._worker = worker
        worker.start()

    def _on_frame(self, image) -> None:
        self._last_frame = image
        if self._state == _STATE_RECOGNIZING:
            self._set_camera_indicator("on")
            self.recognize_page.camera.set_frame(image)
        elif self._state == _STATE_REGISTERING:
            self._set_camera_indicator("on")
            self.register_page.camera.set_frame(image)
        if self._secondary_attached():
            self._secondary.set_frame(image)

    def _on_status(self, text: str) -> None:
        if self._state == _STATE_RECOGNIZING:
            self.recognize_page.set_status(text)
        elif self._state == _STATE_REGISTERING:
            self.register_page.set_status(text)

    def _on_progress(self, remaining: float) -> None:
        if self._state == _STATE_RECOGNIZING and not self._result_handled:
            self.recognize_page.update_progress(remaining, self._active_window_sec)

    # ---------------------------------------------------------- kết quả quét
    def _on_recognized(self, person, confidence: float, reason: str) -> None:
        if self._state != _STATE_RECOGNIZING or self._result_handled:
            return
        self._result_handled = True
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
        window = self._active_window_sec or self.config.recognition_window_sec

        if person is None:
            title, detail = self._error_display(reason, confidence, self._camera_error_detail, window)
            if reason == "no_match":
                self.recognize_page.set_result_error(title, detail, pill_text="Không tồn tại")
                self._secondary_not_found("Không có trong dữ liệu sinh trắc.")
            elif reason == "empty_database":
                self.recognize_page.set_result_error(title, detail, pill_text="Không tồn tại")
                self._secondary_not_found("Chưa có dữ liệu sinh trắc trong ứng dụng.")
            else:
                self.recognize_page.set_result_error(title, detail)
                self._secondary_failed()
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
        if self._secondary_attached():
            self._secondary.set_scanning("Đang xác thực…")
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

    def _on_registered(self, embedding) -> None:
        if self._state != _STATE_REGISTERING or self._pending_person is None:
            return
        name, phone = self._pending_person
        if not name or not phone:
            return
        try:
            self.db.add_person(name, phone, embedding)
        except DuplicatePhoneError as exc:
            self._register_outcome = "error"
            self.register_page.set_scan_error(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._register_outcome = "error"
            self.register_page.set_scan_error(f"Không lưu được hồ sơ: {exc}")
            return

        self._register_outcome = "registered"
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

    def _on_failed(self, message: str) -> None:
        if self._state == _STATE_RECOGNIZING:
            if self._result_handled:
                return
            self._result_handled = True
            self._camera_error_detail = message
            self._handle_recognition_result(None, 0.0, "camera_error")
        elif self._state == _STATE_REGISTERING:
            self._register_outcome = "error"
            self.register_page.set_scan_error(message)

    def _on_worker_stopped(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.wait(1000)
            worker.deleteLater()
        self._set_camera_indicator("off")

        if self._state == _STATE_RECOGNIZING:
            self._state = _STATE_IDLE
            self.recognize_page.set_idle()
            if not self._result_handled:
                if self._cancel_requested:
                    self.recognize_page.set_result_cancelled()
                    self._secondary_finish_idle()
                else:
                    # Phòng trường hợp worker dừng bất ngờ không phát failed/recognized.
                    self._camera_error_detail = "Camera đã dừng bất ngờ."
                    self._handle_recognition_result(None, 0.0, "camera_error")
            self._result_handled = False
            self._cancel_requested = False
            self._refresh_log()

        elif self._state == _STATE_REGISTERING:
            self._state = _STATE_IDLE
            outcome = self._register_outcome
            if outcome is None:
                if self._cancel_requested:
                    self.register_page.set_scan_cancelled()
                else:
                    self.register_page.set_scan_error(
                        "Quét khuôn mặt đã dừng bất ngờ. Vui lòng thử lại."
                    )
            self._pending_person = None
            self._register_outcome = None
            self._cancel_requested = False
            self._secondary_finish_idle()
            self._refresh_people_data()
            self._refresh_log()

    def _cancel_active(self) -> None:
        if self._worker is None or self._state == _STATE_IDLE or self._cancel_requested:
            return
        if self._state == _STATE_RECOGNIZING and self._result_handled:
            return
        self._cancel_requested = True
        if self._state == _STATE_RECOGNIZING:
            self.recognize_page.set_stopping()
        elif self._state == _STATE_REGISTERING:
            self.register_page.set_stopping()
        self._worker.request_stop()

    # ==================================================================== API
    def _try_add_event(self, **kwargs) -> int | None:
        try:
            return self.db.add_event(**kwargs)
        except Exception:  # noqa: BLE001 - lỗi ghi log không được chặn luồng chính
            return None

    def _send_verify(
        self,
        event_id: int | None,
        name: str,
        phone: str,
        seq: int | None = None,
    ) -> None:
        """Gọi Auth API (thread nền) để xác thực học viên theo họ tên + SĐT."""
        if seq is None:
            seq = self._auth_seq

        worker = AuthVerifyWorker(name=name, phone=phone, client=self._api_client, parent=self)
        self._api_workers.add(worker)

        def on_done(result, eid: int | None = event_id, s: int = seq) -> None:
            self._on_api_done(eid, result, s)

        worker.done.connect(on_done)
        worker.finished.connect(lambda w=worker: self._api_workers.discard(w))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _on_api_done(
        self,
        event_id: int | None,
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
                    self._secondary_success(name, phone)
            elif outcome == OUTCOME_UNVERIFIED:
                self.recognize_page.set_result_unverified()
                self._secondary_unverified()
            else:
                self.recognize_page.set_result_api_error(detail)
                self._secondary_api_error(detail)
        if self.stack.currentWidget() in (self.log_page, self.settings_page):
            self._refresh_log()

    # ================================================================ CÀI ĐẶT
    def _on_save_settings(self, cfg: AppConfig) -> None:
        cfg = cfg.normalized()
        default_dir = resolve_storage_dir("", self._data_dir)
        try:
            target_dir = resolve_storage_dir(cfg.storage_dir, self._data_dir)
        except (OSError, ValueError) as exc:
            self.settings_page.set_feedback(f"Đường dẫn lưu dữ liệu không hợp lệ: {exc}", False)
            return
        cfg.storage_dir = "" if self._same_path(target_dir, default_dir) else str(target_dir)

        changing = not self._same_path(target_dir, self._storage_dir)
        if changing and (self._state != _STATE_IDLE or bool(self._api_workers)):
            self.settings_page.set_feedback(
                "Không thể đổi thư mục lưu dữ liệu khi camera đang quét hoặc đang chờ "
                "Auth API. Vui lòng thử lại sau.",
                False,
            )
            return

        new_db: Database | None = None
        copied = False
        target_existed = False
        if changing:
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
                if not target_dir.is_dir():
                    raise OSError("Đường dẫn không phải là thư mục.")
                probe = target_dir / f".facegate_write_test_{os.getpid()}"
                probe.write_bytes(b"")
                probe.unlink()
            except OSError as exc:
                self.settings_page.set_feedback(
                    f"Không ghi được vào thư mục lưu dữ liệu {target_dir}: {exc}", False
                )
                return

            target_db_path = target_dir / DB_FILENAME
            current_db_path = Path(self.db.path).expanduser().absolute()
            target_existed = target_db_path.exists()
            try:
                if not target_existed and current_db_path.is_file():
                    # Mang dữ liệu sinh trắc hiện có sang thư mục mới (giữ nguyên bản cũ).
                    copy_database(current_db_path, target_db_path)
                    copied = True
                new_db = Database(target_db_path)
            except Exception as exc:  # noqa: BLE001
                if not target_existed:
                    self._remove_created_db(target_db_path)
                self.settings_page.set_feedback(
                    f"Không mở được dữ liệu sinh trắc tại {target_dir}: {exc}", False
                )
                return

        try:
            save_config(self._config_file, cfg)
        except OSError as exc:
            if changing and not target_existed:
                # Không để lại file CSDL dở dang trong thư mục đích khi chưa lưu được cấu hình.
                self._remove_created_db(target_db_path)
            self.settings_page.set_feedback(f"Không ghi được config.json: {exc}", False)
            return

        self.config = cfg
        if changing and new_db is not None:
            self.db = new_db
            self._storage_dir = target_dir
            self._latest_event_id = None
            self._latest_auth_info = None
            self._refresh_people_data()
            self._refresh_log()
        self.recognize_page.set_window_seconds(self.config.recognition_window_sec)
        self._apply_secondary_screen()
        # Hiển thị đúng đường dẫn tuyệt đối hiện hành (xóa feedback cũ nếu có).
        self.settings_page.storage_edit.setText(str(self._storage_dir))
        if changing:
            if copied:
                note = (
                    "Đã sao chép dữ liệu sinh trắc hiện tại sang thư mục mới "
                    "(bản cũ được giữ nguyên)."
                )
            elif target_existed:
                note = "Đang dùng dữ liệu sinh trắc có sẵn trong thư mục mới."
            else:
                note = "Dữ liệu sinh trắc mới sẽ được lưu tại thư mục này."
            self.settings_page.set_feedback(f"Đã lưu cài đặt. {note}", True)
        else:
            self.settings_page.set_feedback(
                "Đã lưu cài đặt. Cấu hình mới áp dụng cho lần quét tiếp theo.", True
            )

    @staticmethod
    def _remove_created_db(db_file: Path) -> None:
        """Xoá file CSDL vừa tạo/copy dở (kèm file WAL/SHM) khi lưu cài đặt thất bại."""
        for suffix in ("", "-wal", "-shm"):
            try:
                Path(f"{db_file}{suffix}").unlink(missing_ok=True)
            except OSError:
                pass

    def _open_data_dir(self) -> None:
        try:
            self._storage_dir.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._storage_dir)))
        except Exception as exc:  # noqa: BLE001
            self.settings_page.set_feedback(f"Không mở được thư mục: {exc}", False)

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

    def _on_delete_person(self, person_id: int) -> None:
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
        confirmed = self._confirm(
            "Xóa nhật ký",
            "Xóa toàn bộ nhật ký đăng ký và nhận diện?\n\nHồ sơ người dùng và cài đặt không bị ảnh hưởng.",
            "Xóa nhật ký",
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
        worker = self._worker
        if worker is not None:
            worker.request_stop()
            worker.wait(2500)
        for api_worker in list(self._api_workers):
            try:
                api_worker.wait(400)
            except Exception:  # noqa: BLE001
                pass
        try:
            self._secondary.detach()
            self._secondary.close()
        except Exception:  # noqa: BLE001
            pass
        event.accept()
