# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: đóng gói FaceGate thành 1 file chạy độc lập.

Build trên Windows:  python -m PyInstaller --noconfirm --clean FaceGate.spec
Kết quả: dist/FaceGate.exe (onefile, không cần cài Python hay bất cứ thứ gì).
"""

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve()
ICON_FILE = ROOT / "assets" / "icons" / "app.ico"
if sys.platform == "win32" and not ICON_FILE.is_file():
    raise SystemExit(f"Thieu icon ung dung: {ICON_FILE}")

datas = [
    (str(ROOT / "assets" / "models"), "assets/models"),
    (str(ROOT / "assets" / "icons"), "assets/icons"),
]

a = Analysis(
    [str(ROOT / "run.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "PIL", "pytest"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="FaceGate",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_FILE) if sys.platform == "win32" else None,
)
