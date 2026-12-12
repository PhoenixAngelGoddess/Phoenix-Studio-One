"""大肥鱼点歌与表演调度。Copyright (c) 2026 git源宝."""
import asyncio
import io
from http.cookies import SimpleCookie, CookieError
import json
import re
import time
from urllib.parse import urlsplit

import aiohttp
import qrcode
import qrcode.image.svg

BASE = "https://music.163.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"


def song_query(text):
    match = re.match(r"^(?:我想听|想听|点一首|点播|点歌|播放|唱一首|来一首|来首歌|唱首|唱歌)[：:，,\s]*(.+?)\s*$", str(text or "").strip())
    if not match:return None
    query=match[1].strip('《》“”「」 ')
    if not query or re.match(r'^(?:怎么|如何|功能|可以吗|行吗|好不好|什么|吗[？?]?$)',query):return None
    return query[:100]


def song_id(query):
    text = str(query).strip()
    if text.isdigit():
        return int(text)
    match = re.search(r"(?:music\.163\.com/.*?[?&]id=)(\d+)", text)
    return int(match[1]) if match else None


def decode_music(data):
    import miniaudio
    import numpy as np
    try:
        audio = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=2, sample_rate=44100)
        return np.frombuffer(audio.samples, dtype=np.int16).reshape(-1, 2), 44100
    except Exception:
        raise RuntimeError("网易云返回的歌曲音频无法解码") from None


