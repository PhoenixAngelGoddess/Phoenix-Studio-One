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
Start-Sleep -Seconds 3

$p = "$r\release\Phoenix-Studio-One-1.0.0-portable-x64"
foreach ($d in @("$r\dist\Phoenix Studio One", $p)) {
  if (-not (Test-Path -LiteralPath $d)) { throw "目录缺失: $d" }
  Remove-Safe "$d\config.json"
  Remove-Safe "$d\logs" -Recurse
  Copy-Item -LiteralPath "$r\web\studio.html" -Destination "$d\_internal\web\studio.html" -Force
  Copy-Item -LiteralPath "$r\web\stage.html" -Destination "$d\_internal\web\stage.html" -Force
}
Write-Host 'web synced'

$zip = "$r\release\Phoenix-Studio-One-1.0.0-portable-x64.zip"
Remove-Safe $zip
& 'C:\Program Files\7-Zip\7z.exe' a -tzip -mx=1 -mmt=on -bso0 -bsp0 $zip "$p\*" 2>&1 | Out-Null
if (-not (Test-Path $zip)) { throw '压缩失败' }
Write-Host 'zip ok'

Remove-Safe "$r\release\Phoenix-Studio-One-1.0.0-Setup-x64.exe"
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" "/DAppVersion=1.0.0" "PhoenixStudioOne.iss" 2>&1 | Select-Object -Last 2
Write-Host 'setup done'

Get-ChildItem -LiteralPath "$r\release" | Where-Object { -not $_.PSIsContainer } |
  Select-Object Name, @{n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }, LastWriteTime | Format-Table -AutoSize
