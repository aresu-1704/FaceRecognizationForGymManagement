"""Trang "Danh sách": xem, tìm kiếm và xoá người đã đăng ký."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.database import Person
from app.ui.theme import MUTED
from app.ui.widgets import Card, EmptyState, make_label
from app.utils import fold_text, format_timestamp

_ROW_HEIGHT = 50


class PeoplePage(QWidget):
    delete_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._people: list[Person] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(16)

        # Header + tìm kiếm
        header = QHBoxLayout()
        header.setSpacing(16)
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title_col.addWidget(make_label("Danh sách người dùng", "h1"))
        self.subtitle = make_label("0 người", "subtitle")
        title_col.addWidget(self.subtitle)
        header.addLayout(title_col)
        header.addStretch(1)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchInput")
        self.search_edit.setPlaceholderText("Tìm theo họ tên hoặc số điện thoại…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(280)
        header.addWidget(self.search_edit, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        # Card chứa bảng / trạng thái rỗng
        card = Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.setSpacing(0)

        self.stack = QStackedWidget()
        self.empty = EmptyState("?", "Chưa có người dùng nào", "")

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["", "", "", ""])
        for col, label in enumerate(("HỌ TÊN", "SỐ ĐIỆN THOẠI", "NGÀY THÊM", "")):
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
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 160)
        self.table.setColumnWidth(2, 180)
        self.table.setColumnWidth(3, 84)

        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)
        card_layout.addWidget(self.stack)
        outer.addWidget(card, 1)

        self.search_edit.textChanged.connect(self._apply_filter)

    # ------------------------------------------------------------------ data
    def set_people(self, people: list[Person]) -> None:
        self._people = list(people)
        self._apply_filter()

    def _apply_filter(self) -> None:
        query_raw = self.search_edit.text().strip()
        query = fold_text(query_raw)
        if query:
            filtered = [
                p
                for p in self._people
                if query in fold_text(p.full_name) or query in fold_text(p.phone)
            ]
        else:
            filtered = list(self._people)

        total = len(self._people)
        self.subtitle.setText(f"{total} người")

        if total == 0:
            self.empty.set_texts(
                "?",
                "Chưa có người dùng nào",
                "Chuyển sang “Thêm người” để đăng ký khuôn mặt.",
            )
            self.stack.setCurrentWidget(self.empty)
            return
        if not filtered:
            self.empty.set_texts(
                "?",
                "Không tìm thấy kết quả",
                f"Không có ai khớp với “{query_raw}”.",
            )
            self.stack.setCurrentWidget(self.empty)
            return

        self._fill_table(filtered)
        self.stack.setCurrentWidget(self.table)

    def _fill_table(self, people: list[Person]) -> None:
        self.table.setRowCount(len(people))
        for row, person in enumerate(people):
            # Họ tên
            name_item = QTableWidgetItem(person.full_name)
            name_item.setData(Qt.ItemDataRole.UserRole, person.id)
            name_item.setToolTip(person.full_name)
            name_font = QFont(name_item.font())
            name_font.setWeight(QFont.Weight.DemiBold)
            name_item.setFont(name_font)
            self.table.setItem(row, 0, name_item)

            # Số điện thoại
            phone_item = QTableWidgetItem(person.phone)
            phone_item.setForeground(QColor("#C7D2E5"))
            self.table.setItem(row, 1, phone_item)

            # Ngày thêm
            date_item = QTableWidgetItem(format_timestamp(person.created_at))
            date_item.setForeground(QColor(MUTED))
            self.table.setItem(row, 2, date_item)

            # Nút xóa
            delete_btn = QPushButton("Xóa")
            delete_btn.setObjectName("rowDanger")
            delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            delete_btn.setToolTip(f"Xóa {person.full_name} khỏi cơ sở dữ liệu")
            person_id = person.id
            delete_btn.clicked.connect(lambda _checked=False, pid=person_id: self.delete_requested.emit(pid))

            container = QWidget()
            container.setStyleSheet("background: transparent;")
            cell = QHBoxLayout(container)
            cell.setContentsMargins(4, 0, 4, 0)
            cell.addWidget(delete_btn, 0, Qt.AlignmentFlag.AlignCenter)
            self.table.setCellWidget(row, 3, container)
            self.table.setRowHeight(row, _ROW_HEIGHT)
