param([switch]$SkipInstall, [string]$OutputDirectory = "portable_windows_1.1")
$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectDir

if (-not (Test-Path .\.venv\Scripts\python.exe)) {
    & .\setup_windows.ps1
}
if (-not $SkipInstall) {
    & .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }
}

$DistDir = Join-Path $ProjectDir $OutputDirectory
$WorkDir = Join-Path $ProjectDir "build\release11-folder"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $ProjectDir "build\pyinstaller-cache"
$env:PYTHONNOUSERSITE = "1"
$env:PYTHONUSERBASE = Join-Path $ProjectDir "build\python-user-base"
New-Item -ItemType Directory -Path $env:PYTHONUSERBASE -Force | Out-Null
& .\.venv\Scripts\python.exe -m PyInstaller `
    --noconfirm `
    --clean `
    --distpath $DistDir `
    --workpath $WorkDir `
    .\build\XiaoYRobot.spec
if ($LASTEXITCODE -ne 0) { throw "Folder build failed with exit code $LASTEXITCODE" }

# A true single-file edition is the safest file to move between PCs.  The
# one-folder EXE depends on its adjacent _internal directory and fails at
# QtCore import time when somebody copies only XiaoYRobot.exe.
& .\.venv\Scripts\python.exe -m PyInstaller `
    --noconfirm `
    --clean `
    --distpath $DistDir `
    --workpath (Join-Path $ProjectDir "build\release11-onefile") `
    .\build\XiaoYRobot_Portable.spec
if ($LASTEXITCODE -ne 0) { throw "Single-file build failed with exit code $LASTEXITCODE" }

Copy-Item -LiteralPath .\README.md -Destination (Join-Path $DistDir "XiaoYRobot\使用说明.md") -Force
Copy-Item -LiteralPath .\README.md -Destination (Join-Path $DistDir "使用说明.md") -Force
Copy-Item -LiteralPath .\start_windows.bat -Destination (Join-Path $DistDir "启动小Y机械臂.bat") -Force
Write-Host "Portable builds created at: $DistDir" -ForegroundColor Green
Write-Host "Move just XiaoYRobot_Portable.exe, or move the entire XiaoYRobot folder." -ForegroundColor Yellow
