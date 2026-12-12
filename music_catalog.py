"""Bounded NetEase catalog requests. Copyright (c) 2026 git源宝."""
import asyncio
import json
import time

import aiohttp


async def request_catalog(path, params, cookie, return_cookie=False):
    if not path.startswith('/api/') or '?' in path or '#' in path:
        raise ValueError('无效音乐接口路径')
    headers = {'User-Agent': 'Mozilla/5.0 Chrome/130.0', 'Referer': 'https://music.163.com/',
               'Cache-Control': 'no-cache'}
    if cookie:
        headers['Cookie'] = cookie
    query = dict(params or {})
    query['timestamp'] = time.time_ns() // 1_000_000
    try:
        timeout = aiohttp.ClientTimeout(total=20, connect=8)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            async with session.get('https://music.163.com' + path, params=query, headers=headers,
                                   allow_redirects=False) as response:
                if response.status != 200:
                    raise RuntimeError(f'网易云接口 HTTP {response.status}，请稍后重试')
                chunks = bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    chunks.extend(chunk)
                    if len(chunks) > 2 * 1024 * 1024:
                        raise RuntimeError('网易云返回内容过大')
                try:
                    payload = json.loads(chunks)
                except ValueError:
                    raise RuntimeError('网易云未返回有效数据，请稍后重试') from None
                if not isinstance(payload, dict):
                    raise RuntimeError('网易云返回格式错误')
                if not return_cookie:
                    return payload
                cookie_text = '; '.join(name + '=' + morsel.value for name, morsel in response.cookies.items())
                return payload, cookie_text
    except (aiohttp.ClientError, asyncio.TimeoutError):
        raise RuntimeError('网易云连接失败，请检查网络后重试') from None


def describe_song(raw):
    artists = raw.get('artists', raw.get('ar', []))
    duration = float(raw.get('duration', raw.get('dt', 0)) or 0)
    return dict(id=int(raw['id']), name=str(raw.get('name') or '未知歌曲')[:160],
                artist='、'.join(str(artist.get('name', '')) for artist in artists)[:200],
                duration=round(duration / 1000, 1))
