"""Smoke test giao diện (offscreen, không cần camera/API thật)."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tests._qt import ensure_app

import numpy as np
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QDialog

from app.api_client import VerifyResult
from app.config import AppConfig
from app.database import Database
from app.ui.main_window import MainWindow
from app.ui.secondary_window import (
    SecondaryScreenDialog,
    screen_key,
    screen_key_display,
)
from app.ui.theme import STYLESHEET
from app.ui.widgets import Pill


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
        self.db = Database(self.tmp / "test.db")
        self.cfg = AppConfig(recognition_window_sec=10.0).normalized()
        self.config_file = self.tmp / "config.json"
        self.window = MainWindow(
            database=self.db,
            config=self.cfg,
            config_file=self.config_file,
            data_directory=self.tmp,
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

    def _enable_secondary(self) -> str:
        screens = QGuiApplication.screens()
        self.assertTrue(screens, "Qt offscreen phải có ít nhất 1 màn hình")
        key = screen_key(screens[0])
        self.assertTrue(key)
        self.window.config.secondary_screen = key
        self.window._apply_secondary_screen()
        self._flush()
        self.assertIsNotNone(self.window._secondary.screen)
        return key

    # ------------------------------------------------------------ điều hướng
    def test_pages_and_navigation(self):
        w = self.window
        self.assertIsNone(w._secondary.screen)
        self.assertFalse(w._secondary.isVisible())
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

    def test_recognize_layout_camera_on_top_controls_and_result_below(self):
        w = self.window
        page = w.recognize_page
        self._flush()
        cam = page.camera.geometry()
        trig = page.trigger_card.geometry()
        res = page.result_card.geometry()
        # Camera nằm trên, chiếm toàn bộ chiều ngang.
        self.assertEqual(cam.left(), 0)
        self.assertEqual(cam.width(), page.width())
        self.assertLess(cam.bottom(), trig.top())
        self.assertLess(cam.bottom(), res.top())
        # Kích hoạt và Kết quả nằm cạnh nhau thành hàng ngang ở dưới.
        self.assertEqual(trig.top(), res.top())
        self.assertLess(trig.right(), res.left())
        self.assertLess(trig.bottom(), page.height())
        self.assertTrue(page.trigger_btn.isVisible())
        self.assertFalse(page.cancel_btn.isVisible())
        self.assertEqual(page.trigger_card.width(), 320)
        self.assertEqual(page.result_avatar.parentWidget(), page.result_card)

    # --------------------------------------------------------------- đăng ký
    def test_register_form_validation_does_not_open_camera(self):
        w = self.window
        w._goto("register")
        w.register_page.start_btn.click()
        self._flush()
        self.assertTrue(w.register_page.form_error.isVisible())
        self.assertIn("họ và tên", w.register_page.form_error.text())
        self.assertEqual(w._state, "idle")
        self.assertIsNone(w._worker)

        w.register_page.name_edit.setText("Nguyễn Văn An")
        w.register_page.phone_edit.setText("123")
        w.register_page.start_btn.click()
        self._flush()
        self.assertIn("Số điện thoại không hợp lệ", w.register_page.form_error.text())
        self.assertIsNone(w._worker)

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
        self.assertIsNone(w._worker)
        self.assertEqual(w.db.count_people(), 1)

    # ------------------------------------------------------------ nhận diện
    def test_empty_database_recognition_reports_error_and_does_not_call_api(self):
        w = self.window
        calls = self._capture_verify()
        w.recognize_page.trigger_btn.click()
        self._flush()
        self.assertEqual(w._state, "idle")
        self.assertIsNone(w._worker)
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

    # -------------------------------------------------------------- cài đặt
    def test_settings_has_no_manual_api_config_and_saves_camera_settings(self):
        w = self.window
        self._login()
        w._goto("settings")
        page = w.settings_page
        self.assertEqual(Path(page.storage_edit.text()), self.tmp.absolute())
        self.assertTrue(page.choose_dir_btn.isVisible())
        self.assertTrue(page.open_dir_btn.isVisible())

        # Không còn ô nhập URL / headers / timeout API thủ công.
        for removed in ("url_edit", "headers_edit", "timeout_spin", "data_dir_label"):
            self.assertFalse(hasattr(page, removed), removed)
        self.assertIn("GymManagement Auth API", page.api_info.text())
        self.assertIn("127.0.0.1:5088/api/verify", page.api_info.text())
        self.assertIn("5089–5098", page.api_info.text())
        self.assertIn("Không cần cấu hình", page.api_info.text())
        self.assertIs(page.api_stack.currentWidget(), page.api_empty)
        self.assertIn("Chưa có lần gọi", page.api_summary.text())

        # Chưa lưu gì -> chưa có config.json
        self.assertFalse(self.config_file.exists())

        page.camera_spin.setValue(2)
        page.window_spin.setValue(15)
        page.threshold_spin.setValue(0.5)
        if page.screen_combo.count() > 1:
            page.screen_combo.setCurrentIndex(1)
            expected_screen = page.screen_combo.itemData(1)
        else:
            expected_screen = ""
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
                "secondary_screen": expected_screen,
                "storage_dir": "",
            },
        )
        for removed in ("api_url", "api_headers", "api_timeout_sec"):
            self.assertNotIn(removed, saved)
        self.assertEqual(w.config.camera_index, 2)
        self.assertEqual(w.config.recognition_window_sec, 15.0)
        self.assertEqual(w.config.match_threshold, 0.5)
        self.assertEqual(w.recognize_page._window_sec, 15.0)
        self.assertIn("15 giây", w.recognize_page.camera._placeholder_sub)
        if expected_screen:
            self.assertEqual(w._secondary.screen, QGuiApplication.screens()[0])
            self.assertEqual(w._applied_screen_key, expected_screen)
            self.assertEqual(
                w.recognize_page.secondary_btn.text(),
                f"Màn hình phụ: {screen_key_display(expected_screen)}",
            )
        else:
            self.assertEqual(w.recognize_page.secondary_btn.text(), "Màn hình phụ: Tắt")

        # Bỏ chọn màn hình phụ -> cửa sổ phụ tắt ngay khi lưu
        page.screen_combo.setCurrentIndex(0)
        page.save_btn.click()
        self._flush()
        self.assertIsNone(w._secondary.screen)
        self.assertFalse(w._secondary.isVisible())
        self.assertEqual(w.config.secondary_screen, "")
        self.assertEqual(w.recognize_page.secondary_btn.text(), "Màn hình phụ: Tắt")

    def test_settings_changes_biometric_storage_dir(self):
        w = self.window
        self._login()
        self._add_person("Nguyễn Văn An", "0912345678")
        w._refresh_people_data()
        w._goto("settings")
        page = w.settings_page

        # Chọn thư mục mới chưa có dữ liệu -> sao chép dữ liệu hiện tại sang.
        new_dir = self.tmp / "face-data"
        page.storage_edit.setText(str(new_dir))
        page.save_btn.click()
        self._flush()
        self.assertIn("Đã lưu cài đặt", page.feedback.text())
        self.assertIn("sao chép", page.feedback.text())
        self.assertEqual(Path(w.db.path), (new_dir / "facegate.db").absolute())
        self.assertEqual(Path(w.storage_dir), new_dir.absolute())
        self.assertEqual(w.db.count_people(), 1)
        self.assertEqual(w.db.person_by_phone("0912345678").full_name, "Nguyễn Văn An")
        self.assertEqual(page.storage_edit.text(), str(new_dir.absolute()))
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["storage_dir"], str(new_dir.absolute()))
        self.assertEqual(w.config.storage_dir, str(new_dir.absolute()))
        # Bản cũ vẫn được giữ nguyên; dữ liệu mới ghi vào thư mục mới.
        old_db = Database(self.tmp / "test.db")
        self.assertEqual(old_db.count_people(), 1)
        vec = np.zeros(128, dtype=np.float32)
        vec[1] = 1.0
        w.db.add_person("Trần Thị Bích", "0987654321", vec)
        self.assertEqual(w.db.count_people(), 2)
        self.assertEqual(old_db.count_people(), 1)

        # Chọn thư mục đã có facegate.db -> dùng luôn dữ liệu có sẵn trong đó.
        other = self.tmp / "existing-data"
        other.mkdir()
        other_db = Database(other / "facegate.db")
        other_db.add_person("Lê Văn Cường", "0900000000", vec)
        page.storage_edit.setText(str(other))
        page.save_btn.click()
        self._flush()
        self.assertIn("Đã lưu cài đặt", page.feedback.text())
        self.assertIn("có sẵn", page.feedback.text())
        self.assertEqual(Path(w.db.path), (other / "facegate.db").absolute())
        self.assertEqual(w.db.count_people(), 1)
        self.assertEqual(w.db.person_by_phone("0900000000").full_name, "Lê Văn Cường")
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["storage_dir"], str(other.absolute()))

        # Đường dẫn trỏ vào 1 file -> báo lỗi, không đổi CSDL / cấu hình.
        blocker = self.tmp / "blocker.txt"
        blocker.write_text("x", encoding="utf-8")
        page.storage_edit.setText(str(blocker))
        page.save_btn.click()
        self._flush()
        self.assertIn("Không ghi được", page.feedback.text())
        self.assertEqual(Path(w.db.path), (other / "facegate.db").absolute())
        self.assertEqual(w.config.storage_dir, str(other.absolute()))
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["storage_dir"], str(other.absolute()))

        # Trở lại thư mục mặc định (để trống ô đường dẫn) -> lưu storage_dir = "".
        page.storage_edit.setText("")
        page.save_btn.click()
        self._flush()
        self.assertIn("Đã lưu cài đặt", page.feedback.text())
        self.assertEqual(Path(w.db.path), (self.tmp / "facegate.db").absolute())
        self.assertEqual(Path(w.storage_dir), self.tmp.absolute())
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["storage_dir"], "")
        # Máy mặc định trước đó chưa có facegate.db nên dữ liệu hiện tại được sao chép về.
        self.assertEqual(w.db.person_by_phone("0900000000").full_name, "Lê Văn Cường")

        # Khởi động lại với storage_dir trong config -> mở đúng CSDL ở thư mục đã chọn.
        w2 = MainWindow(
            config=AppConfig(storage_dir=str(other)),
            config_file=self.tmp / "config2.json",
            data_directory=self.tmp,
        )
        try:
            self.assertEqual(Path(w2.db.path), (other / "facegate.db").absolute())
            self.assertEqual(w2.db.count_people(), 1)
            self.assertEqual(w2.settings_page.storage_edit.text(), str(other.absolute()))
        finally:
            w2.close()
            w2.deleteLater()
            self._flush()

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

    def test_secondary_button_picker_and_immediate_save(self):
        w = self.window
        btn = w.recognize_page.secondary_btn
        self.assertTrue(btn.isVisible())
        self.assertEqual(btn.text(), "Màn hình phụ: Tắt")
        self.assertIn("màn hình phụ", btn.toolTip().lower())
        screens = QGuiApplication.screens()
        self.assertTrue(screens)
        key = screen_key(screens[0])
        self.assertFalse(self.config_file.exists())

        class FakePicker:
            def __init__(self, selected, parent=None):
                self.selected = selected
                self.parent = parent

            def exec(self):
                return QDialog.DialogCode.Accepted

            def selected_key(self):
                return key

        # Bấm nút trên trang Nhận diện -> chọn màn hình, không cần đăng nhập admin
        with patch("app.ui.main_window.SecondaryScreenDialog", FakePicker):
            btn.click()
            self._flush()
        self.assertFalse(w.is_admin)
        self.assertEqual(w.config.secondary_screen, key)
        self.assertTrue(self.config_file.exists())
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["secondary_screen"], key)
        self.assertIsNotNone(w._secondary.screen)
        self.assertTrue(w._secondary.isVisible())
        self.assertEqual(btn.text(), f"Màn hình phụ: {screen_key_display(key)}")
        self.assertNotIn("Tắt", btn.text())

        # Hủy hộp thoại -> giữ nguyên lựa chọn
        class CancelPicker(FakePicker):
            def exec(self):
                return QDialog.DialogCode.Rejected

            def selected_key(self):
                return ""

        with patch("app.ui.main_window.SecondaryScreenDialog", CancelPicker):
            btn.click()
            self._flush()
        self.assertEqual(w.config.secondary_screen, key)
        self.assertIsNotNone(w._secondary.screen)
        self.assertEqual(btn.text(), f"Màn hình phụ: {screen_key_display(key)}")

        # Chọn Tắt -> lưu ngay, tháo màn hình phụ
        self.assertTrue(w.set_secondary_screen(""))
        self._flush()
        self.assertEqual(w.config.secondary_screen, "")
        self.assertIsNone(w._secondary.screen)
        self.assertFalse(w._secondary.isVisible())
        self.assertEqual(btn.text(), "Màn hình phụ: Tắt")
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["secondary_screen"], "")

        # Màn hình không tồn tại bị từ chối, không ghi đè config
        self.assertFalse(w.set_secondary_screen("khong-ton-tai"))
        self.assertEqual(w.config.secondary_screen, "")
        saved = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["secondary_screen"], "")

    def test_secondary_screen_dialog_and_labels(self):
        self.assertEqual(screen_key_display(""), "Tắt")
        self.assertIn("chưa kết nối", screen_key_display("khong-co"))
        screens = QGuiApplication.screens()
        key = screen_key(screens[0])
        self.assertEqual(screen_key_display(key), "Màn hình 1")

        dlg = SecondaryScreenDialog(key)
        dlg.show()
        self._flush()
        self.assertEqual(dlg.combo.itemText(0), "Tắt")
        self.assertEqual(dlg.combo.itemData(0), "")
        self.assertGreaterEqual(dlg.combo.count(), 2)
        position = dlg.combo.findData(key)
        self.assertGreaterEqual(position, 1)
        self.assertEqual(dlg.combo.currentIndex(), position)
        label_item = dlg.combo.itemText(position)
        self.assertIn("Màn hình 1", label_item)
        self.assertIn("màn hình chính", label_item)

        dlg.combo.setCurrentIndex(0)
        self.assertEqual(dlg.selected_key(), "")
        dlg.refresh_btn.click()
        self._flush()
        self.assertEqual(dlg.selected_key(), "")

        dlg.combo.setCurrentIndex(position)
        dlg.apply_btn.click()
        self._flush()
        self.assertEqual(dlg.result(), int(QDialog.DialogCode.Accepted))
        self.assertEqual(dlg.selected_key(), key)
        dlg.close()

    # ------------------------------------------------------------ màn hình phụ
    def test_secondary_screen_attach_failed_and_detach(self):
        w = self.window
        key = self._enable_secondary()
        self.assertEqual(w._applied_screen_key, key)
        self.assertTrue(w._secondary.isVisible())

        # Chưa có dữ liệu sinh trắc -> cả 2 màn hình báo "Người dùng không tồn tại"
        w.trigger_recognition()
        self._flush()
        self.assertEqual(w.recognize_page.result_title.text(), "Người dùng không tồn tại")
        self.assertEqual(w._secondary.title_label.text(), "Người dùng không tồn tại")
        self.assertEqual(
            w._secondary.detail_label.text(),
            "Chưa có dữ liệu sinh trắc trong ứng dụng.",
        )

        # Chọn Tắt -> tháo màn hình phụ
        w.config.secondary_screen = ""
        w._apply_secondary_screen()
        self._flush()
        self.assertIsNone(w._secondary.screen)
        self.assertFalse(w._secondary.isVisible())
        self.assertEqual(w._secondary.title_label.text(), "Sẵn sàng")

        # Màn hình đã chọn không còn kết nối -> không hiển thị, không lỗi
        w.config.secondary_screen = "khong-ton-tai"
        w._apply_secondary_screen()
        self._flush()
        self.assertIsNone(w._secondary.screen)
        self.assertFalse(w._secondary.isVisible())

    # ------------------------------------------------------------- xác thực API
    def test_api_verification_true_false_error_and_stale_guard(self):
        w = self.window
        self._enable_secondary()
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
        self.assertEqual(w._secondary.title_label.text(), "Đang xác thực…")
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
        self.assertEqual(w._secondary.title_label.text(), "Xác thực thành công")
        self.assertIn("Nguyễn Văn An", w._secondary.detail_label.text())
        self.assertIn("0912345678", w._secondary.detail_label.text())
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
        self.assertEqual(w._secondary.title_label.text(), "Xác thực thất bại")
        self.assertEqual(w._secondary.detail_label.text(), "")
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
        self.assertEqual(w._secondary.title_label.text(), "Không xác thực được")
        self.assertEqual(w._secondary.detail_label.text(), err_detail)
        event = w.db.list_events()[0]
        self.assertEqual(event.api_status, "failed")
        self.assertEqual(event.result, "error")
        self.assertEqual(event.api_detail, err_detail)

        # B5: phản hồi cũ về muộn không ghi đè giao diện hiện tại
        w._on_api_done(eid_ok, VerifyResult("error", "late response"), seq_ok)
        self._flush()
        self.assertEqual(w.recognize_page.result_title.text(), "Không xác thực được")
        self.assertEqual(w._secondary.title_label.text(), "Không xác thực được")
        old_event = next(e for e in w.db.list_events() if e.id == eid_ok)
        self.assertEqual(old_event.api_status, "failed")

    def test_verify_worker_updates_ui_with_real_thread(self):
        w = self.window
        self._enable_secondary()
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
        self.assertEqual(w._secondary.title_label.text(), "Xác thực thành công")
        event = w.db.list_events()[0]
        self.assertEqual(event.api_status, "success")
        self.assertEqual(event.api_detail, "127.0.0.1:5090 · HTTP 200 · true")

    def test_app_layer_failure_is_reported_locally_without_calling_api(self):
        w = self.window
        self._enable_secondary()
        calls = self._capture_verify()
        w._handle_recognition_result(None, 0.25, "no_match")
        self._flush()
        self.assertEqual(calls, [])
        self.assertEqual(w.recognize_page.result_title.text(), "Người dùng không tồn tại")
        self.assertIn("Vui lòng thử lại", w.recognize_page.result_sub.text())
        self.assertIn("dữ liệu sinh trắc", w.recognize_page.result_sub.text())
        self.assertEqual(w.recognize_page.result_pill.text(), "Không tồn tại")
        self.assertEqual(w._secondary.title_label.text(), "Người dùng không tồn tại")
        self.assertEqual(w._secondary.detail_label.text(), "Không có trong dữ liệu sinh trắc.")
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
        self.assertEqual(w._secondary.title_label.text(), "Người dùng không tồn tại")
        self.assertEqual(
            w._secondary.detail_label.text(),
            "Chưa có dữ liệu sinh trắc trong ứng dụng.",
        )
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
                self.assertEqual(w._secondary.title_label.text(), "Xác thực thất bại")
                self.assertEqual(w._secondary.detail_label.text(), "Vui lòng thử lại.")
                self.assertIsNone(w.db.list_events()[0].api_status)


if __name__ == "__main__":
    unittest.main()
