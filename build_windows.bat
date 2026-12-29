@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  FaceGate - Build Windows EXE (onefile)
echo ============================================================
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo [LOI] Khong tim thay Python launcher "py".
    echo Hay cai Python 3.11 tu https://www.python.org/downloads/windows/
    echo va tick chon "Add python.exe to PATH".
    pause
    exit /b 1
)

if not exist ".venv-build\Scripts\python.exe" (
    py -3.11 -m venv .venv-build 2>nul || py -3.12 -m venv .venv-build
)
if not exist ".venv-build\Scripts\python.exe" (
    echo [LOI] Khong tao duoc moi truong ao .venv-build.
    pause
    exit /b 1
)

call ".venv-build\Scripts\activate.bat"

python -m pip install --upgrade pip
python -m pip install -r requirements-build.txt -r requirements-test.txt
if errorlevel 1 goto :error

python -m unittest discover -s tests -v
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm --clean FaceGate.spec
if errorlevel 1 goto :error

echo.
echo ============================================================
echo  BUILD THANH CONG!
echo  File chay doc lap: dist\FaceGate.exe
echo  Chi can copy file nay sang may Windows khac de chay.
echo ============================================================
pause
exit /b 0

:error
echo.
echo [LOI] Build that bai. Xem thong bao phia tren.
pause
exit /b 1
