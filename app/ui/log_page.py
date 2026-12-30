"""Trang "Nhật ký": lịch sử đăng ký, nhận diện và kết quả gửi API."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.database import Event
from app.ui.theme import DANGER, MUTED, SUCCESS
from app.ui.widgets import Card, EmptyState, Pill, make_label
from app.utils import format_percent, format_timestamp

_ROW_HEIGHT = 46


def api_pill_info(event: Event) -> tuple[str, str, str]:
    """Trả về (chữ ngắn, state màu, tooltip) cho trạng thái gọi Auth API."""
    status = event.api_status
    detail = event.api_detail or ""
    if status == "success":
        return "Hợp lệ", "ok", detail or "Auth API trả về true"
    if status == "rejected":
        return "Không hợp lệ", "error", detail or "Auth API trả về false"
    if status == "failed":
        return "Lỗi API", "error", detail or "Gọi Auth API thất bại"
    if status == "pending":
        return "Đang gọi…", "warn", detail or "Đang gọi Auth API…"
    if status == "skipped":
        return "Bỏ qua", "muted", detail or "Không gọi Auth API"
    return "—", "muted", ""


def centered_cell(
    widget: QWidget, margins: tuple[int, int, int, int] = (10, 0, 8, 0)
) -> QWidget:
    container = QWidget()
    container.setStyleSheet("background: transparent;")
    layout = QHBoxLayout(container)
    layout.setContentsMargins(*margins)
    layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    layout.addStretch(1)
    return container


class LogPage(QWidget):
    clear_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._events: list[Event] = []
        self._is_admin = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(16)
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title_col.addWidget(make_label("Nhật ký hoạt động", "h1"))
        self.subtitle = make_label("Chưa có sự kiện nào.", "subtitle")
        title_col.addWidget(self.subtitle)
        header.addLayout(title_col)
        header.addStretch(1)

        self.clear_btn = QPushButton("Xóa nhật ký")
        self.clear_btn.setObjectName("ghost")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setToolTip(
            "Xóa vĩnh viễn toàn bộ nhật ký khỏi cơ sở dữ liệu (chỉ admin)."
        )
        self.clear_btn.setEnabled(False)
        self.clear_btn.setVisible(False)
        header.addWidget(self.clear_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        card = Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.setSpacing(0)

        self.stack = QStackedWidget()
        self.empty = EmptyState("∅", "Chưa có nhật ký", "")

        self.table = QTableWidget(0, 7)
        header_labels = [
            "THỜI GIAN", "HOẠT ĐỘNG", "KẾT QUẢ", "HỌ TÊN", "SỐ ĐIỆN THOẠI", "ĐỘ KHỚP", "API"
        ]
        self.table.setHorizontalHeaderLabels([""] * len(header_labels))
        for col, label in enumerate(header_labels):
            item = QTableWidgetItem(label)
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setHorizontalHeaderItem(col, item)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setWordWrap(False)
        header_view = self.table.horizontalHeader()
        header_view.setHighlightSections(False)
        header_view.setFixedHeight(40)
        for col, width in ((0, 172), (1, 96), (2, 100), (4, 118), (5, 76)):
            header_view.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)

        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)
        card_layout.addWidget(self.stack)
        outer.addWidget(card, 1)

        self.clear_btn.clicked.connect(lambda: self.clear_requested.emit())

    # ------------------------------------------------------------------ data
    def set_admin(self, is_admin: bool) -> None:
        """Chỉ hiển thị nút xóa cứng nhật ký khi đã đăng nhập admin."""
        self._is_admin = bool(is_admin)
        self.clear_btn.setVisible(self._is_admin)
        self._update_clear_button()

    def _update_clear_button(self) -> None:
        self.clear_btn.setEnabled(self._is_admin and bool(self._events))

    def set_events(self, events: list[Event]) -> None:
        self._events = list(events)
        count = len(self._events)
        self._update_clear_button()
        if count == 0:
            self.subtitle.setText("Chưa có sự kiện nào.")
            self.stack.setCurrentWidget(self.empty)
            return
        self.subtitle.setText(f"Hiển thị {count} sự kiện gần nhất.")
        self._fill_table(self._events)
        self.stack.setCurrentWidget(self.table)

    def _fill_table(self, events: list[Event]) -> None:
        # Xoá hẳn dòng cũ trước khi dựng lại: setRowCount cùng số dòng sẽ giữ lại
        # cell widget (Pill API) của lần vẽ trước và đè lên nội dung mới.
        self.table.setRowCount(0)
        self.table.setRowCount(len(events))
        for row, event in enumerate(events):
            # Thời gian
            time_item = QTableWidgetItem(format_timestamp(event.created_at))
            time_item.setForeground(QColor(MUTED))
            self.table.setItem(row, 0, time_item)

            # Hoạt động
            action_text = "Đăng ký" if event.action == "register" else "Nhận diện"
            action_item = QTableWidgetItem(action_text)
            action_item.setForeground(QColor("#C7D2E5"))
            self.table.setItem(row, 1, action_item)

            # Kết quả
            if event.result == "success":
                result_item = QTableWidgetItem("Thành công")
                result_item.setForeground(QColor(SUCCESS))
            else:
                result_item = QTableWidgetItem("Thất bại")
                result_item.setForeground(QColor(DANGER))
            self.table.setItem(row, 2, result_item)

            # Họ tên
            name_item = QTableWidgetItem(event.full_name or "—")
            if event.full_name:
                name_item.setToolTip(event.full_name)
            else:
                name_item.setForeground(QColor(MUTED))
            self.table.setItem(row, 3, name_item)

            # Số điện thoại
            phone_item = QTableWidgetItem(event.phone or "—")
            if event.phone:
                phone_item.setForeground(QColor("#C7D2E5"))
            else:
                phone_item.setForeground(QColor(MUTED))
            self.table.setItem(row, 4, phone_item)

            # Độ khớp
            confidence_text = format_percent(event.confidence) if event.confidence is not None else "—"
            conf_item = QTableWidgetItem(confidence_text)
            if event.confidence is None:
                conf_item.setForeground(QColor(MUTED))
            self.table.setItem(row, 5, conf_item)

            # API
            pill_text, pill_state, tip = api_pill_info(event)
            if pill_state == "muted" and pill_text == "—":
                api_item = QTableWidgetItem("—")
                api_item.setForeground(QColor(MUTED))
                self.table.setItem(row, 6, api_item)
            else:
                pill = Pill(pill_text, pill_state)
                pill.setToolTip(tip)
                self.table.setCellWidget(row, 6, centered_cell(pill))

            # Tooltip tổng hợp cho cả hàng
            tooltip_parts = []
            if event.detail:
                tooltip_parts.append(event.detail)
            if event.api_detail and event.api_status in ("success", "failed", "rejected", "skipped"):
                tooltip_parts.append(f"API: {event.api_detail}")
            if tooltip_parts:
                tip_all = "\n".join(tooltip_parts)
                for col in (0, 1, 2, 3, 4, 5):
                    item = self.table.item(row, col)
                    if item is not None:
                        item.setToolTip(tip_all)

            self.table.setRowHeight(row, _ROW_HEIGHT)
