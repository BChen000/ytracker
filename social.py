#!/usr/bin/env python3
import base64
import gzip
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone


def env(name, default):
    return (os.environ.get(name) or default).strip()


NOW = int(env('RECORDER_NOW_MS', '0')) or int(time.time() * 1000)
GRAPH = env('IG_API_BASE', 'https://graph.facebook.com/')
TT = env('TT_API_BASE', 'https://open.tiktokapis.com/v2/')
MCP = env('TT_MCP_URL', 'https://business-api.tiktok.com/open_mcp/tt-ads-mcp-organic-social')
YTA = env('YT_ANALYTICS_BASE', 'https://youtubeanalytics.googleapis.com/v2/') + 'reports?'
GOOGLE = env('YT_TOKEN_URL', 'https://oauth2.googleapis.com/token')
YT = env('YT_API_BASE', 'https://www.googleapis.com/youtube/v3/')
XAPI = env('X_API_BASE', 'https://api.x.com/2/')
HOUR = 3_600_000
DAY = 24 * HOUR
MARKS = [HOUR * h for h in (1, 6, 24, 72, 168, 336, 720)]
KEEP_FULL = 7 * DAY
TRIES = 4
META_PAGES = 40
TT_PAGES = 40
PACE = {'hourly_days': 3, 'six_hour_days': 14, 'daily_days': 60, 'account_hours': 6, 'meta_posts_per_run': 40, 'youtube_details_per_run': 60, 'x_dollars_per_month': 3}
try:
    with open(env('COLLECT_FILE', 'collect.json'), encoding='utf-8') as f:
        PACE.update({k: v for k, v in json.load(f).items() if k in PACE and isinstance(v, (int, float)) and v > 0})
except (FileNotFoundError, ValueError):
    pass
ACCOUNT = PACE['account_hours'] * HOUR
META_CALLS, YT_DETAIL = int(PACE['meta_posts_per_run']), int(PACE['youtube_details_per_run'])
POINTS_MAX = 400
RAW = []
IG_MEDIA = ['views', 'reach', 'likes', 'comments', 'shares', 'saved', 'reposts', 'total_interactions']
IG_REEL = IG_MEDIA + ['ig_reels_avg_watch_time', 'ig_reels_video_view_total_time', 'reels_skip_rate']
IG_DAY = ['views', 'reach', 'accounts_engaged', 'total_interactions', 'likes', 'comments', 'shares', 'saves', 'replies', 'reposts', 'profile_links_taps', 'follows_and_unfollows']
IG_NAMES = {'saved': 'saves', 'total_interactions': 'interactions', 'ig_reels_avg_watch_time': 'avg_watch_s', 'ig_reels_video_view_total_time': 'total_watch_s', 'reels_skip_rate': 'skip_pct'}
FB_REEL = ['blue_reels_play_count', 'fb_reels_replay_count', 'fb_reels_total_plays', 'post_impressions_unique', 'post_video_avg_time_watched', 'post_video_view_time', 'post_video_followers',
           'post_video_likes_by_reaction_type', 'post_video_social_actions', 'post_video_retention_graph', 'creator_monetization_qualified_views', 'total_video_ad_break_earnings', 'total_video_ad_break_ad_cpm']
FB_NAMES = {'blue_reels_play_count': 'views', 'fb_reels_replay_count': 'replays', 'fb_reels_total_plays': 'plays_with_replays', 'post_impressions_unique': 'reach', 'post_video_avg_time_watched': 'avg_watch_s',
            'post_video_view_time': 'total_watch_s', 'post_video_followers': 'follows', 'creator_monetization_qualified_views': 'qualified_views', 'total_video_ad_break_earnings': 'earnings', 'total_video_ad_break_ad_cpm': 'cpm'}
TT_DISPLAY = 'id,title,video_description,create_time,cover_image_url,share_url,duration,view_count,like_count,comment_count,share_count'
TT_BASIC = ['item_id', 'media_type', 'create_time', 'caption', 'share_url', 'thumbnail_url', 'video_duration', 'video_views', 'likes', 'comments', 'shares', 'favorites', 'reach']
TT_DEEP = ['total_time_watched', 'average_time_watched', 'full_video_watched_rate', 'new_followers', 'profile_views', 'video_view_retention', 'engagement_likes', 'impression_sources', 'audience_genders',
           'audience_countries', 'audience_cities', 'audience_types']
TT_NAMES = {'video_views': 'views', 'favorites': 'saves', 'total_time_watched': 'total_watch_s', 'average_time_watched': 'avg_watch_s', 'full_video_watched_rate': 'completion_pct', 'new_followers': 'follows',
            'profile_views': 'profile_visits', 'likes': 'likes', 'comments': 'comments', 'shares': 'shares', 'reach': 'reach'}
TT_DAY = ['followers_count', 'video_views', 'unique_video_views', 'profile_views', 'likes', 'comments', 'shares', 'daily_total_followers', 'daily_new_followers', 'daily_lost_followers', 'engaged_audience', 'audience_activity']
TT_WHO = ['username', 'display_name', 'profile_image', 'followers_count', 'total_likes', 'videos_count', 'has_advanced_access', 'audience_ages', 'audience_genders', 'audience_countries', 'audience_cities']
YT_VIDEO = ['views', 'engagedViews', 'estimatedMinutesWatched', 'averageViewDuration', 'averageViewPercentage', 'likes', 'comments', 'shares', 'subscribersGained', 'subscribersLost', 'videosAddedToPlaylists']
YT_NAMES = {'engagedViews': 'engaged_views', 'estimatedMinutesWatched': 'total_watch_s', 'averageViewDuration': 'avg_watch_s', 'averageViewPercentage': 'avg_watch_pct', 'subscribersGained': 'follows',
            'subscribersLost': 'unfollows', 'videosAddedToPlaylists': 'playlist_adds'}
YT_PAID = {'estimatedRevenue': 'earnings', 'cpm': 'cpm', 'monetizedPlaybacks': 'monetized'}
YT_PAY = list(YT_PAID)
X_POST, X_MEDIA, X_PROFILE = .001, .005, .01
X_MARKS = (7, 14, 30)
X_LOOK = {'exclude': 'replies,retweets', 'max_results': 100}
X_TEXT = 'attachments,created_at,public_metrics,text'
X_CLIP = {'expansions': 'attachments.media_keys', 'media.fields': 'duration_ms,preview_image_url,public_metrics,type'}
X_OWN = ',non_public_metrics,organic_metrics'
X_WHO = 'name,profile_image_url,public_metrics,username'
YT_MONEY = ['estimatedRevenue', 'estimatedAdRevenue', 'grossRevenue', 'cpm', 'playbackBasedCpm', 'monetizedPlaybacks', 'adImpressions']


class ApiError(Exception):
    def __init__(self, message, code=0, auth=False, early=False, limit=False, retry=False, wait=0, denied=False):
        super().__init__(message)
        self.code, self.auth, self.early, self.limit, self.retry, self.wait, self.denied = code, auth, early, limit, retry, wait, denied


def clean(text, most=240):
    text = re.sub(r'(access_token|refresh_token|client_secret|code|key)=[^&\s"]+', r'\1=...', str(text))
    return re.sub(r'(EAA[\w-]{12,}|AIza[\w-]{20,}|ya29\.[\w.-]+|1//[\w-]{12,}|act\.[\w!.%-]+|rft\.[\w!.%-]+|eyJ[\w.-]{20,})', '...', text)[:most]


