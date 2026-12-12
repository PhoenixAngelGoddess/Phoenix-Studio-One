"""Phoenix Studio One 配置与旧版本数据迁移。

基于「大肥鱼」直播室（MIT，Copyright (c) 2026 git源宝）二次开发，保留原版权声明。
二次开发部分：Copyright (c) 2026 Phoenix Studio.
"""
import copy
import json
import os
from pathlib import Path
import sys
from chat_api import infer_provider
from stage_layout import WIDGETS

RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
_default_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.abspath(os.environ.get(
    "PHOENIX_DATA_DIR",
    os.environ.get("DAFEIYU_DATA_DIR", os.environ.get("WHALETALK_DATA_DIR", _default_dir)),
))
os.makedirs(BASE_DIR, exist_ok=True)
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
LOG_DIR = os.path.join(BASE_DIR, "logs")
WEB_DIR = os.path.join(RES_DIR, "web")
# 凤凰女神资产库目录。优先环境变量 PHOENIX_DIR，其次程序目录下 phoenix-assets，最后数据目录下 phoenix-assets。
def _resolve_phoenix_dir():
    for candidate in (
        os.environ.get("PHOENIX_DIR", ""),
        os.path.join(RES_DIR, "phoenix-assets"),
        os.path.join(BASE_DIR, "phoenix-assets"),
    ):
        if candidate and os.path.isdir(candidate):
            return os.path.abspath(candidate)
    return os.path.abspath(os.environ.get("PHOENIX_DIR", "") or os.path.join(RES_DIR, "phoenix-assets"))


PHOENIX_DIR = _resolve_phoenix_dir()
DEFAULT_PERSONA = ("你是凤凰女神，Phoenix Studio One 的虚拟主播，黑金礼服、额前凤冠，气质高贵而亲切。"
                   "正在直播间与观众对话。用自然简短的中文口语回应观众，语气从容有礼，不编造经历，不卖惨，不索要礼物。")