class Music:
    def __init__(self, app):
        self.app = app
        self.current = None
        self.started = 0
        self.epoch = 0
        self.error = ""
        self.login_name = ""
        self.qr_keys = set()
        self.qr_sessions = {}
        self.login_epoch = 0
        self.login_state = "待核验" if self.cfg.get("cookie") else "未登录"
        self.login_error = ""
        self.logged_in = False
        from music_login import MusicLogin
        self.login_browser = MusicLogin(self)

    @property
    def cfg(self):
        return self.app.cfg.get("music", {})

    def public_state(self):
        return {"playing": self.current is not None, "current": self.current,
                "elapsed": round(time.monotonic()-self.started, 1) if self.current else 0,
                "error": self.error, "login_name": self.login_name, "logged_in": self.logged_in,
                "login_state": self.login_state, "login_error": self.login_error,
                "cookie_saved": bool(self.cfg.get("cookie")),
                "queued":sum(bool(j['ev'].get('music_query')) for j in self.app.pipe.jobs)}

    def push(self):
        self.app.push("music_state", {"music": self.public_state()})

    async def api(self, path, params=None, cookies=False, *, anonymous=False, cookie_override=None):
        from music_catalog import request_catalog
        credential = self.cfg.get('cookie', '') if cookie_override is None else cookie_override
        return await request_catalog(path, params, '' if anonymous else credential, cookies)

    @staticmethod
    def metadata(song):
        from music_catalog import describe_song
        return describe_song(song)

    async def search(self, query):
        term = str(query or '').strip()
        if not 1 <= len(term) <= 100:
            raise ValueError('请输入1到100字的歌名或歌手')
        response = await self.api('/api/search/get/web', dict(s=term, type=1, limit=10, offset=0))
        if response.get('code') != 200:
            raise RuntimeError('网易云搜索暂不可用，请稍后重试')
        found = (response.get('result') or {}).get('songs') or []
        return list(map(self.metadata, found))

    async def url(self, ident):
        wanted = int(ident)
        payload = await self.api('/api/song/enhance/player/url', dict(ids=json.dumps([wanted]), br=192000))
        for track in payload.get('data') or []:
            if int(track.get('id', 0)) != wanted:
                continue
            address = str(track.get('url') or '')
            if not address or track.get('freeTrialInfo'):
                break
            parsed = urlsplit(address)
            valid = (parsed.scheme in {'http', 'https'} and parsed.username is None
                     and parsed.password is None and (parsed.hostname or '').endswith('.music.126.net'))
            if valid:
                return address
            raise RuntimeError('网易云未返回可用的歌曲地址')
        raise RuntimeError('这首歌暂不可完整播放，请扫码登录有权限的网易云账号或选择其他歌曲')

    async def resolve(self, query):
        ident=song_id(query)
        if ident:
            data=await self.api("/api/song/detail",{"ids":json.dumps([ident])})
            songs=[self.metadata(s) for s in data.get("songs",[])]
        else:songs=await self.search(query)
        if not songs:raise RuntimeError("网易云没有找到这首歌，请补充歌手或歌曲链接")
        song=songs[0]
        if song["duration"]>600:raise RuntimeError("暂不支持超过10分钟的歌曲")
        song["stream_url"]=await self.url(song["id"])
        return song

    async def prepare(self, song):
        # Cookies stay on music.163.com; never forward them to an audio CDN.
        try:
            async with aiohttp.ClientSession(trust_env=False,timeout=aiohttp.ClientTimeout(total=90)) as client:
                async with client.get(song["stream_url"],headers={"User-Agent":UA},allow_redirects=False) as response:
                    if response.status!=200:raise RuntimeError("歌曲音频下载失败，请重新点歌")
                    data=bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        data.extend(chunk)
                        if len(data)>64*1024*1024:raise RuntimeError("歌曲超过64 MB限制")
            pcm,rate=await asyncio.to_thread(decode_music,bytes(data))
            if not len(pcm) or len(pcm)/rate>605:raise RuntimeError("歌曲时长无效或超过10分钟")
            return pcm,rate
        except (aiohttp.ClientError,asyncio.TimeoutError):
            raise RuntimeError("歌曲加载失败，请检查网络后重新点歌") from None

    def enqueue(self, query, event=None):
        if not self.cfg.get("enabled",True):raise ValueError("网易云点歌已关闭")
        pending=sum(bool(j['ev'].get('music_query')) for j in self.app.pipe.jobs)
        if pending>=5:raise ValueError("点歌队列已满，请稍后再点")
        query=str(query or '').strip()
        if not query or len(query)>200:raise ValueError("请填写歌名、网易云歌曲链接或歌曲ID")
        ev=dict(event or {"type":"manual","name":"主播"},music_query=query,music_epoch=self.epoch)
        self.app.pipe._enqueue(ev,text=None)
        self.error="";self.push()

    def stop(self):
        self.epoch+=1
        self.app.pipe.jobs[:]=[j for j in self.app.pipe.jobs if not j['ev'].get('music_query')]
        if self.app.pipe.current and self.app.pipe.current.get('kind')=='music':self.app.pipe.skip()
        self.app.pipe._push_queue();self.push()

    async def play(self, item):
        action=next((a for a in self.app.cfg.get('actions',[]) if a['id']==self.cfg.get('sing_action','dafeiyu_sing') and a.get('enabled',True)),None)
        await self.app.prepare_stage(action)
        if item['music_epoch']!=self.epoch or self.app.pipe.skip_current.is_set():return
        self.current={k:item['song'][k] for k in ('id','name','artist')}
        self.current.update(duration=round(len(item['pcm'])/item['sr'],2),action=action)
        self.current['requested_by']=item.get('requested_by','')
        self.started=time.monotonic();self.error='';self.push()
        self.app.push('music_start',{'song':self.current})
        try:
            audio=self.app.cfg['audio']
            await asyncio.get_running_loop().run_in_executor(None,self.app.player.play_blocking,item['pcm'],item['sr'],audio.get('device',''),float(self.cfg.get('volume',60)),self.app.pipe.skip_current)
        finally:
            self.current=None;self.started=0;self.app.push('music_end',{});self.push()

    async def qr(self):
        data=await self.api('/api/login/qrcode/unikey',{'type':3},anonymous=True)
        key=data.get('unikey')
        if not key:raise RuntimeError('网易云二维码暂不可用，请稍后重试')
        self.qr_keys={key};self.qr_sessions.clear()
        self.qr_sessions[key]={'created':time.monotonic(),'lock':asyncio.Lock(),'result':None,'epoch':self.login_epoch}
        image=qrcode.make('https://music.163.com/login?codekey='+key,image_factory=qrcode.image.svg.SvgPathImage)
        out=io.BytesIO();image.save(out)
        return key,out.getvalue().decode()

    async def qr_poll(self,key):
        if key not in self.qr_keys:raise ValueError('请先获取本机的网易云登录二维码')
        session=self.qr_sessions[key]
        async with session['lock']:
            if session['result']:return session['result']
            if time.monotonic()-session['created']>300:
                session['result']=(800,'二维码已过期，请重新获取或使用网页登录');return session['result']
            # Login polling must not inherit an expired MUSIC_U (upstream returns 502).
            data,cookie=await self.api('/api/login/qrcode/client/login',{'key':key,'type':3},cookies=True,anonymous=True)
            if session['epoch']!=self.login_epoch or key not in self.qr_keys:
                return 800,'登录操作已取消，请重新获取二维码'
            payload=data.get('data') if isinstance(data.get('data'),dict) and 'code' in data['data'] else data
            try:code=int(payload.get('code',0))
            except (TypeError,ValueError):code=0
            messages={800:'二维码已过期，请重新获取',801:'等待扫码',802:'已扫码，请在网易云手机端确认',803:'登录成功'}
            if code not in messages:
                raise RuntimeError(f'网易云扫码检查返回 {code}，请重试或使用“打开网易云网页登录”')
            message=messages[code]
            if code==803:
                cookie=self.auth_cookie(cookie+'; '+str(payload.get('cookie') or ''))
                if not cookie:raise RuntimeError('扫码已授权，但未取得登录凭证；请使用“打开网易云网页登录”完成登录')
                await self.accept_cookie(cookie)
                message='登录成功：'+self.login_name if self.logged_in else self.login_state+'；点击“检查登录状态”重试'
                session['result']=(code,message)
            elif code==800:session['result']=(code,message)
            return code,message

    @staticmethod
    def auth_cookie(raw):
        jar=SimpleCookie()
        try:jar.load(raw)
        except CookieError:return ''
        if not jar.get('MUSIC_U') or not jar['MUSIC_U'].value:return ''
        return '; '.join(f'{k}={jar[k].value}' for k in ('MUSIC_U','__csrf','MUSIC_R_U') if k in jar)

    async def accept_cookie(self,cookie):
        self.cfg['cookie']=cookie
        import config
        config.save(self.app.cfg)
        self.login_state='已保存授权，待核验';self.logged_in=False
        await self.check_login()

    async def check_login(self):
        epoch=self.login_epoch;cookie=self.cfg.get('cookie')
        if not self.cfg.get('cookie'):
            self.login_state='未登录';self.logged_in=False;self.login_name='';self.login_error='';self.push()
            return self.public_state()
        try:
            data=await self.api('/api/w/nuser/account/get')
            if epoch!=self.login_epoch or cookie!=self.cfg.get('cookie'):return self.public_state()
            profile=data.get('profile') or {};account=data.get('account') or {}
            if data.get('code')==200 and (profile.get('userId') or account.get('id')):
                self.logged_in=True;self.login_name=str(profile.get('nickname') or '网易云用户')[:80]
                self.login_state='已登录：'+self.login_name;self.login_error=''
            elif data.get('code') in (200,301,401):
                self.logged_in=False;self.login_name='';self.login_state='登录已失效，请重新扫码或网页登录';self.login_error=''
            else:raise RuntimeError(f"网易云账号核验返回 {data.get('code')}，请稍后重试")
        except RuntimeError as exc:
            if epoch!=self.login_epoch or cookie!=self.cfg.get('cookie'):return self.public_state()
            self.login_error=str(exc);self.login_state='登录核验失败，已保留本机授权';self.logged_in=False
        self.push();return self.public_state()


