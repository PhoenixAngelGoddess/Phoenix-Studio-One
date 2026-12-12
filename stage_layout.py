"""Small, validated layout updates; never overwrite unrelated account settings."""
import copy
import math

WIDGETS = {
    'brand': dict(name='直播间名牌', x=.03, y=.046, scale=1., enabled=True, theme='pearl', text=''),
    'comment': dict(name='观众弹幕', x=.045, y=.23, scale=1., enabled=True, theme='ocean', text=''),
    'caption': dict(name='回复气泡', x=.045, y=.39, scale=1., enabled=True, theme='pearl', text=''),
    'music': dict(name='正在播放', x=.64, y=.075, scale=1., enabled=True, theme='pearl', text=''),
    'request': dict(name='点歌提示', x=.66, y=.82, scale=1., enabled=True, theme='ocean', text='弹幕发送：点歌 歌名'),
    'clock': dict(name='海底时钟', x=.82, y=.025, scale=1., enabled=False, theme='pearl', text=''),
    'note': dict(name='心情留言牌', x=.04, y=.79, scale=1., enabled=True, theme='sand', text='把今天的烦恼留在岸上'),
    'stars': dict(name='海星挂饰', x=.84, y=.37, scale=1., enabled=True, theme='sand', text=''),
    'bubbles': dict(name='珍珠泡泡', x=.03, y=.55, scale=1., enabled=False, theme='pearl', text=''),
}

def number(value, low, high, label):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(label+'超出可用范围')

def validate_stage(stage):
    if not isinstance(stage,dict):raise ValueError('直播画面设置格式无效')
    for key, low, high in [('actor_x',.05,.95),('actor_y',0,.75),('actor_height',.25,.98)]:
        number(stage.get(key, {'actor_x':.54,'actor_y':0,'actor_height':.92}[key]),low,high,'人物位置或大小')
    widgets=stage.get('widgets',{})
    if not isinstance(widgets,dict) or set(widgets)-set(WIDGETS):raise ValueError('未知直播间组件')
    for ident, item in widgets.items():
        if not isinstance(item,dict):raise ValueError('组件设置格式无效')
        if set(item)-{'name','x','y','scale','enabled','theme','text'}:raise ValueError('未知组件设置')
        for key, low, high in [('x',0,.98),('y',0,.98),('scale',.55,1.8)]:
            number(item.get(key,WIDGETS[ident][key]),low,high,'组件位置或大小')
        if not isinstance(item.get('enabled',True),bool):raise ValueError('组件显示状态无效')
        if item.get('theme','pearl') not in ('pearl','ocean','sand'):raise ValueError('未知组件配色')
        if not isinstance(item.get('text',''),str) or len(item.get('text',''))>120:raise ValueError('组件文字最多120字')

def register_layout_routes(routes,app,ok):
    import config
    @routes.post('/api/stage/layout')
    async def update(request):
        body=await request.json()
        if not isinstance(body,dict):raise ValueError('布置设置格式无效')
        stage=copy.deepcopy(app.cfg['stage'])
        if body.get('reset') is True:
            stage['widgets']=copy.deepcopy(WIDGETS)
        elif body.get('item')=='actor':
            patch=body.get('patch',{})
            if not isinstance(patch,dict) or set(patch)-{'actor_x','actor_y','actor_height','roam_enabled'}:raise ValueError('未知人物设置')
            if 'roam_enabled' in patch and not isinstance(patch['roam_enabled'],bool):raise ValueError('走动状态无效')
            stage.update(patch)
        else:
            ident=body.get('item');patch=body.get('patch',{})
            if not isinstance(ident,str) or ident not in WIDGETS or not isinstance(patch,dict):raise ValueError('未知直播间组件')
            if set(patch)-{'x','y','scale','enabled','theme','text'}:raise ValueError('未知组件设置')
            stage.setdefault('widgets',copy.deepcopy(WIDGETS))
            stage['widgets'][ident]={**WIDGETS[ident],**stage['widgets'].get(ident,{}),**patch}
        validate_stage(stage)
        app.cfg['stage']=stage
        config.save(app.cfg)
        app.push('stage_config',{'stage':stage})
        return ok(stage=stage)
