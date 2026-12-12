import test_support  # isolate settings before importing application modules
"""Mock APIs and owned test videos only: no paid services, platform login or messages."""
import asyncio
import base64
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
import wave

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import numpy as np

import config
from action_library import ActionLibrary, validate_library
from main import App, build_web
from speech_api import ApiSpeech
from tts import SpeechEngine
from music import song_query, song_id
from chat_api import OpenAIChat, base_url, settings as ai_settings


def audio():
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.sin(np.arange(8000) * .08) * 3000).astype("int16").tobytes())
    return out.getvalue()


class ChatTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls=[];self.code=200;self.empty=False;self.bad_json=False;self.disconnects=0
        async def handler(request):
            if request.method=='GET':
                return web.json_response({'data':[{'id':'chat-b'},{'id':'chat-a'},{'id':'chat-a'}]})
            body=await request.json();self.calls.append((body,request.headers.get('Authorization')))
            if self.disconnects:
                self.disconnects-=1
                request.transport.close()
                return web.Response()
            if self.code!=200:return web.Response(status=self.code,text='echo private-chat-key')
            if self.bad_json:return web.Response(text='not-json private-chat-key')
            return web.json_response({'choices':[{'message':{'content':'' if self.empty else '欢迎回来，鲸鱼娘给你挥挥手！','reasoning_content':'不可播报的思考'}}], 'usage':{'total_tokens':35}})
        server=web.Application();server.router.add_route('*','/v1/{path:.*}',handler)
        self.server=TestServer(server);await self.server.start_server()
        self.cfg=dict(config.DEFAULTS['ai'],openai_base=str(self.server.make_url('/v1')),openai_key='private-chat-key',openai_model='chat-a')

    async def asyncTearDown(self):await self.server.close()

    async def test_chat_contract_history_isolation_and_fast_reply(self):
        chat=OpenAIChat();text=await chat.ask(self.cfg,'主播人设','你好')
        self.assertIn('挥挥手',text)
        body,auth=self.calls[-1];self.assertEqual(auth,'Bearer private-chat-key')
        self.assertEqual(body['thinking'],{'type':'disabled'});self.assertFalse(body['stream'])
        self.assertEqual(body['model'],'chat-a');self.assertEqual(chat.last_result['usage']['total_tokens'],35)
        await chat.ask(self.cfg,'主播人设','继续');self.assertEqual(len(self.calls[-1][0]['messages']),4)
        await chat.ask(dict(self.cfg,openai_model='chat-b'),'主播人设','新模型')
        self.assertEqual(len(self.calls[-1][0]['messages']),2)
        chat.reset();self.assertEqual(len(chat.history),0)

    async def test_viewer_history_isolated_bounded_and_connections_reused(self):
        chat=OpenAIChat(reuse_connections=True);self.addAsyncCleanup(chat.close)
        await chat.ask(self.cfg,'人设','源宝喜欢海豚',conversation_id='douyin:1')
        session=chat.session
        await chat.ask(self.cfg,'人设','星星喜欢什么',conversation_id='douyin:2')
        self.assertEqual(len(self.calls[-1][0]['messages']),2)
        self.assertNotIn('源宝',str(self.calls[-1][0]['messages']))
        await chat.ask(self.cfg,'人设','我刚才说喜欢什么',conversation_id='douyin:1')
        self.assertEqual(len(self.calls[-1][0]['messages']),4)
        self.assertIn('海豚',str(self.calls[-1][0]['messages']))
        self.assertIs(chat.session,session)
        for i in range(8):await chat.ask(self.cfg,'人设',str(i),conversation_id='douyin:1')
        self.assertLessEqual(len(chat.history),6)
        chat.reset();self.assertFalse(chat.histories)

    async def test_models_binary_errors_and_no_secret_echo(self):
        self.assertEqual(await OpenAIChat.list_models(self.cfg),['chat-a','chat-b'])
        chat=OpenAIChat();self.code=401
        with self.assertRaisesRegex(RuntimeError,'401'):await chat.ask(self.cfg,'人设','你好')
        self.assertNotIn('private-chat-key',chat.last_error);self.assertFalse(chat.history)
        self.code=200;self.empty=True
        with self.assertRaisesRegex(RuntimeError,'可播报'):await chat.ask(self.cfg,'人设','你好')
        self.empty=False;self.bad_json=True
        with self.assertRaisesRegex(RuntimeError,'JSON'):await chat.ask(self.cfg,'人设','你好')
        self.assertNotIn('private-chat-key',chat.last_error)

    async def test_provider_params_url_and_key_binding(self):
        chat=OpenAIChat();await chat.ask(dict(self.cfg,provider='siliconflow'),'人设','你好')
        self.assertFalse(self.calls[-1][0]['enable_thinking'])
        await chat.ask(dict(self.cfg,provider='aliyun'),'人设','你好')
        self.assertFalse(self.calls[-1][0]['enable_thinking'])
        await chat.ask(dict(self.cfg,provider='compatible'),'人设','你好')
        self.assertNotIn('thinking',self.calls[-1][0]);self.assertNotIn('enable_thinking',self.calls[-1][0])
        self.assertEqual(base_url('https://api.example/v1/chat/completions/'),'https://api.example/v1')
        with self.assertRaises(ValueError):base_url('https://key@api.example/v1')
        with self.assertRaises(ValueError):ai_settings(self.cfg,{'openai_base':'https://other.example/v1','openai_key':''})
        self.assertEqual(ai_settings(self.cfg,{'openai_key':''})['openai_key'],'private-chat-key')
        with self.assertRaisesRegex(RuntimeError,'Key'):await OpenAIChat().ask(dict(self.cfg,openai_key=''),'人设','你好')

    async def test_warm_connection_does_not_generate_or_change_history(self):
        chat=OpenAIChat(reuse_connections=True);self.addAsyncCleanup(chat.close)
        self.assertTrue(await chat.warm(self.cfg))
        self.assertFalse(self.calls);self.assertFalse(chat.history);self.assertFalse(chat.last_result)
        session=chat.session
        await chat.ask(self.cfg,'人设','陪我聊聊')
        self.assertIs(chat.session,session);self.assertEqual(len(self.calls),1)

    async def test_connection_drop_retries_once_without_duplicate_history(self):
        chat=OpenAIChat(reuse_connections=True);self.addAsyncCleanup(chat.close)
        self.disconnects=1
        await chat.ask(self.cfg,'人设','陪我聊天')
        self.assertEqual(len(self.calls),2);self.assertEqual(len(chat.history),2)
        self.assertEqual(self.calls[0][0],self.calls[1][0])
        self.calls.clear();self.disconnects=3
        with self.assertRaisesRegex(RuntimeError,'无法连接'):await chat.ask(self.cfg,'人设','再聊聊')
        self.assertEqual(len(self.calls),2);self.assertEqual(len(chat.history),2)
        self.calls.clear();self.disconnects=0;self.code=403
        with self.assertRaisesRegex(RuntimeError,'403'):await chat.ask(self.cfg,'人设','再聊聊')
        self.assertEqual(len(self.calls),1)


class SpeechTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.code = 200
        self.minimax_error = False
        async def handler(request):
            body = await request.json()
            self.requests.append((body, request.headers.get("Authorization")))
            if self.code != 200:
                return web.Response(status=self.code, text="provider-echo super-private-key")
            if "voice_setting" in body:
                return web.json_response({"base_resp":{"status_code":1001 if self.minimax_error else 0},"data":{"audio":audio().hex()}})
            return web.Response(body=audio(), content_type="audio/wav")
        app = web.Application(); app.router.add_post("/speech", handler)
        self.server = TestServer(app); await self.server.start_server()
        self.cfg = copy.deepcopy(config.DEFAULTS["tts"])
        self.cfg.update(url=str(self.server.make_url("/speech")), key="super-private-key")

    async def asyncTearDown(self):
        await self.server.close()

    async def test_binary_speech_contract_and_audio_decode(self):
        pcm, rate = await ApiSpeech().synth(self.cfg, "欢迎欢迎")
        self.assertEqual((len(pcm), rate), (8000,16000))
        body, auth = self.requests[0]
        self.assertEqual(auth, "Bearer super-private-key")
        self.assertEqual(body["input"], "欢迎欢迎")
        self.assertEqual(body["response_format"], "wav")
        self.assertEqual(body["voice"], self.cfg["voice"])

    async def test_minimax_hex_and_body_error(self):
        self.cfg.update(provider="minimax",model="speech-2.8-hd",voice="female-shaonv")
        pcm, _ = await ApiSpeech().synth(self.cfg,"晚安")
        self.assertEqual(len(pcm),8000)
        self.assertEqual(self.requests[0][0]["output_format"],"hex")
        self.minimax_error=True
        with self.assertRaisesRegex(RuntimeError,"MiniMax"):
            await ApiSpeech().synth(self.cfg,"晚安")

    async def test_missing_key_and_http_errors_do_not_leak_secrets(self):
        api=ApiSpeech()
        with self.assertRaisesRegex(RuntimeError,"Key"):
            await api.synth(dict(self.cfg,key=""),"测试")
        self.assertFalse(self.requests)
        self.code=401
        with self.assertRaises(RuntimeError) as ctx:
            await api.synth(self.cfg,"测试")
        self.assertNotIn("super-private-key",str(ctx.exception))
        self.assertNotIn("super-private-key",api.last_error)

    async def test_no_silent_cpu_fallback(self):
        engine=SpeechEngine(); engine.api.synth=AsyncMock(side_effect=RuntimeError("API down"))
        engine.piper.synth=AsyncMock(return_value=(np.zeros((50,1),dtype="int16"),16000))
        with self.assertRaisesRegex(RuntimeError,"API down"):
            await engine.synth(self.cfg,"测试")
        engine.piper.synth.assert_not_awaited()
        await engine.synth(dict(self.cfg,fallback_piper=True),"测试")
        engine.piper.synth.assert_awaited_once()


class AliyunTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls=[];self.download_auth=[];self.code=200;self.inline=False;self.body_error=False
        async def speech(request):
            self.calls.append(await request.json())
            self.assertEqual(request.headers.get('Authorization'),'Bearer fake-aliyun-secret')
            if self.code!=200:return web.Response(status=self.code,text='fake-aliyun-secret signed-url')
            if self.body_error:return web.json_response({'code':'InvalidParameter','message':'fake-aliyun-secret'})
            payload={'data':base64.b64encode(audio()).decode()} if self.inline else {'url':str(self.server.make_url('/audio.wav'))}
            return web.json_response({'output':{'audio':payload}})
        async def download(request):
            self.download_auth.append(request.headers.get('Authorization'))
            return web.Response(body=audio(),content_type='audio/wav')
        async def customize(request):
            body=await request.json();self.calls.append(body)
            return web.json_response({'output':{'status':'OK','target_model':'qwen-audio-3.1-tts-flash','resource_link':'private-url'}})
        app=web.Application();app.router.add_post('/api/v1/services/audio/tts/SpeechSynthesizer',speech)
        app.router.add_post('/api/v1/services/audio/tts/customization',customize);app.router.add_get('/audio.wav',download)
        self.server=TestServer(app);await self.server.start_server()
        self.cfg=dict(config.DEFAULTS['tts'],provider='aliyun',url=str(self.server.make_url('/api/v1/services/audio/tts/SpeechSynthesizer')),model='qwen-audio-3.1-tts-flash',voice='test-voice',voice_name='大肥鱼',key='fake-aliyun-secret',speed=1.1)

    async def asyncTearDown(self):await self.server.close()

    async def test_aliyun_warm_is_read_only_and_reuses_voice_connection(self):
        api=ApiSpeech(reuse_connections=True)
        self.addAsyncCleanup(api.close)
        with patch('chat_api.request_json',new_callable=AsyncMock) as request:
            self.assertFalse(await api.warm(self.cfg))
            request.assert_not_awaited()
            cfg=dict(self.cfg,url='https://llm-example.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer')
            self.assertTrue(await api.warm(cfg))
            self.assertEqual(request.call_args.args[1:],('GET','/models'))
            self.assertIs(request.call_args.kwargs['session'],api.session)
            self.assertEqual(len(api.cache),0)
            self.assertEqual(api.last_success,0)
        connection=api.session
        await api.synth(self.cfg,'准备好了')
        self.assertIs(api.session,connection)
        self.assertEqual(len(self.calls),1)

    async def test_aliyun_http_contract_and_private_audio_download(self):
        pcm,rate=await ApiSpeech().synth(self.cfg,'欢迎来到直播间')
        self.assertEqual((len(pcm),rate),(8000,16000))
        body=self.calls[0];self.assertEqual(body['model'],'qwen-audio-3.1-tts-flash')
        self.assertEqual(body['input']['voice'],'test-voice');self.assertEqual(body['input']['rate'],1.1)
        self.assertEqual(body['input']['sample_rate'],24000);self.assertEqual(self.download_auth,[None])
        self.inline=True;pcm,_=await ApiSpeech().synth(self.cfg,'谢谢支持')
        self.assertEqual(len(pcm),8000)

    async def test_aliyun_safe_errors_and_endpoint(self):
        from aliyun_voice import endpoint,customize
        self.assertIn('llm-example.cn-beijing.maas.aliyuncs.com',endpoint('llm-example'))
        with self.assertRaises(ValueError):endpoint('bad/host')
        with self.assertRaises(ValueError):endpoint('llm-example','wrong-region')
        api=ApiSpeech();self.code=403
        with self.assertRaisesRegex(RuntimeError,'403'):await api.synth(self.cfg,'你好')
        self.assertNotIn('fake-aliyun-secret',api.last_error)
        self.code=200;self.body_error=True
        with self.assertRaisesRegex(RuntimeError,'音色'):await api.synth(self.cfg,'你好')
        self.assertNotIn('fake-aliyun-secret',api.last_error)
        r=await customize(self.cfg,'query_voice',voice_id='test-voice')
        self.assertEqual(r['output']['status'],'OK');self.assertEqual(self.calls[-1]['model'],'voice-enrollment')


