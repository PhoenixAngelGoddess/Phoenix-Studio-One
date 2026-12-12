$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$extraData = @()
# Some bundled Python runtimes load a certificate file next to ssl.py.
# Preserve that runtime behavior when freezing; standard Python needs no extra file.
$sslData = & '.\.venv\Scripts\python.exe' -c "import pathlib,ssl; p=pathlib.Path(ssl.__file__).with_name('codex-rejected-cas.pem'); print(str(p) if p.is_file() else '')"
if ($sslData) { $extraData += @('--add-data', "$sslData;.") }
& '.\.venv\Scripts\python.exe' -m PyInstaller --noconfirm --clean --onefile --console --icon web/dafeiyu.ico --name 大肥鱼 --version-file assets/windows-version.txt --add-data 'web;web' @extraData --collect-all playwright --collect-all obsws_python --collect-all imageio_ffmpeg --hidden-import playwright.async_api --hidden-import qrcode.image.svg --hidden-import miniaudio --hidden-import obsws_python --exclude-module matplotlib --exclude-module PyQt5 main.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
Write-Host 'Created dist/大肥鱼.exe'
