"""Low-priority idle performances use the same single playback queue as viewers."""
import asyncio
import random
import time


def validate(settings):
    lo, hi = float(settings.get('interval_min',45)), float(settings.get('interval_max',90))
    if not 15 <= lo <= hi <= 1800:
        raise ValueError('空闲间隔需为15到1800秒，最大值不能小于最小值')
    for key in ('actions','songs'):
        values=settings.get(key,[])
        if not isinstance(values,list) or len(values)>30 or any(not isinstance(x,str) or not x.strip() or len(x)>200 for x in values):
            raise ValueError('待机动作和歌单各最多30项，每项限200字')


class IdlePerformance:
    def __init__(self,app):
        self.app=app
        self.epoch=0
        self.cancelled=asyncio.Event()
        self.next_at=0
        self.last_choice=None
        self.last_error=''
        self.schedule()

    @property
    def cfg(self):return self.app.cfg.get('idle_performance',{})

    def schedule(self):
        self.next_at=time.monotonic()+random.uniform(float(self.cfg.get('interval_min',45)),float(self.cfg.get('interval_max',90)))

    def valid(self,item):
        return not item.get('idle_auto') or item.get('idle_epoch')==self.epoch

    def busy(self):
        p=self.app.pipe
        return bool(p.current or p.jobs or p.merging or p.generating or p.synthesizing or not p.synth_q.empty() or not p.play_q.empty() or self.app.brain.openai.lock.locked() or self.app.engine.lock.locked())

    def interrupt(self):
        self.cancelled.set();self.cancelled=asyncio.Event()
        self.epoch+=1
        self.schedule()
        p=self.app.pipe
        p.jobs[:]=[j for j in p.jobs if not j['ev'].get('idle_auto')]
        if p.current and p.current.get('idle_auto'):p.skip()

    async def work(self,awaitable,item):
        if not item.get('idle_auto'):return await awaitable
        task=asyncio.ensure_future(awaitable)
        signal=asyncio.create_task(self.cancelled.wait())
        try:
            if not self.valid(item):return None
            await asyncio.wait((task,signal),return_when=asyncio.FIRST_COMPLETED)
            if signal.done() or not self.valid(item):return None
            return task.result()
        finally:
            for pending in (task,signal):
                if not pending.done():pending.cancel()
            await asyncio.gather(task,signal,return_exceptions=True)

    def state(self):
        item=self.app.pipe.current or {}
        return {'enabled':bool(self.cfg.get('enabled')), 'active':bool(item.get('idle_auto')),
                'next_in':max(0,round(self.next_at-time.monotonic())), 'error':self.last_error}

    def perform(self,kind='random'):
        if kind not in ('random','dance','heart','sing'):raise ValueError('不支持的才艺类型')
        if self.app.pipe.paused:raise ValueError('自动回复已暂停')
        if self.busy():raise ValueError('正在回应观众或播放，请稍后再试')
        if not any(not ws.closed for ws in self.app.stage_clients):raise ValueError('请先打开直播画面')
        actions=[a for a in self.app.cfg.get('actions',[]) if a.get('enabled',True) and a.get('url') and a['id'] in self.cfg.get('actions',[])]
        choices=[('action',a['id']) for a in actions if kind=='random' or a['id']=='dafeiyu_'+kind]
        if kind in ('random','sing') and self.app.music.cfg.get('enabled',True):
            choices += [('song',s) for s in self.cfg.get('songs',[])]
        if not choices:raise ValueError('没有可用表演；唱歌需先填写网易云歌单')
        pool=[c for c in choices if c!=self.last_choice] or choices
        chosen=random.choice(pool);self.last_choice=chosen;self.last_error='';self.schedule()
        tag={'idle_auto':True,'idle_epoch':self.epoch}
        if chosen[0]=='song':
            self.app.music.enqueue(chosen[1],{'type':'manual','name':'待机才艺',**tag})
        else:
            action=next(a for a in actions if a['id']==chosen[1])
            if hasattr(self.app,'actions'):action=self.app.actions.rotate_dance(self.app.cfg.get('actions',[]),action)
            self.app.pipe.play_q.put_nowait({'kind':'idle_action','action':dict(action,loop=False,audio=False,max_seconds=action['max_seconds'] if action.get('nodes') else min(15,float(action.get('max_seconds',5)))),**tag})
        return chosen

    async def run(self):
        while True:
            await asyncio.sleep(1)
            if not any(not ws.closed for ws in self.app.stage_clients) or self.app.pipe.paused:
                self.interrupt()
                continue
            if not self.cfg.get('enabled'):
                self.schedule();continue
            if self.busy():self.schedule();continue
            if time.monotonic()>=self.next_at:
                try:self.perform()
                except (ValueError,RuntimeError) as exc:self.last_error=str(exc);self.schedule()


def register_idle_routes(routes,app,ok):
    @routes.post('/api/idle/perform')
    async def perform(request):
        choice=app.idle.perform((await request.json()).get('kind','random'))
        return ok(choice=choice)
    @routes.post('/api/idle/stop')
    async def stop(_):
        app.idle.interrupt();return ok()