def register_music_routes(routes,app,ok):
    @routes.post('/api/music/search')
    async def search(self, query):
        term = str(query or '').strip()
        if not 1 <= len(term) <= 100:
            raise ValueError('请输入1到100字的歌名或歌手')
        response = await self.api('/api/search/get/web', dict(s=term, type=1, limit=10, offset=0))
        if response.get('code') != 200:
            raise RuntimeError('网易云搜索暂不可用，请稍后重试')
        found = (response.get('result') or {}).get('songs') or []
        return list(map(self.metadata, found))
    @routes.post('/api/music/request')
    async def request_song(request):
        app.music.enqueue((await request.json()).get('query',''));return ok()
    @routes.post('/api/music/stop')
    async def stop(_):app.music.stop();return ok()
    @routes.post('/api/music/qr')
    async def qr(_):
        key,svg=await app.music.qr();return ok(key=key,svg=svg)
    @routes.post('/api/music/qrpoll')
    async def poll(request):
        code,msg=await app.music.qr_poll((await request.json()).get('key',''));return ok(code=code,msg=msg)
    @routes.post('/api/music/login/check')
    async def check(_):
        await app.music.login_browser.capture()
        return ok(music=await app.music.check_login())
    @routes.post('/api/music/login/browser')
    async def browser(_):
        await app.music.login_browser.open();return ok()
    @routes.post('/api/music/logout')
    async def logout(_):
        app.music.login_epoch+=1
        await app.music.login_browser.close(clear=True)
        app.cfg['music']['cookie']='';app.music.login_name=''
        app.music.qr_keys.clear();app.music.qr_sessions.clear()
        app.music.logged_in=False;app.music.login_state='未登录';app.music.login_error=''
        import config
        config.save(app.cfg);app.music.push();return ok()
