#!/usr/bin/env python3
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

NOW = int(os.environ.get('RECORDER_NOW_MS') or time.time() * 1000)
IG = os.environ.get('IG_API_BASE') or 'https://graph.instagram.com/'
TT = os.environ.get('TT_API_BASE') or 'https://open.tiktokapis.com/v2/'
HOUR = 3_600_000
DAY = 24 * HOUR
KEEP_FULL = 7 * DAY
IG_CALLS = 30
IG_PAGES = 4
TT_PAGES = 25
POINTS_MAX = 400
IG_METRICS = ['views', 'reach', 'likes', 'comments', 'shares', 'saved']
IG_REEL = IG_METRICS + ['ig_reels_avg_watch_time']
TT_FIELDS = 'id,title,video_description,create_time,cover_image_url,share_url,duration,view_count,like_count,comment_count,share_count'


class ApiError(Exception):
    def __init__(self, message, auth=False):
        super().__init__(message)
        self.auth = auth


def clean(text):
    text = re.sub(r'(access_token|refresh_token|client_secret|code)=[^&\s"]+', r'\1=...', str(text))
    return re.sub(r'(IG[A-Za-z0-9]{2,}[\w.-]{16,}|act\.[\w!.%-]+|rft\.[\w!.%-]+)', '...', text)[:240]


def call(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')
        try:
            err = json.loads(raw).get('error')
        except ValueError:
            err = None
        info = err if isinstance(err, dict) else {}
        message = info.get('message') or (err if isinstance(err, str) else raw) or f'HTTP {e.code}'
        auth = e.code == 401 or info.get('code') in (190, 'access_token_invalid', 'scope_not_authorized')
        raise ApiError(clean(f'{e.code}: {message}'), auth) from None
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ApiError(clean(e)) from None


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def write(path, obj):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)


def keys(secret, salt):
    master = hashlib.pbkdf2_hmac('sha256', secret.encode(), salt, 200_000, 64)
    return master[:32], master[32:]


def stream(key, n):
    out = bytearray()
    i = 0
    while len(out) < n:
        out += hmac.new(key, i.to_bytes(8, 'big'), hashlib.sha256).digest()
        i += 1
    return bytes(out[:n])


def seal(secret, obj):
    salt = secrets.token_bytes(16)
    enc, mac = keys(secret, salt)
    raw = json.dumps(obj).encode()
    body = bytes(a ^ b for a, b in zip(raw, stream(enc, len(raw))))
    tag = hmac.new(mac, salt + body, hashlib.sha256).digest()
    return base64.b64encode(salt + tag + body).decode()


def unseal(secret, text):
    blob = base64.b64decode(text)
    salt, tag, body = blob[:16], blob[16:48], blob[48:]
    enc, mac = keys(secret, salt)
    if not hmac.compare_digest(tag, hmac.new(mac, salt + body, hashlib.sha256).digest()):
        return None
    return json.loads(bytes(a ^ b for a, b in zip(body, stream(enc, len(body)))))


def num(x):
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def handle(x):
    return str(x or '').strip().lstrip('@').lower()


