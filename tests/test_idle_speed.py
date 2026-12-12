import test_support  # isolate settings before importing application modules
import asyncio
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import numpy as np
import config
from brain import quick_reply
from speech_api import ApiSpeech
from idle_performance import IdlePerformance,validate

class SpeedTests(unittest.IsolatedAsyncioTestCase):
    async def test_voice_cache_changes_with_voice_key_and_text(self):
        api=ApiSpeech();api._synth=AsyncMock(return_value=(np.zeros(24000,dtype='int16'),24000))
        cfg=dict(config.DEFAULTS['tts'],key='first-key')
        await api.synth(cfg,'比心给你');await api.synth(cfg,'比心给你')
        self.assertEqual(api._synth.await_count,1);self.assertTrue(api.cache_hit)
        await api.synth(dict(cfg,voice='another'),'比心给你')
        await api.synth(dict(cfg,key='changed-key'),'比心给你')
        await api.synth(cfg,'另一个回复')
        self.assertEqual(api._synth.await_count,4)
        self.assertNotIn('first-key',str(api.cache.keys()))
        for i in range(70):await api.synth(cfg,str(i))
        self.assertLessEqual(len(api.cache),64);self.assertLessEqual(api.cache_bytes,32*1024*1024)

    def test_quick_social_not_substantive_questions(self):
        cfg=copy.deepcopy(config.DEFAULTS)
        for text in ['给我比个心吧','你好','跳个舞吧','谢谢你的陪伴']:
            reply=quick_reply(cfg,{'type':'danmaku','text':text})
            self.assertTrue(reply);self.assertLessEqual(len(reply),32)
        for text in ['为什么要比心','你好，今天心情怎么样','跳舞有什么技巧','点歌 晴天']:
            self.assertIsNone(quick_reply(cfg,{'type':'danmaku','text':text}))
        cfg['ai']['fast_replies']=False
        self.assertIsNone(quick_reply(cfg,{'type':'danmaku','text':'你好'}))

    def test_current_nickname_is_used_without_generic_alias(self):
        cfg=copy.deepcopy(config.DEFAULTS)
        ev={'type':'danmaku','name':'源宝','text':'跳个舞吧'}
        self.assertEqual(quick_reply(cfg,ev),'源宝，好呀，看我跳一段！')
        self.assertEqual(quick_reply(cfg,dict(ev,text='我叫什么名字')),'你的昵称是源宝。')
        reply=quick_reply(cfg,dict(ev,name='星星'))
        self.assertIn('星星',reply);self.assertNotIn('源宝',reply);self.assertNotIn('小鱼',reply)
        self.assertNotIn('***',quick_reply(cfg,dict(ev,name='***')))
        self.assertIsNone(quick_reply(cfg,dict(ev,text='跳舞能不能改善心情？')))

class IdleTests(unittest.IsolatedAsyncioTestCase):
    def make_app(self):
        pipe=SimpleNamespace(current=None,jobs=[],merging={},generating=False,synthesizing=False,paused=False,
             synth_q=asyncio.Queue(),play_q=asyncio.Queue(maxsize=1),skip=Mock())
        app=SimpleNamespace(cfg=copy.deepcopy(config.DEFAULTS),pipe=pipe,stage_clients={Mock(closed=False):True},
            brain=SimpleNamespace(openai=SimpleNamespace(lock=asyncio.Lock())),engine=SimpleNamespace(lock=asyncio.Lock()),
            music=SimpleNamespace(cfg={'enabled':True},enqueue=Mock()))
        app.idle=IdlePerformance(app);return app

    async def test_interruption_discards_only_auto_jobs_and_pending_media(self):
        app=self.make_app();idle=app.idle
        item={'idle_auto':True,'idle_epoch':idle.epoch}
        app.pipe.jobs=[{'ev':item},{'ev':{'music_query':'观众的点歌'}}]
        app.pipe.current=item
        started=asyncio.Event();cancelled=asyncio.Event()
        async def slow():
            started.set()
            try:await asyncio.sleep(100)
            finally:cancelled.set()
        task=asyncio.create_task(idle.work(slow(),item));await started.wait();idle.interrupt()
        self.assertIsNone(await asyncio.wait_for(task,1));self.assertTrue(cancelled.is_set())
        self.assertEqual(len(app.pipe.jobs),1);self.assertEqual(app.pipe.jobs[0]['ev']['music_query'],'观众的点歌')
        app.pipe.skip.assert_called_once();self.assertFalse(idle.valid(item))
        self.assertTrue(idle.valid({'kind':'music'}))

    async def test_auto_action_song_busy_and_random_nonrepeat(self):
        app=self.make_app();idle=app.idle
        for _ in range(6):
            previous=idle.last_choice;chosen=idle.perform()
            self.assertNotEqual(previous,chosen)
            item=app.pipe.play_q.get_nowait();self.assertTrue(item['idle_auto'])
        app.cfg['idle_performance']['songs']=['1451396976']
        idle.perform('sing');app.music.enqueue.assert_called_once()
        app.pipe.generating=True
        with self.assertRaisesRegex(ValueError,'正在'):idle.perform()
        app.pipe.generating=False;app.stage_clients={}
        with self.assertRaisesRegex(ValueError,'画面'):idle.perform()
        with self.assertRaises(ValueError):validate({'interval_min':10,'interval_max':15})
