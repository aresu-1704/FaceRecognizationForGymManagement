"""Trang "Cài đặt": Auth API tự động + nhật ký gọi API, camera, màn hình phụ, dữ liệu."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.api_client import (
    API_DEFAULT_PORT,
    API_FALLBACK_PORTS,
    API_HEALTH_PATH,
    API_HOST,
    API_SERVICE_NAME,
    API_VERIFY_PATH,
    format_api_ports,
)
from app.config import AppConfig, validate_config_form
from app.database import Event
from app.ui.log_page import api_pill_info, centered_cell
from app.ui.secondary_window import populate_screen_combo
from app.ui.theme import MUTED
from app.ui.widgets import Card, EmptyState, Pill, make_label, page_header
from app.utils import format_timestamp

_API_LOG_HEIGHT = 256
_API_ROW_HEIGHT = 42


def _field(label: str, widget: QWidget) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(make_label(label, "fieldLabel"))
    layout.addWidget(widget)
    return box


class SettingsPage(QWidget):
    save_requested = Signal(object)
    open_data_dir_requested = Signal()
    refresh_api_log_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)
        outer.addWidget(page_header("Cài đặt"))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setStyleSheet("background: transparent;")

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 2, 10, 2)
        col.setSpacing(10)

        # --------------------------------- Card Auth API tự động + nhật ký gọi API
        api_card = Card()
        api_lay = QVBoxLayout(api_card)
        api_lay.setContentsMargins(20, 14, 20, 14)
        api_lay.setSpacing(8)

        api_head = QHBoxLayout()
        api_head.setSpacing(10)
        api_head.addWidget(make_label("AUTH API & NHẬT KÝ GỌI API", "section"))
        api_head.addStretch(1)
        self.refresh_api_btn = QPushButton("Làm mới")
        self.refresh_api_btn.setObjectName("ghost")
        self.refresh_api_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_api_btn.setToolTip("Tải lại nhật ký gọi Auth API gần nhất.")
        api_head.addWidget(self.refresh_api_btn)
        api_lay.addLayout(api_head)

        self.api_info = make_label(
            f"Tự động kết nối {API_SERVICE_NAME} cùng máy: "
            f"POST http://{API_HOST}:{API_DEFAULT_PORT}{API_VERIFY_PATH} "
            f"(nếu cổng {API_DEFAULT_PORT} bận sẽ tự thử {format_api_ports(API_FALLBACK_PORTS)}). "
            "Không cần cấu hình URL/header.",
            "hint",
            wrap=True,
        )
        self.api_info.setToolTip(
            f"Trước mỗi lần xác thực, ứng dụng dò GET http://{API_HOST}:<cổng>{API_HEALTH_PATH} "
            f"và chỉ gọi loopback {API_HOST}, bỏ qua proxy."
        )
        api_lay.addWidget(self.api_info)

        self.api_summary = make_label("Chưa có lần gọi Auth API nào.", "hintDim", wrap=True)
        api_lay.addWidget(self.api_summary)

        self.api_stack = QStackedWidget()
        self.api_stack.setFixedHeight(_API_LOG_HEIGHT)
        self.api_empty = EmptyState(
            "∅",
            "Chưa có lần gọi API",
            "Khi nhận diện được khuôn mặt, ứng dụng sẽ tự gọi Auth API và hiển thị kết quả tại đây.",
        )

        self.api_table = QTableWidget(0, 5)
        api_headers = ["THỜI GIAN", "HỌ TÊN", "SỐ ĐIỆN THOẠI", "KẾT QUẢ", "CHI TIẾT"]
        self.api_table.setHorizontalHeaderLabels([""] * len(api_headers))
        for col_index, label in enumerate(api_headers):
            item = QTableWidgetItem(label)
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.api_table.setHorizontalHeaderItem(col_index, item)
        self.api_table.verticalHeader().setVisible(False)
        self.api_table.verticalHeader().setDefaultSectionSize(_API_ROW_HEIGHT)
        self.api_table.setShowGrid(False)
        self.api_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.api_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.api_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.api_table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.api_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.api_table.setWordWrap(False)
        api_header = self.api_table.horizontalHeader()
        api_header.setHighlightSections(False)
        api_header.setFixedHeight(40)
        for col_index, width in ((0, 148), (2, 110), (3, 150)):
            api_header.setSectionResizeMode(col_index, QHeaderView.ResizeMode.Fixed)
            self.api_table.setColumnWidth(col_index, width)
        api_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        api_header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        self.api_stack.addWidget(self.api_empty)
        self.api_stack.addWidget(self.api_table)
        api_lay.addWidget(self.api_stack)
        col.addWidget(api_card)

        # --------------------------------------------------------- Card camera
        cam_card = Card()
        cam_lay = QVBoxLayout(cam_card)
        cam_lay.setContentsMargins(20, 12, 20, 12)
        cam_lay.setSpacing(8)
        cam_lay.addWidget(make_label("CAMERA & NHẬN DIỆN", "section"))

        self.camera_spin = QSpinBox()
        self.camera_spin.setRange(0, 10)
        self.camera_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

        self.window_spin = QDoubleSpinBox()
        self.window_spin.setRange(3.0, 60.0)
        self.window_spin.setDecimals(0)
        self.window_spin.setSingleStep(1.0)
        self.window_spin.setSuffix(" giây")
        self.window_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

        self.threshold_spin = QDoubleSpinBox()
        self.threshold_spin.setRange(0.10, 0.95)
        self.threshold_spin.setDecimals(3)
        self.threshold_spin.setSingleStep(0.005)
        self.threshold_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

        cam_row = QHBoxLayout()
        cam_row.setSpacing(16)
        cam_row.addWidget(_field("CHỈ SỐ CAMERA", self.camera_spin), 1)
        cam_row.addWidget(_field("THỜI GIAN MỞ CAMERA", self.window_spin), 1)
        cam_row.addWidget(_field("NGƯỠNG KHỚP KHUÔN MẶT", self.threshold_spin), 1)
        cam_lay.addLayout(cam_row)
        col.addWidget(cam_card)

        # ----------------------------------------------------- Card màn hình phụ
        screen_card = Card()
        s_lay = QVBoxLayout(screen_card)
        s_lay.setContentsMargins(20, 12, 20, 12)
        s_lay.setSpacing(8)
        s_lay.addWidget(make_label("MÀN HÌNH PHỤ", "section"))

        self.screen_combo = QComboBox()
        self.screen_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.refresh_screens_btn = QPushButton("Làm mới")
        self.refresh_screens_btn.setObjectName("ghost")
        self.refresh_screens_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        screen_box = QWidget()
        screen_row = QHBoxLayout(screen_box)
        screen_row.setContentsMargins(0, 0, 0, 0)
        screen_row.setSpacing(10)
        screen_row.addWidget(self.screen_combo, 1)
        screen_row.addWidget(self.refresh_screens_btn, 0)
        s_lay.addWidget(_field("HIỂN THỊ CAMERA TRÊN MÀN HÌNH", screen_box))
        col.addWidget(screen_card)

        # ----------------------------------------------------------- Card dữ liệu
        data_card = Card()
        d_lay = QVBoxLayout(data_card)
        d_lay.setContentsMargins(20, 12, 20, 12)
        d_lay.setSpacing(8)
        d_lay.addWidget(make_label("DỮ LIỆU SINH TRẮC", "section"))

        self.storage_edit = QLineEdit()
        self.storage_edit.setPlaceholderText("Để trống để dùng thư mục dữ liệu mặc định")
        self.storage_edit.setToolTip(
            "Thư mục chứa file facegate.db (đặc trưng khuôn mặt + nhật ký). "
            "Bấm Lưu cài đặt để áp dụng."
        )
        self.choose_dir_btn = QPushButton("Chọn thư mục…")
        self.choose_dir_btn.setObjectName("ghost")
        self.choose_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_dir_btn = QPushButton("Mở thư mục dữ liệu")
        self.open_dir_btn.setObjectName("ghost")
        self.open_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        path_box = QWidget()
        path_row = QHBoxLayout(path_box)
        path_row.setContentsMargins(0, 0, 0, 0)
        path_row.setSpacing(10)
        path_row.addWidget(self.storage_edit, 1)
        path_row.addWidget(self.choose_dir_btn, 0)
        path_row.addWidget(self.open_dir_btn, 0)
        d_lay.addWidget(_field("THƯ MỤC LƯU DỮ LIỆU SINH TRẮC", path_box))
        d_lay.addWidget(
            make_label(
                "File facegate.db (đặc trưng khuôn mặt + nhật ký) nằm trong thư mục này. "
                "Khi đổi sang thư mục mới chưa có dữ liệu, dữ liệu hiện tại sẽ được sao chép sang; "
                "bản cũ vẫn được giữ nguyên.",
                "hintDim",
                wrap=True,
            )
        )
        col.addWidget(data_card)

        col.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        # Footer lưu
        footer = QHBoxLayout()
        footer.setSpacing(14)
        self.save_btn = QPushButton("Lưu cài đặt")
        self.save_btn.setObjectName("primary")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setFixedWidth(190)
        self.feedback = make_label("", "hint", wrap=True)
        footer.addWidget(self.save_btn)
        footer.addWidget(self.feedback, 1)
        outer.addLayout(footer)

        # Sự kiện
        self.save_btn.clicked.connect(self._on_save)
        self.choose_dir_btn.clicked.connect(self._on_choose_dir)
        self.open_dir_btn.clicked.connect(lambda: self.open_data_dir_requested.emit())
        self.refresh_screens_btn.clicked.connect(self._on_refresh_screens)
        self.refresh_api_btn.clicked.connect(lambda: self.refresh_api_log_requested.emit())
        self.screen_combo.currentIndexChanged.connect(self._clear_feedback)
        self.storage_edit.textChanged.connect(self._clear_feedback)
        for widget in (self.camera_spin, self.window_spin, self.threshold_spin):
            widget.valueChanged.connect(self._clear_feedback)

    def _on_choose_dir(self) -> None:
        """Mở hộp thoại chọn thư mục lưu dữ liệu sinh trắc."""
        current = self.storage_edit.text().strip()
        start_dir = Path.home()
        if current:
            candidate = Path(current).expanduser()
            if candidate.is_dir():
                start_dir = candidate
            elif candidate.parent.is_dir():
                start_dir = candidate.parent
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Chọn thư mục lưu dữ liệu sinh trắc",
            str(start_dir),
        )
        if chosen:
            self.storage_edit.setText(chosen)

    # -------------------------------------------------------------- màn hình phụ
    def _populate_screens(self, selected: str) -> None:
        populate_screen_combo(self.screen_combo, selected)

    def _on_refresh_screens(self) -> None:
        current = self.screen_combo.currentData() or ""
        self._populate_screens(current)
        self._clear_feedback()

    # ------------------------------------------------------- nhật ký gọi API
    def set_api_events(self, events: list[Event]) -> None:
        """Cập nhật bảng Nhật ký gọi API (chỉ các sự kiện có gọi Auth API)."""
        events = list(events)
        if not events:
            self.api_summary.setText("Chưa có lần gọi Auth API nào.")
            self.api_table.setRowCount(0)
            self.api_stack.setCurrentWidget(self.api_empty)
            return
        self.api_summary.setText(f"Hiển thị {len(events)} lần gọi gần nhất.")
        self._fill_api_table(events)
        self.api_stack.setCurrentWidget(self.api_table)

    def _fill_api_table(self, events: list[Event]) -> None:
        self.api_table.setRowCount(0)
        self.api_table.setRowCount(len(events))
        for row, event in enumerate(events):
            time_item = QTableWidgetItem(format_timestamp(event.created_at))
            time_item.setForeground(QColor(MUTED))
            self.api_table.setItem(row, 0, time_item)

            name_item = QTableWidgetItem(event.full_name or "—")
            if event.full_name:
                name_item.setToolTip(event.full_name)
            else:
                name_item.setForeground(QColor(MUTED))
            self.api_table.setItem(row, 1, name_item)

            phone_item = QTableWidgetItem(event.phone or "—")
            if event.phone:
                phone_item.setForeground(QColor("#C7D2E5"))
            else:
                phone_item.setForeground(QColor(MUTED))
            self.api_table.setItem(row, 2, phone_item)

            pill_text, pill_state, tip = api_pill_info(event)
            if pill_state == "muted" and pill_text == "—":
                result_item = QTableWidgetItem("—")
                result_item.setForeground(QColor(MUTED))
                self.api_table.setItem(row, 3, result_item)
            else:
                pill = Pill(pill_text, pill_state)
                pill.setToolTip(tip)
                self.api_table.setCellWidget(row, 3, centered_cell(pill))

            detail_item = QTableWidgetItem(event.api_detail or "—")
            detail_item.setToolTip(event.api_detail or "")
            if not event.api_detail:
                detail_item.setForeground(QColor(MUTED))
            else:
                detail_item.setForeground(QColor("#C7D2E5"))
            self.api_table.setItem(row, 4, detail_item)

            self.api_table.setRowHeight(row, _API_ROW_HEIGHT)

    # ------------------------------------------------------------------ config
    def load_config(self, config: AppConfig, storage_dir: Path) -> None:
        cfg = config.normalized()
        self.camera_spin.setValue(cfg.camera_index)
        self.window_spin.setValue(cfg.recognition_window_sec)
        self.threshold_spin.setValue(cfg.match_threshold)
        self._populate_screens(cfg.secondary_screen)
        self.storage_edit.setText(str(storage_dir))
        self.set_feedback("", True)
        self._clear_feedback()

    def _clear_feedback(self, *_args) -> None:
        self.feedback.setText("")

    def set_feedback(self, text: str, ok: bool = True) -> None:
        self.feedback.setText(text)
        color = "#6EE7B7" if ok else "#FDA4AF"
        self.feedback.setStyleSheet(f"font-size: 12px; color: {color};")

    def _on_save(self) -> None:
        cfg, error = validate_config_form(
            camera_index=int(self.camera_spin.value()),
            window_sec=float(self.window_spin.value()),
            threshold=float(self.threshold_spin.value()),
            secondary_screen=self.screen_combo.currentData() or "",
            storage_dir=self.storage_edit.text().strip(),
        )
        if error or cfg is None:
            self.set_feedback(error or "Dữ liệu không hợp lệ.", False)
            return
        self.save_requested.emit(cfg)
