"""Các widget tuỳ biến dùng chung: CameraView, Avatar, Pill, NavButton, Card..."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app.assets import make_icon
from app.ui.theme import ACCENT, BORDER, MUTED


def make_label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if role:
        label.setProperty("role", role)
    label.setWordWrap(wrap)
    return label


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("card")


class Pill(QLabel):
    """Nhãn nhỏ dạng viên thuốc với các trạng thái màu."""

    _STYLES: dict[str, tuple[str, str, str]] = {
        "neutral": ("#C7D2E5", "rgba(148, 163, 184, 36)", "rgba(148, 163, 184, 89)"),
        "ok": ("#6EE7B7", "rgba(52, 211, 153, 36)", "rgba(52, 211, 153, 107)"),
        "error": ("#FDA4AF", "rgba(251, 113, 133, 36)", "rgba(251, 113, 133, 107)"),
        "warn": ("#FCD34D", "rgba(251, 191, 36, 36)", "rgba(251, 191, 36, 107)"),
        "info": ("#7DD3FC", "rgba(56, 189, 248, 36)", "rgba(56, 189, 248, 107)"),
        "muted": ("#8A9BB8", "rgba(138, 155, 184, 26)", "rgba(138, 155, 184, 66)"),
    }

    def __init__(self, text: str = "", state: str = "neutral", parent: QWidget | None = None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_state(text, state)

    def set_state(self, text: str, state: str = "neutral") -> None:
        fg, bg, border = self._STYLES.get(state, self._STYLES["neutral"])
        self.setText(text)
        self.setStyleSheet(
            f"QLabel {{ color: {fg}; background-color: {bg}; border: 1px solid {border}; "
            "border-radius: 11px; padding: 3px 10px; font-size: 11px; font-weight: 700; }"
        )


class Avatar(QWidget):
    """Hình tròn hiển thị chữ cái đại diện hoặc dấu ? / !."""

    _STATES = {
        "idle": ("#16213A", "#2A3A5C", "#8A9BB8"),
        "ok": ("rgba(45, 212, 191, 41)", "rgba(45, 212, 191, 179)", "#99F6E4"),
        "error": ("rgba(251, 113, 133, 41)", "rgba(251, 113, 133, 179)", "#FECDD3"),
        "warn": ("rgba(251, 191, 36, 36)", "rgba(251, 191, 36, 166)", "#FDE68A"),
    }

    def __init__(self, size: int = 52, parent: QWidget | None = None):
        super().__init__(parent)
        self._size = size
        self._text = "?"
        self._state = "idle"
        self.setFixedSize(size, size)

    def set(self, text: str, state: str = "idle") -> None:
        self._text = text or "?"
        self._state = state
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - API Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg, border, fg = self._STATES.get(self._state, self._STATES["idle"])
        rect = QRectF(1.5, 1.5, self._size - 3, self._size - 3)
        painter.setPen(QPen(QColor(border), 1.5))
        painter.setBrush(QColor(bg))
        painter.drawEllipse(rect)
        font = QFont(self.font())
        font.setPixelSize(int(self._size * (0.34 if len(self._text) < 2 else 0.30)))
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(fg))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)


def page_header(title: str, subtitle: str = "") -> QWidget:
    header = QWidget()
    layout = QVBoxLayout(header)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(make_label(title, "h1"))
    if subtitle:
        layout.addWidget(make_label(subtitle, "subtitle", wrap=True))
    return header


class EmptyState(QWidget):
    """Trạng thái rỗng cho bảng (chưa có dữ liệu / không tìm thấy)."""

    def __init__(self, glyph: str = "?", title: str = "", hint: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._avatar = Avatar(58)
        self._title = make_label("", "strong")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint = make_label("", "hint", wrap=True)
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setFixedWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        layout.addStretch(1)
        layout.addWidget(self._avatar, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(4)
        layout.addWidget(self._title, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._hint, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        self.set_texts(glyph, title, hint)

    def set_texts(self, glyph: str, title: str, hint: str, state: str = "idle") -> None:
        self._avatar.set(glyph, state)
        self._title.setText(title)
        self._hint.setText(hint)
        self._hint.setMinimumHeight(max(20, self._hint.heightForWidth(460)))


class CameraView(QWidget):
    """Khung hiển thị camera: ảnh từ worker, placeholder khi tắt, badge trạng thái."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._image: QImage | None = None
        self._placeholder_title = "Đang mở camera…"
        self._placeholder_sub = "Camera luôn hoạt động để tự động nhận diện khuôn mặt."
        self._badge_text: str | None = None
        self._badge_color = QColor(ACCENT)
        self.setMinimumSize(560, 360)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_frame(self, image: QImage) -> None:
        self._image = image
        self.update()

    def clear(
        self,
        title: str = "Đang mở camera…",
        subtitle: str = "Camera luôn hoạt động để tự động nhận diện khuôn mặt.",
    ) -> None:
        self._image = None
        self._badge_text = None
        self._placeholder_title = title
        self._placeholder_sub = subtitle
        self.update()

    def set_badge(self, text: str | None, color: str = ACCENT) -> None:
        self._badge_text = text
        if text is None:
            self.update()
            return
        self._badge_color = QColor(color)
        self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802 - API Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = self.rect()
        outer = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(outer, 18, 18)

        if self._image is not None and not self._image.isNull():
            painter.fillPath(path, QColor("#050A14"))
            painter.save()
            painter.setClipPath(path)
            iw, ih = self._image.width(), self._image.height()
            scale = min(rect.width() / max(1, iw), rect.height() / max(1, ih))
            w, h = iw * scale, ih * scale
            x = rect.x() + (rect.width() - w) / 2.0
            y = rect.y() + (rect.height() - h) / 2.0
            painter.drawImage(QRectF(x, y, w, h), self._image)
            painter.restore()
        else:
            painter.fillPath(path, QColor("#0C1526"))
            self._paint_placeholder(painter, rect)

        # Viền
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        if self._badge_text:
            self._paint_badge(painter, rect)

    def _paint_placeholder(self, painter: QPainter, rect) -> None:
        cx = rect.center().x()
        icon_cy = rect.center().y() - 34.0

        # Nền tròn + biểu tượng quét khuôn mặt
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#111E36"))
        painter.drawEllipse(QPointF(cx, icon_cy), 46, 46)

        pen = QPen(QColor(45, 212, 191, 200), 3.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        left, top, right, bottom = cx - 19.0, icon_cy - 19.0, cx + 19.0, icon_cy + 19.0
        arm = 9.0
        for pts in (
            [(left, top + arm), (left, top), (left + arm, top)],
            [(right - arm, top), (right, top), (right, top + arm)],
            [(left, bottom - arm), (left, bottom), (left + arm, bottom)],
            [(right - arm, bottom), (right, bottom), (right, bottom - arm)],
        ):
            bracket = QPainterPath()
            bracket.moveTo(*pts[0])
            bracket.lineTo(*pts[1])
            bracket.lineTo(*pts[2])
            painter.drawPath(bracket)

        face_pen = QPen(QColor("#7DD3FC"), 2.2)
        face_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(face_pen)
        painter.drawEllipse(QPointF(cx, icon_cy - 2.5), 6.5, 6.5)
        smile = QPainterPath()
        smile.moveTo(cx - 6.8, icon_cy + 9.5)
        smile.cubicTo(cx - 3.2, icon_cy + 14.8, cx + 3.2, icon_cy + 14.8, cx + 6.8, icon_cy + 9.5)
        painter.drawPath(smile)

        # Tiêu đề
        title_font = QFont(self.font())
        title_font.setPixelSize(15)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(QColor("#D7E2F2"))
        title_rect = QRectF(rect.x() + 32, icon_cy + 62, rect.width() - 64, 26)
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self._placeholder_title)

        # Mô tả
        sub_font = QFont(self.font())
        sub_font.setPixelSize(12)
        sub_font.setWeight(QFont.Weight.Normal)
        painter.setFont(sub_font)
        painter.setPen(QColor(MUTED))
        sub_rect = QRectF(rect.x() + 44, title_rect.bottom() + 6, rect.width() - 88, 46)
        painter.drawText(
            sub_rect,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            self._placeholder_sub,
        )

    def _paint_badge(self, painter: QPainter, rect) -> None:
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        text = self._badge_text or ""
        pill_height = 30.0
        text_width = metrics.horizontalAdvance(text)
        pill_width = 12 + 8 + 8 + text_width + 14
        pill = QRectF(rect.x() + 14, rect.y() + 14, pill_width, pill_height)

        color = QColor(self._badge_color)
        bg = QColor(6, 12, 24, 215)
        border = QColor(color)
        border.setAlpha(110)
        painter.setPen(QPen(border, 1))
        painter.setBrush(bg)
        painter.drawRoundedRect(pill, pill_height / 2, pill_height / 2)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(pill.x() + 16, pill.center().y()), 4.0, 4.0)

        painter.setPen(QColor("#F1F5F9"))
        text_rect = QRectF(pill.x() + 28, pill.y(), pill.width() - 34, pill.height())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("navButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(20, 20))
        self.setFixedHeight(44)
        self.setIcon(make_icon(f"nav_{icon_name}.png", f"nav_{icon_name}_active.png"))


class StatusDot(QWidget):
    """Chấm tròn trạng thái (ví dụ: camera bật/tắt) có viền quầng nhẹ."""

    def __init__(self, color: str = MUTED, size: int = 10, parent: QWidget | None = None):
        super().__init__(parent)
        self._color = QColor(color)
        self._size = size
        self.setFixedSize(size + 6, size + 6)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - API Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QRectF(self.rect()).center()
        halo = QColor(self._color)
        halo.setAlpha(50)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, self._size / 2 + 2.5, self._size / 2 + 2.5)
        painter.setBrush(self._color)
        painter.drawEllipse(center, self._size / 2 - 1.0, self._size / 2 - 1.0)
