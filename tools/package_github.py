"""Build a reviewable GitHub repository ZIP without local runtime data."""
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.package_portable import audit_settings

VERSION = '0.7.2'


def public_paths():
    paths = set(ROOT.glob('*.py'))
    names = ['README.md', 'LICENSE', 'THIRD-PARTY-NOTICES.md', 'UPSTREAM.md',
             'CHANGELOG.md', 'CONTRIBUTING.md', 'SECURITY.md', '.gitignore',
             'requirements.txt', 'requirements-dev.txt', 'setup-dual.ps1', 'build-dual.ps1',
             'WhaleTalk-Dual.iss', 'assets/windows-version.txt', 'docs/portable-readme.md',
             'docs/REWRITE.md', 'docs/GITHUB.md', 'docs/studio-preview.png',
             'tools/package_portable.py', 'tools/package_github.py',
             'tools/verify_packaged.py', 'tools/verify_action_nodes.py']
    paths.update(ROOT / name for name in names)
    for folder in ('web', 'blivedm', 'licenses', '.github', 'tests'):
        paths.update(path for path in (ROOT / folder).rglob('*')
                     if path.is_file() and '__pycache__' not in path.parts)
    return sorted(paths)


def main():
    import config
    audit_settings(config.DEFAULTS)
    paths = public_paths()
    forbidden = {'config.json', '.env', '.git', '.qa', 'browser-profile', 'logs', 'dist', 'build'}
    entries = []
    for path in paths:
        relative = path.relative_to(ROOT)
        if not path.is_file():
            raise RuntimeError('缺少公开文件：' + relative.as_posix())
        if forbidden.intersection(relative.parts) or '.private.' in path.name or path.suffix in {'.exe', '.pem', '.key', '.pyc'}:
            raise RuntimeError('拒绝打包私有或运行文件：' + relative.as_posix())
        if path.stat().st_size >= 100 * 1024 * 1024:
            raise RuntimeError('文件超过源码仓库单文件上限：' + relative.as_posix())
        if path.suffix.lower() in {'.py', '.js', '.html', '.md', '.txt', '.json', '.yml', '.ps1'}:
            text = path.read_text('utf-8-sig')
            if re.search(r'\bsk-[A-Za-z0-9_-]{20,}|\bo1_[A-Za-z0-9_-]{20,}', text):
                raise RuntimeError('检测到疑似密钥：' + relative.as_posix())
            if any(ord(char) < 32 and char not in '\r\n\t' for char in text):
                raise RuntimeError('文本存在不可见控制字符：' + relative.as_posix())
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append((path, relative.as_posix(), digest))
    output = ROOT / 'release' / f'大肥鱼-GitHub源码-v{VERSION}.zip'
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path, relative, _ in entries:
            archive.write(path, 'dafeiyu/' + relative)
        manifest = ''.join(digest + '  ' + relative + '\n' for _, relative, digest in entries)
        archive.writestr('dafeiyu/SOURCE-SHA256SUMS.txt', manifest.encode('utf-8'))
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
    with output.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    output.with_suffix('.zip.sha256').write_text(digest + '  ' + output.name + '\n', 'utf-8')
    print(json.dumps(dict(path=str(output), files=len(entries) + 1, bytes=output.stat().st_size,
                         private_data=False, credentials=False), ensure_ascii=False))


if __name__ == '__main__':
    main()
