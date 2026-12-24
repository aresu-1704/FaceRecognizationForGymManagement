"""Bảng màu + stylesheet chung cho toàn bộ giao diện (dark theme)."""

from __future__ import annotations

BG = "#0B1220"
SIDEBAR = "#080E1A"
SURFACE = "#111A2E"
SURFACE_2 = "#16213A"
INPUT_BG = "#0C1526"
BORDER = "#1E2A44"
BORDER_SOFT = "#17233C"
TEXT = "#E8EEF9"
TEXT_SOFT = "#C7D2E5"
MUTED = "#8A9BB8"
MUTED_DARK = "#64748B"
ACCENT = "#2DD4BF"
ACCENT_HOVER = "#5EEAD4"
ACCENT_PRESSED = "#14B8A6"
ACCENT_INK = "#042F2E"
SUCCESS = "#34D399"
WARNING = "#FBBF24"
DANGER = "#FB7185"
INFO = "#38BDF8"


STYLESHEET = f"""
* {{
    outline: none;
}}

QMainWindow, QWidget#root, QWidget#secondaryRoot {{
    background-color: {BG};
}}

QWidget {{
    color: {TEXT};
    font-size: 13px;
}}

/* --------------------------------------------------------------- Dialogs */
QDialog {{
    background-color: {SURFACE};
}}
QLabel#dialogTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {TEXT};
}}

/* ------------------------------------------------------------- Sidebar */
QWidget#sidebar {{
    background-color: {SIDEBAR};
    border-right: 1px solid #111C31;
}}

QLabel#brandName {{
    font-size: 18px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#brandSub {{
    font-size: 11px;
    color: {MUTED_DARK};
}}
QLabel#sideCaption {{
    font-size: 10px;
    font-weight: 700;
    color: {MUTED_DARK};
}}
QLabel#sideStatValue {{
    font-size: 16px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#sideStatHint {{
    font-size: 11px;
    color: {MUTED};
}}

QPushButton#navButton {{
    text-align: left;
    padding: 0px 14px;
    border: 1px solid transparent;
    border-radius: 10px;
    background-color: transparent;
    color: {MUTED};
    font-size: 14px;
    font-weight: 600;
}}
QPushButton#navButton:hover {{
    background-color: #0F1A2F;
    color: {TEXT_SOFT};
}}
QPushButton#navButton:checked {{
    background-color: #10292D;
    border-color: #173B3D;
    color: {ACCENT};
}}

QFrame#sideCard {{
    background-color: #0D1729;
    border: 1px solid {BORDER_SOFT};
    border-radius: 14px;
}}
QFrame#authCard {{
    background-color: #0D1729;
    border: 1px solid {BORDER_SOFT};
    border-radius: 12px;
}}
QLabel#authStatus {{
    font-size: 12px;
    font-weight: 600;
    color: {MUTED};
}}

/* ------------------------------------------------------------ Typography */
QLabel[role="h1"] {{
    font-size: 24px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel[role="subtitle"] {{
    font-size: 13px;
    color: {MUTED};
}}
QLabel[role="section"] {{
    font-size: 11px;
    font-weight: 700;
    color: #7C8DA9;
}}
QLabel[role="fieldLabel"] {{
    font-size: 11px;
    font-weight: 700;
    color: #93A4C0;
}}
QLabel[role="hint"] {{
    font-size: 12px;
    color: {MUTED};
}}
QLabel[role="hintDim"] {{
    font-size: 11px;
    color: {MUTED_DARK};
}}
QLabel[role="body"] {{
    font-size: 13px;
    color: {TEXT_SOFT};
}}
QLabel[role="strong"] {{
    font-size: 15px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel[role="resultName"] {{
    font-size: 18px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel[role="resultMeta"] {{
    font-size: 13px;
    color: {TEXT_SOFT};
}}
QLabel[role="fieldError"] {{
    font-size: 12px;
    color: #FDA4AF;
}}
QLabel[role="successText"] {{
    font-size: 12px;
    color: #6EE7B7;
}}
QLabel[role="dangerText"] {{
    font-size: 12px;
    color: #FDA4AF;
}}
QLabel[role="cameraStatus"] {{
    font-size: 13px;
    color: {TEXT_SOFT};
}}

/* ----------------------------------------------------------------- Cards */
QFrame#card {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QFrame[role="softCard"] {{
    background-color: #0E1729;
    border: 1px solid {BORDER_SOFT};
    border-radius: 12px;
}}
QFrame#successBanner {{
    background-color: rgba(52, 211, 153, 26);
    border: 1px solid rgba(52, 211, 153, 89);
    border-radius: 12px;
}}
QFrame#errorBanner {{
    background-color: rgba(251, 113, 133, 26);
    border: 1px solid rgba(251, 113, 133, 89);
    border-radius: 12px;
}}

/* --------------------------------------------------------------- Buttons */
QPushButton {{
    font-size: 13px;
}}
QPushButton#primary {{
    background-color: {ACCENT};
    color: {ACCENT_INK};
    font-size: 14px;
    font-weight: 700;
    border: none;
    border-radius: 12px;
    padding: 13px 18px;
}}
QPushButton#primary:hover {{
    background-color: {ACCENT_HOVER};
}}
QPushButton#primary:pressed {{
    background-color: {ACCENT_PRESSED};
}}
QPushButton#primary:disabled {{
    background-color: #163437;
    color: #5E8582;
}}
QPushButton#ghost {{
    background-color: {SURFACE_2};
    color: #DBE6F5;
    border: 1px solid #243250;
    border-radius: 10px;
    padding: 10px 16px;
    font-weight: 600;
}}
QPushButton#ghost:hover {{
    background-color: #1B2A46;
    border-color: #33456A;
}}
QPushButton#ghost:pressed {{
    background-color: #13203A;
}}
QPushButton#ghost:disabled {{
    color: #5B6C86;
    background-color: #111B2E;
    border-color: #1B2740;
}}
QPushButton#dangerGhost {{
    background-color: transparent;
    color: #FDA4AF;
    border: 1px solid #4C1D2A;
    border-radius: 10px;
    padding: 10px 16px;
    font-weight: 600;
}}
QPushButton#dangerGhost:hover {{
    background-color: #2A121C;
    border-color: #7F1D32;
}}
QPushButton#link {{
    background-color: transparent;
    border: none;
    color: {ACCENT};
    font-weight: 600;
    font-size: 12px;
    padding: 2px 0px;
    text-align: left;
}}
QPushButton#link:hover {{
    color: #99F6E4;
}}
QPushButton#rowDanger {{
    background-color: transparent;
    border: 1px solid transparent;
    color: #FDA4AF;
    font-size: 12px;
    font-weight: 600;
    padding: 5px 10px;
    border-radius: 8px;
}}
QPushButton#rowDanger:hover {{
    background-color: #2A121C;
    border-color: #7F1D32;
}}
QPushButton#rowGhost {{
    background-color: transparent;
    border: 1px solid {BORDER};
    color: {TEXT_SOFT};
    font-size: 12px;
    font-weight: 600;
    padding: 5px 10px;
    border-radius: 8px;
}}
QPushButton#rowGhost:hover {{
    background-color: {SURFACE_2};
}}

/* ---------------------------------------------------------------- Inputs */
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {{
    background-color: {INPUT_BG};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 9px 12px;
    color: {TEXT};
    selection-background-color: #0F766E;
    selection-color: #F0FDFA;
    font-size: 13px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {ACCENT};
    background-color: #0D1829;
}}
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: #64748B;
    background-color: #0A1322;
    border-color: #16213A;
}}
QLineEdit[invalid="true"] {{
    border: 1px solid {DANGER};
}}
QLineEdit#searchInput {{
    padding: 8px 12px;
    border-radius: 10px;
}}
QComboBox {{
    background-color: {INPUT_BG};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 9px 12px;
    color: {TEXT};
    font-size: 13px;
    min-height: 20px;
}}
QComboBox:focus {{
    border: 1px solid {ACCENT};
    background-color: #0D1829;
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QComboBox QAbstractItemView {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    color: {TEXT};
    selection-background-color: #0F766E;
    selection-color: #F0FDFA;
    outline: 0;
    padding: 4px;
}}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    width: 0px;
    height: 0px;
    border: none;
}}

/* ------------------------------------------------------------- Progress */
QProgressBar#scanProgress {{
    background-color: #12203A;
    border: none;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
    text-align: center;
}}
QProgressBar#scanProgress::chunk {{
    background-color: {ACCENT};
    border-radius: 3px;
}}

/* --------------------------------------------------------------- Tables */
QTableWidget {{
    background-color: transparent;
    border: none;
    gridline-color: transparent;
    color: #DCE6F5;
    font-size: 13px;
    outline: 0;
    alternate-background-color: transparent;
}}
QTableWidget::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {BORDER_SOFT};
}}
QTableWidget::item:selected {{
    background-color: rgba(45, 212, 191, 26);
    color: {TEXT};
}}
QHeaderView {{
    background-color: transparent;
}}
QHeaderView::section {{
    background-color: transparent;
    color: #7C8DA9;
    font-size: 11px;
    font-weight: 700;
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px 10px;
}}
QTableCornerButton::section {{
    background-color: transparent;
    border: none;
}}
QTableWidget QScrollBar:vertical {{
    margin-right: 2px;
}}

/* ----------------------------------------------------------- ScrollBars */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: #243250;
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: #33456A;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
}}
QScrollBar::handle:horizontal {{
    background: #243250;
    min-width: 28px;
    border-radius: 4px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

QScrollArea {{
    background: transparent;
    border: none;
}}

/* ----------------------------------------------------------- MsgBox */
QMessageBox {{
    background-color: {SURFACE};
}}
QMessageBox QLabel {{
    color: {TEXT};
    font-size: 13px;
}}
QMessageBox QPushButton {{
    background-color: {SURFACE_2};
    border: 1px solid #2A3A5C;
    border-radius: 9px;
    padding: 8px 20px;
    color: {TEXT};
    font-weight: 600;
    min-width: 72px;
}}
QMessageBox QPushButton:hover {{
    background-color: #1D2D4A;
    border-color: #3B4F78;
}}
QMessageBox QPushButton:default {{
    background-color: {ACCENT};
    color: {ACCENT_INK};
    border: none;
}}
QMessageBox QPushButton:default:hover {{
    background-color: {ACCENT_HOVER};
}}

QToolTip {{
    background-color: #0F172A;
    color: #E2E8F0;
    border: 1px solid #243250;
    padding: 5px 8px;
    font-size: 12px;
}}
"""
