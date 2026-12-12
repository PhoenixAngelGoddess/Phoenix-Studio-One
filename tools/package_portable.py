"""Create an allowlisted, credential-free portable ZIP in a fresh directory."""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import config


def sha256(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def audit_settings(value, trail=''):
    if isinstance(value, dict):
        for key, child in value.items():
            name = f'{trail}.{key}'
            if re.search(r'(^|_)(key|token|cookie|password|secret)$', key) and child:
                raise ValueError(f'Nonempty credential field: {name}')
            audit_settings(child, name)
    elif isinstance(value, list):
        for child in value:
            audit_settings(child, trail)


def main():
    version = re.search(r'#define AppVersion "([^"]+)"', (ROOT / 'WhaleTalk-Dual.iss').read_text(encoding='utf-8')).group(1)
    name = f'大肥鱼-源宝小猫版-Windows-x64-v{version}'
    release = ROOT / 'release'
    release.mkdir(exist_ok=True)
    output = release / f'{name}.zip'
    defaults = copy.deepcopy(config.DEFAULTS)
    defaults['auto_connect'] = False
    defaults['obs']['auto_connect'] = False
    defaults['obs']['auto_setup'] = False
    audit_settings(defaults)
    # Never read the user's config, logs, browser profiles or private media.
    with tempfile.TemporaryDirectory(prefix='portable-public-', dir=release) as temporary:
        bundle = Path(temporary) / name
        bundle.mkdir()
        for public in ('CHANGELOG.md', 'UPSTREAM.md', 'LICENSE', 'THIRD-PARTY-NOTICES.md'):
            shutil.copy2(ROOT / public, bundle / public)
        shutil.copy2(ROOT / 'docs/portable-readme.md', bundle / 'README.md')
        (bundle / 'docs').mkdir()
        shutil.copy2(ROOT / 'docs/REWRITE.md', bundle / 'docs/REWRITE.md')
        shutil.copy2(ROOT / 'dist/大肥鱼.exe', bundle / '大肥鱼.exe')
        shutil.copytree(ROOT / 'licenses', bundle / 'licenses')
        shutil.copy2(ROOT / 'blivedm/LICENSE', bundle / 'licenses/blivedm-MIT.txt')
        (bundle / 'branding').mkdir()
        shutil.copy2(ROOT / 'web/yuanbao-cat.png', bundle / 'branding/yuanbao-cat.png')
        guide = (ROOT / 'web/guide.html').read_text(encoding='utf-8').replace('src="yuanbao-cat.png"', 'src="branding/yuanbao-cat.png"')
        (bundle / '使用指南.html').write_text(guide, encoding='utf-8')
        (bundle / 'config.json').write_text(json.dumps(defaults, ensure_ascii=False, indent=2), encoding='utf-8')
        (bundle / '启动大肥鱼.cmd').write_bytes(('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\n'
            'if not exist "%~dp0大肥鱼.exe" (\r\n echo 请先完整解压压缩包，再启动大肥鱼。\r\n pause\r\n exit /b 1\r\n)\r\n'
            '"%~dp0大肥鱼.exe"\r\nif errorlevel 1 (\r\n echo 启动失败，请查看 README.md 和 logs 目录。\r\n pause\r\n)\r\n').encode('utf-8'))
        paths = sorted(p for p in bundle.rglob('*') if p.is_file())
        for path in paths:
            if path.suffix.lower() in ('.md', '.txt', '.json', '.html', '.cmd'):
                text = path.read_text(encoding='utf-8-sig', errors='replace')
                if re.search(r'\bsk-[A-Za-z0-9_-]{20,}|\bo1_[A-Za-z0-9_-]{20,}', text):
                    raise ValueError(f'Possible credential in {path.name}')
        manifest = bundle / 'SHA256SUMS.txt'
        manifest.write_text(''.join(f'{sha256(p)}  {p.relative_to(bundle).as_posix()}\n' for p in paths), encoding='utf-8')
        paths.append(manifest)
        staging_zip = Path(temporary) / 'release.zip'
        with zipfile.ZipFile(staging_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in paths:
                archive.write(path, Path(name) / path.relative_to(bundle))
        with zipfile.ZipFile(staging_zip) as archive:
            if archive.testzip() is not None:
                raise RuntimeError('ZIP integrity failed')
            if any('/logs/' in n or '/browser-profile/' in n or '/.qa/' in n or '.private.' in n for n in archive.namelist()):
                raise RuntimeError('Private files present')
        os.replace(staging_zip, output)
    output.with_suffix('.zip.sha256').write_text(f'{sha256(output)}  {output.name}\n', encoding='utf-8')
    print(json.dumps({'path': str(output), 'bytes': output.stat().st_size, 'files': len(paths), 'credentials': 'empty', 'integrity': 'passed'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
