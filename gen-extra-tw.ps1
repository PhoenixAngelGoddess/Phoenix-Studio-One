$ErrorActionPreference = 'Stop'
$root = 'C:\Users\Queen\Doubao\chats\2026-12-12\new-chat\src\big-fat-fish-live-room'
if ([string]::IsNullOrWhiteSpace($root)) { throw 'root 为空' }
$r = (Resolve-Path -LiteralPath $root).Path

$py = @'
import io, os, re
from opencc import OpenCC
root = r"C:\Users\Queen\Doubao\chats\2026-12-12\new-chat\src\big-fat-fish-live-room"
src = io.open(os.path.join(root, "web", "i18n", "extra.en.js"), encoding="utf-8").read()
keys = re.findall(r'^\s*"([^"]+)":', src, re.M)
cc = OpenCC("s2twp")
lines = ['window.PS_I18N = window.PS_I18N || {};', 'window.PS_I18N["zh-TW"] = Object.assign(window.PS_I18N["zh-TW"] || {}, {']
for i, k in enumerate(keys):
    v = cc.convert(k).replace('"', '\\"')
    lines.append('  "%s": "%s"%s' % (k, v, "," if i < len(keys) - 1 else ""))
lines.append('});')
io.open(os.path.join(root, "web", "i18n", "extra.zh-TW.js"), "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
print(len(keys), "keys")
'@
$py | Out-File -FilePath (Join-Path $r '.shots\gen_tw_extra.py') -Encoding UTF8
& "$r\.venv-build\Scripts\python.exe" (Join-Path $r '.shots\gen_tw_extra.py')