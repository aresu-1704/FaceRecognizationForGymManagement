"""Nạp icon từ thư mục assets/icons (hoạt động cả khi chạy source và khi đóng gói)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QIcon, QPixmap

from app.paths import resource_dir


def icon_path(name: str) -> Path:
    return resource_dir() / "assets" / "icons" / name


def load_pixmap(name: str) -> QPixmap:
    return QPixmap(str(icon_path(name)))


def make_icon(normal_name: str, active_name: str | None = None) -> QIcon:
    """Tạo QIcon; nếu có active_name, icon sẽ đổi màu khi nút ở trạng thái checked/on."""
    icon = QIcon()
    normal = QPixmap(str(icon_path(normal_name)))
    if not normal.isNull():
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
    if active_name:
        active = QPixmap(str(icon_path(active_name)))
        if not active.isNull():
            icon.addPixmap(active, QIcon.Mode.Normal, QIcon.State.On)
            icon.addPixmap(active, QIcon.Mode.Active, QIcon.State.On)
            icon.addPixmap(active, QIcon.Mode.Active, QIcon.State.Off)
    return icon


def app_icon() -> QIcon:
    """Icon ứng dụng (cửa sổ, taskbar). Trên Windows dùng .ico nhiều kích thước."""
    icon = QIcon()
    ico = icon_path("app.ico")
    if ico.is_file():
        ico_icon = QIcon(str(ico))
        if not ico_icon.isNull():
            icon = ico_icon
    png = load_pixmap("app_256.png")
    if not png.isNull():
        icon.addPixmap(png)
    return icon