def once(url, data, headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers or {}), timeout=40) as r:
            raw = r.read().decode('utf-8', 'replace')
            if 'event-stream' in (r.headers.get('Content-Type') or ''):
                raw = [x[5:].strip() for x in raw.splitlines() if x.startswith('data:')][-1]
            return json.loads(raw or '{}')
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}
        err = body.get('error') if isinstance(body, dict) else None
        info = err if isinstance(err, dict) else {}
        message = info.get('message') or (isinstance(body, dict) and (body.get('error_description') or body.get('message') or body.get('detail') or body.get('title'))) or (err if isinstance(err, str) else '') or re.sub(r'<[^>]+>', ' ', raw)[:120] or 'no answer'
        kind = info.get('code')
        limit = e.code == 429 or kind in (4, 17, 32, 613, 'rate_limit_exceeded') or 'quota' in str(message).lower()
        auth = e.code == 401 or kind in (190, 'access_token_invalid', 'scope_not_authorized') or err in ('invalid_grant', 'invalid_client')
        early = info.get('error_subcode') == 2108006 or 'posted before' in str(info.get('error_user_title')).lower()
        try:
            wait = float(e.headers.get('Retry-After') or 0)
        except ValueError:
            wait = 0
        raise ApiError(clean(f'{e.code}: {message}'), e.code, auth, early, limit, e.code >= 500 or kind in (1, 2) or (limit and 0 < wait <= 30) or (e.code == 403 and raw.lstrip().startswith('<')), wait, isinstance(kind, int) and (kind in (3, 10) or 200 <= kind < 300) and 'permission' in str(message).lower()) from None
    except (urllib.error.URLError, OSError, ValueError, IndexError) as e:
        raise ApiError(clean(e), retry=True) from None


def call(url, data=None, headers=None):
    pause = 1
    for turn in range(TRIES):
        try:
            return once(url, data, headers)
        except ApiError as e:
            if turn == TRIES - 1 or not e.retry:
                raise
            time.sleep(min(e.wait or pause, 30))
            pause *= 3


def form(url, **fields):
    return call(url, urllib.parse.urlencode(fields).encode(), {'Content-Type': 'application/x-www-form-urlencoded'})


def q(**fields):
    return urllib.parse.urlencode(fields)


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def write(path, obj):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    blob = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode()
    with open(path + '.tmp', 'wb') as f:
        f.write(blob)
    os.replace(path + '.tmp', path)


def cipher(key, iv, raw):
    return subprocess.run(['openssl', 'enc', '-aes-256-ctr', '-K', key.hex(), '-iv', iv.hex()], input=raw, capture_output=True, check=True).stdout


def halves(secret):
    return [hmac.new(secret.encode(), part, hashlib.sha256).digest() for part in (b'lock', b'check')]


def lock(secret, raw):
    enc, mac = halves(secret)
    iv = secrets.token_bytes(8) + bytes(8)
    body = iv + cipher(enc, iv, gzip.compress(raw, 6))
    return hmac.new(mac, body, hashlib.sha256).digest() + body


def unlock(secret, blob):
    enc, mac = halves(secret)
    if len(blob) < 48 or not hmac.compare_digest(blob[:32], hmac.new(mac, blob[32:], hashlib.sha256).digest()):
        return None
    return gzip.decompress(cipher(enc, blob[32:48], blob[48:]))


def num(x):
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return x
    try:
        v = float(x)
        return int(v) if v.is_integer() else v
    except (TypeError, ValueError):
        return None


def handle(x):
    return str(x or '').strip().lstrip('@').lower()


def when(text):
    if not text:
        return 0
    if str(text).isdigit():
        return int(text) * 1000
    return int(datetime.fromisoformat(re.sub(r'([+-]\d\d)(\d\d)$', r'\1:\2', str(text).replace('Z', '+00:00'))).timestamp() * 1000)


def day(offset=0):
    return (datetime.fromtimestamp(NOW / 1000, timezone.utc) + timedelta(days=offset)).strftime('%Y-%m-%d')


def raw(platform, what, body):
    text = json.dumps(body, ensure_ascii=False, separators=(',', ':'))
    RAW.append({'t': NOW, 'p': platform, 'q': what, 'r': json.loads(re.sub(r'(access_token|appsecret_proof)=[^&"\\]+', r'\1=...', text))})


def pace(age):
    return HOUR if age < PACE['hourly_days'] * DAY else 6 * HOUR if age < PACE['six_hour_days'] * DAY else DAY if age < PACE['daily_days'] * DAY else 7 * DAY


def crossed(last, born):
    return any(last < born + m <= NOW for m in MARKS)


def due(rec, born):
    last = rec.get('at') or 0
    return not last or crossed(last, born) or NOW - last >= pace(NOW - born)


def note(platform, ident, rec, born, body):
    last = rec.get('raw') or 0
    if not last or crossed(last, born) or NOW - last >= (DAY if NOW - born < 14 * DAY else 7 * DAY):
        raw(platform, ident, body)
        rec['raw'] = NOW


