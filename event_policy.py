"""大肥鱼事件接纳与窗口聚合。Copyright (c) 2026 git源宝.

这里只处理数据，不启动网络、音频或任务；运行时由 Pipeline 驱动。
"""
import re
import random
import time
from copy import deepcopy

from events import user_key


def words(value):
    return tuple(filter(None, (part.strip() for part in re.split('[,，;；\n]', str(value or '')))))


class Admission:
    def __init__(self):
        self.cooldowns = {}

    def check(self, event, cfg):
        kind = event['type']
        options = cfg['events'].get(kind, {})
        fixed = event.get('fixed_rule') is not None
        if not options or not (fixed or options.get('enabled')):
            return '该类型未启用'
        filters = cfg['filter']
        identities = {str(event.get('uid', '')), str(event.get('raw_name', ''))}
        if identities.intersection(words(filters.get('ignore_users'))):
            return '忽略名单'
        if (filters.get('ignore_owner') and event.get('owner_uid') and not event.get('test')
                and str(event['owner_uid']) == str(event.get('uid'))):
            return '主播本人'
        searchable = str(event.get('text', '')) + '\n' + str(event.get('raw_name', ''))
        if any(word in searchable for word in words(filters.get('blocklist'))):
            return '屏蔽词'
        if kind == 'danmaku' and not fixed:
            if event.get('emoticon') and options.get('ignore_emoticon'):
                return '表情弹幕'
            triggers = words(options.get('trigger_words'))
            if triggers and not any(word in event.get('text', '') for word in triggers):
                return '未含触发词'
            if not event.get('test') and random.uniform(0, 100) >= float(options.get('probability', 100)):
                return '按概率跳过'
        if kind == 'gift':
            minimum = float(options.get('min_value') or 0)
            if event.get('paid') is False and not options.get('thank_free', True):
                return '免费礼物'
            if minimum and event.get('value_known') is False:
                return '礼物人民币价值未知，无法判断最低金额'
            if event.get('paid') and float(event.get('value') or 0) < minimum:
                return '低于礼物最低金额'
        if event.get('test'):
            return None
        delay = 30 if kind == 'guard' else float(options.get('cooldown_user') or 0)
        if delay <= 0:
            return None
        now = time.monotonic()
        key = (kind, user_key(event), event.get('level'))
        if self.cooldowns.get(key, -1) > now:
            return '冷却中'
        # Expiry-based storage avoids a permanent entry for every visiting account.
        if len(self.cooldowns) >= 2048:
            self.cooldowns = {k: deadline for k, deadline in self.cooldowns.items() if deadline > now}
        self.cooldowns[key] = now + delay
        return None


class EventWindows:
    def __init__(self):
        self.pending = {}

    def add(self, event, seconds):
        kind = event['type']
        if seconds <= 0 or kind not in ('enter', 'follow', 'like', 'gift'):
            return False
        key = ((kind, user_key(event), event.get('gift')) if kind == 'gift'
               else (event.get('platform', 'bilibili'), kind))
        now = time.monotonic()
        batch = self.pending.get(key)
        if batch is None:
            self.pending[key] = dict(ev=deepcopy(event), first=now, deadline=now + seconds,
                                     names=[event.get('name', '')] if kind != 'gift' else None)
        elif kind != 'gift':
            if event['name'] not in batch['names']:
                batch['names'].append(event['name'])
        else:
            target = batch['ev']
            for field in ('num', 'coins'):
                target[field] = (target.get(field) or 0) + (event.get(field) or 0)
            unknown = target.get('value_known') is False or event.get('value_known') is False
            target['value_known'] = not unknown
            target['value'] = None if unknown else round(float(target.get('value') or 0) + float(event.get('value') or 0), 2)
            batch['deadline'] = min(now + seconds, batch['first'] + 3 * seconds)
        return True

    def due(self):
        now = time.monotonic()
        ready = [key for key, batch in self.pending.items() if batch['deadline'] <= now]
        return [self.pending.pop(key) for key in ready]

    @staticmethod
    def finish(batch, cfg):
        event = deepcopy(batch['ev'])
        names = batch.get('names')
        if names:
            count = max(1, int(cfg['events'][event['type']].get('max_names', 3)))
            selected = names[:count]
            event['name'] = '和'.join(selected) if len(selected) <= 2 else '、'.join(selected[:-1]) + '和' + selected[-1]
            if len(names) > count:
                event['name'] += f'等{len(names)}位朋友'
        return event


def fixed_reply(text, rules):
    text = str(text or '').strip()
    for rule in rules:
        if not rule.get('enabled', True) or not str(rule.get('reply', '')).strip():
            continue
        pattern = str(rule.get('keywords', '')).strip()
        if not pattern:
            continue
        mode = rule.get('match', 'contains')
        try:
            hit = bool(re.search(pattern, text)) if mode == 'regex' else (
                text in words(pattern) if mode == 'exact' else any(word in text for word in words(pattern)))
        except re.error:
            hit = False
        if hit:
            return deepcopy(rule)
    return None
