@echo off
setlocal
cd /d "%~dp0"

set "SRC=%~dp0dist\FaceGate.exe"
if not exist "%SRC%" (
    echo [LOI] Khong tim thay dist\FaceGate.exe. Hay chay build_windows.bat truoc.
    pause
    exit /b 1
)

set "DEST=%LOCALAPPDATA%\Programs\FaceGate"
if not exist "%DEST%" mkdir "%DEST%"
copy /Y "%SRC%" "%DEST%\FaceGate.exe" >nul
if errorlevel 1 (
    echo [LOI] Khong copy duoc FaceGate.exe vao "%DEST%".
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\create_windows_shortcut.ps1" -ExePath "%DEST%\FaceGate.exe"
if errorlevel 1 (
    echo [LOI] Khong tao duoc shortcut FaceGate.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Da cai FaceGate vao: "%DEST%\FaceGate.exe"
echo  Da tao shortcut (Desktop + Start Menu); icon lay tu FaceGate.exe.
echo  Chay bang shortcut "FaceGate" tren Desktop hoac Start Menu.
echo ============================================================
pause
exit /b 0
