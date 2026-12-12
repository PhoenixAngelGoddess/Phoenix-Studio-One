"""Local service ownership and event delivery. Copyright (c) 2026 git源宝."""
import asyncio
import json
import logging
import os
import socket
import subprocess
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web


class EventHub:
    """Ordered sends per browser, bounded queues, explicit shutdown."""
    def __init__(self, app):
        self.app = app
        self.mailboxes = {}
        self.workers = {}
        self.tasks = set()

    def publish(self, kind, payload):
        message = dict(payload, kind=kind, t=time.strftime('%H:%M:%S'))
        if kind in {'log', 'reply', 'event'}:
            self.app.history.append(message)
        wire = json.dumps(message, ensure_ascii=False)
        for client in tuple(self.app.ws):
            if client.closed:
                continue
            mailbox = self.mailboxes.get(client)
            if mailbox is None:
                mailbox = asyncio.Queue(128)
                self.mailboxes[client] = mailbox
                worker = asyncio.create_task(self._send(client, mailbox), name='dafeiyu-browser')
                self.workers[client] = worker
                self.tasks.add(worker)
                worker.add_done_callback(self.tasks.discard)
            if mailbox.full():
                # Never silently reorder animation/speech messages. Disconnect a stalled browser.
                task = asyncio.create_task(client.close(code=1013, message=b'client too slow'))
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)
            else:
                mailbox.put_nowait(wire)

    async def _send(self, client, mailbox):
        try:
            while not client.closed:
                payload = await mailbox.get()
                await asyncio.wait_for(client.send_str(payload), 5)
        except (ConnectionError, RuntimeError, asyncio.TimeoutError):
            await client.close()
        finally:
            self.mailboxes.pop(client, None)
            self.workers.pop(client, None)

    def detach(self, client):
        worker = self.workers.pop(client, None)
        if worker is not None:
            worker.cancel()
        self.mailboxes.pop(client, None)

    async def close(self):
        active = list(self.tasks)
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)
        async def close_client(client):
            try:
                await asyncio.wait_for(client.send_json({'kind': 'bye'}), .5)
                await asyncio.wait_for(client.close(), .5)
            except Exception:
                pass
        await asyncio.gather(*(close_client(client) for client in tuple(self.app.ws)))
        self.app.ws.clear()


class InterfaceLog(logging.Handler):
    def __init__(self, app):
        super().__init__(logging.WARNING)
        self.app = app

    def emit(self, record):
        if record.name not in {'ai', 'tts', 'bili', 'app'}:
            return
        payload = dict(level='error' if record.levelno >= logging.ERROR else 'warn', msg=record.getMessage())
        loop = self.app.loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(self.app.push, 'log', payload)


@web.middleware
async def local_requests(request, handler):
    try:
        hostname = urlsplit('http://' + request.host).hostname
    except ValueError:
        hostname = None
    if hostname not in {'localhost', '127.0.0.1'}:
        return web.json_response({'ok': False, 'error': '仅允许本机访问'}, status=403)
    origin = request.headers.get('Origin')
    if origin and urlsplit(origin).netloc != request.host:
        return web.json_response({'ok': False, 'error': '不允许跨站访问'}, status=403)
    if request.method not in {'GET', 'HEAD', 'OPTIONS'} and request.headers.get('X-BVB') != '1':
        return web.json_response({'ok': False, 'error': '缺少本地请求标记'}, status=403)
    try:
        return await handler(request)
    except (ValueError, RuntimeError) as error:
        return web.json_response({'ok': False, 'error': str(error)[:240]}, status=400)


def find_edge():
    candidates = [Path(value) / 'Microsoft/Edge/Application/msedge.exe'
                  for key in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA')
                  if (value := os.environ.get(key))]
    return next((str(path) for path in candidates if path.is_file()), None)


def open_ui(url):
    browser = find_edge()
    if browser is None:
        webbrowser.open_new_tab(url)
        return
    subprocess.Popen([browser, '--app=' + url, '--window-size=1440,960'],
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def port_in_use(port):
    try:
        connection = socket.create_connection(('127.0.0.1', int(port)), timeout=.4)
    except OSError:
        return False
    connection.close()
    return True


async def stop_services(app):
    app.pipe.skip_current.set()
    app.pipe.node_done.set()
    app.player.skip()
    tasks = set(app.tasks) | set(app.pipe.tasks) | set(app.connection_tasks)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await app.hub.close()
    async def finish(operation):
        try:
            await asyncio.wait_for(operation, 5)
        except Exception as error:
            logging.getLogger('runtime').warning('关闭服务未完成：%s', type(error).__name__)
    operations = (app.bili.stop(), app.douyin.stop(), app.brain.close(), app.simulator_brain.close(),
                  app.engine.api.close(), app.music.login_browser.close())
    await asyncio.gather(*(finish(operation) for operation in operations))
    app.player.close()
    app.obs.disconnect()
    if app.cfg['tts'].get('stop_on_exit', True):
        app.engine.stop()
    logging.getLogger().removeHandler(app.ui_logger)