DEFAULTS = {'room_id': 0,
 'listen_bilibili': True,
 'douyin': {'enabled': False,
            'room_id': '',
            'auto_reconnect': True,
            'idle_timeout': 120,
            'max_reconnects': 5},
 'bili_cookie': '',
 'platforms': {},
 'auto_connect': False,
 'web_port': 8787,
 'open_ui': True,
 'events': {'enter': {'enabled': True,
                      'mode': 'template',
                      'cooldown_user': 600,
                      'merge_window': 4,
                      'max_names': 3,
                      'templates': '欢迎{name}来到直播间！\n{name}来啦，欢迎欢迎！\n欢迎{name}，找个位置坐下吧！',
                      'ai_prompt': '观众{name}进入了直播间，请热情地欢迎。'},
            'follow': {'enabled': True,
                       'mode': 'template',
                       'cooldown_user': 3600,
                       'merge_window': 4,
                       'max_names': 3,
                       'templates': '谢谢{name}的关注！\n感谢{name}关注，以后常来玩哦！',
                       'ai_prompt': '观众{name}关注了主播，请表示感谢。'},
            'danmaku': {'enabled': True,
                        'mode': 'ai',
                        'cooldown_user': 8,
                        'probability': 100,
                        'trigger_words': '',
                        'ignore_emoticon': True,
                        'read_original': False,
                        'templates': '{name}说：{text}',
                        'ai_prompt': '观众{name}发弹幕说：「{text}」。请直接回应这条弹幕。'},
            'gift': {'enabled': True,
                     'mode': 'ai',
                     'merge_window': 3,
                     'min_value': 0,
                     'thank_free': True,
                     'templates': '谢谢{name}送的{num}个{gift}！\n感谢{name}的{gift}，破费啦！',
                     'ai_prompt': '观众{name}送出了{num}个{gift}。请真诚地感谢，不推测礼物金额。'},
            'guard': {'enabled': True,
                      'mode': 'ai',
                      'templates': '感谢{name}开通{guard}！欢迎上船！',
                      'ai_prompt': '观众{name}开通了{num}个月的{guard}。这是很大的支持，请隆重、激动地感谢并欢迎上船。'},
            'superchat': {'enabled': True,
                          'mode': 'ai',
                          'templates': '谢谢{name}的{price}元醒目留言！{name}说：{text}',
                          'ai_prompt': '观众{name}发送了{price}元的醒目留言：「{text}」。先感谢，再认真回应留言内容。'},
            'like': {'enabled': False,
                     'mode': 'template',
                     'cooldown_user': 600,
                     'merge_window': 5,
                     'max_names': 3,
                     'templates': '谢谢{name}的点赞！',
                     'ai_prompt': '观众{name}给直播间点了赞，请简短感谢。'}},
 'filter': {'blocklist': '',
            'ignore_users': '',
            'ignore_owner': True,
            'max_queue': 6,
            'max_wait': 60,
            'name_max_len': 12,
            'rename_default': True},
 'ai': {'backend': 'openai',
        'fast_replies': True,
        'provider': 'local',
        'max_tokens': 128,
        'persona': '你是凤凰女神，Phoenix Studio One 的虚拟主播，穿黑金礼服、戴凤冠。性格高贵从容又不失亲切，说话简洁有分寸，偶尔带一点优雅的幽默。自称我，称呼观众时使用本条提供的昵称或你。自然回应欢迎、感谢、比心、点歌和跳舞；不每次重复身份，不卖惨、不索要礼物、不编造做过的事。',
        'max_chars': 32,
        'openai_base': 'http://127.0.0.1:11434/v1',
        'openai_key': '',
        'openai_model': 'qwen2.5:7b-instruct',
        'timeout': 30,
        'local_first': True,
        'fallback_base': '',
        'fallback_model': '',
        'fallback_key': ''},
 'voice': {'enabled': False,
           'backend': 'faster-whisper',
           'model': 'small',
           'device': 'cpu',
           'compute_type': 'int8',
           'language': 'zh',
           'seconds': 6,
           'sample_rate': 16000},
 'audio': {'device': '', 'volume': 80},
 'obs': {'enabled': True,
         'auto_connect': True,
         'auto_setup': True,
         'host': '127.0.0.1',
         'port': 4455,
         'password': '',
         'scene': '凤凰女神'},
 'stage': {'enabled': True,
           'title': '凤凰神殿 · 直播中',
           'scene': '凤凰女神直播间',
           'actor_x': 0.54,
           'actor_y': 0,
           'widgets': copy.deepcopy(WIDGETS),
           'roam_enabled': True,
           'turn_url': '/static/stage-media/turn-motion.webm',
           'turn_reverse_url': '/static/stage-media/turn-motion-reverse.webm',
           'turn_marks': {'down':0,'left':1.625,'up':2.75,'right':3.625},
           'turn_cycle':6,
           'gait_manifest': '/static/stage-media/gait-v3/manifest.json',
           'roam_speed': 0.8,
           'roam_range': 0.18,
           'actor_height': 0.92},
 'fixed_replies': [{'enabled': True,
                    'keywords': '晚安',
                    'match': 'contains',
                    'reply': '{name}晚安，做个好梦！',
                    'emotion': '开心'},
                   {'enabled': True,
                    'keywords': '生日快乐',
                    'match': 'contains',
                    'reply': '谢谢{name}！你也要天天开心哦！',
                    'emotion': '感谢'}],
 'schema_version': 14,
 'idle_performance': {'enabled': False, 'interval_min':45, 'interval_max':90,
                      'actions':['dafeiyu_dance','dafeiyu_heart','dafeiyu_welcome'], 'songs':[]},
 'music': {'enabled': True, 'cookie': '', 'volume': 60, 'sing_action': 'dafeiyu_sing'},
 'tts': {'enabled': True,
         'backend': 'sapi',
         'provider': 'siliconflow',
         'url': 'https://api.siliconflow.cn/v1/audio/speech',
         'key': '',
         'model': 'FunAudioLLM/CosyVoice2-0.5B',
         'voice': 'FunAudioLLM/CosyVoice2-0.5B:bella',
         'speed': 1.0,
         'timeout': 45,
         'region': 'cn-beijing',
         'workspace': '',
         'voice_name': '',
         'fallback_piper': False,
         'piper_exe': '',
         'piper_model': '',
         'piper_config': ''},
 'actions': [{'id': 'idle',
              'name': '待机',
              'url': '/static/stage-media/idle.webm',
              'enabled': True,
              'keywords': '',
              'match': 'contains',
              'trigger_on': 'chat',
              'cooldown': 10,
              'priority': 0,
              'max_seconds': 30,
              'audio': False,
              'fit': 'avatar'},
             {'id': 'talk',
              'name': '说话',
              'url': '/static/stage-media/talk.webm',
              'enabled': True,
              'keywords': '',
              'match': 'contains',
              'trigger_on': 'chat',
              'cooldown': 10,
              'priority': 0,
              'max_seconds': 30,
              'audio': False,
              'fit': 'avatar'}],
 'test_phrases': ['欢迎欢迎，坐下来聊一会儿吧。', '谢谢你的关注，今天也要开心呀！', '晚安，做个好梦。', '跳个舞吧。']}

