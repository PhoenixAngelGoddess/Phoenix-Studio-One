import test_support  # isolate settings before importing application modules
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from aiohttp.test_utils import TestClient, TestServer
import config
from main import App, build_web
from music import song_query


class RoomLayoutTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original_dir,self.original_path=config.BASE_DIR,config.CONFIG_PATH
        self.temp=tempfile.TemporaryDirectory()
        config.BASE_DIR=self.temp.name;config.CONFIG_PATH=str(Path(self.temp.name)/'config.json')
        self.app=App();self.app.cfg=copy.deepcopy(config.DEFAULTS)
        self.client=TestClient(TestServer(build_web(self.app)));await self.client.start_server()

    async def asyncTearDown(self):
        await self.app.shutdown();await self.client.close()
        config.BASE_DIR,config.CONFIG_PATH=self.original_dir,self.original_path
        self.temp.cleanup()

    async def post(self,body):
        return await self.client.post('/api/stage/layout',json=body,headers={'X-BVB':'1'})

    async def test_partial_widget_and_actor_updates_preserve_other_settings(self):
        before=copy.deepcopy(self.app.cfg);self.app.push=Mock()
        r=await self.post({'item':'music','patch':{'x':.6,'y':.1,'scale':1.2,'theme':'ocean'}})
        self.assertEqual(r.status,200)
        r=await self.post({'item':'actor','patch':{'actor_x':.78,'actor_y':.22,'roam_enabled':False}})
        self.assertEqual(r.status,200)
        self.assertEqual(self.app.cfg['stage']['widgets']['music']['scale'],1.2)
        self.assertEqual(self.app.cfg['stage']['widgets']['brand'],before['stage']['widgets']['brand'])
        self.assertEqual({k:v for k,v in self.app.cfg.items() if k!='stage'},{k:v for k,v in before.items() if k!='stage'})
        saved=json.loads(Path(config.CONFIG_PATH).read_text(encoding='utf-8'))
        self.assertEqual(saved['stage'],self.app.cfg['stage'])
        self.app.push.assert_called_with('stage_config',{'stage':self.app.cfg['stage']})

    async def test_layout_rejects_invalid_data_without_saving(self):
        before=copy.deepcopy(self.app.cfg)
        for body in ({'item':'unknown','patch':{}},{'item':'music','patch':{'x':float('nan')}},{'item':'music','patch':{'scale':20}},{'item':'music','patch':{'text':'x'*121}},{'item':'actor','patch':{'actor_x':5}},{'item':'actor','patch':{'roam_enabled':'yes'}},{'item':'note','patch':{'url':'https://bad.example'}},{'item':'clock','patch':{'enabled':1}}):
            self.assertEqual((await self.post(body)).status,400)
            self.assertEqual(self.app.cfg,before)
        r=await self.client.post('/api/config',json={'stage':{'actor_x':float('inf')}},headers={'X-BVB':'1'})
        self.assertEqual(r.status,400)

    async def test_widget_reset_keeps_character_and_accounts(self):
        await self.post({'item':'actor','patch':{'actor_x':.72,'actor_y':.2}})
        await self.post({'item':'note','patch':{'enabled':True,'text':'海底晚安'}})
        r=await self.post({'reset':True});self.assertEqual(r.status,200)
        self.assertEqual(self.app.cfg['stage']['actor_x'],.72)
        self.assertEqual(self.app.cfg['stage']['actor_y'],.2)
        self.assertEqual(self.app.cfg['stage']['widgets'],config.DEFAULTS['stage']['widgets'])

    async def test_danmaku_song_request_goes_directly_to_music_queue(self):
        self.app.music.enqueue=Mock();self.app.brain.reply=Mock()
        self.app.pipe.on_event({'platform':'douyin','uid':'requester','type':'danmaku','name':'源宝','text':'想听《小星星》','test':True})
        self.app.music.enqueue.assert_called_once()
        query,event=self.app.music.enqueue.call_args.args
        self.assertEqual(query,'小星星');self.assertEqual(event['name'],'源宝')
        self.app.brain.reply.assert_not_called()

    async def test_drag_is_transient_and_disconnect_releases_character(self):
        before=copy.deepcopy(self.app.cfg)
        source=await self.client.ws_connect('/ws?stage=1&preview=1')
        observer=await self.client.ws_connect('/ws?stage=1')
        await source.receive_json();await observer.receive_json()
        await source.send_json({'kind':'stage_drag','client':'test','held':True,'x':.6,'y':.1,'dizzy':True})
        held=await observer.receive_json(timeout=2)
        self.assertEqual(held['kind'],'stage_drag');self.assertTrue(held['held'])
        self.assertTrue(held['dizzy'])
        self.assertEqual(self.app.cfg,before)
        await source.send_json({'kind':'stage_drag','client':'test','held':True,'x':float('inf'),'y':.1})
        await source.close()
        released=await observer.receive_json(timeout=2)
        self.assertFalse(released['held']);self.assertEqual(released['x'],.6)
        self.assertTrue(released['dizzy'])
        self.assertIsNone(self.app.stage_drag_owner)
        await observer.close()


class SongCommandTests(unittest.TestCase):
    def test_requests_and_ordinary_questions(self):
        for text in ('点歌 小星星','想听《小星星》','我想听 小星星','点一首：小星星','来一首 小星星'):
            self.assertEqual(song_query(text),'小星星')
        for text in ('唱歌','点歌','点歌功能怎么用','播放什么歌曲比较好','不要播放小星星','你喜欢听什么音乐？'):
            self.assertIsNone(song_query(text))

