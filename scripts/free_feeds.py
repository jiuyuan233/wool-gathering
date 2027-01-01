"""每日整理时刷新独立的免费权益目录，避免把动态价格当成永久活动。"""
from datetime import date, datetime, timedelta
import re
from urllib.parse import urlsplit

import requests

from dedup import normalize_activity
from utils import BJ_TZ, DATA_DIR, load_json, log, make_id, save_json, today_bj

FEEDS = {
    'TokenMost': 'https://raw.githubusercontent.com/KJAI123/free-ai-tokens/main/deals.json',
    'OpenRouter': 'https://openrouter.ai/api/v1/models',
    'GamerPower': 'https://www.gamerpower.com/api/giveaways',
}
CACHE = DATA_DIR / 'free-feeds'
TYPES = {'free_tier': '免费额度', 'free_model': '免费模型', 'signup_bonus': '新用户福利', 'student': '学生权益'}
EXCLUDE = re.compile(r'纯付费|首充|充值后|已转付费|已停|已结束|已过期|暂停|已下架|付费用户|订阅用户|需订阅|邀请码|邀请专属|会员价资格')


def clean(text):
    return ' '.join(text.replace('**', '').replace('<', '＜').replace('>', '＞').split())


def day(text):
    dt = datetime.fromisoformat(text)
    return (dt.astimezone(BJ_TZ) if dt.tzinfo else dt).date()


def tokenmost(row, today):
    kind = row['type']
    if (kind not in TYPES or row['published'] is not True or row['verify_status'] != 'verified'
            or row.get('gate') not in (None, 'student', 'verify') or row.get('via') == 'invite'
            or row.get('superseded_by') or row.get('archive_reason') or row.get('claim_status')
            or re.search(r'/(invite|referral)/|[?&](invite\w*|ref|aff)=', row['url'], re.I)
            or row.get('quota_paid') or EXCLUDE.search(row['value'])):
        return
    verified = day(row['verified_at'])
    if not today - timedelta(days=30) <= verified <= today:
        return
    end = day(row['deadline']) if row.get('deadline') else None
    if (end and end < today) or (row.get('starts_at') and day(row['starts_at']) > today):
        return
    return dict(title=f"{clean(row['provider'])} · {TYPES[kind]}", value=clean(row['value']),
                description=clean(row.get('rule') or ''), requirements=[f'TokenMost 核验于 {verified}，资格和额度以官网为准'],
                source_url='https://github.com/KJAI123/free-ai-tokens', claim_url=row['url'],
                end_date=str(end) if end else None, tags=['TokenMost', TYPES[kind], 'CC BY 4.0'])


def openrouter(row, today):
    model = row['id']
    pricing = row['pricing']
    if not re.fullmatch(r'[\w.-]+/[\w.-]+:free', model) or any(
            float(pricing[k]) != 0 for k in ('prompt', 'completion')) or float(pricing.get('request', 0)) != 0:
        return
    end = day(row['expiration_date']) if row.get('expiration_date') else None
    if end and end < today:
        return
    return dict(title=f'OpenRouter · {model}', value='文本输入、输出均为零价',
                description='使用带 :free 后缀的模型 ID。受账号速率和供应商可用性限制，额外工具可能计费。',
                source_url=FEEDS['OpenRouter'], claim_url='https://openrouter.ai/' + model,
                end_date=str(end) if end else None, tags=['OpenRouter', '免费模型'])


def gamerpower(row, today):
    if row['type'] not in ('Game', 'DLC') or row['status'] != 'Active' or row['end_date'] == 'N/A':
        return
    start, end = day(row['published_date']), day(row['end_date'])
    if not start <= today <= end or re.search(r'\b(prime gaming|subscription|invite code)\b', row['title'], re.I):
        return
    kind = '游戏本体' if row['type'] == 'Game' else 'DLC / 礼包'
    if re.search(r'\brequires? \d+ ARP\b|\bsubscription required\b', row['description'], re.I):
        return
    return dict(title=clean(row['title']).removesuffix(' Giveaway'), value=f"{kind} · {row['platforms']}",
                description=clean(row['description']), start_date=str(start), end_date=str(end),
                requirements=['日期沿用 GamerPower 公告，截止时间和地区限制以商店为准。DLC 可能需要本体。'],
                source_url=row['gamerpower_url'], claim_url=row['open_giveaway_url'], tags=['GamerPower', kind])


PARSERS = {'TokenMost': tokenmost, 'OpenRouter': openrouter, 'GamerPower': gamerpower}


def parse_feed(name, payload, today):
    rows = payload['data'] if name == 'OpenRouter' else payload
    if not isinstance(rows, list):
        raise ValueError('缺少活动列表')
    result = {}
    for row in rows:
        try:
            raw = PARSERS[name](row, today)
            if not raw:
                continue
            url = raw['claim_url']
            if not all(urlsplit(u).scheme == 'https' and urlsplit(u).hostname and not re.search(r'[\s<>|()\\]', u)
                       for u in (url, raw['source_url'])):
                continue
            raw['id'] = make_id(name, str(row['id']))
            raw['discovered_at'] = today.isoformat()
            act = normalize_activity(raw, 'games' if name == 'GamerPower' else 'ai')
            if act:
                act['last_seen'] = today.isoformat()
                result[act['id']] = act
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            continue
    return list(result.values())


def refresh_feeds():
    today = today_bj()
    for name, url in FEEDS.items():
        path = CACHE / f'{name}.json'
        try:
            response = requests.get(url, timeout=20)
            response.raise_for_status()
            rows = parse_feed(name, response.json(), today)
            if not rows:
                raise ValueError('未解析到有效条目')
        except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
            log(f'[{name}] 刷新失败，最多沿用 3 天内的快照：{exc}', level='WARN')
            continue
        first_seen = {a['id']: a['discovered_at'] for a in load_json(path) or []}
        for a in rows:
            a['discovered_at'] = first_seen.get(a['id'], a['discovered_at'])
        save_json(path, rows)
        log(f'[{name}] 有效免费条目 {len(rows)} 条')


def game_key(title):
    platform = re.search(r'epic|itch\.?io|steam|gog', title, re.I)
    if not platform:
        return None
    title = re.sub(r'^\[.*?\]|^(?:Epic 免费游戏|GOG 免费|Steam 限免)[:：]|（限免）|\((Epic Games|itch\.?io|Steam|GOG)\)', '', title, flags=re.I)
    return platform.group().lower().replace('.', ''), re.sub(r'[\W_]', '', title.lower())


def current_offers(existing, today: date):
    games = {game_key(a['title']) for a in existing if a['category'] == 'games' and a['status'] == 'active'}
    seen = {(a.get('claim_url'), a.get('value')) for a in existing if a['status'] == 'active'}
    for name in FEEDS:
        for a in load_json(CACHE / f'{name}.json') or []:
            if day(a['last_seen']) < today - timedelta(days=3) or (a['end_date'] and day(a['end_date']) < today):
                continue
            key = game_key(a['title']) if a['category'] == 'games' else None
            pair = a['claim_url'], a['value']
            if pair in seen or (key and key in games):
                continue
            seen.add(pair)
            if key:
                games.add(key)
            yield dict(a, free_feed=name)
