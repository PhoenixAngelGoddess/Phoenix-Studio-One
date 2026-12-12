# Phoenix Studio One · Windows 打包
# 依次产出：dist 目录 → 便携包 zip → 安装包 exe（需要 Inno Setup 6 的 ISCC.exe）
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$python = Join-Path $PSScriptRoot '.venv-build\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "缺少构建环境 $python，请先 python -m venv .venv-build 并安装依赖" }
$version = '1.0.0'
$appName = 'Phoenix Studio One'
$release = Join-Path $PSScriptRoot 'release'
New-Item -ItemType Directory -Force -Path $release | Out-Null

Write-Host '== 1/4 PyInstaller 打包 =='
& $python -m PyInstaller --noconfirm --clean --onedir --windowed `
  --name $appName `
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
  main.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 打包失败' }

Write-Host '== 2/4 便携包 =='
$portable = Join-Path $release "Phoenix-Studio-One-$version-portable-x64"
if (Test-Path $portable) { Remove-Item -LiteralPath $portable -Recurse -Force }
New-Item -ItemType Directory -Force -Path $portable | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "dist\$appName\*") -Destination $portable -Recurse -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'docs\portable-readme.md') -Destination (Join-Path $portable '使用说明.md') -Force
$launcher = @"
@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" "$appName.exe"
"@
Set-Content -LiteralPath (Join-Path $portable '启动-Phoenix Studio One.cmd') -Value $launcher -Encoding UTF8
$console = @"
@echo off
chcp 65001 >nul
cd /d "%~dp0"
"$appName.exe" --no-ui
pause
"@
Set-Content -LiteralPath (Join-Path $portable '调试-带控制台启动.cmd') -Value $console -Encoding UTF8

$zip = Join-Path $release "Phoenix-Studio-One-$version-portable-x64.zip"
if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $portable '*') -DestinationPath $zip -CompressionLevel Optimal
Write-Host ("便携包：" + $zip + "  " + [math]::Round((Get-Item $zip).Length/1MB,1) + " MB")

Write-Host '== 3/4 安装包 =='
$iscc = @("$env:ProgramFiles\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
  & $iscc "/DAppVersion=$version" 'PhoenixStudioOne.iss'
  if ($LASTEXITCODE -ne 0) { throw 'Inno Setup 编译失败' }
  Write-Host '安装包已生成（release 目录）'
} else {
  Write-Warning '未找到 Inno Setup 6（ISCC.exe），安装包未生成；可安装 Inno Setup 后重跑本脚本第 3 步。'
}

Write-Host '== 4/4 完成 =='
Get-ChildItem -LiteralPath $release | Select-Object Name, @{n='MB';e={[math]::Round($_.Length/1MB,1)}}
