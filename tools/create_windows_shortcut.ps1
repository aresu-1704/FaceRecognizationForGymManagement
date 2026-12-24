# Tao shortcut FaceGate tren Desktop va Start Menu (Windows).
# Shortcut tro thang toi FaceGate.exe va dat IconLocation = "<exe>,0"
# de icon luon lay tu resource nhung trong file exe, khong bi mat icon.
param(
    [string]$ExePath = "$env:LOCALAPPDATA\Programs\FaceGate\FaceGate.exe",
    [switch]$SkipDesktop
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $ExePath)) {
    throw "Khong tim thay $ExePath. Hay chay install_windows.bat hoac copy FaceGate.exe vao thu muc truoc."
}

$exe = (Resolve-Path -LiteralPath $ExePath).Path
$workDir = Split-Path -Parent $exe
$iconLocation = "$exe,0"
$shell = New-Object -ComObject WScript.Shell

function New-FaceGateShortcut([string]$LinkPath) {
    $shortcut = $shell.CreateShortcut($LinkPath)
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = $workDir
    $shortcut.IconLocation = $iconLocation
    $shortcut.Description = "FaceGate - Nhan dien khuon mat"
    $shortcut.Save()
    Write-Host "  Shortcut: $LinkPath"
}

$programs = [Environment]::GetFolderPath("Programs")
New-FaceGateShortcut (Join-Path $programs "FaceGate.lnk")

if (-not $SkipDesktop) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    New-FaceGateShortcut (Join-Path $desktop "FaceGate.lnk")
}

Write-Host "Da tao shortcut FaceGate voi icon tu: $exe"
