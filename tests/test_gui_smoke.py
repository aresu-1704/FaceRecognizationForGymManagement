"""Smoke test giao diện (offscreen, không cần camera/API thật)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tests._qt import ensure_app

import mongomock
import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QFont, QImage, QShortcut
from PySide6.QtWidgets import QDialog

from app.api_client import VerifyResult
from app.config import AppConfig
from app.backup import BACKUP_FORMAT
from app.database import Database, DatabaseUnavailableError
from app.ui.main_window import MainWindow
from app.ui.theme import STYLESHEET
from app.ui.widgets import Pill


class FakeLiveWorker(QObject):
    """Camera giả cho test giao diện: ghi lại chế độ và không mở thiết bị thật."""

    frame_ready = Signal(object)
    status_changed = Signal(str)
    scanning_started = Signal()
    scanning_stopped = Signal()
    registered = Signal(object)
    recognized = Signal(object, float, str)
    failed = Signal(str)
    camera_ready = Signal()
    stopped = Signal()

    created: list["FakeLiveWorker"] = []

    def __init__(self, **kwargs):
        super().__init__(kwargs.get("parent"))
        self.kwargs = kwargs
        self.modes: list[str] = []
        self.started = False
        self.stopped_request = False
        FakeLiveWorker.created.append(self)

    def start(self):
        self.started = True

    def start_auto_recognition(self, people=None, match_threshold=None, window_sec=None):
        self.modes.append("auto")
        self.last_people = list(people or [])

    def start_recognition(self, people=None, match_threshold=None, window_sec=None):
        self.modes.append("recognize")

    def start_registration(self):
        self.modes.append("register")

    def show_preview(self):
        self.modes.append("preview")

    def update_recognition(self, people=None, match_threshold=None, window_sec=None):
        self.last_people = list(people or [])

    def request_stop(self):
        self.stopped_request = True

    def wait(self, *args):
        return True

    def deleteLater(self):
        pass


class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ensure_app()
        cls.app.setStyle("Fusion")
        font = QFont(cls.app.font())
        font.setPixelSize(13)
        cls.app.setFont(font)
        cls.app.setStyleSheet(STYLESHEET)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.mongo_client = mongomock.MongoClient()
        self.db = Database("mongodb://localhost", "facegate_gui_test", client=self.mongo_client)
        self.cfg = AppConfig(recognition_window_sec=10.0).normalized()
        self.config_file = self.tmp / "config.json"
        self.window = MainWindow(
            database=self.db,
            config=self.cfg,
            config_file=self.config_file,
            data_directory=self.tmp,
            start_camera=False,
        )
        self.window.show()
        self._flush()

    def tearDown(self):
        self.window.close()
        self._flush()
        self.window.deleteLater()
        self._flush()
        self._tmp.cleanup()

    def _flush(self):
        for _ in range(3):
            self.app.processEvents()

    def _login(self):
        self.assertTrue(self.window.login_admin("admin", "010605"))
        self.assertTrue(self.window.is_admin)

    def _add_person(self, name: str, phone: str):
        vec = np.zeros(128, dtype=np.float32)
        vec[0] = 1.0
        return self.db.add_person(name, phone, vec)

    def _capture_verify(self):
        """Thay _send_verify bằng bản ghi lại lời gọi để test luồng API không cần mạng."""
        calls: list[dict] = []

        def fake_send(event_id, name, phone, seq=None):
            calls.append({"event_id": event_id, "name": name, "phone": phone, "seq": seq})

        self.window._send_verify = fake_send
        return calls

    @staticmethod
    def _pill_in_cell(table, row: int, col: int) -> Pill:
        cell = table.cellWidget(row, col)
        assert cell is not None, f"Không có pill ở hàng {row}, cột {col}"
        pills = cell.findChildren(Pill)
        assert len(pills) == 1, f"Cần đúng 1 pill, thấy {len(pills)}"
        return pills[0]

    # ------------------------------------------------------------ điều hướng
    def test_pages_and_navigation(self):
        w = self.window
        self.assertIs(w.stack.currentWidget(), w.recognize_page)
        # Chưa đăng nhập: ẩn các trang chỉ dành cho quản trị.
        self.assertFalse(w._nav_buttons["people"].isVisible())
        self.assertFalse(w._nav_buttons["settings"].isVisible())
        # Trang công khai mở được khi chưa đăng nhập
        for key in ("register", "log", "recognize"):
            w._goto(key)
            self.assertIs(w.stack.currentWidget(), w._pages[key])
            self.assertTrue(w._nav_buttons[key].isChecked())
            self.assertEqual(sum(b.isChecked() for b in w._nav_buttons.values()), 1)
        # Trang quản trị mở được sau khi đăng nhập admin
        self._login()
        self._flush()
        self.assertTrue(w._nav_buttons["people"].isVisible())
        self.assertTrue(w._nav_buttons["settings"].isVisible())
        for key in ("people", "settings", "recognize"):
            w._goto(key)
            self.assertIs(w.stack.currentWidget(), w._pages[key])
            self.assertTrue(w._nav_buttons[key].isChecked())
            self.assertEqual(sum(b.isChecked() for b in w._nav_buttons.values()), 1)
        self.assertEqual(w.db_count_label.text(), "0 người")
        self.assertIn("Camera: Sẵn sàng", w.cam_label.text())

    # ------------------------------------------------------------- quản trị
    def test_admin_gate_and_login_session(self):
        w = self.window
        self.assertFalse(w.is_admin)
        self.assertEqual(w.auth_status.text(), "Chưa đăng nhập")
        self.assertEqual(w.auth_btn.text(), "Đăng nhập quản trị")
        self.assertIn("quản trị", w._nav_buttons["people"].toolTip())
        self.assertIn("quản trị", w._nav_buttons["settings"].toolTip())
        # Chức năng chỉ dành cho admin bị ẩn khi chưa đăng nhập.
        self.assertFalse(w._nav_buttons["people"].isVisible())
        self.assertFalse(w._nav_buttons["settings"].isVisible())

        calls: list[int] = []

        def cancel_prompt() -> bool:
            calls.append(1)
            return False

        w._prompt_admin_login = cancel_prompt

        # Hủy đăng nhập -> không vào được Danh sách / Cài đặt, nút đang chọn trở về trang cũ
        for key in ("people", "settings"):
            with self.subTest(blocked=key):
                w._goto(key)
                self._flush()
                self.assertIs(w.stack.currentWidget(), w.recognize_page)
                self.assertTrue(w._nav_buttons["recognize"].isChecked())
                self.assertFalse(w._nav_buttons[key].isChecked())
        self.assertEqual(len(calls), 2)

        # Trang công khai vẫn mở bình thường
        w._goto("register")
        self.assertIs(w.stack.currentWidget(), w.register_page)
        w._goto("log")
        self.assertIs(w.stack.currentWidget(), w.log_page)
        w._goto("recognize")
        self.assertIs(w.stack.currentWidget(), w.recognize_page)

        # Sai tài khoản không mở khóa
        self.assertFalse(w.login_admin("admin", "0106056"))
        self.assertFalse(w.login_admin("user", "010605"))
        self.assertFalse(w.login_admin("", ""))
        self.assertFalse(w.is_admin)

        # Đúng tài khoản qua hộp thoại khi bấm Danh sách -> mở khóa và vào trang
        def prompt_ok() -> bool:
            calls.append(2)
            return w.login_admin("admin", "010605")

        w._prompt_admin_login = prompt_ok
        w._goto("people")
        self._flush()
        self.assertEqual(calls, [1, 1, 2])
        self.assertTrue(w.is_admin)
        self.assertIs(w.stack.currentWidget(), w.people_page)
        self.assertTrue(w._nav_buttons["people"].isChecked())
        self.assertEqual(w.auth_status.text(), "Đã đăng nhập (admin)")
        self.assertEqual(w.auth_btn.text(), "Đăng xuất")
        self.assertEqual(w._nav_buttons["people"].toolTip(), "")
        self.assertEqual(w._nav_buttons["settings"].toolTip(), "")
        self.assertTrue(w._nav_buttons["people"].isVisible())
        self.assertTrue(w._nav_buttons["settings"].isVisible())

        # Đã đăng nhập thì Cài đặt mở thẳng, không hỏi lại
        w._goto("settings")
        self._flush()
        self.assertIs(w.stack.currentWidget(), w.settings_page)
        self.assertEqual(calls, [1, 1, 2])

        # Đăng xuất khi đang ở Cài đặt -> quay về Nhận diện, khóa lại
        w._prompt_admin_login = cancel_prompt
        w.logout_admin()
        self._flush()
        self.assertFalse(w.is_admin)
        self.assertIs(w.stack.currentWidget(), w.recognize_page)
        self.assertTrue(w._nav_buttons["recognize"].isChecked())
        self.assertEqual(w.auth_status.text(), "Chưa đăng nhập")
        self.assertEqual(w.auth_btn.text(), "Đăng nhập quản trị")
        self.assertFalse(w._nav_buttons["people"].isVisible())
        self.assertFalse(w._nav_buttons["settings"].isVisible())
        w._goto("settings")
        self._flush()
        self.assertIs(w.stack.currentWidget(), w.recognize_page)

    def test_auth_button_logs_in_and_out(self):
        w = self.window
        w._prompt_admin_login = lambda: w.login_admin("admin", "010605")
        w.auth_btn.click()
        self._flush()
        self.assertTrue(w.is_admin)
        self.assertEqual(w.auth_btn.text(), "Đăng xuất")
        w._goto("people")
        self._flush()
        self.assertIs(w.stack.currentWidget(), w.people_page)

        w.auth_btn.click()
        self._flush()
        self.assertFalse(w.is_admin)
        self.assertIs(w.stack.currentWidget(), w.recognize_page)
        self.assertEqual(w.auth_btn.text(), "Đăng nhập quản trị")

        # Bấm đăng nhập nhưng hủy hộp thoại -> vẫn đăng xuất
        w._prompt_admin_login = lambda: False
        w.auth_btn.click()
        self._flush()
        self.assertFalse(w.is_admin)
        self.assertIs(w.stack.currentWidget(), w.recognize_page)

    def test_main_screen_has_no_api_box_and_hides_admin_shortcuts(self):
        w = self.window
        page = w.recognize_page
        # Ô API (và nút xem nhật ký gọi API) đã bị loại khỏi màn hình chính.
        for removed in ("api_pill", "api_detail", "api_endpoint", "api_log_btn"):
            self.assertFalse(hasattr(page, removed), removed)
        # Khi chưa đăng nhập, Danh sách / Cài đặt bị ẩn khỏi sidebar.
        self.assertFalse(w._nav_buttons["people"].isVisible())
        self.assertFalse(w._nav_buttons["settings"].isVisible())
        self.assertFalse(w._nav_buttons["register"].isHidden())
        self.assertFalse(w._nav_buttons["log"].isHidden())
        # Gọi trực tiếp _goto vẫn được bảo vệ bởi đăng nhập quản trị.
        w._prompt_admin_login = lambda: False
        w._goto("settings")
        self._flush()
        self.assertFalse(w.is_admin)
        self.assertIs(w.stack.currentWidget(), w.recognize_page)

        self._login()
        self._flush()
        self.assertTrue(w._nav_buttons["people"].isVisible())
        self.assertTrue(w._nav_buttons["settings"].isVisible())
        w._goto("settings")
        self._flush()
        self.assertIs(w.stack.currentWidget(), w.settings_page)

    def test_recognize_layout_camera_on_top_result_below_without_activation(self):
        w = self.window
        page = w.recognize_page
        self._flush()
        cam = page.camera.geometry()
        res = page.result_card.geometry()
        # Camera nằm trên, chiếm toàn bộ chiều ngang.
        self.assertEqual(cam.left(), 0)
        self.assertEqual(cam.width(), page.width())
        self.assertLess(cam.bottom(), res.top())
        self.assertLess(res.bottom(), page.height())
        self.assertEqual(res.width(), page.width())
        self.assertEqual(page.result_avatar.parentWidget(), page.result_card)
        # Không còn nút kích hoạt, hủy phiên hay nút màn hình phụ trên giao diện chính.
        for removed in (
            "trigger_btn",
            "trigger_card",
            "cancel_btn",
            "secondary_btn",
            "progress",
        ):
            self.assertFalse(hasattr(page, removed), removed)
        # Phím F9 vẫn kích hoạt thủ công; Esc hủy quét đăng ký.
        shortcuts = [s.key().toString() for s in w.findChildren(QShortcut)]
        self.assertIn("F9", shortcuts)
        self.assertIn("Esc", shortcuts)
        self.assertIn("Tự động nhận diện", page.status_label.text())
        self.assertEqual(page.mode_pill.text(), "Sẵn sàng")

    # --------------------------------------------------------------- đăng ký
    def test_register_form_validation_does_not_open_camera(self):
        w = self.window
        w._goto("register")
        w.register_page.start_btn.click()
        self._flush()
        self.assertTrue(w.register_page.form_error.isVisible())
        self.assertIn("họ và tên", w.register_page.form_error.text())
        self.assertEqual(w._state, "idle")
        self.assertIsNone(w._camera_worker)

        w.register_page.name_edit.setText("Nguyễn Văn An")
        w.register_page.phone_edit.setText("123")
        w.register_page.start_btn.click()
        self._flush()
        self.assertIn("Số điện thoại không hợp lệ", w.register_page.form_error.text())
        self.assertIsNone(w._camera_worker)

        # Sửa input thì lỗi biến mất
        w.register_page.phone_edit.setText("0912 345 678")
        self._flush()
        self.assertFalse(w.register_page.form_error.isVisible())

    def test_duplicate_phone_is_rejected_before_camera(self):
        w = self.window
        self._add_person("Nguyễn Văn An", "0912345678")
        w._refresh_people_data()
        w._goto("register")
        w.register_page.name_edit.setText("Người Trùng")
        w.register_page.phone_edit.setText("0912 345 678")
        w.register_page.start_btn.click()
        self._flush()
        self.assertIn("đã được đăng ký cho Nguyễn Văn An", w.register_page.form_error.text())
        self.assertEqual(w._state, "idle")
        self.assertIsNone(w._camera_worker)
        self.assertEqual(w.db.count_people(), 1)

    # ------------------------------------------------------------ nhận diện
    def test_empty_database_recognition_reports_error_and_does_not_call_api(self):
        w = self.window
        calls = self._capture_verify()
        # Camera liên tục báo có khuôn mặt khi CSDL trống (không cần bấm kích hoạt).
        w._on_recognized(None, 0.0, "empty_database")
        self._flush()
        self.assertEqual(w._state, "idle")
        self.assertEqual(calls, [])
        self.assertEqual(w.recognize_page.result_title.text(), "Người dùng không tồn tại")
        self.assertIn("Chưa có dữ liệu sinh trắc", w.recognize_page.result_sub.text())
        self.assertIn("Vui lòng thử lại", w.recognize_page.result_sub.text())
        self.assertEqual(w.recognize_page.result_pill.text(), "Không tồn tại")

        events = w.db.list_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].action, "recognize")
        self.assertEqual(events[0].result, "error")
        self.assertIsNone(events[0].api_status)
        self.assertIn("Chưa có dữ liệu sinh trắc", events[0].detail)
        self.assertIn("Vui lòng thử lại", events[0].detail)
        self.assertEqual(w.db.list_api_events(), [])

        w._goto("log")
        self.assertIs(w.log_page.stack.currentWidget(), w.log_page.table)
        self.assertEqual(w.log_page.table.rowCount(), 1)
        self.assertIn("1 sự kiện", w.log_page.subtitle.text())
        api_item = w.log_page.table.item(0, 6)
        self.assertIsNotNone(api_item)
        self.assertEqual(api_item.text(), "—")

    # ------------------------------------------------------------- danh sách
    def test_people_search_is_accent_insensitive(self):
        w = self.window
        self._login()
        self._add_person("Nguyễn Văn An", "0912345678")
        self._add_person("Trần Thị Bích", "0987654321")
        w._refresh_people_data()
        w._goto("people")
        page = w.people_page
        self.assertEqual(page.subtitle.text(), "2 người")
        self.assertIs(page.stack.currentWidget(), page.table)
        self.assertEqual(page.table.rowCount(), 2)

        page.search_edit.setText("bich")
        self._flush()
        self.assertIs(page.stack.currentWidget(), page.table)
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 0).text(), "Trần Thị Bích")

        page.search_edit.setText("nguyen")
        self._flush()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 0).text(), "Nguyễn Văn An")

        page.search_edit.setText("zzz")
        self._flush()
        self.assertIs(page.stack.currentWidget(), page.empty)
        self.assertEqual(page.empty._title.text(), "Không tìm thấy kết quả")

        page.search_edit.setText("")
        self._flush()
        self.assertEqual(page.table.rowCount(), 2)

    def test_people_empty_state(self):
        w = self.window
        self._login()
        w._goto("people")
        self.assertIs(w.people_page.stack.currentWidget(), w.people_page.empty)
        self.assertEqual(w.people_page.empty._title.text(), "Chưa có người dùng nào")

    # ------------------------------------------------------------------ log
    def test_log_page_shows_api_status(self):
        w = self.window
        eid = w.db.add_event(
            "recognize",
            "error",
            "Nguyễn Văn An",
            "0912345678",
            confidence=0.91,
            api_status="failed",
            api_detail="127.0.0.1:5088 · HTTP 500 · boom",
        )
        w.db.add_event(
            "recognize",
            "success",
            "Nguyễn Văn An",
            "0912345678",
            confidence=0.95,
            api_status="success",
            api_detail="127.0.0.1:5088 · HTTP 200 · true",
        )
        w.db.add_event(
            "recognize",
            "error",
            "Nguyễn Văn An",
            "0912345678",
            confidence=0.89,
            api_status="rejected",
            api_detail="127.0.0.1:5088 · HTTP 200 · false",
        )
        w.db.add_event("recognize", "error", detail="Không phát hiện khuôn mặt")
        w._refresh_log()
        w._goto("log")
        page = w.log_page
        self.assertEqual(page.table.rowCount(), 4)

        # Dòng mới nhất trước: không gọi API, rejected, success, failed.
        self.assertEqual(page.table.item(0, 6).text(), "—")
        rejected_pill = self._pill_in_cell(page.table, 1, 6)
        self.assertEqual(rejected_pill.text(), "Không hợp lệ")
        self.assertIn("false", rejected_pill.toolTip())
        self.assertEqual(page.table.item(1, 2).text(), "Thất bại")

        ok_pill = self._pill_in_cell(page.table, 2, 6)
        self.assertEqual(ok_pill.text(), "Hợp lệ")
        self.assertIn("HTTP 200", ok_pill.toolTip())
        self.assertEqual(page.table.item(2, 1).text(), "Nhận diện")
        self.assertEqual(page.table.item(2, 3).text(), "Nguyễn Văn An")
        self.assertEqual(page.table.item(2, 4).text(), "0912345678")
        self.assertEqual(page.table.item(2, 5).text(), "95.0%")
        self.assertEqual(page.table.item(2, 2).text(), "Thành công")

        failed_pill = self._pill_in_cell(page.table, 3, 6)
        self.assertEqual(failed_pill.text(), "Lỗi API")
        self.assertIn("boom", failed_pill.toolTip())
        self.assertTrue(w.db.list_events()[0].id > eid)

        # Vẽ lại cùng số dòng nhưng sự kiện mới nhất không gọi API: pill cũ phải biến mất.
        self.db.update_event_api(eid, "pending", "Đang gọi…")
        w._refresh_log()
        self.assertEqual(page.table.rowCount(), 4)
        self.assertEqual(self._pill_in_cell(page.table, 3, 6).text(), "Đang gọi…")
        self.db.clear_events()
        self.db.add_event("recognize", "error", detail="Không phát hiện khuôn mặt")
        self.db.add_event(
            "recognize", "success", "Nguyễn Văn An", "0912345678",
            api_status="success", api_detail="HTTP 200 · true",
        )
        self.db.add_event("recognize", "error", detail="Không phát hiện khuôn mặt")
        self.db.add_event("recognize", "error", detail="Không phát hiện khuôn mặt")
        w._refresh_log()
        self.assertEqual(page.table.rowCount(), 4)
        self.assertIsNone(page.table.cellWidget(0, 6))
        self.assertEqual(page.table.item(0, 6).text(), "—")
        self.assertIsNone(page.table.cellWidget(1, 6))
        self.assertEqual(page.table.item(1, 6).text(), "—")
        self.assertEqual(self._pill_in_cell(page.table, 2, 6).text(), "Hợp lệ")
        self.assertIsNone(page.table.cellWidget(3, 6))
        self.assertEqual(page.table.item(3, 6).text(), "—")

    def test_admin_only_hard_delete_log(self):
        w = self.window
        w.db.add_event("recognize", "error", detail="Không phát hiện khuôn mặt")
        w._refresh_log()
        w._goto("log")
        page = w.log_page

        # Chưa đăng nhập: nút xóa nhật ký bị ẩn và gọi thẳng cũng bị chặn.
        self.assertFalse(page.clear_btn.isVisible())
        w._prompt_admin_login = lambda: False
        w._on_clear_log()
        self._flush()
        self.assertEqual(len(w.db.list_events()), 1)

        # Đăng nhập admin: nút hiện ra; hủy xác nhận thì giữ nguyên nhật ký.
        self._login()
        w._refresh_log()
        self._flush()
        self.assertTrue(page.clear_btn.isVisible())
        self.assertTrue(page.clear_btn.isEnabled())
        w._confirm = lambda *args: False
        page.clear_btn.click()
        self._flush()
        self.assertEqual(len(w.db.list_events()), 1)

        # Đồng ý: xóa cứng khỏi MongoDB Atlas, không thể khôi phục.
        w._confirm = lambda *args: True
        page.clear_btn.click()
        self._flush()
        self.assertEqual(w.db.list_events(), [])
        self.assertEqual(
            self.mongo_client["facegate_gui_test"]["events"].count_documents({}), 0
        )
        self.assertIs(page.stack.currentWidget(), page.empty)
        self.assertFalse(page.clear_btn.isEnabled())

        # Đăng xuất: nút xóa nhật ký bị ẩn lại.
        w.logout_admin()
        self._flush()
        self.assertFalse(page.clear_btn.isVisible())

    # -------------------------------------------------------------- cài đặt
    def test_settings_has_no_manual_api_config_and_saves_camera_settings(self):
        w = self.window
        self._login()
        w._goto("settings")
        page = w.settings_page
        # Không còn tùy chọn/ô nhập thư mục lưu dữ liệu cục bộ (SQLite).
        for removed in (
            "storage_edit",
            "choose_dir_btn",
            "open_dir_btn",
            "data_dir_label",
            "url_edit",
            "headers_edit",
            "timeout_spin",
        ):
            self.assertFalse(hasattr(page, removed), removed)
        self.assertEqual(page.mongodb_uri_edit.text(), "")
        self.assertEqual(page.mongodb_db_edit.text(), "facegate")
        self.assertEqual(page.backup_dir_edit.text(), "")
        self.assertIn("Chưa cấu hình MongoDB Atlas", page.connection_status.text())
        for widget in (
            page.mongodb_uri_edit,
            page.mongodb_db_edit,
            page.test_connection_btn,
            page.backup_dir_edit,
            page.choose_backup_dir_btn,
            page.backup_btn,
            page.import_legacy_btn,
            page.import_backup_btn,
        ):
            self.assertTrue(widget.isVisible(), widget)
        self.assertIn("GymManagement Auth API", page.api_info.text())
        self.assertIn("127.0.0.1:5088/api/verify", page.api_info.text())
        self.assertIn("5089–5098", page.api_info.text())
        self.assertIn("Không cần cấu hình", page.api_info.text())
        self.assertIs(page.api_stack.currentWidget(), page.api_empty)
        self.assertIn("Chưa có lần gọi", page.api_summary.text())

        # Chưa lưu gì -> chưa có config.json
        self.assertFalse(self.config_file.exists())

        # Màn hình phụ đã bị loại bỏ khỏi Cài đặt.
        for removed in ("screen_combo", "refresh_screens_btn"):
            self.assertFalse(hasattr(page, removed), removed)

        page.camera_spin.setValue(2)
        page.window_spin.setValue(15)
        page.threshold_spin.setValue(0.5)
        page.backup_dir_edit.setText(str(self.tmp / "backups"))
        page.save_btn.click()
        self._flush()
        self.assertIn("Đã lưu cài đặt", page.feedback.text())
        self.assertTrue(self.config_file.exists())
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(
            saved,
            {
                "camera_index": 2,
                "recognition_window_sec": 15.0,
                "match_threshold": 0.5,
                "mongodb_uri": "",
                "mongodb_database": "facegate",
                "backup_dir": str(self.tmp / "backups"),
            },
        )
        for removed in (
            "api_url",
            "api_headers",
            "api_timeout_sec",
            "secondary_screen",
            "storage_dir",
        ):
            self.assertNotIn(removed, saved)
        self.assertEqual(w.config.camera_index, 2)
        self.assertEqual(w.config.recognition_window_sec, 15.0)
        self.assertEqual(w.config.match_threshold, 0.5)
        self.assertEqual(w.config.backup_dir, str(self.tmp / "backups"))
        self.assertEqual(w.recognize_page._window_sec, 15.0)
        # Chưa đổi thông tin MongoDB nên vẫn dùng CSDL đã tiêm ban đầu.
        self.assertIs(w.db, self.db)

    def test_settings_mongo_connection_save_test_and_failure(self):
        w = self.window
        self._login()
        w._goto("settings")
        page = w.settings_page

        # Chưa nhập URI -> kiểm tra kết nối báo lỗi, không gọi mạng.
        page.test_connection_btn.click()
        self._flush()
        self.assertIn("Vui lòng nhập chuỗi kết nối", page.connection_status.text())

        created: list[tuple[str, str]] = []

        def fake_database(uri, database, **kwargs):
            created.append((uri, database))
            return Database(uri, database, client=mongomock.MongoClient())

        with patch("app.ui.main_window.Database", side_effect=fake_database):
            page.mongodb_uri_edit.setText("mongodb+srv://user:secret@cluster.example.net/")
            page.mongodb_db_edit.setText("facegate_cloud")
            page.test_connection_btn.click()
            self._flush()
            self.assertIn("Kết nối thành công", page.connection_status.text())
            self.assertEqual(created[-1], ("mongodb+srv://user:secret@cluster.example.net/", "facegate_cloud"))

            old_db = w.db
            page.save_btn.click()
            self._flush()
            self.assertIn("Đã lưu cài đặt", page.feedback.text())
            self.assertNotEqual(w.db, old_db)
            self.assertEqual(w.db.database_name, "facegate_cloud")
            self.assertTrue(w._owns_db)
            self.assertIn("Kết nối MongoDB Atlas thành công", page.connection_status.text())
            saved = json.loads(self.config_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["mongodb_uri"], "mongodb+srv://user:secret@cluster.example.net/")
            self.assertEqual(saved["mongodb_database"], "facegate_cloud")

        class BrokenDatabase:
            def __init__(self, *args, **kwargs):
                pass

            def ping(self):
                raise DatabaseUnavailableError("mất kết nối thử nghiệm")

            def close(self):
                pass

        with patch("app.ui.main_window.Database", return_value=BrokenDatabase()):
            page.mongodb_uri_edit.setText("mongodb+srv://user:secret@other.example.net/")
            page.mongodb_db_edit.setText("other_cloud")
            page.save_btn.click()
            self._flush()
            self.assertIn("Không kết nối được MongoDB Atlas", page.feedback.text())
            self.assertIn("Kết nối thất bại", page.connection_status.text())
            # Cấu hình cũ và CSDL cũ được giữ nguyên khi kết nối mới thất bại.
            self.assertEqual(w.config.mongodb_database, "facegate_cloud")
            self.assertEqual(w.db.database_name, "facegate_cloud")
            saved = json.loads(self.config_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["mongodb_database"], "facegate_cloud")
            self.assertEqual(saved["mongodb_uri"], "mongodb+srv://user:secret@cluster.example.net/")

    def test_settings_backup_path_and_import_backup(self):
        w = self.window
        self._login()
        person = self._add_person("Nguyễn Văn An", "0912345678")
        w.db.add_event("register", "success", "Nguyễn Văn An", "0912345678", detail="Đăng ký")
        w.db.add_event(
            "recognize", "success", "Nguyễn Văn An", "0912345678",
            confidence=0.91, api_status="success", api_detail="HTTP 200 · true",
        )
        w._refresh_people_data()
        w._refresh_log()
        w._goto("settings")
        page = w.settings_page

        backup_dir = self.tmp / "my-backups"
        page.backup_dir_edit.setText(str(backup_dir))
        page.backup_btn.click()
        self._flush()
        self.assertIn("Đã sao lưu dữ liệu vào", page.data_feedback.text())
        files = sorted(backup_dir.glob("facegate-backup-*.json"))
        self.assertEqual(len(files), 1)
        backup_file = files[0]
        self.assertIn(str(backup_file), page.data_feedback.text())
        payload = json.loads(backup_file.read_text(encoding="utf-8"))
        self.assertEqual(payload["format"], BACKUP_FORMAT)
        self.assertEqual(len(payload["people"]), 1)
        self.assertEqual(len(payload["events"]), 2)

        # Bấm sao lưu lần 2 ngay trong cùng giây không ghi đè tệp cũ.
        page.backup_btn.click()
        self._flush()
        files = sorted(backup_dir.glob("facegate-backup-*.json"))
        self.assertEqual(len(files), 2)

        # Nhập bản sao lưu vào một CSDL Atlas khác (giả lập bằng mongomock).
        fresh_db = Database("mongodb://localhost", "restored_gui", client=mongomock.MongoClient())
        w2 = MainWindow(
            database=fresh_db,
            config=self.cfg,
            config_file=self.tmp / "config2.json",
            data_directory=self.tmp,
            start_camera=False,
        )
        try:
            self.assertTrue(w2.login_admin("admin", "010605"))
            w2._goto("settings")
            w2._on_import_backup(str(backup_file))
            self._flush()
            self.assertIn("Đã nhập dữ liệu từ bản sao lưu", w2.settings_page.data_feedback.text())
            self.assertIn("1 người dùng mới", w2.settings_page.data_feedback.text())
            self.assertIn("2 sự kiện", w2.settings_page.data_feedback.text())
            self.assertEqual(fresh_db.count_people(), 1)
            loaded = fresh_db.person_by_phone("0912345678")
            self.assertEqual(loaded.full_name, "Nguyễn Văn An")
            np.testing.assert_allclose(loaded.embedding, person.embedding)
            self.assertEqual(len(fresh_db.list_events()), 2)
            self.assertEqual(len(fresh_db.list_api_events()), 1)
            self.assertEqual(w2.db_count_label.text(), "1 người")
            w2._goto("log")
            self.assertEqual(w2.log_page.table.rowCount(), 2)

            # Nhập lại bản sao lưu: bỏ qua bản ghi đã có, không nhân đôi.
            w2._on_import_backup(str(backup_file))
            self._flush()
            self.assertIn("bỏ qua 1 người đã có", w2.settings_page.data_feedback.text())
            self.assertIn("bỏ qua 2 sự kiện đã có", w2.settings_page.data_feedback.text())
            self.assertEqual(fresh_db.count_people(), 1)
            self.assertEqual(len(fresh_db.list_events()), 2)

            w2._on_import_backup(str(self.tmp / "missing.json"))
            self.assertIn("Không nhập được dữ liệu", w2.settings_page.data_feedback.text())
        finally:
            w2.close()
            w2.deleteLater()
            self._flush()

    def test_settings_import_legacy_facegate_db(self):
        w = self.window
        self._login()
        legacy = self.tmp / "old-machine" / "facegate.db"
        legacy.parent.mkdir()
        vec = np.ones(128, dtype=np.float32) / np.sqrt(128)
        conn = sqlite3.connect(str(legacy))
        try:
            conn.executescript(
                """
                CREATE TABLE people (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    phone TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    embedding_dim INTEGER NOT NULL
                );
                CREATE TABLE events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    action TEXT NOT NULL,
                    result TEXT NOT NULL,
                    full_name TEXT,
                    phone TEXT,
                    confidence REAL,
                    api_status TEXT,
                    api_detail TEXT,
                    detail TEXT
                );
                """
            )
            conn.execute(
                "INSERT INTO people (full_name, phone, created_at, embedding, embedding_dim) VALUES (?, ?, ?, ?, ?)",
                ("Lê Văn Cường", "0900000000", "2025-02-01T07:00:00+07:00", vec.astype("<f4").tobytes(), 128),
            )
            conn.execute(
                "INSERT INTO events (created_at, action, result, full_name, phone, confidence, api_status, api_detail, detail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "2025-02-01T07:05:00+07:00", "recognize", "success", "Lê Văn Cường",
                    "0900000000", 0.88, "success", "HTTP 200 · true", "Xác thực thành công",
                ),
            )
            conn.commit()
        finally:
            conn.close()

        w._goto("settings")
        page = w.settings_page
        w._on_import_legacy(str(legacy))
        self._flush()
        self.assertIn("Đã nhập dữ liệu từ máy cũ", page.data_feedback.text())
        self.assertIn("1 người dùng mới", page.data_feedback.text())
        self.assertEqual(w.db.count_people(), 1)
        imported = w.db.person_by_phone("0900000000")
        self.assertEqual(imported.full_name, "Lê Văn Cường")
        self.assertEqual(imported.created_at, "2025-02-01T07:00:00+07:00")
        np.testing.assert_allclose(imported.embedding, vec, rtol=1e-6, atol=1e-6)
        self.assertEqual(len(w.db.list_events()), 1)
        self.assertEqual(w.db.list_api_events()[0].api_detail, "HTTP 200 · true")
        self.assertEqual(w.db_count_label.text(), "1 người")
        w._goto("log")
        self.assertEqual(w.log_page.table.rowCount(), 1)

        # Nhập lại file cũ không tạo bản ghi trùng.
        w._on_import_legacy(str(legacy))
        self._flush()
        self.assertIn("bỏ qua 1 người đã có", page.data_feedback.text())
        self.assertEqual(w.db.count_people(), 1)
        self.assertEqual(len(w.db.list_events()), 1)

        junk = self.tmp / "junk.txt"
        junk.write_text("junk", encoding="utf-8")
        w._on_import_legacy(str(junk))
        self.assertIn("Không nhập được dữ liệu", page.data_feedback.text())

    def test_settings_backup_defaults_to_data_dir_and_cancel_on_busy(self):
        w = self.window
        self._login()
        w._goto("settings")
        page = w.settings_page
        # Không chọn thư mục -> lưu vào thư mục dữ liệu đã cấu hình (data_directory).
        page.backup_dir_edit.setText("")
        page.backup_btn.click()
        self._flush()
        self.assertIn("Đã sao lưu dữ liệu vào", page.data_feedback.text())
        self.assertEqual(len(list(self.tmp.glob("facegate-backup-*.json"))), 1)

        # Đường dẫn tương đối được tính từ thư mục dữ liệu FaceGate.
        page.backup_dir_edit.setText("relative-backups")
        page.backup_btn.click()
        self._flush()
        self.assertIn("Đã sao lưu dữ liệu vào", page.data_feedback.text())
        self.assertEqual(
            len(list((self.tmp / "relative-backups").glob("facegate-backup-*.json"))), 1
        )

        # Đang quét đăng ký -> chặn sao lưu/nhập dữ liệu.
        w._state = "registering"
        page.backup_btn.click()
        self._flush()
        self.assertIn("Không thể sao lưu", page.data_feedback.text())
        w._on_import_legacy(str(self.tmp / "anything.db"))
        self.assertIn("Không thể nhập dữ liệu", page.data_feedback.text())
        w._state = "idle"

    def test_settings_api_call_log_lists_only_actual_api_calls(self):
        w = self.window
        self._login()
        w._goto("settings")
        page = w.settings_page
        self.assertIs(page.api_stack.currentWidget(), page.api_empty)

        # Sự kiện không nhận diện được khuôn mặt -> không gọi API -> không vào log gọi API.
        w._handle_recognition_result(None, 0.0, "no_face")
        self._flush()
        self.assertIs(page.api_stack.currentWidget(), page.api_empty)
        self.assertIn("Chưa có lần gọi", page.api_summary.text())

        person = self._add_person("Nguyễn Văn An", "0912345678")
        calls = self._capture_verify()
        w._handle_recognition_result(person, 0.9, "matched")
        self._flush()

        # Đang gọi Auth API -> bảng log hiển thị trạng thái chờ.
        self.assertIs(page.api_stack.currentWidget(), page.api_table)
        self.assertEqual(page.api_table.rowCount(), 1)
        pending_pill = self._pill_in_cell(page.api_table, 0, 3)
        self.assertEqual(pending_pill.text(), "Đang gọi…")
        self.assertEqual(page.api_table.item(0, 1).text(), "Nguyễn Văn An")
        self.assertEqual(page.api_table.item(0, 2).text(), "0912345678")
        self.assertEqual(page.api_table.item(0, 4).text(), "Đang gọi Auth API…")
        self.assertEqual(page.api_summary.text(), "Hiển thị 1 lần gọi gần nhất.")

        # Auth API trả true -> Hợp lệ
        eid_ok, seq_ok = calls[0]["event_id"], calls[0]["seq"]
        w._on_api_done(
            eid_ok,
            VerifyResult("verified", "127.0.0.1:5088 · HTTP 200 · true", 200, 5088),
            seq_ok,
        )
        self._flush()
        ok_pill = self._pill_in_cell(page.api_table, 0, 3)
        self.assertEqual(ok_pill.text(), "Hợp lệ")
        self.assertEqual(page.api_table.item(0, 4).text(), "127.0.0.1:5088 · HTTP 200 · true")
        self.assertTrue(page.api_table.item(0, 0).text())  # thời gian

        # Auth API lỗi -> Lỗi API
        w._handle_recognition_result(person, 0.88, "matched")
        self._flush()
        eid_err, seq_err = calls[-1]["event_id"], calls[-1]["seq"]
        error_detail = "Không tìm thấy GymManagement Auth API tại 127.0.0.1 (đã thử cổng 5088–5098)."
        w._on_api_done(eid_err, VerifyResult("error", error_detail), seq_err)
        self._flush()
        self.assertEqual(page.api_table.rowCount(), 2)
        self.assertEqual(page.api_summary.text(), "Hiển thị 2 lần gọi gần nhất.")
        self.assertEqual(self._pill_in_cell(page.api_table, 0, 3).text(), "Lỗi API")
        self.assertEqual(page.api_table.item(0, 4).text(), error_detail)
        self.assertEqual(self._pill_in_cell(page.api_table, 1, 3).text(), "Hợp lệ")

        # Sự kiện mới không gọi API không làm thay đổi bảng; nút Làm mới tải lại từ CSDL.
        w._handle_recognition_result(None, 0.0, "no_face")
        self._flush()
        self.assertEqual(page.api_table.rowCount(), 2)
        page.refresh_api_btn.click()
        self._flush()
        self.assertEqual(page.api_table.rowCount(), 2)
        self.assertEqual(page.api_summary.text(), "Hiển thị 2 lần gọi gần nhất.")

        # Trang Nhật ký công khai vẫn có đủ mọi sự kiện (kể cả không gọi API).
        w._goto("log")
        self.assertEqual(w.log_page.table.rowCount(), 4)

    # ------------------------------------------------------------- xác thực API
    def test_api_verification_true_false_error_and_stale_guard(self):
        w = self.window
        person = self._add_person("Nguyễn Văn An", "0912345678")
        calls = self._capture_verify()

        # B1: nhận diện được khuôn mặt -> đang gọi Auth API, chưa báo thành công
        w._handle_recognition_result(person, 0.8123, "matched")
        self._flush()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["name"], "Nguyễn Văn An")
        self.assertEqual(calls[0]["phone"], "0912345678")
        self.assertEqual(w.recognize_page.result_title.text(), "Đang xác thực…")
        self.assertEqual(w.recognize_page.result_sub.text(), "Nguyễn Văn An · 0912345678")
        event = w.db.list_events()[0]
        self.assertEqual(event.api_status, "pending")
        self.assertEqual(event.api_detail, "Đang gọi Auth API…")
        self.assertEqual(event.result, "success")
        self.assertIn("chờ Auth API xác thực", event.detail)

        # B2: Auth API trả về true -> Xác thực thành công
        eid_ok, seq_ok = calls[0]["event_id"], calls[0]["seq"]
        w._on_api_done(
            eid_ok,
            VerifyResult("verified", "127.0.0.1:5088 · HTTP 200 · true", 200, 5088),
            seq_ok,
        )
        self._flush()
        self.assertEqual(w.recognize_page.result_title.text(), "Nguyễn Văn An")
        self.assertEqual(w.recognize_page.result_sub.text(), "0912345678")
        self.assertEqual(w.recognize_page.result_pill.text(), "Xác thực thành công")
        event = w.db.list_events()[0]
        self.assertEqual(event.api_status, "success")
        self.assertEqual(event.result, "success")
        self.assertEqual(event.api_detail, "127.0.0.1:5088 · HTTP 200 · true")
        self.assertIn("Xác thực thành công", event.detail)

        # B3: Auth API trả về false -> báo xác thực thất bại (không báo không tồn tại / hết hạn)
        w._handle_recognition_result(person, 0.9, "matched")
        eid_false, seq_false = calls[-1]["event_id"], calls[-1]["seq"]
        w._on_api_done(
            eid_false,
            VerifyResult("unverified", "127.0.0.1:5089 · HTTP 200 · false", 200, 5089),
            seq_false,
        )
        self._flush()
        self.assertEqual(w.recognize_page.result_title.text(), "Xác thực thất bại")
        self.assertEqual(w.recognize_page.result_sub.text(), "")
        self.assertEqual(w.recognize_page.result_pill.text(), "Không hợp lệ")
        event = w.db.list_events()[0]
        self.assertEqual(event.api_status, "rejected")
        self.assertEqual(event.result, "error")
        self.assertEqual(event.detail, "Xác thực thất bại.")

        # B4: lỗi gọi Auth API (không tìm thấy server / HTTP 500 / timeout)
        w._handle_recognition_result(person, 0.91, "matched")
        eid_err, seq_err = calls[-1]["event_id"], calls[-1]["seq"]
        err_detail = "Không tìm thấy GymManagement Auth API tại 127.0.0.1 (đã thử cổng 5088–5098)."
        w._on_api_done(eid_err, VerifyResult("error", err_detail), seq_err)
        self._flush()
        self.assertEqual(w.recognize_page.result_title.text(), "Không xác thực được")
        self.assertEqual(w.recognize_page.result_sub.text(), err_detail)
        self.assertEqual(w.recognize_page.result_pill.text(), "Lỗi")
        event = w.db.list_events()[0]
        self.assertEqual(event.api_status, "failed")
        self.assertEqual(event.result, "error")
        self.assertEqual(event.api_detail, err_detail)

        # B5: phản hồi cũ về muộn không ghi đè giao diện hiện tại
        w._on_api_done(eid_ok, VerifyResult("error", "late response"), seq_ok)
        self._flush()
        self.assertEqual(w.recognize_page.result_title.text(), "Không xác thực được")
        old_event = next(e for e in w.db.list_events() if e.id == eid_ok)
        self.assertEqual(old_event.api_status, "failed")

    def test_verify_worker_updates_ui_with_real_thread(self):
        w = self.window
        person = self._add_person("Nguyễn Văn An", "0912345678")

        class FakeClient:
            def __init__(self):
                self.calls = []

            def verify(self, name, phone):
                self.calls.append((name, phone))
                return VerifyResult("verified", "127.0.0.1:5090 · HTTP 200 · true", 200, 5090)

        fake = FakeClient()
        w._api_client = fake
        w._handle_recognition_result(person, 0.77, "matched")

        deadline = time.monotonic() + 3.0
        while w._api_workers and time.monotonic() < deadline:
            self._flush()
            time.sleep(0.005)
        self.assertFalse(w._api_workers, "Worker gọi Auth API chưa kết thúc")
        self._flush()

        self.assertEqual(fake.calls, [("Nguyễn Văn An", "0912345678")])
        self.assertEqual(w.recognize_page.result_title.text(), "Nguyễn Văn An")
        self.assertEqual(w.recognize_page.result_pill.text(), "Xác thực thành công")
        event = w.db.list_events()[0]
        self.assertEqual(event.api_status, "success")
        self.assertEqual(event.api_detail, "127.0.0.1:5090 · HTTP 200 · true")

    def test_app_layer_failure_is_reported_locally_without_calling_api(self):
        w = self.window
        calls = self._capture_verify()
        w._handle_recognition_result(None, 0.25, "no_match")
        self._flush()
        self.assertEqual(calls, [])
        self.assertEqual(w.recognize_page.result_title.text(), "Người dùng không tồn tại")
        self.assertIn("Vui lòng thử lại", w.recognize_page.result_sub.text())
        self.assertIn("dữ liệu sinh trắc", w.recognize_page.result_sub.text())
        self.assertEqual(w.recognize_page.result_pill.text(), "Không tồn tại")
        event = w.db.list_events()[0]
        self.assertEqual(event.result, "error")
        self.assertIsNone(event.api_status)
        self.assertEqual(w.db.list_api_events(), [])

        # empty_database báo "Người dùng không tồn tại"
        w._handle_recognition_result(None, 0.0, "empty_database")
        self._flush()
        self.assertEqual(calls, [])
        self.assertEqual(w.recognize_page.result_title.text(), "Người dùng không tồn tại")
        self.assertIn("Chưa có dữ liệu sinh trắc", w.recognize_page.result_sub.text())
        self.assertIn("Vui lòng thử lại", w.recognize_page.result_sub.text())
        self.assertEqual(w.recognize_page.result_pill.text(), "Không tồn tại")
        self.assertIsNone(w.db.list_events()[0].api_status)

        # no_face / camera_error dùng thông điệp "Xác thực thất bại … thử lại"
        for reason, detail, needle in (
            ("no_face", "", "Không phát hiện khuôn mặt"),
            ("camera_error", "Không mở được camera.", "Không mở được camera"),
        ):
            with self.subTest(reason=reason):
                w._camera_error_detail = detail
                w._handle_recognition_result(None, 0.0, reason)
                self._flush()
                self.assertEqual(calls, [])
                self.assertEqual(w.recognize_page.result_title.text(), "Xác thực thất bại")
                self.assertIn(needle, w.recognize_page.result_sub.text())
                self.assertIn("Vui lòng thử lại", w.recognize_page.result_sub.text())
                self.assertIsNone(w.db.list_events()[0].api_status)

    # ---------------------------------------------------- camera liên tục
    def test_camera_starts_automatically_and_stays_on_for_registration(self):
        FakeLiveWorker.created.clear()
        with patch("app.ui.main_window.LiveCameraWorker", FakeLiveWorker):
            w2 = MainWindow(
                database=self.db,
                config=self.cfg,
                config_file=self.tmp / "config2.json",
                data_directory=self.tmp,
            )
            try:
                self._flush()
                fake = FakeLiveWorker.created[-1]
                self.assertTrue(fake.started)
                # Mở ứng dụng là camera tự bật ở chế độ giám sát chuyển động nhẹ
                # (không detect khuôn mặt liên tục).
                self.assertEqual(fake.modes[-1], "auto")
                self.assertIn("Tự động nhận diện", w2.recognize_page.status_label.text())
                self.assertEqual(w2.cam_label.text(), "Camera: Đang mở…")

                # Sang trang Thêm người: camera vẫn mở (xem trước), chưa quét.
                w2._goto("register")
                self._flush()
                self.assertEqual(fake.modes[-1], "preview")
                self.assertEqual(w2._state, "idle")
                self.assertIn("đang hoạt động", w2.register_page.status_label.text().lower())

                # Chỉ khi bấm nút bắt đầu quét mới chuyển sang quét đăng ký.
                w2.register_page.name_edit.setText("Nguyễn Văn An")
                w2.register_page.phone_edit.setText("0912345678")
                w2.register_page.start_btn.click()
                self._flush()
                self.assertEqual(w2._state, "registering")
                self.assertEqual(fake.modes[-1], "register")
                self.assertFalse(fake.stopped_request)

                # Camera báo sẵn sàng + frame vẫn hiển thị trên màn hình chính.
                fake.camera_ready.emit()
                img = QImage(32, 24, QImage.Format.Format_RGB888)
                img.fill(0)
                fake.frame_ready.emit(img)
                self._flush()
                self.assertEqual(w2.cam_label.text(), "Camera: Đang bật")
                self.assertIsNotNone(w2.register_page.camera._image)

                # Hủy quét: về xem trước, camera không bị tắt.
                w2._cancel_active()
                self._flush()
                self.assertEqual(w2._state, "idle")
                self.assertEqual(fake.modes[-1], "preview")
                self.assertFalse(fake.stopped_request)

                # Hoàn tất đăng ký: lưu người, cập nhật danh sách cho camera, vẫn mở.
                w2.register_page.name_edit.setText("Trần Thị Bích")
                w2.register_page.phone_edit.setText("0987654321")
                w2.register_page.start_btn.click()
                self._flush()
                emb = np.zeros(128, dtype=np.float32)
                emb[1] = 1.0
                fake.registered.emit(emb)
                self._flush()
                self.assertEqual(w2._state, "idle")
                self.assertEqual(w2.db.count_people(), 1)
                self.assertIn("Trần Thị Bích", w2.register_page.banner_label.text())
                self.assertEqual(len(fake.last_people), 1)
                self.assertFalse(fake.stopped_request)
            finally:
                w2.close()
                w2.deleteLater()
                self._flush()

    def test_f9_triggers_recognition_session_and_existing_auth_flow(self):
        w = self.window
        w._goto("recognize")
        fake = FakeLiveWorker(parent=w)
        fake.scanning_started.connect(w._on_scanning_started)
        fake.recognized.connect(w._on_recognized)
        w._camera_worker = fake
        w._goto("recognize")
        # Vào trang Nhận diện ở chế độ giám sát chuyển động, chưa detect.
        self.assertEqual(fake.modes[-1], "auto")
        self.assertIn("Tự động nhận diện", w.recognize_page.status_label.text())
        self.assertEqual(w.recognize_page.mode_pill.text(), "Sẵn sàng")

        person = self._add_person("Nguyễn Văn An", "0912345678")
        calls = self._capture_verify()
        # Nhấn F9 -> bắt đầu phiên nhận diện thủ công.
        w._f9.activated.emit()
        self._flush()
        self.assertEqual(fake.modes[-1], "recognize")
        self.assertEqual(w.recognize_page.mode_pill.text(), "Đang quét")
        self.assertIn("Đang quét", w.recognize_page.status_label.text())

        # Có kết quả -> gọi luồng xác thực hiện có và trở về giám sát nhẹ.
        fake.recognized.emit(person, 0.91, "matched")
        self._flush()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["name"], "Nguyễn Văn An")
        self.assertEqual(w.recognize_page.result_title.text(), "Đang xác thực…")
        self.assertEqual(w.recognize_page.mode_pill.text(), "Sẵn sàng")
        self.assertIn("Tự động nhận diện", w.recognize_page.status_label.text())
        eid, seq = calls[0]["event_id"], calls[0]["seq"]
        w._on_api_done(
            eid,
            VerifyResult("verified", "127.0.0.1:5088 · HTTP 200 · true", 200, 5088),
            seq,
        )
        self._flush()
        self.assertEqual(w.recognize_page.result_pill.text(), "Xác thực thành công")

        # Nhấn F9 lần nữa phải bắt đầu phiên mới và nhận diện lại cùng người.
        w._f9.activated.emit()
        self._flush()
        self.assertEqual(fake.modes[-1], "recognize")
        self.assertEqual(w.recognize_page.mode_pill.text(), "Đang quét")
        fake.recognized.emit(person, 0.91, "matched")
        self._flush()
        self.assertEqual(len(calls), 2)
        self.assertEqual(w.recognize_page.mode_pill.text(), "Sẵn sàng")
        w._camera_worker = None

    def test_motion_wake_scans_automatically_without_pressing_button(self):
        w = self.window
        w._goto("recognize")
        fake = FakeLiveWorker(parent=w)
        fake.scanning_started.connect(w._on_scanning_started)
        fake.scanning_stopped.connect(w._on_scanning_stopped)
        fake.recognized.connect(w._on_recognized)
        w._camera_worker = fake
        w._goto("recognize")
        self.assertEqual(fake.modes[-1], "auto")
        self.assertEqual(w.recognize_page.mode_pill.text(), "Sẵn sàng")

        person = self._add_person("Nguyễn Văn An", "0912345678")
        calls = self._capture_verify()
        # Worker phát hiện chuyển động -> tự bắt đầu quét, không cần F9.
        fake.scanning_started.emit()
        self._flush()
        self.assertEqual(w.recognize_page.mode_pill.text(), "Đang quét")
        self.assertIn("Đang quét", w.recognize_page.status_label.text())

        # Chuyển động không có khuôn mặt -> worker dừng quét, giao diện về giám sát.
        fake.scanning_stopped.emit()
        self._flush()
        self.assertEqual(w.recognize_page.mode_pill.text(), "Sẵn sàng")
        self.assertIn("Tự động nhận diện", w.recognize_page.status_label.text())

        # Có người trở lại -> tự quét và nhận diện như bình thường.
        fake.scanning_started.emit()
        self._flush()
        self.assertEqual(w.recognize_page.mode_pill.text(), "Đang quét")
        fake.recognized.emit(person, 0.92, "matched")
        self._flush()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["name"], "Nguyễn Văn An")
        self.assertEqual(w.recognize_page.mode_pill.text(), "Sẵn sàng")
        self.assertIn("Tự động nhận diện", w.recognize_page.status_label.text())
        w._camera_worker = None


if __name__ == "__main__":
    unittest.main()
