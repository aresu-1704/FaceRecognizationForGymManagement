"""Kiểm tra tài khoản quản trị cố định và hộp thoại đăng nhập admin."""

from __future__ import annotations

import unittest

from tests._qt import ensure_app

from PySide6.QtWidgets import QDialog, QLineEdit

from app.auth import ADMIN_PASSWORD, ADMIN_USERNAME, verify_admin_credentials
from app.ui.login_dialog import AdminLoginDialog


class AdminCredentialsTests(unittest.TestCase):
    def test_fixed_admin_credentials(self):
        self.assertEqual(ADMIN_USERNAME, "admin")
        self.assertEqual(ADMIN_PASSWORD, "010605")
        self.assertTrue(verify_admin_credentials("admin", "010605"))
        self.assertTrue(verify_admin_credentials("  admin  ", "010605"))
        for username, password, label in (
            ("", "", "rong"),
            ("admin", "", "thieu mat khau"),
            ("", "010605", "thieu tai khoan"),
            ("admin", "0106056", "sai mat khau"),
            ("Admin", "010605", "sai hoa thuong"),
            ("root", "010605", "sai tai khoan"),
            ("admin", " 010605", "mat khau co khoang trang"),
            ("admin", "010605 ", "mat khau co khoang trang cuoi"),
        ):
            with self.subTest(case=label):
                self.assertFalse(verify_admin_credentials(username, password))


class AdminLoginDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ensure_app()

    def test_wrong_credentials_show_error_and_keep_dialog_open(self):
        dlg = AdminLoginDialog()
        dlg.show()
        self.app.processEvents()
        self.assertEqual(dlg.password_edit.echoMode(), QLineEdit.EchoMode.Password)
        self.assertFalse(dlg.error_label.isVisible())

        dlg.username_edit.setText("admin")
        dlg.password_edit.setText("sai-mat-khau")
        dlg.login_btn.click()
        self.app.processEvents()
        self.assertTrue(dlg.error_label.isVisible())
        self.assertEqual(dlg.error_label.text(), "Sai tên đăng nhập hoặc mật khẩu.")
        self.assertTrue(dlg.isVisible())
        self.assertNotEqual(dlg.result(), int(QDialog.DialogCode.Accepted))

        # Sửa mật khẩu thì xóa thông báo lỗi; đăng nhập đúng thì chấp nhận
        dlg.password_edit.setText("010605")
        self.app.processEvents()
        self.assertFalse(dlg.error_label.isVisible())
        self.assertEqual(dlg.error_label.text(), "")
        dlg.login_btn.click()
        self.app.processEvents()
        self.assertEqual(dlg.result(), int(QDialog.DialogCode.Accepted))
        self.assertFalse(dlg.isVisible())
        dlg.close()

    def test_cancel_and_empty_fields_rejected(self):
        dlg = AdminLoginDialog()
        dlg.show()
        self.app.processEvents()
        dlg.login_btn.click()
        self.app.processEvents()
        self.assertTrue(dlg.error_label.isVisible())
        self.assertFalse(dlg.try_login())
        self.assertTrue(dlg.isVisible())

        dlg.cancel_btn.click()
        self.app.processEvents()
        self.assertEqual(dlg.result(), int(QDialog.DialogCode.Rejected))
        self.assertFalse(dlg.isVisible())
        dlg.close()


if __name__ == "__main__":
    unittest.main()