class ActionTests(unittest.TestCase):
    def rule(self, **kw):
        return dict(id="dance",name="跳舞",url="/static/stage-media/talk.webm",keywords="跳舞,跳个舞",trigger_on="chat",match="contains",enabled=True,cooldown=20,max_seconds=10,priority=1,**kw)

    def test_priority_sources_exact_and_cooldown(self):
        a=ActionLibrary(); low=self.rule(); high=dict(low,id="wave",name="挥手",priority=5,trigger_on="reply")
        self.assertEqual(a.match([high,low],"来跳个舞吧","chat")["id"],"dance")
        self.assertEqual(a.match([high,low],"来跳个舞吧","reply")["id"],"wave")
        self.assertIsNone(a.match([dict(low,match="exact")],"来跳个舞吧"))
        self.assertIsNotNone(a.match([low],"跳舞",commit=True))
        self.assertIsNone(a.match([low],"跳舞",commit=True))
        self.assertIsNotNone(a.match([low],"跳舞",commit=False))

    def test_reply_priority_and_finite_duration(self):
        a=ActionLibrary(); low=self.rule()
        high=dict(low,id="reply_dance",trigger_on="reply",priority=9)
        self.assertEqual(a.choose([low,high],"跳舞","跳舞")["id"],"reply_dance")
        self.assertEqual(a.choose([low,high],"跳舞","跳舞")["id"],"dance")
        self.assertIsNone(a.choose([low,high],"跳舞","跳舞"))
        with self.assertRaises(ValueError):
            validate_library(copy.deepcopy(config.DEFAULTS["actions"])+[dict(low,duration=float('nan'))])

    def test_validation_and_required_basics(self):
        basics=copy.deepcopy(config.DEFAULTS["actions"])
        validate_library(basics+[self.rule()])
        for value in [[self.rule()],basics+[dict(self.rule(),url="file:///C:/secrets")],basics+[dict(self.rule(),url="https://evil.invalid/video")],basics+[dict(self.rule(),id="../bad")]]:
            with self.assertRaises(ValueError):validate_library(value)

    def test_event_bound_performances_and_song_commands(self):
        rules=copy.deepcopy(config.DEFAULTS['actions']);lib=ActionLibrary()
        self.assertEqual(lib.choose(rules,'','',event_type='enter')['id'],'dafeiyu_welcome')
        self.assertEqual(lib.choose(rules,'','',event_type='gift')['id'],'dafeiyu_thanks')
        self.assertEqual(song_query('点歌：晴天 周杰伦'),'晴天 周杰伦')
        self.assertEqual(song_query('唱歌 小星星'),'小星星')
        self.assertIsNone(song_query('今天好开心'));self.assertIsNone(song_query('唱歌'))
        self.assertEqual(song_id('https://music.163.com/#/song?id=123'),123)
        self.assertIsNone(song_id('晴天'))

    def test_performance_upgrade_preserves_user_edits_and_deleted_rules(self):
        edited=copy.deepcopy(config.DEFAULTS['actions'][2]);edited['url']='/media/actions/'+'a'*32+'.webm'
        upgraded=config.migrate({'schema_version':4,'actions':copy.deepcopy(config.DEFAULTS['actions'][:2])+[edited]})
        self.assertEqual({a['id'] for a in upgraded['actions']},{a['id'] for a in config.DEFAULTS['actions']})
        self.assertEqual(next(a['url'] for a in upgraded['actions'] if a['id']==edited['id']),edited['url'])
        upgraded['actions']=[a for a in upgraded['actions'] if a['id']!='dafeiyu_walk']
        self.assertFalse(any(a['id']=='dafeiyu_walk' for a in config.migrate(upgraded)['actions']))

    def test_direction_upgrade_adds_only_missing_directions_to_v05(self):
        old=copy.deepcopy(config.DEFAULTS)
        old['schema_version']=5
        old['actions']=[a for a in old['actions'] if not a['id'].startswith('dafeiyu_walk_') and a['id']!='dafeiyu_welcome']
        old['actions'].append(dict(id='dafeiyu_walk_left',name='我的左走',url='/media/actions/'+'b'*32+'.webm',enabled=True,keywords='',match='contains',trigger_on='chat',cooldown=0,max_seconds=5,audio=False,fit='avatar',priority=0))
        upgraded=config.migrate(old)
        self.assertFalse(any(a['id']=='dafeiyu_welcome' for a in upgraded['actions']))
        self.assertEqual(len([a for a in upgraded['actions'] if a['id'].startswith('dafeiyu_walk_')]),4)
        self.assertEqual(next(a['name'] for a in upgraded['actions'] if a['id']=='dafeiyu_walk_left'),'我的左走')
        upgraded['actions']=[a for a in upgraded['actions'] if a['id']!='dafeiyu_walk_up']
        self.assertFalse(any(a['id']=='dafeiyu_walk_up' for a in config.migrate(upgraded)['actions']))

    def test_migration_removes_unused_features_and_keeps_credentials(self):
        old={"schema_version":3,"tts":{"backend":"auto","gsv_dir":"legacy"},"live2d":{"enabled":True},"songs":{"netease_cookie":"secret"},"ai":{"openai_key":"keep"},"bili_cookie":"keep-bili"}
        new=config.migrate(old)
        self.assertEqual(new["tts"]["backend"],"api")
        self.assertEqual(new["ai"]["openai_key"],"keep")
        self.assertEqual(new["bili_cookie"],"keep-bili")
        self.assertNotIn("songs",new);self.assertNotIn("live2d",new);self.assertNotIn("gsv_dir",new["tts"])

    def test_new_turn_updates_builtins_but_keeps_custom_media_and_keywords(self):
        old=copy.deepcopy(config.DEFAULTS);old['schema_version']=8
        old['stage'].update(turn_cycle=3.375,turn_marks={'down':0,'left':.625,'up':1.625,'right':2.875})
        turn=next(a for a in old['actions'] if a['id']=='dafeiyu_turn')
        turn.update(duration=3.375,max_seconds=5,keywords='我的转身口令')
        new=config.migrate(old)
        self.assertEqual(new['stage']['turn_cycle'],6)
        updated=next(a for a in new['actions'] if a['id']=='dafeiyu_turn')
        self.assertEqual(updated['duration'],6)
        self.assertEqual(updated['keywords'],'我的转身口令')
        self.assertGreaterEqual(updated['max_seconds'],6)
        turn.update(url='/media/actions/'+'c'*32+'.webm',duration=3,max_seconds=4)
        old['stage']['turn_url']='/media/actions/'+'d'*32+'.webm'
        custom=config.migrate(old)
        self.assertEqual(custom['stage']['turn_cycle'],3.375)
        self.assertEqual(next(a for a in custom['actions'] if a['id']=='dafeiyu_turn'),turn)


class StudioApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old_dir,self.old_path=config.BASE_DIR,config.CONFIG_PATH
        self.temp=tempfile.TemporaryDirectory(prefix="studio-api-")
        config.BASE_DIR=self.temp.name;config.CONFIG_PATH=str(Path(self.temp.name)/"config.json")
        self.app=App();self.app.cfg=copy.deepcopy(config.DEFAULTS)
        self.app.cfg['actions']=[a for a in self.app.cfg['actions'] if a['id'] in ('idle','talk')]
        self.client=TestClient(TestServer(build_web(self.app)));await self.client.start_server()

    async def asyncTearDown(self):
        await self.app.shutdown();await self.client.close()
        config.BASE_DIR,config.CONFIG_PATH=self.old_dir,self.old_path;self.temp.cleanup()

    async def post(self,path,body):
        return await self.client.post(path,json=body,headers={"X-BVB":"1"})

    async def test_simulator_matches_without_broadcast_or_paid_api(self):
        from unittest.mock import Mock
        self.app.cfg['actions']=copy.deepcopy(config.DEFAULTS['actions'])
        before=copy.deepcopy(self.app.cfg)
        self.app.push=Mock();self.app.on_event=Mock();self.app.engine.synth=AsyncMock()
        self.app.brain.ai=AsyncMock()
        for kind,text,expected in [('danmaku','跳个舞吧','dafeiyu_dance'),('enter','','dafeiyu_welcome'),('gift','','dafeiyu_thanks')]:
            response=await self.post('/api/simulator/event',{'platform':'douyin','type':kind,'text':text,'name':'测试观众'})
            self.assertEqual(response.status,200)
            body=await response.json();self.assertEqual(body['action']['id'],expected)
            self.assertFalse(body['action']['audio']);self.assertEqual(body['mode'],'local_preview')
        self.app.push.assert_not_called();self.app.on_event.assert_not_called()
        self.app.brain.ai.assert_not_called();self.app.engine.synth.assert_not_called()
        self.assertEqual(self.app.cfg,before)
        self.assertEqual(self.app.actions.last,{})

    async def test_simulator_validation_and_fixed_reply(self):
        for body in ({'type':'unknown'},{'type':'danmaku','text':''},{'type':'enter','platform':'unknown'},{'type':'danmaku','text':'x'*501}):
            self.assertEqual((await self.post('/api/simulator/event',body)).status,400)
        self.app.cfg['fixed_replies']=[{'keywords':'晚安','reply':'{name}晚安呀','match':'contains'}]
        body=await (await self.post('/api/simulator/event',{'type':'danmaku','text':'晚安','name':'小鱼'})).json()
        self.assertEqual(body['reply'],'小鱼晚安呀')

    async def test_simulator_music_is_private_stereo_and_never_broadcasts(self):
        from unittest.mock import Mock
        self.app.cfg['actions']=copy.deepcopy(config.DEFAULTS['actions'])
        self.app.music.resolve=AsyncMock(return_value={'id':123,'name':'测试歌曲','artist':'测试歌手','stream_url':'private-url'})
        self.app.music.prepare=AsyncMock(return_value=(np.zeros((16000,2),dtype='int16'),16000))
        self.app.engine.synth=AsyncMock();self.app.push=Mock()
        body=await (await self.post('/api/simulator/event',{'type':'danmaku','text':'点歌 小星星'})).json()
        self.assertEqual(body['music_query'],'小星星');self.assertEqual(body['action']['id'],'dafeiyu_sing')
        response=await self.post('/api/simulator/music',{'query':'123'})
        self.assertEqual(response.status,200)
        self.assertNotIn('private-url',str(response.headers))
        with wave.open(io.BytesIO(await response.read())) as wav:
            self.assertEqual(wav.getnchannels(),2);self.assertEqual(wav.getnframes(),16000)
        self.assertFalse(self.app.pipe.jobs);self.app.push.assert_not_called();self.app.engine.synth.assert_not_awaited()
        self.app.music.resolve.side_effect=RuntimeError('这首歌暂不可完整播放')
        failed=await self.post('/api/simulator/music',{'query':'123'})
        self.assertEqual(failed.status,400);self.assertIn('完整播放',(await failed.json())['error'])
        self.assertEqual((await self.post('/api/simulator/music',{'query':''})).status,400)

    async def test_simulator_model_persona_and_heart_with_visible_fallback(self):
        from unittest.mock import patch, Mock
        from brain import clean_reply
        self.app.cfg['actions']=copy.deepcopy(config.DEFAULTS['actions'])
        self.app.cfg['ai']['max_chars']=32
        self.app.cfg['ai']['persona']='你是大肥鱼鲸鱼娘'
        self.app.cfg['ai']['fast_replies']=False
        self.app.push=Mock()
        with patch('brain.OpenAIChat.ask',new_callable=AsyncMock,return_value='给你一颗小爱心，今天也要开心呀！') as ask:
            result=await (await self.post('/api/simulator/event',{'text':'给我比个心吧','use_ai':True})).json()
            self.assertEqual(result['reply_source'],'模型 API');self.assertEqual(result['action']['id'],'dafeiyu_heart')
            self.assertIn('大肥鱼',ask.call_args.args[1]);self.assertIn('32字',ask.call_args.args[1])
            self.assertLessEqual(len(result['reply']),32)
            self.assertFalse(self.app.brain.openai.history);self.app.push.assert_not_called()
        with patch('brain.OpenAIChat.ask',new_callable=AsyncMock,side_effect=RuntimeError('模型 API HTTP 401')):
            result=await (await self.post('/api/simulator/event',{'text':'给我比个心吧','use_ai':True})).json()
            self.assertIn('401',result['model_error']);self.assertIn('备用',result['reply_source'])
            self.assertEqual(result['action']['id'],'dafeiyu_heart')
        with patch('brain.OpenAIChat.ask',new_callable=AsyncMock) as ask:
            await self.post('/api/simulator/event',{'text':'点歌 小星星','use_ai':True})
            await self.post('/api/simulator/event',{'text':'晚安','use_ai':True})
            ask.assert_not_awaited()
        self.assertLessEqual(len(clean_reply('长'*100,32)),32)

    async def test_secrets_are_blank_and_blank_save_preserves_them(self):
        self.app.cfg["tts"]["key"]="voice-secret";self.app.cfg["obs"]["password"]="obs-secret"
        body=await (await self.client.get('/api/config')).json()
        self.assertEqual(body["tts"]["key"],"");self.assertTrue(body["tts"]["_key_configured"])
        self.assertEqual(body["obs"]["password"],"")
        await self.post('/api/config',{"tts":{"key":"","speed":1.1},"obs":{"password":""}})
        self.assertEqual(self.app.cfg['tts']['key'],'voice-secret');self.assertEqual(self.app.cfg['obs']['password'],'obs-secret')
        await self.post('/api/speech/key',{'key':''});self.assertFalse(self.app.cfg['tts']['key'])

    async def test_no_legacy_pages_or_sdk(self):
        for path in ['/live2d','/api/l2d/info','/songs','/static/vendor/pixi.min.js']:
            self.assertEqual((await self.client.get(path)).status,404)

    async def test_voice_preview_and_phrase_validation(self):
        self.app.engine.synth=AsyncMock(return_value=(np.zeros((800,1),dtype='int16'),16000))
        r=await self.post('/api/speech/preview',{'text':'欢迎欢迎'})
        self.assertEqual(r.status,200);self.assertEqual(r.content_type,'audio/wav')
        self.assertTrue((await r.read()).startswith(b'RIFF'))
        r=await self.post('/api/config',{'test_phrases':['x'*501]});self.assertEqual(r.status,400)

    async def test_danmaku_to_custom_action_and_speech_end(self):
        self.app.cfg['tts']['enabled']=False
        self.app.cfg['fixed_replies']=[{'enabled':True,'keywords':'跳舞','reply':'好呀','match':'contains'}]
        rule=ActionTests().rule();self.app.cfg['actions'].append(rule)
        ws=await self.client.ws_connect('/ws');await ws.receive_json();self.app.pipe.start()
        await self.post('/api/test_event',{'platform':'douyin','type':'danmaku','name':'测试','text':'跳舞'})
        seen=[]
        async with asyncio.timeout(7):
            while 'speak_end' not in seen:
                m=await ws.receive_json();seen.append(m['kind'])
                if m['kind']=='speak':self.assertEqual(m['action']['id'],'dance')
        self.assertIn('reply',seen);await ws.close()

    async def test_original_audio_skips_tts_and_can_be_skipped(self):
        self.app.cfg['actions'].append(dict(ActionTests().rule(),audio=True,duration=30))
        self.app.engine.synth=AsyncMock()
        ws=await self.client.ws_connect('/ws');await ws.receive_json();self.app.pipe.start()
        await self.post('/api/lab/run',{'text':'跳舞','speech':True})
        async with asyncio.timeout(4):
            while True:
                message=await ws.receive_json()
                if message['kind']=='speak':break
            self.assertTrue(message['action']['audio'])
            self.app.engine.synth.assert_not_awaited()
            await self.post('/api/control',{'action':'skip'})
            while (await ws.receive_json())['kind']!='speak_end':pass
        await ws.close()

    async def test_match_is_dry_and_preview_is_explicit(self):
        self.app.cfg['actions'].append(ActionTests().rule())
        ws=await self.client.ws_connect('/ws');await ws.receive_json()
        result=await (await self.post('/api/actions/match',{'text':'跳个舞'})).json()
        self.assertEqual(result['action']['id'],'dance')
        with self.assertRaises(asyncio.TimeoutError):await asyncio.wait_for(ws.receive_json(),.05)
        await self.post('/api/actions/play',{'id':'dance'})
        self.assertEqual((await ws.receive_json())['kind'],'custom_action');await ws.close()

    async def chat_mock(self):
        self.chat_calls=[]
        async def handler(request):
            if request.method=='GET':return web.json_response({'data':[{'id':'chat-test'}]})
            body=await request.json();self.chat_calls.append(body)
            return web.json_response({'choices':[{'message':{'content':'好呀，给你挥挥手！'}}],'usage':{'total_tokens':25}})
        service=web.Application();service.router.add_route('*','/v1/{path:.*}',handler)
        server=TestServer(service);await server.start_server();self.addAsyncCleanup(server.close)
        return dict(config.DEFAULTS['ai'],openai_base=str(server.make_url('/v1')),openai_model='chat-test',openai_key='test-model-secret')

    async def test_model_draft_test_is_private_and_does_not_save_or_play(self):
        settings=await self.chat_mock()
        r=await self.post('/api/ai/models',{'settings':settings});self.assertEqual((await r.json())['models'],['chat-test'])
        r=await self.post('/api/ai/test',{'prompt':'挥手','settings':settings});data=await r.json()
        self.assertEqual(r.status,200);self.assertIn('挥挥手',data['text']);self.assertEqual(data['model'],'chat-test')
        self.assertEqual(data['usage']['total_tokens'],25)
        self.assertFalse(self.app.cfg['ai']['openai_key']);self.assertFalse(self.app.pipe.jobs)
        self.assertFalse(self.app.brain.openai.history)
        r=await self.post('/api/ai/test',{'prompt':''});self.assertEqual(r.status,400)

    async def test_model_save_danmaku_to_speech_and_action(self):
        settings=await self.chat_mock()
        r=await self.post('/api/config',{'ai':settings});self.assertEqual(r.status,200)
        c=await (await self.client.get('/api/config')).json()
        self.assertEqual(c['ai']['openai_key'],'');self.assertTrue(c['ai']['_openai_logged_in'])
        self.app.cfg['actions'].append(dict(ActionTests().rule(),keywords='挥手'))
        self.app.cfg['events']['danmaku']['mode']='ai'
        self.app.engine.synth=AsyncMock(return_value=(np.zeros((800,1),dtype='int16'),16000))
        self.app.player.play_blocking=lambda *a:None
        ws=await self.client.ws_connect('/ws');await ws.receive_json();self.app.pipe.start()
        await self.post('/api/test_event',{'type':'danmaku','platform':'douyin','name':'测试观众','text':'挥手'})
        seen=[]
        async with asyncio.timeout(5):
            while True:
                m=await ws.receive_json();seen.append(m['kind'])
                if m['kind']=='reply':self.assertIn('AI',m['src'])
                if m['kind']=='speak':
                    self.assertEqual(m['action']['id'],'dance');self.assertTrue(m['audio_available'])
                if m['kind']=='speak_end':break
        self.assertIn('reply',seen);self.assertEqual(len(self.chat_calls),1)
        self.assertIn('挥手',self.chat_calls[0]['messages'][-1]['content'])
        self.app.engine.synth.assert_awaited_once();await ws.close()
        await self.post('/api/ai/key',{'key':''});self.assertFalse(self.app.cfg['ai']['openai_key'])
        self.assertFalse(self.app.brain.openai.history)

    async def test_voice_origin_change_requires_new_key(self):
        self.app.cfg['tts']['key']='keep-private'
        r=await self.post('/api/config',{'tts':{'url':'https://other.invalid/v1/audio/speech','key':''}})
        self.assertEqual(r.status,400);self.assertEqual(self.app.cfg['tts']['key'],'keep-private')
        self.assertNotIn('keep-private',await r.text())

    async def test_aliyun_voice_check_only_returns_safe_fields(self):
        from unittest.mock import patch
        self.app.cfg['tts'].update(provider='aliyun',url='https://llm-test.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer',model='qwen-audio-3.1-tts-flash',voice='test-voice',voice_name='大肥鱼',key='fake-private')
        with patch('aliyun_voice.customize',AsyncMock(return_value={'output':{'status':'OK','target_model':'qwen-audio-3.1-tts-flash','resource_link':'signed-secret'}})) as query:
            r=await self.post('/api/speech/aliyun/check',{});d=await r.json()
            self.assertEqual(r.status,200);self.assertTrue(d['matched']);self.assertEqual(d['name'],'大肥鱼')
            self.assertNotIn('signed-secret',str(d));self.assertNotIn('fake-private',str(d));query.assert_awaited_once()

    async def test_music_qr_success_is_serialized_verified_and_private(self):
        self.app.cfg['music']['cookie']='MUSIC_U=expired'
        calls=[]
        async def remote(path,params=None,cookies=False,**kwargs):
            calls.append((path,kwargs))
            if path.endswith('unikey'):return {'code':200,'unikey':'local-qr-key'}
            if cookies:
                await asyncio.sleep(.02)
                return {'code':'803'},'MUSIC_U=real-secret; __csrf=csrf-secret'
            self.assertEqual(path,'/api/w/nuser/account/get')
            return {'code':200,'profile':{'userId':1,'nickname':'测试账号'}}
        self.app.music.api=remote
        key,_=await self.app.music.qr()
        results=await asyncio.gather(self.app.music.qr_poll(key),self.app.music.qr_poll(key))
        self.assertTrue(all(x[0]==803 for x in results));self.assertEqual(sum('client/login' in p for p,_ in calls),1)
        self.assertTrue(all(k.get('anonymous') for p,k in calls if '/qrcode/' in p))
        state=self.app.music.public_state();self.assertTrue(state['logged_in']);self.assertEqual(state['login_name'],'测试账号')
        self.assertNotIn('real-secret',str(state));self.assertNotIn('csrf-secret',str(state))
        result=await (await self.post('/api/music/login/check',{})).json()
        self.assertTrue(result['music']['logged_in']);self.assertNotIn('real-secret',str(result))

    async def test_music_logout_cancels_inflight_qr_authorization(self):
        self.app.music.api=AsyncMock(return_value={'unikey':'late-key'})
        key,_=await self.app.music.qr();entered=asyncio.Event();release=asyncio.Event()
        async def remote(*args,**kwargs):
            entered.set();await release.wait()
            return {'code':803},'MUSIC_U=late-private'
        self.app.music.api=remote
        task=asyncio.create_task(self.app.music.qr_poll(key));await entered.wait()
        await self.post('/api/music/logout',{});release.set()
        self.assertEqual((await task)[0],800)
        self.assertFalse(self.app.cfg['music']['cookie'])

    async def test_music_qr_unknown_and_missing_auth_are_actionable(self):
        self.app.music.api=AsyncMock(return_value={'unikey':'local-key'})
        key,_=await self.app.music.qr()
        self.app.music.api=AsyncMock(return_value=({'code':502},''))
        with self.assertRaisesRegex(RuntimeError,'502'):await self.app.music.qr_poll(key)
        self.app.music.api=AsyncMock(return_value=({'code':803},'NMTID=anonymous'))
        with self.assertRaisesRegex(RuntimeError,'未取得登录凭证'):await self.app.music.qr_poll(key)
        self.assertFalse(self.app.music.public_state()['logged_in'])

    async def test_music_saved_cookie_requires_account_validation(self):
        self.app.cfg['music']['cookie']='MUSIC_U=private'
        self.app.music.api=AsyncMock(return_value={'code':200,'profile':None,'account':None})
        state=await self.app.music.check_login();self.assertFalse(state['logged_in']);self.assertIn('失效',state['login_state'])
        self.assertEqual(self.app.cfg['music']['cookie'],'MUSIC_U=private')
        self.app.music.api=AsyncMock(side_effect=RuntimeError('连接失败'))
        state=await self.app.music.check_login();self.assertFalse(state['logged_in']);self.assertIn('已保留',state['login_state'])
        self.assertEqual(self.app.cfg['music']['cookie'],'MUSIC_U=private')

    async def test_real_danmaku_counters_exclude_simulation_and_duplicates(self):
        self.app.pipe.on_event=lambda ev:None
        self.app.on_event({'platform':'douyin','type':'danmaku','uid':1,'text':'测试','event_id':'mock-1','test':True})
        self.assertEqual(self.app.connection_status()['douyin']['danmaku'],0)
        ev={'platform':'douyin','type':'danmaku','uid':1,'text':'你好','event_id':'real-1'}
        self.app.on_event(ev);self.app.on_event(ev)
        state=self.app.connection_status()['douyin'];self.assertEqual(state['danmaku'],1);self.assertGreater(state['last_danmaku'],0)
        self.assertEqual(self.app.connection_status()['bilibili']['danmaku'],0)

    async def test_music_private_cookie_and_permission_failures(self):
        self.app.cfg['music']['cookie']='MUSIC_U=keep-private'
        cfg=await (await self.client.get('/api/config')).json()
        self.assertEqual(cfg['music']['cookie'],'');self.assertTrue(cfg['music']['_logged_in'])
        await self.post('/api/config',{'music':{'volume':40,'cookie':'MUSIC_U=bad'}})
        self.assertEqual(self.app.cfg['music']['cookie'],'MUSIC_U=keep-private')
        self.app.music.api=AsyncMock(return_value={'data':[{'id':123,'url':'https://m7.music.126.net/track.mp3','freeTrialInfo':{'end':30}}]})
        with self.assertRaisesRegex(RuntimeError,'完整播放'):await self.app.music.url(123)
        self.app.music.api=AsyncMock(return_value={'data':[{'id':123,'url':'https://evil.invalid/audio'}]})
        with self.assertRaisesRegex(RuntimeError,'歌曲地址'):await self.app.music.url(123)
        await self.post('/api/music/logout',{});self.assertFalse(self.app.cfg['music']['cookie'])

    async def test_music_stops_pending_requests_and_boundaries(self):
        self.app.music.enqueue('晴天');self.app.music.enqueue('小星星')
        self.assertEqual(len(self.app.pipe.jobs),2);old=self.app.music.epoch
        await self.post('/api/music/stop',{});self.assertEqual(self.app.pipe.jobs,[])
        self.assertGreater(self.app.music.epoch,old)
        self.app.cfg['music']['enabled']=False
        self.assertEqual((await self.post('/api/music/request',{'query':'晴天'})).status,400)
        self.assertEqual((await self.post('/api/config',{'music':{'volume':101}})).status,400)

    async def test_music_danmaku_bypasses_tts_and_loops_selected_action(self):
        self.app.cfg['actions']=copy.deepcopy(config.DEFAULTS['actions'])
        self.app.music.resolve=AsyncMock(return_value={'id':123,'name':'小星星','artist':'纯音乐','duration':1,'stream_url':'unused'})
        self.app.music.prepare=AsyncMock(return_value=(np.zeros((16000,2),dtype='int16'),16000))
        self.app.engine.synth=AsyncMock()
        self.app.player.play_blocking=lambda *a:None
        ws=await self.client.ws_connect('/ws');await ws.receive_json();self.app.pipe.start()
        await self.post('/api/test_event',{'type':'danmaku','platform':'douyin','name':'点歌观众','text':'点歌 小星星'})
        async with asyncio.timeout(4):
            while True:
                m=await ws.receive_json()
                if m['kind']=='music_start':
                    self.assertEqual(m['song']['action']['id'],'dafeiyu_sing')
                    self.assertNotIn('stream_url',str(m));break
            while (await ws.receive_json())['kind']!='music_end':pass
        self.app.engine.synth.assert_not_awaited();self.app.music.resolve.assert_awaited_once_with('小星星')
        self.assertFalse(self.app.music.public_state()['playing']);await ws.close()

    async def test_idle_action_yields_to_viewer_and_reply_is_quick(self):
        from unittest.mock import Mock
        self.app.cfg['actions']=copy.deepcopy(config.DEFAULTS['actions'])
        self.app.cfg['tts']['enabled']=False
        self.app.prepare_stage=AsyncMock()
        self.app.stage_clients={Mock(closed=False):True}
        self.app.brain.ai=AsyncMock(side_effect=RuntimeError('quick reply must not call model'))
        ws=await self.client.ws_connect('/ws');await ws.receive_json();self.app.pipe.start()
        result=await self.post('/api/idle/perform',{'kind':'dance'});self.assertEqual(result.status,200)
        async with asyncio.timeout(3):
            while (await ws.receive_json())['kind']!='custom_action':pass
        self.assertTrue(self.app.pipe.current['idle_auto'])
        await self.post('/api/test_event',{'platform':'douyin','type':'danmaku','name':'观众','text':'给我比个心吧'})
        async with asyncio.timeout(3):
            while True:
                message=await ws.receive_json()
                if message['kind']=='reply':
                    self.assertIn('快捷回复',message['src']);break
        self.app.brain.ai.assert_not_awaited()
        self.app.stage_clients={};self.app.pipe.skip();await ws.close()

    async def test_idle_song_loading_is_cancelled_for_viewer_reply(self):
        from unittest.mock import Mock
        self.app.cfg['idle_performance']['songs']=['1451396976']
        self.app.cfg['tts']['enabled']=False
        self.app.prepare_stage=AsyncMock()
        self.app.stage_clients={Mock(closed=False):True}
        started=asyncio.Event();cancelled=asyncio.Event()
        async def slow(query):
            started.set()
            try:await asyncio.sleep(100)
            finally:cancelled.set()
        self.app.music.resolve=slow
        ws=await self.client.ws_connect('/ws');await ws.receive_json();self.app.pipe.start()
        result=await self.post('/api/idle/perform',{'kind':'sing'});self.assertEqual(result.status,200)
        await asyncio.wait_for(started.wait(),1)
        await self.post('/api/test_event',{'platform':'douyin','type':'danmaku','name':'观众','text':'给我比个心吧'})
        async with asyncio.timeout(2):
            while True:
                message=await ws.receive_json()
                if message['kind']=='reply':
                    self.assertIn('快捷回复',message['src']);break
        self.assertTrue(cancelled.is_set())
        self.app.stage_clients={};self.app.pipe.skip();await ws.close()

    async def test_music_decode_download_does_not_forward_cookie(self):
        seen=[]
        async def handler(request):
            seen.append((request.headers.get('Cookie'),request.headers.get('Authorization')))
            return web.Response(body=audio(),content_type='audio/wav')
        server_app=web.Application();server_app.router.add_get('/track.wav',handler)
        server=TestServer(server_app);await server.start_server();self.addAsyncCleanup(server.close)
        self.app.cfg['music']['cookie']='MUSIC_U=private'
        pcm,rate=await self.app.music.prepare({'stream_url':str(server.make_url('/track.wav'))})
        self.assertEqual(rate,44100);self.assertEqual(pcm.shape[1],2);self.assertEqual(seen,[(None,None)])

    async def test_speech_waits_for_visible_frame_and_skip_during_start(self):
        stage=await self.client.ws_connect('/ws?stage=1');await stage.receive_json()
        self.app.engine.synth=AsyncMock(return_value=(np.zeros(1600,dtype='int16'),16000))
        self.app.prepare_stage=AsyncMock()
        played=[];self.app.player.play_blocking=lambda *args:played.append(True)
        self.app.pipe.start()
        await self.post('/api/say',{'text':'同步检查'})
        async with asyncio.timeout(3):
            while True:
                m=await stage.receive_json()
                if m['kind']=='speak':break
        self.assertFalse(played)
        self.app.pipe.skip()
        await stage.send_json({'kind':'stage_ready','token':m['token']})
        async with asyncio.timeout(2):
            while (await stage.receive_json())['kind']!='speak_end':pass
        self.assertFalse(played);await stage.close()

    async def test_only_the_primary_stage_can_release_prepared_audio(self):
        preview=await self.client.ws_connect('/ws?stage=1&preview=1');await preview.receive_json()
        primary=await self.client.ws_connect('/ws?stage=1');await primary.receive_json()
        control=await self.client.ws_connect('/ws');await control.receive_json()
        pending=asyncio.create_task(self.app.prepare_stage())
        message=await primary.receive_json();self.assertEqual(message['kind'],'stage_prepare')
        token=message['token']
        await control.send_json({'kind':'stage_ready','token':token})
        await preview.send_json({'kind':'stage_ready','token':token})
        await asyncio.sleep(.05);self.assertFalse(pending.done())
        await primary.send_json({'kind':'stage_ready','token':token})
        await asyncio.wait_for(pending,.5)
        self.assertEqual(self.app.stage_waiters,{})
        await primary.close();await preview.close();await control.close()

    async def test_skip_during_turn_preparation_does_not_play_late_speech(self):
        stage=await self.client.ws_connect('/ws?stage=1');await stage.receive_json()
        self.app.engine.synth=AsyncMock(return_value=(np.zeros(1600,dtype='int16'),16000))
        played=[];self.app.player.play_blocking=lambda *args:played.append(True)
        messages=[];push=self.app.push
        def capture(kind,data):messages.append(kind);push(kind,data)
        self.app.push=capture;self.app.pipe.start()
        await self.post('/api/lab/run',{'text':'你好','speech':True})
        async with asyncio.timeout(3):
            while True:
                message=await stage.receive_json()
                if message['kind']=='stage_prepare':break
        self.app.pipe.skip()
        await stage.send_json({'kind':'stage_ready','token':message['token']})
        async with asyncio.timeout(2):
            while 'speak_end' not in messages:await asyncio.sleep(.01)
        self.assertNotIn('speak',messages);self.assertEqual(played,[])
        await stage.close()

    async def test_invalid_upload_rejected_and_no_path_traversal(self):
        form=aiohttp.FormData();form.add_field('file',b'not-a-video',filename='../../secrets.txt')
        r=await self.client.post('/api/actions/upload',data=form,headers={'X-BVB':'1'})
        self.assertEqual(r.status,400)
        self.assertEqual((await self.client.get('/media/actions/not-a-safe-name')).status,404)


if __name__=='__main__':unittest.main()
