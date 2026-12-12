$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Queen\Doubao\chats\2026-12-12\new-chat\src\big-fat-fish-live-room'
$r = (Resolve-Path -LiteralPath $root).Path
Set-Location $r
$env:PYTHONUTF8 = '1'
$python = Join-Path $r '.venv-build\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw '缺少构建环境' }

& $python -m PyInstaller --noconfirm --clean --onedir --windowed `
  --name 'Phoenix Studio One' `
  --icon 'web/phoenix.ico' `
  --version-file 'assets/windows-version.txt' `
  --add-data 'web;web' `
  --add-data 'phoenix-assets;phoenix-assets' `
  --add-data 'assets;assets' `
  --add-data 'docs;docs' `
  --add-data 'LICENSE;.' `
  --add-data 'UPSTREAM.md;.' `
  --add-data 'THIRD-PARTY-NOTICES.md;.' `
  --add-data 'README.md;.' `
  --collect-data imageio_ffmpeg `
  --collect-submodules playwright `
  --hidden-import playwright.async_api `
  --hidden-import qrcode.image.svg `
  --hidden-import miniaudio `
  --hidden-import sounddevice `
  --hidden-import obsws_python `
  --exclude-module matplotlib `
  --exclude-module PyQt5 `
  --exclude-module tkinter `
  main.py 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 打包失败' }
if (-not (Test-Path -LiteralPath "$r\dist\Phoenix Studio One\Phoenix Studio One.exe")) { throw 'dist 缺失' }
Write-Host 'dist rebuilt'
