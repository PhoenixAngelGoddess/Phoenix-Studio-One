"""Atomic, recoverable settings storage for 大肥鱼. Copyright (c) 2026 git源宝."""
import json
import os
import tempfile
import time
from copy import deepcopy
from pathlib import Path
from threading import RLock

_write_lock = RLock()


def overlay(original, changes):
    if not isinstance(original, dict) or not isinstance(changes, dict):
        return deepcopy(changes)
    result = deepcopy(original)
    pending = [(result, changes)]
    while pending:
        target, patch = pending.pop()
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(target.get(key), dict):
                pending.append((target[key], value))
            else:
                target[key] = deepcopy(value)
    return result


def read_settings(filename):
    path = Path(filename)
    if not path.exists():
        return {}
    raw = path.read_text(encoding='utf-8-sig')
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError('配置根节点必须为对象')
        int(parsed.get('schema_version', 0))
    except (ValueError, TypeError):
        path.rename(path.with_name(f'{path.name}.{time.time_ns()}.broken'))
        return {}
    if int(parsed.get('schema_version', 0)) < 4:
        backup = path.with_name('config.before-v0.4.private.json')
        if not backup.exists():
            backup.write_bytes(path.read_bytes())
    return parsed


def write_settings(filename, data):
    destination = Path(filename)
    content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    with _write_lock:
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix='.dafeiyu-', suffix='.tmp', dir=destination.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            Path(temporary).unlink(missing_ok=True)
