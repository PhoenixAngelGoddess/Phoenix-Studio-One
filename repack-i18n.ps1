$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Queen\Doubao\chats\2026-12-12\new-chat\src\big-fat-fish-live-room'
if ([string]::IsNullOrWhiteSpace($root)) { throw 'root 为空' }
if (-not (Test-Path -LiteralPath $root)) { throw "root 不存在: $root" }
$r = (Resolve-Path -LiteralPath $root).Path
if ($r -match '^[A-Za-z]:\\?$') { throw "root 非法: $r" }
Set-Location $r

function Remove-Safe([string]$path, [switch]$Recurse) {
  if ([string]::IsNullOrWhiteSpace($path)) { throw '删除路径为空' }
  $full = [System.IO.Path]::GetFullPath($path)
  if ($full -match '^[A-Za-z]:\\?$') { throw "拒绝删除盘符根: $full" }
  if ($full.Length -le $r.Length) { throw "拒绝删除 root 及以上路径: $full" }
  if (-not $full.StartsWith($r + '\', [System.StringComparison]::OrdinalIgnoreCase)) { throw "拒绝删除越界路径: $full" }
  if (-not (Test-Path -LiteralPath $full)) { return }
  if ($Recurse) { Remove-Item -LiteralPath $full -Recurse -Force } else { Remove-Item -LiteralPath $full -Force }
}

Get-Process | Where-Object { $_.ProcessName -like 'Phoenix Studio One*' } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

$dist = "$r\dist\Phoenix Studio One"
if (-not (Test-Path -LiteralPath "$dist\Phoenix Studio One.exe")) { throw 'dist 缺失' }

# 1) sync web (i18n dictionaries are new files)
& robocopy "$r\web" "$dist\_internal\web" /E /NFL /NDL /NJH /NJS /NP | Out-Null
# 2) sync docs into dist
foreach ($f in @('README.md', 'README.zh-TW.md', 'README.en.md', 'README.ja.md', 'README.ko.md', 'CHANGELOG.md', 'UPSTREAM.md')) {
  if (Test-Path -LiteralPath "$r\$f") { Copy-Item -LiteralPath "$r\$f" -Destination "$dist\$f" -Force }
}
New-Item -ItemType Directory -Force -Path "$dist\docs" | Out-Null
Copy-Item -LiteralPath "$r\docs\portable-readme.md" -Destination "$dist\docs\portable-readme.md" -Force -ErrorAction SilentlyContinue
Remove-Safe "$dist\config.json"
Remove-Safe "$dist\logs" -Recurse
Write-Host 'dist synced'

# 3) rebuild portable dir
$p = "$r\release\Phoenix-Studio-One-1.0.0-portable-x64"
Remove-Safe $p -Recurse
New-Item -ItemType Directory -Force -Path $p | Out-Null
Get-ChildItem -LiteralPath $dist -Force | Copy-Item -Destination $p -Recurse -Force
Copy-Item -LiteralPath "$r\docs\portable-readme.md" -Destination "$p\使用说明.md" -Force
$l1 = "@echo off`r`ncd /d `"%~dp0`"`r`nstart `"`" `"Phoenix Studio One.exe`"`r`n"
$l2 = "@echo off`r`nchcp 65001 >nul`r`ncd /d `"%~dp0`"`r`n`"Phoenix Studio One.exe`" --no-ui`r`npause`r`n"
[System.IO.File]::WriteAllText((Join-Path $p '启动-Phoenix Studio One.cmd'), $l1, [System.Text.Encoding]::Default)
[System.IO.File]::WriteAllText((Join-Path $p '调试-带控制台启动.cmd'), $l2, [System.Text.Encoding]::Default)
Write-Host 'portable dir ok'

# 4) zip
$zip = "$r\release\Phoenix-Studio-One-1.0.0-portable-x64.zip"
Remove-Safe $zip
& 'C:\Program Files\7-Zip\7z.exe' a -tzip -mx=1 -mmt=on -bso0 -bsp0 $zip "$p\*" 2>&1 | Out-Null
if (-not (Test-Path $zip)) { throw '压缩失败' }
Write-Host 'zip ok'

# 5) installer
Remove-Safe "$r\release\Phoenix-Studio-One-1.0.0-Setup-x64.exe"
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" "/DAppVersion=1.0.0" "PhoenixStudioOne.iss" 2>&1 | Select-Object -Last 4
Write-Host 'setup done'

Get-ChildItem -LiteralPath "$r\release" | Where-Object { -not $_.PSIsContainer } |
  Select-Object Name, @{n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }, LastWriteTime | Format-Table -AutoSize
