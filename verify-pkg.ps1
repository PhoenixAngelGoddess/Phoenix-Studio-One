$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Queen\Doubao\chats\2026-12-12\new-chat\src\big-fat-fish-live-room'
$r = (Resolve-Path -LiteralPath $root).Path
Set-Location $r
$zip = "$r\release\Phoenix-Studio-One-1.0.0-portable-x64-ja.zip"
$dir = "$r\.verify-ja"
if ([string]::IsNullOrWhiteSpace($dir)) { throw '目录为空' }
$full = [System.IO.Path]::GetFullPath($dir)
if (-not $full.StartsWith($r + '\.verify-', [System.StringComparison]::OrdinalIgnoreCase)) { throw "越界: $full" }
if (Test-Path -LiteralPath $full) { Remove-Item -LiteralPath $full -Recurse -Force }
New-Item -ItemType Directory -Force -Path $full | Out-Null
& 'C:\Program Files\7-Zip\7z.exe' x $zip "-o$full" -y -bso0 -bsp0 | Out-Null
$exe = Join-Path $full 'Phoenix Studio One.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw '解压缺少主程序' }
Start-Process -FilePath $exe -ArgumentList '--no-ui' -WorkingDirectory $full -WindowStyle Hidden
Start-Sleep -Seconds 14
try {
  $html = (Invoke-WebRequest -Uri 'http://127.0.0.1:8787/' -UseBasicParsing -TimeoutSec 8).Content
  Write-Output ("langSel built: " + ($html -match 'installLangSelect|langSel'))
} catch { Write-Output ('http err ' + $_.Exception.Message) }
& 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe' --headless=new --disable-gpu --no-first-run --user-data-dir="$env:TEMP\edge-v-ja" --hide-scrollbars --window-size=1500,980 --screenshot="$r\.shots\pkg-ja-default.png" --virtual-time-budget=7000 "http://127.0.0.1:8787/#live" 2>&1 | Out-Null
Get-Item "$r\.shots\pkg-ja-default.png" | Select-Object Name, Length