def pull_instagram(tok, old):
    if NOW - tok.get('refreshed', 0) > 7 * DAY:
        try:
            r = call(IG + 'refresh_access_token?' + urllib.parse.urlencode({'grant_type': 'ig_refresh_token', 'access_token': tok['token']}))
            if r.get('access_token'):
                tok['token'], tok['refreshed'] = r['access_token'], NOW
        except ApiError as e:
            if e.auth:
                raise
            tok['refreshed'] = NOW - 6 * DAY
    auth = {'access_token': tok['token']}
    me = call(IG + 'me?' + urllib.parse.urlencode({'fields': 'user_id,username,name,profile_picture_url,followers_count,media_count', **auth}))
    known = {v['id']: v for v in old.get('videos') or []}
    url = IG + 'me/media?' + urllib.parse.urlencode({'fields': 'id,caption,media_type,media_product_type,permalink,thumbnail_url,media_url,timestamp,like_count,comments_count', 'limit': 50, **auth})
    seen = []
    for _ in range(IG_PAGES):
        r = call(url)
        for m in r.get('data') or []:
            v = dict(known.get(m['id']) or {'id': m['id']})
            v.update(title=(m.get('caption') or '').strip()[:300], url=m.get('permalink'),
                     thumb=m.get('thumbnail_url') or (m.get('media_url') if m.get('media_type') != 'VIDEO' else None),
                     t=int(datetime.fromisoformat(m['timestamp'].replace('Z', '+00:00').replace('+0000', '+00:00')).timestamp() * 1000),
                     kind=m.get('media_product_type') or m.get('media_type'))
            for field, name in (('like_count', 'likes'), ('comments_count', 'comments')):
                if num(m.get(field)) is not None:
                    v[name] = num(m[field])
            seen.append(v)
        url = (r.get('paging') or {}).get('next')
        if not url:
            break
    fresh = {v['id'] for v in seen}
    videos = seen + [v for v in old.get('videos') or [] if v['id'] not in fresh]
    due = sorted(seen, key=lambda v: (v.get('checked', 0) > 0, v.get('checked', 0) + (HOUR if NOW - v['t'] > 3 * DAY else 0) + (6 * HOUR if NOW - v['t'] > 30 * DAY else 0)))
    problem = None
    for v in due[:IG_CALLS]:
        try:
            wanted = IG_REEL if v.get('kind') == 'REELS' else IG_METRICS
            r = call(f"{IG}{v['id']}/insights?" + urllib.parse.urlencode({'metric': ','.join(wanted), **auth}))
        except ApiError as e:
            problem = problem or e
            if e.auth:
                break
            continue
        for m in r.get('data') or []:
            val = ((m.get('values') or [{}])[0]).get('value')
            val = num(val) if val is not None else num((m.get('total_value') or {}).get('value'))
            if val is None:
                continue
            name = {'saved': 'saves', 'ig_reels_avg_watch_time': 'watch'}.get(m.get('name'), m.get('name'))
            v[name] = round(val / 1000, 1) if name == 'watch' else val
        v['checked'] = NOW
    return {'id': str(me.get('user_id') or me.get('id')), 'handle': handle(me.get('username')), 'name': me.get('name') or me.get('username'),
            'avatar': me.get('profile_picture_url'), 'followers': num(me.get('followers_count')), 'uploads': num(me.get('media_count')), 'videos': videos}, problem


def pull_tiktok(tok, old):
    if NOW > tok.get('expires', 0) - 2 * HOUR or not tok.get('access'):
        body = urllib.parse.urlencode({'client_key': tok['client_key'], 'client_secret': tok['client_secret'], 'grant_type': 'refresh_token', 'refresh_token': tok['refresh']}).encode()
        r = call(TT + 'oauth/token/', body, {'Content-Type': 'application/x-www-form-urlencoded'})
        if not r.get('access_token'):
            raise ApiError(clean(r.get('error_description') or r.get('error') or 'TikTok gave no access token'), True)
        tok['access'], tok['expires'] = r['access_token'], NOW + int(r.get('expires_in') or 86400) * 1000
        tok['refresh'] = r.get('refresh_token') or tok['refresh']
    auth = {'Authorization': 'Bearer ' + tok['access']}
    me = (call(TT + 'user/info/?fields=open_id,display_name,avatar_url,username,follower_count,likes_count,video_count', None, auth).get('data') or {}).get('user') or {}
    known = {v['id']: v for v in old.get('videos') or []}
    seen, cursor = [], None
    for _ in range(TT_PAGES):
        body = {'max_count': 20}
        if cursor:
            body['cursor'] = cursor
        r = (call(TT + 'video/list/?fields=' + TT_FIELDS, json.dumps(body).encode(), {**auth, 'Content-Type': 'application/json'}).get('data')) or {}
        for m in r.get('videos') or []:
            v = dict(known.get(m['id']) or {'id': m['id']})
            v.update(title=(m.get('title') or m.get('video_description') or '').strip()[:300], url=m.get('share_url'), thumb=m.get('cover_image_url'),
                     t=int(m.get('create_time') or 0) * 1000, checked=NOW)
            for field, name in (('view_count', 'views'), ('like_count', 'likes'), ('comment_count', 'comments'), ('share_count', 'shares')):
                if num(m.get(field)) is not None:
                    v[name] = num(m[field])
            seen.append(v)
        cursor = r.get('cursor')
        if not r.get('has_more') or not cursor:
            break
    fresh = {v['id'] for v in seen}
    return {'id': me.get('open_id'), 'handle': handle(me.get('username')) or tok.get('handle'), 'name': me.get('display_name'), 'avatar': me.get('avatar_url'),
            'followers': num(me.get('follower_count')), 'uploads': num(me.get('video_count')),
            'videos': seen + [v for v in old.get('videos') or [] if v['id'] not in fresh]}, None