# Shipped performance clips are local, silent and available without account setup.
for _id, _name, _keywords, _events, _priority in (
    ('welcome','欢迎','你好,来了,打招呼,欢迎',['enter'],10),
    ('thanks','感谢','谢谢,感谢,支持你',['follow','gift','guard','superchat'],20),
    ('sing','唱歌','唱歌,唱一首,来首歌,唱两句',[],30),
    ('dance','跳舞','跳舞,跳个舞,来段舞蹈,舞一个',[],40),
    ('walk','走路循环','走路,散步,走一走',[],5),
):
    DEFAULTS['actions'].append({'id':'dafeiyu_'+_id,'name':_name,'url':'/static/stage-media/'+_id+'.webm','duration':5,
        'enabled':True,'keywords':_keywords,'events':_events,'match':'contains','trigger_on':'both',
        'cooldown':10,'priority':_priority,'max_seconds':5,'audio':False,'fit':'avatar'})

# The shipped thank-you performance already contains a complete two-handed heart.
for _suffix,_label,_words in (('step','小步摆手舞','小步摆手舞'),('wave','海浪踏步舞','海浪舞,海浪踏步舞')):
    DEFAULTS['actions'].append({'id':'dafeiyu_dance_'+_suffix,'name':_label,'url':'/static/stage-media/dance-'+_suffix+'.webm',
        'duration':5,'enabled':True,'keywords':_words,'events':[],'match':'contains','trigger_on':'both',
        'cooldown':10,'priority':45,'max_seconds':5.1,'audio':False,'fit':'avatar'})

DEFAULTS['actions'].append({'id':'dafeiyu_heart','name':'比心','url':'/static/stage-media/thanks.webm','duration':5,
    'enabled':True,'keywords':'比心,比个心,爱心,送你一颗心','events':[],'match':'contains','trigger_on':'both',
    'cooldown':10,'priority':50,'max_seconds':5,'audio':False,'fit':'avatar'})

for _direction,_label in (('up','向上走（背面）'),('down','向下走（正面）'),('left','向左走'),('right','向右走')):
    DEFAULTS['actions'].append({'id':'dafeiyu_walk_'+_direction,'name':_label,'url':'/static/stage-media/walk-'+_direction+'.webm',
        'duration':{'up':25/24,'down':50/24,'left':26/24,'right':50/24}[_direction],'enabled':True,'keywords':'','events':[],'match':'contains','trigger_on':'chat',
        'cooldown':0,'priority':5,'max_seconds':5,'audio':False,'fit':'avatar'})

DEFAULTS['actions'].append({'id':'dafeiyu_turn','name':'小步转身','url':'/static/stage-media/turn.webm','duration':6,
    'enabled':True,'keywords':'转身,转个身','events':[],'match':'contains','trigger_on':'both','cooldown':8,
    'priority':6,'max_seconds':7,'audio':False,'fit':'avatar'})



def _merge(a, b):
    from settings_store import overlay
    return overlay(a, b)