def keep(rec, born, values, why, curves=None):
    snaps = rec.setdefault('snaps', [])
    if values and due(rec, born):
        snaps.append([NOW, values])
        rec['at'] = NOW
        good, seen = [], set()
        for i, s in enumerate(snaps):
            slot = [m for m in MARKS if s[0] >= born + m and not any(x[0] >= born + m for x in snaps[:i])]
            old = NOW - s[0]
            stamp = (1, s[0] // HOUR) if old < 3 * DAY else (2, s[0] // DAY) if old < 14 * DAY else (3, s[0] // (7 * DAY))
            if slot or i == len(snaps) - 1 or stamp not in seen:
                good.append(s)
                seen.add(stamp)
        rec['snaps'] = good
    rec['why'] = why
    for name, points in (curves or {}).items():
        if points:
            box = rec.setdefault('curves', {}).setdefault(name, [])
            if not box or any(box[-1][0] < born + m <= NOW for m in MARKS[2:]):
                box.append([NOW, points])
            else:
                box[-1] = [NOW, points]


def meta(url, names, auth, skip):
    ask = [n for n in names if (skip.get(n) or [0])[0] < NOW]
    out = {}

    def take(r):
        for m in r.get('data') or []:
            v = ((m.get('values') or [{}])[0]).get('value') if m.get('values') else (m.get('total_value') or {}).get('value')
            if v is not None:
                out[m.get('name')] = v
    if not ask:
        return out
    try:
        r = call(url + q(metric=','.join(ask), **auth))
        take(r)
        return out
    except ApiError as e:
        if e.auth or e.early or e.limit or e.retry:
            raise
    refused = {}
    for n in ask:
        try:
            take(call(url + q(metric=n, **auth)))
        except ApiError as e:
            if e.auth or e.limit:
                raise
            (refused if e.denied else skip)[n] = [NOW + 7 * DAY, str(e)[:160]]
            if len(refused) > 2 and not out:
                raise
    skip.update(refused)
    return out


def reasons(asked, got, skip, born, delay, names):
    return {names.get(n, n): ['unsupported', skip[n][1]] if (skip.get(n) or [0])[0] > NOW else ['delayed' if NOW - born < delay else 'missing', ''] for n in asked if n not in got}


def pull_instagram(tok, old, P):
    auth = {'access_token': tok['token']}
    base = GRAPH + str(tok['id'])
    me = call(base + '?' + q(fields='username,name,profile_picture_url,followers_count,media_count', **auth))
    same(tok, me.get('username'))
    known = {v['id']: v for v in old.get('videos') or []}
    url, seen = base + '/media?' + q(fields='id,caption,media_type,permalink,thumbnail_url,media_url,timestamp,like_count,comments_count', limit=50, **auth), []
    full = NOW - (P.get('sweep') or 0) >= DAY
    for _ in range(META_PAGES if full else 1):
        r = call(url)
        for m in r.get('data') or []:
            v = dict(known.get(m['id']) or {'id': m['id']})
            v.update(title=(m.get('caption') or '').strip()[:2200], url=m.get('permalink'), thumb=m.get('thumbnail_url') or (m.get('media_url') if m.get('media_type') != 'VIDEO' else None),
                     t=when(m.get('timestamp')), kind=m.get('media_type'))
            for field, name in (('like_count', 'likes'), ('comments_count', 'comments')):
                if num(m.get(field)) is not None:
                    v[name] = num(m[field])
            seen.append(v)
        url = (r.get('paging') or {}).get('next')
        if not url:
            break
    if not url:
        P['sweep'] = NOW
    skip, problem = P.setdefault('skip', {}), None
    order = sorted(seen, key=lambda v: (NOW - v['t'] > 3 * DAY and not due(P['posts'].get(v['id']) or {}, v['t']), v.get('checked', 0)))
    for v in order[:META_CALLS]:
        rec = P['posts'].setdefault(v['id'], {})
        if NOW - v['t'] > 3 * DAY and not due(rec, v['t']):
            break
        names = IG_REEL if v['kind'] == 'VIDEO' else IG_MEDIA
        try:
            got = meta(f"{GRAPH}{v['id']}/insights?", names, auth, skip.setdefault(v['kind'], {}))
        except ApiError as e:
            if e.early:
                v['checked'] = NOW
                rec.update(at=NOW, why={IG_NAMES.get(n, n): ['restricted', 'Posted before this became a professional account'] for n in names})
                continue
            problem = problem or e
            if e.auth or e.limit or e.denied:
                break
            continue
        fine = {IG_NAMES.get(n, n): round(x / 1000, 2) if n.startswith('ig_reels') else x for n, x in got.items() if num(x) is not None}
        for name in ('views', 'likes', 'comments', 'shares', 'saves'):
            if fine.get(name) is not None:
                v[name] = fine[name]
        v['checked'] = NOW
        note('instagram', v['id'], rec, v['t'], got)
        keep(rec, v['t'], fine, reasons(names, got, skip[v['kind']], v['t'], 2 * DAY, IG_NAMES))
    if NOW - (P.get('daily_at') or 0) >= ACCOUNT and not (problem and problem.denied):
        try:
            instagram_days(base, auth, P, num(me.get('followers_count')) or 0)
        except ApiError as e:
            problem = problem or e
    unread(seen, problem)
    return who(me.get('username'), me.get('name'), me.get('profile_picture_url'), me.get('followers_count'), me.get('media_count'), tok['id'], rest(seen, old, not url)), problem


def instagram_days(base, auth, P, followers):
    days, skip = P.setdefault('days', {}), P.setdefault('skip', {}).setdefault('ACCOUNT', {})
    todo = [d for d in (day(-n) for n in range(1, 90)) if d not in days][:15]
    todo += [d for d in (day(-1), day(-2)) if d not in todo]
    for d in todo:
        start = when(d + 'T00:00:00+00:00') // 1000
        got = meta(f'{base}/insights?', IG_DAY, {'period': 'day', 'metric_type': 'total_value', 'since': start, 'until': start + 86_400, **auth}, skip)
        days[d] = {**{IG_NAMES.get(n, n): v for n, v in got.items() if num(v) is not None}, 'at': NOW}
        raw('instagram', 'day ' + d, got)
    parts = P.setdefault('parts', {})
    for name, metric, cut in (('views_by_follower', 'views', 'follow_type'), ('views_by_type', 'views', 'media_product_type'), ('follows', 'follows_and_unfollows', 'follow_type')):
        ig_split(base, auth, parts, name, metric, cut, {'period': 'day', 'since': NOW // 1000 - 28 * 86_400, 'until': NOW // 1000})
    if followers >= 100:
        for metric in ('follower_demographics', 'engaged_audience_demographics'):
            for cut in ('age', 'gender', 'country', 'city'):
                ig_split(base, auth, parts, f'{metric}_{cut}', metric, cut, {'period': 'lifetime', 'timeframe': 'this_month'})
        try:
            r = call(f'{base}/insights?' + q(metric='online_followers', period='lifetime', **auth))
            parts['active_hours'] = [NOW, ((r.get('data') or [{}])[0].get('values') or [{}])[-1].get('value') or {}]
        except ApiError as e:
            parts['active_hours'] = [NOW, None, str(e)]
    else:
        parts['follower_demographics'] = [NOW, None, 'Instagram shows this from 100 followers']
    P['daily_at'] = NOW


def ig_split(base, auth, parts, name, metric, cut, span):
    try:
        r = call(f'{base}/insights?' + q(metric=metric, breakdown=cut, metric_type='total_value', **span, **auth))
        rows = [x for d in r.get('data') or [] for b in (d.get('total_value') or {}).get('breakdowns') or [] for x in b.get('results') or []]
        parts[name] = [NOW, {' '.join(x.get('dimension_values') or []): x.get('value') for x in rows}]
        raw('instagram', name, r)
    except ApiError as e:
        if e.auth or e.limit:
            raise
        parts[name] = [NOW, None, str(e)]


def pull_facebook(tok, old, P):
    page = call(GRAPH + str(tok['id']) + '?' + q(fields='id,name,username,followers_count,access_token,picture{url}', access_token=tok['token']))
    if str(page.get('id') or tok['id']) != str(tok['id']):
        raise ApiError('This connection belongs to a different Facebook Page, so nothing was recorded.', auth=True)
    auth = {'access_token': page.get('access_token') or tok['token']}
    known = {v['id']: v for v in old.get('videos') or []}
    url, seen = GRAPH + str(tok['id']) + '/video_reels?' + q(fields='id,description,created_time,length,permalink_url,likes.limit(0).summary(true),comments.limit(0).summary(true)', limit=50, **auth), []
    for _ in range(META_PAGES if NOW - (P.get('sweep') or 0) >= DAY else 1):
        r = call(url)
        for m in r.get('data') or []:
            v = dict(known.get(m['id']) or {'id': m['id']})
            link = m.get('permalink_url') or ''
            v.update(title=(m.get('description') or '').strip()[:2200], url='https://www.facebook.com' + link if link.startswith('/') else link, t=when(m.get('created_time')), dur=num(m.get('length')), kind='REEL')
            for field in ('likes', 'comments'):
                n = num(((m.get(field) or {}).get('summary') or {}).get('total_count'))
                if n is not None:
                    v[field] = n
            seen.append(v)
        url = (r.get('paging') or {}).get('next')
        if not url:
            break
    if not url:
        P['sweep'] = NOW
    skip, problem = P.setdefault('skip', {}).setdefault('REEL', {}), None
    for v in sorted(seen, key=lambda v: (NOW - v['t'] > 3 * DAY and not due(P['posts'].get(v['id']) or {}, v['t']), v.get('checked', 0)))[:META_CALLS]:
        rec = P['posts'].setdefault(v['id'], {})
        if NOW - v['t'] > 3 * DAY and not due(rec, v['t']):
            break
        try:
            got = meta(f"{GRAPH}{v['id']}/video_insights?", FB_REEL, auth, skip)
        except ApiError as e:
            problem = problem or e
            if e.auth or e.limit or e.denied:
                break
            continue
        fine = {FB_NAMES[n]: round(x / 1000, 2) if n in ('post_video_avg_time_watched', 'post_video_view_time') else round(x / 100, 4) if 'ad_break' in n else x for n, x in got.items() if n in FB_NAMES and num(x) is not None}
        for n, name in (('post_video_likes_by_reaction_type', 'reactions'), ('post_video_social_actions', 'actions')):
            if isinstance(got.get(n), dict):
                fine[name] = got[n]
        shares = num((fine.get('actions') or {}).get('SHARE'))
        if shares is not None:
            v['shares'] = shares
        if fine.get('views') is not None:
            v['views'] = fine['views']
        v['checked'] = NOW
        graph = got.get('post_video_retention_graph')
        note('facebook', v['id'], rec, v['t'], got)
        points = sorted([num(k), num(x)] for k, x in graph.items()) if isinstance(graph, dict) else []
        scale = 100 if points and max(x for _, x in points) <= 1.5 else 1
        keep(rec, v['t'], fine, reasons(FB_REEL, got, skip, v['t'], 2 * DAY, FB_NAMES), {'retention': [[k, round(x * scale, 2)] for k, x in points]})
    unread(seen, problem)
    videos = rest(seen, old, not url)
    return who(tok['handle'], page.get('name'), ((page.get('picture') or {}).get('data') or {}).get('url'), page.get('followers_count'), sum(not v.get('gone') for v in videos), tok['id'], videos), problem


def rpc(tok, method, params):
    r = call(MCP, json.dumps({'jsonrpc': '2.0', 'id': secrets.randbelow(10 ** 9), 'method': method, 'params': params}).encode(),
             {'Authorization': 'Bearer ' + tok['access'], 'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'})
    if r.get('error'):
        raise ApiError(clean(r['error'].get('message') or r['error']))
    return r.get('result') or {}


def tool(tok, name, **args):
    if name not in (tok.get('tools') or {}) or NOW - (tok.get('tools_at') or 0) > 7 * DAY:
        tok['tools'] = {t['name']: sorted((t.get('inputSchema') or {}).get('properties') or {}) for t in rpc(tok, 'tools/list', {}).get('tools') or []}
        tok['tools_at'] = NOW
    allowed = tok['tools'].get(name)
    if allowed is None:
        raise ApiError(f"TikTok doesn't offer {name} to this account.")
    if tok.get('business_id'):
        args['business_id'] = tok['business_id']
    time.sleep(.2)
    r = rpc(tok, 'tools/call', {'name': name, 'arguments': {k: v for k, v in args.items() if not allowed or k in allowed}})
    body = r.get('structuredContent')
    if not body:
        text = ''.join(c.get('text') or '' for c in r.get('content') or [])
        try:
            body = json.loads(text)
        except ValueError:
            raise ApiError(clean(text or 'TikTok sent an empty answer')) from None
    if r.get('isError') or body.get('code') not in (0, None):
        kind = str(body.get('code') or '')
        raise ApiError(clean(f"{kind}: {body.get('message') or 'TikTok refused'}"), auth=kind in ('40102', '40104', '40105'), limit=kind.startswith('401') and 'rate' in str(body.get('message')).lower())
    return body.get('data') or {}


def pull_tiktok(tok, old, P):
    got, quick, problem = None, None, None
    if tok.get('quick'):
        try:
            quick = tiktok_quick(tok, old)
        except (ApiError, KeyError, ValueError, TypeError) as e:
            problem = e
    try:
        got = tiktok_deep(tok, old, P) if tok.get('refresh') else None
    except (ApiError, KeyError, ValueError, TypeError) as e:
        if not quick:
            raise
        problem = e
    if not got and not quick:
        raise problem or ApiError('Nothing is connected for this account.', auth=True)
    if got and quick:
        live = {v['id']: v for v in quick['videos']}
        for v in got['videos']:
            now = live.pop(v['id'], None)
            if now and now.get('checked') == NOW:
                v.update({k: now[k] for k in ('views', 'likes', 'comments', 'shares', 'dur', 'quick') if now.get(k) is not None}, checked=NOW)
        got['videos'] += live.values()
        got['late'] = 0
    return got or quick, problem


def tiktok_deep(tok, old, P):
    if NOW > (tok.get('expires') or 0) - 2 * HOUR or not tok.get('access'):
        r = form(MCP + '/oauth/tiktok/token', grant_type='refresh_token', refresh_token=tok['refresh'], client_id=tok['client_id'])
        if not r.get('access_token'):
            raise ApiError(clean(r.get('error_description') or r.get('error') or 'TikTok gave no access token'), auth=True)
        tok['access'], tok['expires'], tok['refresh'] = r['access_token'], NOW + int(r.get('expires_in') or 86400) * 1000, r.get('refresh_token') or tok['refresh']
    me = tool(tok, 'account_user_get', fields=['username', 'display_name', 'profile_image', 'followers_count', 'total_likes', 'videos_count'])
    same(tok, me.get('username'))
    known = {v['id']: v for v in old.get('videos') or []}
    sweep = NOW - (P.get('sweep') or 0) >= 6 * HOUR
    skip = P.setdefault('skip', {})
    seen, cursor = [], None
    for _ in range(TT_PAGES if sweep else 1):
        ask = TT_BASIC + [n for n in TT_DEEP if (skip.get(n) or [0])[0] < NOW]
        more = {'cursor': cursor} if cursor else {}
        try:
            r = tool(tok, 'account_user_post_list_get', fields=ask, max_count=20, **more)
        except ApiError as e:
            named = [n for n in TT_DEEP if n in str(e)]
            if e.auth or e.limit or not named:
                raise
            for n in named:
                skip[n] = [NOW + 7 * DAY, str(e)[:160]]
            r = tool(tok, 'account_user_post_list_get', fields=[n for n in ask if n not in named], max_count=20, **more)
        for m in r.get('videos') or r.get('list') or []:
            v = dict(known.get(m['item_id']) or {'id': m['item_id']})
            v.update(title=(m.get('caption') or '').strip()[:2200], url=(m.get('share_url') or '').split('?')[0], thumb=m.get('thumbnail_url'), t=when(m.get('create_time')), kind=m.get('media_type'), checked=NOW)
            if num(m.get('video_duration')):
                v['dur'] = num(m['video_duration'])
            fine = {name: (round(num(m[n]) * 100, 2) if n == 'full_video_watched_rate' else num(m[n])) for n, name in TT_NAMES.items() if num(m.get(n)) is not None}
            for name in ('views', 'likes', 'comments', 'shares', 'saves'):
                if fine.get(name) is not None:
                    v[name] = max(v.get(name) or 0, fine[name]) if NOW - (v.get('quick') or 0) < 3 * DAY else fine[name]
            split = {k: {str(x.get(f)): round(num(x.get('percentage')) or 0, 4) for x in m.get(n) or []} for k, n, f in (('sources', 'impression_sources', 'impression_source'), ('genders', 'audience_genders', 'gender'), ('countries', 'audience_countries', 'country'), ('cities', 'audience_cities', 'city_name'), ('viewers', 'audience_types', 'type'))}
            curves = {k: [[num(x.get('second')), num(x.get('percentage'))] for x in m.get(n) or []] for k, n in (('retention', 'video_view_retention'), ('likes', 'engagement_likes'))}
            rec = P['posts'].setdefault(v['id'], {})
            note('tiktok', v['id'], rec, v['t'], m)
            keep(rec, v['t'], fine, reasons(TT_BASIC[7:] + TT_DEEP, {n for n in m if m[n] not in (None, [], '')}, skip, v['t'], 2 * DAY, TT_NAMES), {**curves, **split})
            seen.append(v)
        cursor = r.get('cursor')
        if not r.get('has_more') or not cursor:
            P['sweep'], cursor = NOW, None
            break
    if NOW - (P.get('daily_at') or 0) >= ACCOUNT:
        first = min(P.get('days') or [day()])
        r = tool(tok, 'account_user_get', fields=TT_DAY, start_date=day(-59) if first > day(-50) else day(-7), end_date=day(-1))
        raw('tiktok', 'days', r)
        for m in r.get('metrics') or []:
            P.setdefault('days', {})[m['date']] = {**{k: v for k, v in m.items() if k != 'date'}, 'at': NOW}
        r = tool(tok, 'account_user_get', fields=TT_WHO)
        raw('tiktok', 'audience', r)
        P['parts'] = {**(P.get('parts') or {}), **{k: [NOW, r.get(k)] if r.get(k) else [NOW, None, 'TikTok shows this from 100 followers'] for k in TT_WHO[7:]}}
        P['advanced'], P['daily_at'] = r.get('has_advanced_access'), NOW
    return {**who(me.get('username'), me.get('display_name'), me.get('profile_image'), me.get('followers_count'), me.get('videos_count'), me.get('username'), rest(seen, old, not cursor)), 'late': 0}


def tiktok_quick(tok, old):
    app = tok['quick']
    if NOW > (app.get('expires') or 0) - 2 * HOUR or not app.get('access'):
        r = form(TT + 'oauth/token/', client_key=app['client_key'], client_secret=app['client_secret'], grant_type='refresh_token', refresh_token=app['refresh'])
        if not r.get('access_token'):
            raise ApiError(clean(r.get('error_description') or r.get('error') or 'TikTok gave no access token'), auth=True)
        app['access'], app['expires'], app['refresh'] = r['access_token'], NOW + int(r.get('expires_in') or 86400) * 1000, r.get('refresh_token') or app['refresh']
    auth = {'Authorization': 'Bearer ' + app['access']}
    me = (call(TT + 'user/info/?fields=open_id,display_name,avatar_url,username,follower_count,likes_count,video_count', None, auth).get('data') or {}).get('user') or {}
    same(tok, me.get('username'))
    known, seen, cursor = {v['id']: v for v in old.get('videos') or []}, [], None
    for _ in range(TT_PAGES):
        r = (call(TT + 'video/list/?fields=' + TT_DISPLAY, json.dumps({'max_count': 20, **({'cursor': cursor} if cursor else {})}).encode(), {**auth, 'Content-Type': 'application/json'}).get('data')) or {}
        for m in r.get('videos') or []:
            v = dict(known.get(m['id']) or {'id': m['id']})
            v.update(title=(m.get('title') or m.get('video_description') or '').strip()[:2200], url=(m.get('share_url') or '').split('?')[0], thumb=m.get('cover_image_url'), t=when(m.get('create_time')), dur=num(m.get('duration')), checked=NOW, quick=NOW)
            for field, name in (('view_count', 'views'), ('like_count', 'likes'), ('comment_count', 'comments'), ('share_count', 'shares')):
                if num(m.get(field)) is not None:
                    v[name] = num(m[field])
            seen.append(v)
        cursor = r.get('cursor')
        if not r.get('has_more') or not cursor:
            cursor = None
            break
    return who(me.get('username'), me.get('display_name'), me.get('avatar_url'), me.get('follower_count'), me.get('video_count'), me.get('open_id'), rest(seen, old, not cursor)) | {'late': 0}


def x_get(tok, path, **fields):
    if not tok.get('access') or NOW > (tok.get('expires') or 0) - HOUR // 4:
        who = base64.b64encode(f"{tok['client_id']}:{tok['client_secret']}".encode()).decode()
        try:
            r = call(XAPI + 'oauth2/token', q(grant_type='refresh_token', refresh_token=tok['refresh']).encode(), {'Content-Type': 'application/x-www-form-urlencoded', 'Authorization': 'Basic ' + who})
        except ApiError as e:
            raise ApiError(str(e), e.code, auth=e.code in (400, 401), limit=e.limit) from None
        if not r.get('access_token'):
            raise ApiError('X gave no access token.', auth=True)
        tok['access'], tok['expires'], tok['refresh'] = r['access_token'], NOW + int(r.get('expires_in') or 7200) * 1000, r.get('refresh_token') or tok['refresh']
    try:
        return call(XAPI + path + '?' + q(**fields), None, {'Authorization': 'Bearer ' + tok['access']})
    except ApiError as e:
        if e.code == 402 or 'credit' in str(e).lower():
            raise ApiError('X has no credits left. Add some at console.x.com to start again.', e.code) from None
        raise


def pull_x(tok, old, P):
    known, month, today = {v['id']: v for v in old.get('videos') or []}, day()[:7], day()
    spent = P.setdefault('spent', {})
    if spent.get('month') != month:
        spent.update(month=month, usd=0)
    if spent.get('day') != today:
        spent.update(day=today, paid=[])
    seen, problem, whole = {}, None, NOW - (P.get('sweep') or 0) >= 30 * DAY
    asks = [(None, None)] if whole else [(NOW - 3 * DAY, None)] if NOW - (P.get('recent') or 0) >= HOUR // 4 else []
    for m in [] if whole else X_MARKS:
        late = [v['t'] for v in known.values() if v['t'] + m * DAY <= NOW < v['t'] + (m + 3) * DAY and (v.get('checked') or 0) < v['t'] + m * DAY]
        if late:
            asks.append((min(late) - 1000, max(late) + 1000))

    def pay(key, usd):
        if key not in spent['paid']:
            spent['paid'].append(key)
            spent['usd'] = round(spent['usd'] + usd, 4)

    def ask(path, **fields):
        if spent['usd'] >= PACE['x_dollars_per_month']:
            raise ApiError(f"Paused until next month. X has used its ${PACE['x_dollars_per_month']:g} limit.", limit=True)
        return x_get(tok, path, **fields)

    def posts(start, end, page=None, clips=False):
        span = {k: x for k, x in (('start_time', start and stamp(start)), ('end_time', end and stamp(end)), ('pagination_token', page)) if x}
        own = bool(start) and start > NOW - 29 * DAY and (P.get('own') or [0])[0] < NOW
        fields = lambda extra: {**X_LOOK, 'tweet.fields': X_TEXT + extra, **({**X_CLIP, 'media.fields': X_CLIP['media.fields'] + extra} if clips else {}), **span}
        try:
            r = ask(f"users/{tok['id']}/tweets", **fields(X_OWN if own else ''))
        except ApiError as e:
            if not own or e.auth or e.limit or e.code not in (400, 403):
                raise
            P['own'] = [NOW + 7 * DAY, str(e)[:160]]
            r = ask(f"users/{tok['id']}/tweets", **fields(''))
        for m in r.get('data') or []:
            pay(str(m['id']), X_POST)
        for m in (r.get('includes') or {}).get('media') or []:
            pay(m['media_key'], X_MEDIA)
        return r

    keys = lambda m: (m.get('attachments') or {}).get('media_keys') or []
    plain, stamp = P.setdefault('plain', []), lambda t: datetime.fromtimestamp(t / 1000, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        for start, end in asks:
            page = None
            for _ in range(TT_PAGES):
                r = posts(start, end, page)
                rows = [m for m in r.get('data') or [] if keys(m) and m['id'] not in plain]
                look = [when(m['created_at']) for m in rows if (P['posts'].get(m['id']) or {}).get('looks', 0) < (2 if NOW - 29 * DAY < when(m['created_at']) < NOW - 3 * DAY else 1)]
                media = {m['media_key']: m for m in (posts(min(look) - 1000, max(look) + 1000, clips=True).get('includes') or {}).get('media') or []} if look else {}
                for m in rows:
                    clip = next((media[k] for k in keys(m) if (media.get(k) or {}).get('type') == 'video'), None)
                    if not clip and m['id'] not in known:
                        plain.append(m['id'])
                        continue
                    v, n = dict(known.get(m['id']) or {'id': m['id']}), m.get('public_metrics') or {}
                    again = num(n.get('retweet_count')) if n.get('retweet_count') is not None else num(n.get('repost_count'))
                    fine = {'views': num(n.get('impression_count')), 'likes': num(n.get('like_count')), 'comments': num(n.get('reply_count')), 'saves': num(n.get('bookmark_count')), 'reposts': again, 'shares': None if again is None and n.get('quote_count') is None else (again or 0) + (num(n.get('quote_count')) or 0)}
                    v.update({k: x for k, x in fine.items() if k != 'reposts' and x is not None})
                    v.update(title=re.sub(r'\s*https://t\.co/\w+\s*$', '', html.unescape(m.get('text') or '')).strip()[:2200], url=f"https://x.com/{handle(tok['handle'])}/status/{m['id']}", t=when(m.get('created_at')), kind='VIDEO', checked=NOW)
                    fine['profile_visits'], curve, rec = num((m.get('non_public_metrics') or {}).get('user_profile_clicks')), None, P['posts'].setdefault(m['id'], {})
                    if clip:
                        v.update(thumb=clip.get('preview_image_url'), dur=round((num(clip.get('duration_ms')) or 0) / 1000, 2) or None)
                        rec['looks'] = rec.get('looks', 0) + 1
                        mine, owned = clip.get('non_public_metrics') or {}, clip.get('organic_metrics') or {}
                        plays = [num((mine if mine.get('playback_0_count') is not None else owned).get(f'playback_{q}_count')) for q in (0, 25, 50, 75, 100)]
                        watch = num(owned.get('watch_time_ms'))
                        fine.update(video_views=num((clip.get('public_metrics') or {}).get('view_count')), engaged_views=plays[0], total_watch_s=None if watch is None else round(watch / 1000, 2))
                        curve = [[round(v['dur'] * q / 4, 2), round(p / plays[0] * 100, 2)] for q, p in enumerate(plays)] if v['dur'] and plays[0] and None not in plays else None
                        if curve:
                            fine['completion_pct'] = curve[-1][1]
                        if watch is not None and plays[0]:
                            fine['avg_watch_s'] = round(watch / 1000 / plays[0], 2)
                    note('x', m['id'], rec, v['t'], {**m, 'video': clip})
                    keep(rec, v['t'], {k: x for k, x in fine.items() if x is not None}, {}, {'retention': curve})
                    seen[m['id']] = v
                page = (r.get('meta') or {}).get('next_token')
                if not page:
                    break
            if start is None and not page:
                P['sweep'] = NOW
            if end is None and not page:
                P['recent'] = NOW
        if (P.get('me') or {}).get('day') != today:
            u = ask('users/me', **{'user.fields': X_WHO}).get('data') or {}
            if str(u.get('id')) != str(tok['id']):
                raise ApiError('This connection belongs to a different X account, so nothing was recorded.', auth=True)
            pay('me', X_PROFILE)
            P['me'] = {'day': today, **{k: u.get(k) for k in ('name', 'profile_image_url')}, 'followers': num((u.get('public_metrics') or {}).get('followers_count'))}
    except ApiError as e:
        if not known and not seen:
            raise
        problem = e
    videos = rest(list(seen.values()), old, whole and bool(P.get('sweep') == NOW))
    me = P.get('me') or {}
    return {**who(tok['handle'], me.get('name') or old.get('name') or tok['handle'], me.get('profile_image_url') or old.get('avatar'), me.get('followers', (old.get('stats') or {}).get('followers')), sum(not v.get('gone') for v in videos), tok['id'], videos), 'late': 0}, problem


def report(tok, metrics, start, end, **more):
    r = call(YTA + q(ids='channel==' + tok['id'], startDate=start, endDate=end, metrics=','.join(metrics), **more), None, {'Authorization': 'Bearer ' + tok['access']})
    heads = [h['name'] for h in r.get('columnHeaders') or []]
    return [dict(zip(heads, row)) for row in r.get('rows') or []], r


def fit(tok, P, group, names, start, end, **more):
    skip = P.setdefault('skip', {}).setdefault(group, {})
    ask = [n for n in names if (skip.get(n) or [0])[0] < NOW]
    try:
        return report(tok, ask, start, end, **more)
    except ApiError as e:
        if e.code != 400 or len(ask) < 2:
            raise
        whole, bad = e, {n: str(e)[:160] for n in ask if re.search(rf'\b{n}\b', str(e))}
    base = ['views'] if 'views' in ask and not bad else []
    for n in [] if bad else ask:
        try:
            report(tok, [*base, *[x for x in [n] if x not in base]], start, end, **more)
        except ApiError as e:
            if e.code != 400:
                raise
            bad[n] = str(e)[:160]
    if not bad or len(bad) == len(ask):
        raise whole
    for n, text in bad.items():
        skip[n] = [NOW + 7 * DAY, text]
    return report(tok, [n for n in ask if n not in bad], start, end, **more)


def pull_youtube(tok, store, P):
    if NOW - (P.get('daily_at') or 0) < ACCOUNT and not P.get('more'):
        return
    r = form(GOOGLE, client_id=tok['client_id'], client_secret=tok['client_secret'], refresh_token=tok['refresh'], grant_type='refresh_token')
    tok = {**tok, 'access': r['access_token']}
    data = load(os.path.join(store, 'data', tok['id'] + '.json'))
    videos = [(v[0], v[3]) for v in (data.get('latest') or {}).get('videos') or []]
    today, parts = day(), P.setdefault('parts', {})
    if NOW - (P.get('daily_at') or 0) >= ACCOUNT:
        days = P.setdefault('days', {})
        rows, body = fit(tok, P, 'day', YT_VIDEO[:-1], day(-10) if days else day(-365), today, dimensions='day', sort='day')
        raw('youtube', 'days', body)
        for x in rows:
            days[x['day']] = {**{YT_NAMES.get(k, k): v * 60 if k == 'estimatedMinutesWatched' else v for k, v in x.items() if k != 'day'}, 'at': NOW}
        P['through'] = rows[-1]['day'] if rows else None
        for i in range(0, len(videos), 200):
            group = videos[i:i + 200]
            rows, body = fit(tok, P, 'video', YT_VIDEO, '2005-02-14', today, dimensions='video', filters='video==' + ','.join(v[0] for v in group), maxResults=200, sort='-views')
            raw('youtube', f'videos {i}', body)
            got, pay = {x['video']: x for x in rows}, {}
            if (P['skip'].get('pay') or [0])[0] < NOW:
                try:
                    rows, body = report(tok, YT_PAY, '2005-02-14', today, dimensions='video', filters='video==' + ','.join(v[0] for v in group), maxResults=200, sort='-estimatedRevenue')
                    pay = {x['video']: {YT_PAID[k]: v for k, v in x.items() if k in YT_PAID and num(v) is not None} for x in rows}
                    raw('youtube', f'video earnings {i}', body)
                except ApiError as e:
                    if e.limit or e.code == 401:
                        raise
                    P['skip']['pay'] = [NOW + 7 * DAY, str(e)[:160]]
            for vid, born in group:
                x = got.get(vid)
                values = {YT_NAMES.get(k, k): v * 60 if k == 'estimatedMinutesWatched' else v for k, v in (x or {}).items() if k != 'video' and num(v) is not None} | pay.get(vid, {})
                keep(P['posts'].setdefault(vid, {}), born, values, {} if x else {'all': ['delayed' if NOW - born < 4 * DAY else 'missing', 'YouTube Analytics runs about 2 to 3 days behind']})
        month = {'start': day(-29), 'end': today}
        for name, metrics, more in (
                ('sources', ['views', 'engagedViews', 'estimatedMinutesWatched'], {'dimensions': 'insightTrafficSourceType', 'sort': '-views'}),
                ('search', ['views', 'estimatedMinutesWatched'], {'dimensions': 'insightTrafficSourceDetail', 'filters': 'insightTrafficSourceType==YT_SEARCH', 'sort': '-views', 'maxResults': 25}),
                ('countries', ['views', 'estimatedMinutesWatched', 'averageViewDuration', 'averageViewPercentage', 'subscribersGained'], {'dimensions': 'country', 'sort': '-views', 'maxResults': 50}),
                ('ages', ['viewerPercentage'], {'dimensions': 'ageGroup,gender'}),
                ('devices', ['views', 'estimatedMinutesWatched'], {'dimensions': 'deviceType', 'sort': '-views'}),
                ('subscribed', ['views', 'estimatedMinutesWatched', 'averageViewPercentage'], {'dimensions': 'subscribedStatus'}),
                ('money', YT_MONEY, {'dimensions': 'day', 'sort': 'day'})):
            try:
                rows, body = fit(tok, P, name, metrics, day(-89) if name == 'money' else month['start'], month['end'], **more)
                parts[name] = [NOW, rows]
                raw('youtube', name, body)
            except ApiError as e:
                if e.auth and e.code == 401 or e.limit:
                    raise
                parts[name] = [NOW, None, str(e)]
        P['daily_at'] = NOW
    todo = []
    for vid, born in videos:
        last = (P['posts'].get(vid) or {}).get('detail') or 0
        if NOW - born >= 3 * DAY and (not last or any(last < born + m + 3 * DAY <= NOW for m in (4 * DAY, 25 * DAY))):
            todo.append(vid)
    size = {x[0]: x[5] for x in (data.get('latest') or {}).get('videos') or []}
    todo.sort(key=lambda v: -(size.get(v) or 0))
    P['more'] = len(todo) > YT_DETAIL
    for vid in todo[:YT_DETAIL]:
        rec = P['posts'].setdefault(vid, {})
        rows, body = report(tok, ['audienceWatchRatio', 'relativeRetentionPerformance'], '2005-02-14', today, dimensions='elapsedVideoTimeRatio', filters='video==' + vid)
        raw('youtube', 'retention ' + vid, body)
        found, body = fit(tok, P, 'video sources', ['views', 'engagedViews', 'estimatedMinutesWatched'], '2005-02-14', today, dimensions='insightTrafficSourceType', filters='video==' + vid, sort='-views')
        raw('youtube', 'sources ' + vid, body)
        curves = rec.setdefault('curves', {})
        if rows:
            curves['retention'] = (curves.get('retention') or [])[-1:] + [[NOW, [[x['elapsedVideoTimeRatio'], round(x['audienceWatchRatio'], 3), round(x['relativeRetentionPerformance'], 3)] for x in rows]]]
        rec['sources'] = [NOW, {x['insightTrafficSourceType']: [x.get('views'), x.get('engagedViews'), x.get('estimatedMinutesWatched')] for x in found}]
        rec['detail'] = NOW
        time.sleep(.15)


def rest(seen, old, whole):
    ids = {v['id'] for v in seen}
    return [{k: x for k, x in v.items() if k != 'gone'} for v in seen] + [{**v, 'gone': 1} if whole else v for v in old.get('videos') or [] if v['id'] not in ids]


def unread(seen, problem):
    if problem and problem.denied and not any(v.get('views') is not None for v in seen):
        raise problem


def same(tok, name):
    if handle(name) != handle(tok.get('handle')):
        raise ApiError(f"This connection belongs to @{handle(name) or 'nobody'}, not @{handle(tok.get('handle'))}, so nothing was recorded.", auth=True)


def listed(token, path, fields):
    try:
        return call(GRAPH + path + '?' + q(fields=fields, limit=100, access_token=token)).get('data') or [], None
    except ApiError as e:
        if e.auth or e.retry or e.limit:
            raise
        return [], e


def find_instagram(token, brand):
    name, trouble = handle(brand['instagram']), None
    rows = listed(token, 'me/assigned_instagram_accounts', 'id,username')[0]
    rows += [p['instagram_business_account'] for p in listed(token, 'me/accounts', 'instagram_business_account{id,username}')[0] if p.get('instagram_business_account')]
    ident = next((x['id'] for x in rows if handle(x.get('username')) == name), None) or brand.get('instagram_id')
    if ident:
        try:
            if handle(call(GRAPH + str(ident) + '?' + q(fields='username', access_token=token)).get('username')) == name:
                return str(ident)
        except ApiError as e:
            if e.auth or e.retry or e.limit:
                raise
            trouble = e
    raise ApiError(f"The key can't open @{name} on Instagram yet. Give the system user access to it in step 3." + (f' Meta said: {trouble}' if trouble else ''))


def find_page(token, brand, store):
    name, trouble = handle(brand['facebook']), None
    known = {v['id'] for v in load(os.path.join(store, 'social', f'facebook-{name}.json')).get('videos') or []}
    pages = {}
    for path in ('me/accounts', 'me/assigned_pages'):
        rows, problem = listed(token, path, 'id,name,username,link')
        trouble = trouble or problem
        pages.update({x['id']: x for x in rows})
    for ident, x in pages.items():
        if name in (ident, handle(x.get('username'))) or re.search(rf'(?:/|id=){re.escape(name)}(?:$|[/?&])', x.get('link') or ''):
            return ident
    for ident in pages if known else ():
        own = call(GRAPH + ident + '?' + q(fields='access_token', access_token=token)).get('access_token') or token
        if known & {r['id'] for r in listed(own, ident + '/video_reels', 'id')[0]}:
            return ident
    seen = ', '.join(sorted(x.get('name') or i for i, x in pages.items()))
    raise ApiError(f"The key can't open the {brand['name']} Facebook Page yet. " + (f'It opens {seen}.' if seen else 'Give the system user access to it in step 3.') + (f' Meta said: {trouble}' if trouble and not seen else ''))


def from_key(tokens, brands, store):
    token, said = env('META_TOKEN', ''), {}
    mark = hashlib.sha256(token.encode()).hexdigest()[:12]
    tokens = [t for t in tokens if t.get('by') != 'key' or token and t['made'] == mark]
    have = {(t['platform'], handle(t['handle'])) for t in tokens}
    for b in brands if token else ():
        for platform, find in (('instagram', lambda: find_instagram(token, b)), ('facebook', lambda: find_page(token, b, store))):
            name = handle(b.get(platform))
            if not name:
                continue
            try:
                if (platform, name) not in have:
                    tokens.append({'platform': platform, 'handle': name, 'id': find(), 'token': token, 'by': 'key', 'made': mark})
                    print(f'{platform} {name}: the key works')
                said[f'{platform}:{name}'] = None
            except (ApiError, KeyError, ValueError, TypeError) as e:
                said[f'{platform}:{name}'] = explain(e, {'by': 'key'})
                print(f"::warning::{platform} {name}: {said[f'{platform}:{name}']}")
    return tokens, said


def who(username, name, avatar, followers, uploads, ident, videos):
    return {'id': str(ident), 'handle': handle(username), 'name': name or username, 'avatar': avatar, 'followers': num(followers), 'uploads': num(uploads), 'videos': videos}


def thin(points):
    out, slot = [], None
    for p in points:
        if NOW - p[0] > KEEP_FULL:
            if p[0] // HOUR == slot:
                continue
            slot = p[0] // HOUR
        out.append(p)
    return out


def merge(platform, got, old):
    vh = old.get('vh') or {}
    for v in got['videos']:
        if v.get('views') is None or v.get('checked') != NOW:
            continue
        pts = vh.setdefault(v['id'], [])
        if not pts or pts[-1][1] != v['views'] or NOW - pts[-1][0] >= 6 * HOUR:
            pts.append([NOW, v['views']])
        if len(pts) > POINTS_MAX or NOW - (v.get('t') or 0) > 35 * DAY and len(pts) > 60:
            del pts[1:-1:2]
    live = [v for v in got['videos'] if not v.get('gone')]
    total = lambda k: sum(v.get(k) or 0 for v in live) if not live or any(v.get(k) is not None for v in live) else None
    stats = {'views': total('views'), 'followers': got['followers'], 'likes': total('likes'), 'comments': total('comments'), 'shares': total('shares'), 'saves': total('saves'), 'uploads': got['uploads'] or len(got['videos'])}
    counted = all(v.get('checked') for v in got['videos']) or bool(old.get('whole', old.get('samples')))
    samples = thin((old.get('samples') or []) + ([] if not counted else [[NOW, stats['views'], stats['followers'], stats['likes'], stats['comments'], stats['shares']]]))
    return {'v': 1, 'platform': platform, **{k: got[k] for k in ('id', 'handle', 'name', 'avatar', 'late') if k in got}, 'updated': NOW, 'whole': counted, 'stats': stats, 'samples': samples,
            'videos': sorted(got['videos'], key=lambda v: -(v.get('t') or 0)), 'vh': vh}


def seeds(store):
    out = {}
    for name in sorted(os.listdir('seed-social')) if os.path.isdir('seed-social') else []:
        d, path = load(os.path.join('seed-social', name)), os.path.join(store, 'social', name)
        have = load(path)
        if not have or (have.get('once') or have.get('via')) and have['updated'] < d['updated']:
            write(path, d)
            have = d
        if have.get('once') or have.get('via'):
            out[(d['platform'], d['handle'])] = {'platform': d['platform'], 'handle': d['handle'], 'file': 'social/' + name, 'name': d['name'], 'avatar': d['avatar'], 'updated': have['updated'], 'once': have.get('once'), 'via': have.get('via'), 'stats': have['stats'], 'error': None}
    return out


def texts(store, brands, key):
    path = os.path.join(store, 'social', 'youtube-text.json')
    have, ids = load(path), []
    for b in brands:
        ids += [v[0] for v in ((load(os.path.join(store, 'data', f"{b.get('youtube')}.json")).get('latest') or {}).get('videos') or []) if v[4]]
    todo = sorted((i for i in ids if NOW - (have.get(i) or [0])[0] > DAY), key=lambda i: (have.get(i) or [0])[0])[:300]
    for i in range(0, len(todo), 50):
        part = todo[i:i + 50]
        found = {x['id']: x['snippet'] for x in call(YT + 'videos?' + q(part='snippet', id=','.join(part), maxResults=50, key=key)).get('items') or []}
        for vid in part:
            have[vid] = [NOW, (found[vid].get('description') or '').strip()[:2200]] if vid in found else [NOW, (have.get(vid) or [0, ''])[1]]
    if todo:
        write(path, have)
        print(f'{len(todo)} YouTube descriptions read')


BOXES = ('instagram_basic', 'instagram_manage_insights', 'instagram_content_publish', 'pages_show_list', 'pages_read_engagement', 'pages_manage_posts', 'read_insights', 'business_management')


def explain(e, tok=None):
    ours = (tok or {}).get('by') == 'key'
    again = 'Meta no longer accepts the key. Make a new one in step 4 and save it again. ' if ours else 'Reconnect this account in Channel Hub. '
    if ours and getattr(e, 'denied', False):
        lacks = [b for b in BOXES if re.search(rf'\b{b}\b', str(e))]
        return f"The key is missing {' and '.join(lacks)}. Make a new one in step 4 with every box ticked." if lacks else clean(f'The key is missing a permission. Make a new one in step 4 with every box ticked. Meta said: {e}', 400)
    return (again if getattr(e, 'auth', False) else '') + clean(e if isinstance(e, ApiError) else f'{type(e).__name__}: {e}')


def read_box(path, key):
    if not key or not os.path.exists(path):
        return None
    with open(path, 'rb') as f:
        body = unlock(key, f.read())
    if body is None:
        raise ValueError(f'{os.path.basename(path)} was locked with another key')
    return body


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: social.py path/to/store')
    store = sys.argv[1]
    brands = load(env('BRANDS_FILE', 'brands.json')).get('brands') or []
    index_path, box_path = (os.path.join(store, n) for n in ('social.json', 'private.bin'))
    vault_path, was = env('VAULT_FILE', os.path.join(store, os.pardir, 'vault', 'tokens')), None
    previous = {(a['platform'], a['handle']): a for a in load(index_path).get('accounts') or []}
    secret, tokens, key = env('HUB_TOKENS', ''), [], ''
    if secret:
        try:
            box = json.loads(secret)
            tokens, key = box['accounts'], box['key']
        except (ValueError, KeyError, TypeError):
            print("::error::The HUB_TOKENS secret isn't the text Channel Hub gave you. Copy it again from Setup.")
    if key and os.path.exists(vault_path):
        with open(vault_path, 'rb') as f:
            kept = unlock(key, f.read())
        was = json.loads(kept) if kept else None
        for t in was or []:
            mine = next((x for x in tokens if x['platform'] == t['platform'] and handle(x['handle']) == handle(t['handle'])), None)
            if mine and mine.get('made') == t.get('made'):
                mine.update({k: v for k, v in t.items() if k != 'quick'})
            if mine and mine.get('quick') and mine['quick'].get('made') == (t.get('quick') or {}).get('made'):
                mine['quick'].update(t['quick'])
            if not mine and t.get('by'):
                tokens.append(t)
    tokens, said = from_key(tokens, brands, store) if key else (tokens, {})
    private, body = {'v': 1, 'accounts': {}}, None
    try:
        body = read_box(box_path, key)
        private = json.loads(body) if body else private
    except ValueError as e:
        spare = f'private-{NOW // 1000}.bin'
        print(f'::warning::{e}. It was kept as {spare}, and a new file starts now.')
        os.replace(box_path, os.path.join(store, spare))
    accounts = {}

    def keep_sign_ins(before):
        if key and tokens != before:
            write(vault_path, lock(key, json.dumps(tokens).encode()))
        return json.loads(json.dumps(tokens))

    for tok in tokens:
        platform, name = tok.get('platform'), handle(tok.get('handle'))
        if platform not in ('instagram', 'facebook', 'tiktok', 'youtube', 'x') or not name:
            continue
        P = private['accounts'].setdefault(f'{platform}:{name}', {})
        P.setdefault('posts', {})
        if P.get('made', tok.get('made')) != tok.get('made'):
            P.pop('skip', None)
        P['made'] = tok.get('made')
        entry = {'platform': platform, 'handle': name}
        try:
            if platform == 'youtube':
                pull_youtube(tok, store, P)
                entry.update(updated=P.get('daily_at'), through=P.get('through'), error=None, private=True)
                print(f"youtube {name}: analytics through {P.get('through')}")
            else:
                path = os.path.join(store, 'social', f"{platform}-{re.sub(r'[^a-z0-9._-]', '_', name)}.json")
                entry['file'] = os.path.relpath(path, store).replace(os.sep, '/')
                old = load(path)
                old = {'samples': old.get('samples') or [], 'whole': False} if old.get('once') or old.get('via') else old
                got, problem = {'instagram': pull_instagram, 'facebook': pull_facebook, 'tiktok': pull_tiktok, 'x': pull_x}[platform](tok, old, P)
                data = merge(platform, got, old)
                write(path, data)
                entry.update(name=data['name'], avatar=data['avatar'], updated=NOW, stats=data['stats'], error=explain(problem, tok) if problem else None, private=True)
                print(f"{platform} @{name}: {data['stats']['views']} views, {len(data['videos'])} videos")
        except (ApiError, KeyError, ValueError, TypeError, IndexError) as e:
            entry = {**previous.get((platform, name), {}), **entry, 'error': explain(e, tok), 'failed': NOW}
            print(f"::warning::{platform} @{name}: {entry['error']}")
        finally:
            was = keep_sign_ins(was)
        accounts[(platform, name)] = entry
    for k, a in {**previous, **seeds(store)}.items():
        accounts.setdefault(k, a)
    if env('YT_API_KEY', ''):
        try:
            texts(store, brands, env('YT_API_KEY', ''))
        except (ApiError, KeyError, ValueError, TypeError) as e:
            print(f'::warning::YouTube descriptions: {explain(e)}')
    if key:
        fresh = json.dumps(private, separators=(',', ':')).encode()
        if private['accounts'] and fresh != body:
            write(box_path, lock(key, fresh))
        if RAW:
            raw_path = os.path.join(store, 'raw', time.strftime('%Y-%m-%d', time.gmtime(NOW / 1000)) + '.bin')
            try:
                before = read_box(raw_path, key) or b''
            except ValueError:
                before = b''
            write(raw_path, lock(key, before + b''.join(json.dumps(x, ensure_ascii=False, separators=(',', ':')).encode() + b'\n' for x in RAW)))
    write(index_path, {'v': 1, 'updated': NOW, 'locked': bool(key), 'brands': brands, 'accounts': list(accounts.values()), **({'key': said} if said else {})})


if __name__ == '__main__':
    main()