def thin(points):
    out, slot = [], None
    for p in points:
        if NOW - p[0] <= KEEP_FULL:
            out.append(p)
            continue
        s = p[0] // HOUR
        if s != slot:
            out.append(p)
            slot = s
    return out


def merge(platform, got, old):
    vh = old.get('vh') or {}
    for v in got['videos']:
        if v.get('views') is None or v.get('checked') != NOW:
            continue
        pts = vh.setdefault(v['id'], [])
        if not pts or pts[-1][1] != v['views'] or NOW - pts[-1][0] >= 6 * HOUR:
            pts.append([NOW, v['views']])
        if len(pts) > POINTS_MAX:
            del pts[1::2]
    total = lambda k: sum(v.get(k) or 0 for v in got['videos'])
    stats = {'views': total('views'), 'followers': got['followers'], 'likes': total('likes'), 'comments': total('comments'), 'shares': total('shares'), 'uploads': got['uploads'] or len(got['videos'])}
    if platform == 'instagram':
        stats['saves'] = total('saves')
    counted = all(v.get('views') is not None for v in got['videos']) or bool(old.get('samples'))
    samples = thin((old.get('samples') or []) + ([] if not counted else [[NOW, stats['views'], stats['followers'], stats['likes'], stats['comments'], stats['shares']]]))
    return {'v': 1, 'platform': platform, **{k: got[k] for k in ('id', 'handle', 'name', 'avatar')}, 'updated': NOW, 'stats': stats, 'samples': samples,
            'videos': sorted(got['videos'], key=lambda v: -(v.get('t') or 0)), 'vh': vh}


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: social.py path/to/store')
    store = sys.argv[1]
    secret = (os.environ.get('HUB_TOKENS') or '').strip()
    brands = load(os.environ.get('BRANDS_FILE') or 'brands.json').get('brands') or []
    index_path = os.path.join(store, 'social.json')
    vault_path = os.path.join(store, 'social.tokens')
    previous = {(a['platform'], a['handle']): a for a in load(index_path).get('accounts') or []}
    tokens = []
    if secret:
        try:
            tokens = json.loads(secret)['accounts']
        except (ValueError, KeyError, TypeError):
            print("::error::The HUB_TOKENS secret isn't the text Channel Hub gave you. Copy it again from Setup.")
        if os.path.exists(vault_path):
            try:
                with open(vault_path, encoding='utf-8') as f:
                    kept = unseal(secret, f.read())
            except ValueError:
                kept = None
            if kept:
                tokens = kept
    accounts = {}
    for tok in tokens:
        platform, name = tok.get('platform'), handle(tok.get('handle'))
        pull = {'instagram': pull_instagram, 'tiktok': pull_tiktok}.get(platform)
        if not pull or not name:
            continue
        path = os.path.join(store, 'social', f"{platform}-{re.sub(r'[^a-z0-9._-]', '_', name)}.json")
        entry = {'platform': platform, 'handle': name, 'file': os.path.relpath(path, store).replace(os.sep, '/')}
        try:
            old = load(path)
            got, problem = pull(tok, old)
            data = merge(platform, got, old)
            write(path, data)
            entry.update(name=data['name'], avatar=data['avatar'], updated=NOW, stats=data['stats'], error=str(problem) if problem else None)
            print(f"{platform} @{name}: {data['stats']['views']} views, {len(data['videos'])} videos")
        except (ApiError, KeyError, ValueError, TypeError) as e:
            entry = {**previous.get((platform, name), {}), **entry, 'error': ('Reconnect this account in Channel Hub. ' if getattr(e, 'auth', False) else '') + clean(e)}
            print(f'::warning::{platform} @{name}: {clean(e)}')
        accounts[(platform, name)] = entry
    for k, a in previous.items():
        accounts.setdefault(k, a)
    if tokens:
        with open(vault_path, 'w', encoding='utf-8') as f:
            f.write(seal(secret, tokens))
    write(index_path, {'v': 1, 'updated': NOW, 'brands': brands, 'accounts': list(accounts.values())})


if __name__ == '__main__':
    main()