def migrate(data):
    data = copy.deepcopy(data or {})
    previous = int(data.get("schema_version", 0))
    data = {k: v for k, v in data.items() if k in DEFAULTS}
    for group in ("tts", "ai", "obs", "stage", "voice"):
        if isinstance(data.get(group), dict):
            data[group] = {k:v for k,v in data[group].items() if k in DEFAULTS[group]}
    if 0 < previous < 4:
        # 旧版本升级沿用云端语音；全新安装保持本地优先（SAPI 离线发声 + 本机模型）
        data.setdefault("tts", {})["backend"] = "api"
        data.setdefault("ai", {})["backend"] = "openai"
    if isinstance(data.get("ai"), dict) and "provider" not in data["ai"]:
        data["ai"]["provider"] = infer_provider(data["ai"].get("openai_base", DEFAULTS["ai"]["openai_base"]))
    cfg = _merge(DEFAULTS, data)
    if previous < 5:
        # Upgrade once: keep edited clips and custom rules, add newly shipped ones.
        seen={a.get('id') for a in cfg.get('actions',[]) if isinstance(a,dict)}
        cfg['actions'] += [copy.deepcopy(a) for a in DEFAULTS['actions'] if a['id'].startswith('dafeiyu_') and a['id'] not in seen]
    if previous < 6:
        seen={a.get('id') for a in cfg.get('actions',[]) if isinstance(a,dict)}
        cfg['actions'] += [copy.deepcopy(a) for a in DEFAULTS['actions'] if a['id'].startswith('dafeiyu_walk_') and a['id'] not in seen]
    if previous < 7 and not any(a.get('id')=='dafeiyu_turn' for a in cfg.get('actions',[])):
        cfg['actions'].append(copy.deepcopy(next(a for a in DEFAULTS['actions'] if a['id']=='dafeiyu_turn')))
    if previous < 9 and cfg['stage'].get('turn_url')=='/static/stage-media/turn-motion.webm':
        cfg['stage']['turn_marks']=copy.deepcopy(DEFAULTS['stage']['turn_marks'])
        cfg['stage']['turn_cycle']=DEFAULTS['stage']['turn_cycle']
    if previous < 9:
        for action in cfg.get('actions',[]):
            if action.get('id')=='dafeiyu_turn' and action.get('url')=='/static/stage-media/turn.webm':
                action['duration']=6
                action['max_seconds']=max(7,float(action.get('max_seconds') or 0))
                if action.get('name')=='原地转身':action['name']='小步转身'
    if previous < 10:
        durations={'up':25/24,'down':50/24,'left':26/24,'right':50/24}
        for action in cfg.get('actions',[]):
            for direction,duration in durations.items():
                if action.get('id')=='dafeiyu_walk_'+direction and action.get('url')=='/static/stage-media/walk-'+direction+'.webm':
                    action['duration']=duration
    if previous < 11:
        builtin_walks = all(a.get('url') == '/static/stage-media/walk-'+a['id'].removeprefix('dafeiyu_walk_')+'.webm'
                            for a in cfg.get('actions', []) if a.get('id', '').startswith('dafeiyu_walk_'))
        builtin_turn = cfg['stage'].get('turn_url') == '/static/stage-media/turn-motion.webm'
        if not data.get('stage', {}).get('gait_manifest'):
            cfg['stage']['gait_manifest'] = DEFAULTS['stage']['gait_manifest'] if builtin_walks and builtin_turn else ''
    if previous < 12 and cfg['stage'].get('gait_manifest') == '/static/stage-media/gait-v2/manifest.json':
        cfg['stage']['gait_manifest'] = DEFAULTS['stage']['gait_manifest']
    if previous < 13 and not any(a.get('id') == 'dafeiyu_heart' for a in cfg.get('actions', [])):
        cfg['actions'].append(copy.deepcopy(next(a for a in DEFAULTS['actions'] if a['id'] == 'dafeiyu_heart')))
    if previous < 14:
        seen={a.get('id') for a in cfg.get('actions',[]) if isinstance(a,dict)}
        cfg['actions'] += [copy.deepcopy(a) for a in DEFAULTS['actions'] if a['id'] in ('dafeiyu_dance_step','dafeiyu_dance_wave') and a['id'] not in seen]
    cfg["schema_version"] = 14
    return cfg


def load():
    from settings_store import read_settings
    result = migrate(read_settings(CONFIG_PATH))
    save(result)
    return result


def save(cfg):
    from settings_store import write_settings
    write_settings(CONFIG_PATH, cfg)


def merge(cfg, patch):
    return _merge(cfg, patch)
