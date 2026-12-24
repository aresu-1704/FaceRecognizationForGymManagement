"""Điểm khởi chạy ứng dụng FaceGate (giao diện PySide6)."""

from __future__ import annotations

import sys
import traceback

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QMessageBox

from app.assets import app_icon
from app.paths import data_dir
from app.ui.main_window import MainWindow
from app.ui.theme import STYLESHEET
from app.utils import iso_now


def _pick_font_family() -> str:
    available = set(QFontDatabase.families())
    if sys.platform.startswith("win"):
        candidates = ["Segoe UI Variable Text", "Segoe UI", "Arial"]
    elif sys.platform == "darwin":
        candidates = ["SF Pro Text", "Helvetica Neue", "Arial"]
    else:
        candidates = ["Inter", "Noto Sans", "DejaVu Sans", "Liberation Sans"]
    for family in candidates:
        if family in available:
            return family
    return QApplication.font().family()


def _install_excepthook() -> None:
    """Ghi lỗi không bắt được vào facegate.log và báo cho người dùng (bản exe không có console)."""

    def hook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_path = None
        try:
            log_path = data_dir() / "facegate.log"
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(f"\n[{iso_now()}] Lỗi không mong muốn:\n{details}\n")
        except OSError:
            pass
        try:
            message = f"Ứng dụng gặp lỗi không mong muốn:\n{exc_value}"
            if log_path is not None:
                message += f"\n\nChi tiết đã được ghi vào:\n{log_path}"
            QMessageBox.critical(None, "FaceGate – Lỗi", message)
        except Exception:  # noqa: BLE001 - không thể làm gì thêm
            pass

    sys.excepthook = hook


def _set_windows_app_id() -> None:
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FaceGate.App.1")
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName("FaceGate")
    app.setApplicationDisplayName("FaceGate")
    app.setOrganizationName("FaceGate")
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())

    font = QFont(_pick_font_family())
    font.setPixelSize(13)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)

    _install_excepthook()

    window = MainWindow()
    window.show()
    return app.exec()
