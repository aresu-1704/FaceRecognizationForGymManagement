"""Sinh icon PNG/ICO cho ứng dụng (chỉ dùng khi phát triển, không cần khi chạy).

Chạy:  python tools/make_assets.py
Kết quả ghi vào assets/icons/.
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QBrush,
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)

ICON_DIR = ROOT / "assets" / "icons"
GRID = 24.0
SIZE = 48
COLOR_NORMAL = "#94A3B8"
COLOR_ACTIVE = "#2DD4BF"


def _new_canvas(size: int = SIZE) -> tuple[QImage, QPainter]:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / GRID, size / GRID)
    return image, painter


def _pen(color: str, width: float = 1.9) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _polyline(painter: QPainter, points: list[tuple[float, float]]) -> None:
    path = QPainterPath()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    painter.drawPath(path)


def draw_recognize(painter: QPainter, color: str) -> None:
    painter.setPen(_pen(color))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for pts in (
        [(3.2, 8.2), (3.2, 3.2), (8.2, 3.2)],
        [(15.8, 3.2), (20.8, 3.2), (20.8, 8.2)],
        [(3.2, 15.8), (3.2, 20.8), (8.2, 20.8)],
        [(20.8, 15.8), (20.8, 20.8), (15.8, 20.8)],
    ):
        _polyline(painter, pts)
    painter.drawEllipse(QPointF(12.0, 11.0), 2.7, 2.7)
    smile = QPainterPath()
    smile.moveTo(8.5, 15.0)
    smile.cubicTo(9.7, 17.4, 14.3, 17.4, 15.5, 15.0)
    painter.drawPath(smile)


def draw_register(painter: QPainter, color: str) -> None:
    painter.setPen(_pen(color))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(9.0, 8.2), 3.4, 3.4)
    shoulder = QPainterPath()
    shoulder.moveTo(2.6, 20.2)
    shoulder.cubicTo(2.6, 16.6, 5.2, 14.6, 9.0, 14.6)
    shoulder.cubicTo(11.2, 14.6, 13.0, 15.2, 14.2, 16.4)
    painter.drawPath(shoulder)
    _polyline(painter, [(18.7, 5.2), (18.7, 11.2)])
    _polyline(painter, [(15.7, 8.2), (21.7, 8.2)])


def draw_people(painter: QPainter, color: str) -> None:
    painter.setPen(_pen(color))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    # Người phía trước (trái)
    painter.drawEllipse(QPointF(8.6, 8.0), 3.2, 3.2)
    front = QPainterPath()
    front.moveTo(2.6, 20.2)
    front.cubicTo(2.6, 16.6, 5.2, 14.6, 8.6, 14.6)
    front.cubicTo(12.0, 14.6, 14.6, 16.6, 14.6, 20.2)
    painter.drawPath(front)
    # Người phía sau (phải)
    painter.drawEllipse(QPointF(17.0, 9.3), 2.6, 2.6)
    back = QPainterPath()
    back.moveTo(16.2, 15.0)
    back.cubicTo(18.6, 14.5, 21.4, 16.0, 21.4, 19.0)
    painter.drawPath(back)


def draw_log(painter: QPainter, color: str) -> None:
    painter.setPen(_pen(color))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(12.0, 12.0), 8.3, 8.3)
    _polyline(painter, [(12.0, 7.2), (12.0, 12.0), (15.5, 14.1)])


def draw_settings(painter: QPainter, color: str) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(_pen(color, 2.0))
    for i in range(8):
        angle = math.radians(i * 45.0)
        inner = 5.4
        outer = 8.6
        painter.drawLine(
            QPointF(12 + inner * math.cos(angle), 12 + inner * math.sin(angle)),
            QPointF(12 + outer * math.cos(angle), 12 + outer * math.sin(angle)),
        )
    painter.setPen(_pen(color, 2.0))
    painter.drawEllipse(QPointF(12.0, 12.0), 6.1, 6.1)
    painter.drawEllipse(QPointF(12.0, 12.0), 2.2, 2.2)


ICONS = {
    "recognize": draw_recognize,
    "register": draw_register,
    "people": draw_people,
    "log": draw_log,
    "settings": draw_settings,
}


def save_icon(name: str, color: str, path: Path) -> None:
    image, painter = _new_canvas()
    ICONS[name](painter, color)
    painter.end()
    image.save(str(path), "PNG")


def make_app_icon() -> QImage:
    size = 256
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    rect = QRectF(8, 8, 240, 240)
    radius = 56
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)

    gradient = QLinearGradient(8, 8, 248, 248)
    gradient.setColorAt(0.0, QColor("#101D34"))
    gradient.setColorAt(0.55, QColor("#0C1A2B"))
    gradient.setColorAt(1.0, QColor("#0D3B36"))
    p.fillPath(path, QBrush(gradient))

    # Vệt sáng nhẹ phía trên
    glow = QLinearGradient(0, 8, 0, 150)
    glow.setColorAt(0.0, QColor(94, 234, 212, 28))
    glow.setColorAt(1.0, QColor(94, 234, 212, 0))
    p.save()
    p.setClipPath(path)
    p.fillRect(QRectF(8, 8, 240, 160), QBrush(glow))
    p.restore()

    # Viền
    border = QPen(QColor(45, 212, 191, 110), 2.5)
    p.setPen(border)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)

    # 4 góc scan
    accent = QColor("#2DD4BF")
    pen = QPen(accent, 13)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    left, top, right, bottom = 54.0, 54.0, 202.0, 202.0
    arm = 34.0
    corners = (
        [(left, top + arm), (left, top), (left + arm, top)],
        [(right - arm, top), (right, top), (right, top + arm)],
        [(left, bottom - arm), (left, bottom), (left + arm, bottom)],
        [(right - arm, bottom), (right, bottom), (right, bottom - arm)],
    )
    for pts in corners:
        corner = QPainterPath()
        corner.moveTo(*pts[0])
        corner.lineTo(*pts[1])
        corner.lineTo(*pts[2])
        p.drawPath(corner)

    # Khuôn mặt cách điệu ở giữa
    face_pen = QPen(QColor("#E6FFFA"), 10)
    face_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(face_pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(128, 118), 30, 30)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#5EEAD4"))
    p.drawEllipse(QPointF(117, 113), 5.0, 5.0)
    p.drawEllipse(QPointF(139, 113), 5.0, 5.0)

    smile_pen = QPen(QColor("#5EEAD4"), 8)
    smile_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(smile_pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    smile = QPainterPath()
    smile.moveTo(113, 130)
    smile.cubicTo(119, 142, 137, 142, 143, 130)
    p.drawPath(smile)

    p.end()
    return image


def png_bytes(image: QImage, size: int) -> bytes:
    scaled = image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    scaled.save(buffer, "PNG")
    return bytes(buffer.data())


def bmp_icon_bytes(image: QImage, size: int) -> bytes:
    """Dữ liệu icon dạng BMP DIB 32-bit (tương thích mọi phiên bản Windows)."""
    scaled = image.scaled(
        size,
        size,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_ARGB32)
    mask_stride = ((size + 31) // 32) * 4
    xor_rows = bytearray()
    and_rows = bytearray()
    for y in range(size - 1, -1, -1):
        row = bytearray()
        mask = bytearray(mask_stride)
        for x in range(size):
            color = scaled.pixelColor(x, y)
            alpha = color.alpha()
            row += bytes((color.blue(), color.green(), color.red(), alpha))
            if alpha == 0:
                mask[x // 8] |= 0x80 >> (x % 8)
        xor_rows += row
        and_rows += mask
    header = struct.pack(
        "<IiiHHIIiiII",
        40,  # biSize
        size,  # biWidth
        size * 2,  # biHeight = XOR + AND mask
        1,  # biPlanes
        32,  # biBitCount
        0,  # biCompression = BI_RGB
        len(xor_rows) + len(and_rows),
        0,
        0,
        0,
        0,
    )
    return header + bytes(xor_rows) + bytes(and_rows)


def write_ico(path: Path, base_image: QImage, sizes: list[int]) -> None:
    """Ghi file .ico chuẩn Windows.

    - 16–128 px: BMP DIB 32-bit (Windows Explorer/taskbar/shortcut đọc ổn định;
      tránh lỗi mất/trắng icon khi mọi kích thước đều nén PNG).
    - 256 px: PNG (theo chuẩn Windows Vista trở lên).
    """
    images: list[tuple[int, bytes]] = []
    for size in sizes:
        data = png_bytes(base_image, size) if size >= 256 else bmp_icon_bytes(base_image, size)
        images.append((size, data))
    header = struct.pack("<HHH", 0, 1, len(images))
    entries = b""
    offset = 6 + 16 * len(images)
    for size, data in images:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(header + entries + b"".join(data for _, data in images))


_APP = None  # giữ tham chiếu QGuiApplication suốt vòng đời script


def main() -> None:
    global _APP
    _APP = QGuiApplication(sys.argv)
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    for name in ICONS:
        save_icon(name, COLOR_NORMAL, ICON_DIR / f"nav_{name}.png")
        save_icon(name, COLOR_ACTIVE, ICON_DIR / f"nav_{name}_active.png")
    app_icon = make_app_icon()
    app_icon.save(str(ICON_DIR / "app_256.png"), "PNG")
    write_ico(ICON_DIR / "app.ico", app_icon, [16, 24, 32, 48, 64, 128, 256])
    print(f"Đã tạo icon trong {ICON_DIR}")


if __name__ == "__main__":
    main()
