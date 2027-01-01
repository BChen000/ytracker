#!/usr/bin/env python3
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

import social
from social import ApiError, call, clean, env, handle, load, q, when, write

NOW = social.NOW
API = env('GITHUB_API_URL', 'https://api.github.com').rstrip('/') + '/'
REPO = env('GITHUB_REPOSITORY', '')
META_FILES = env('RUPLOAD_BASE', 'https://rupload.facebook.com/')
YT_FILES = env('YT_UPLOAD_BASE', 'https://www.googleapis.com/upload/youtube/v3/')
VERSION = 'v25.0'
MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000
ORDER = ('youtube', 'instagram', 'facebook', 'tiktok')
NAMES = {'youtube': 'YouTube', 'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok'}
RULES = {'on': True, 'auto': False, 'late_hours': 12, 'tries': 3, 'per_day': {'youtube': 20, 'instagram': 25, 'facebook': 25}, **load(env('POSTING_FILE', 'posting.json'))}
WAIT = float(env('POST_WAIT', '15'))
ZONE = ZoneInfo(env('TZ_NAME', 'America/New_York'))
DONE = ('posted', 'failed', 'late', 'by hand', 'cancelled')
CURVE = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
PRIVATE = bytes.fromhex('3041020100301306072a8648ce3d020106082a8648ce3d030107042730250201010420')
PUBLIC = bytes.fromhex('3059301306072a8648ce3d020106082a8648ce3d030107034200')
MARK = b'clip1'
DEVICE = env('YT_DEVICE_URL', 'https://oauth2.googleapis.com/device/code')
YT_SIGNS = env('UPLOADS_FILE', 'uploads/youtube')


class Refused(Exception):
    pass


class Straight(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def send(url, data=None, headers=None, method=None, follow=True, timeout=600):
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(Straight)
    try:
        with opener.open(request, timeout=timeout) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        if not follow and 300 <= e.code < 400:
            return e.code, e.headers, b''
        raw = e.read().decode('utf-8', 'replace')
        try:
            info = json.loads(raw)
            info = info.get('error') or info.get('debug_info') or info
            text = info.get('message') or raw if isinstance(info, dict) else str(info)
        except (ValueError, AttributeError):
            text = raw
        raise ApiError(clean(f'{e.code}: {text}', 400), e.code, retry=e.code >= 500 or e.code == 429) from None
    except (urllib.error.URLError, OSError) as e:
        raise ApiError(clean(e), retry=True) from None


def hub(path, method='GET', body=None):
    raw = send(path if path.startswith('http') else API + path, None if body is None else json.dumps(body).encode(),
               {'Authorization': 'Bearer ' + env('GH_TOKEN', ''), 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json', 'User-Agent': 'ytracker'}, method, timeout=60)[2]
    return json.loads(raw or b'{}')


def form(url, **fields):
    return social.once(url, urllib.parse.urlencode(fields).encode(), {'Content-Type': 'application/x-www-form-urlencoded'})


def tool(*args, data=None, cwd=None):
    r = subprocess.run(args, input=data, capture_output=True, cwd=cwd)
    if r.returncode:
        raise ApiError(clean(r.stderr.decode('utf-8', 'replace') or args[0] + ' failed', 400), retry=args[0] == 'git')
    return r.stdout


def private_key(seed):
    return PRIVATE + (int.from_bytes(seed, 'big') % (CURVE - 1) + 1).to_bytes(32, 'big')


def public_key(private):
    return tool('openssl', 'pkey', '-inform', 'DER', '-pubout', '-outform', 'DER', data=private)[-65:]


def own_key():
    text = env('HUB_TOKENS', '')
    if not text:
        raise Refused('the recorder has no key of its own yet')
    return private_key(hmac.new(text.encode(), b'clips', hashlib.sha512).digest())


def halves(private, theirs, first, second):
    with tempfile.NamedTemporaryFile() as f:
        f.write(PUBLIC + theirs)
        f.flush()
        common = tool('openssl', 'pkeyutl', '-derive', '-keyform', 'DER', '-inkey', '/dev/stdin', '-peerform', 'DER', '-peerkey', f.name, data=private)
    base = hmac.new(common, MARK + first + second, hashlib.sha256).digest()
    return [hmac.new(base, w, hashlib.sha256).digest() for w in (b'lock', b'check')]


def turn(source, target, key, iv, skip=0):
    with open(source, 'rb') as f, open(target, 'wb') as out:
        f.seek(skip)
        p = subprocess.Popen(['openssl', 'enc', '-aes-256-ctr', '-K', key.hex(), '-iv', iv.hex()], stdin=subprocess.PIPE, stdout=out)
        for part in iter(lambda: f.read(1 << 20), b''):
            p.stdin.write(part)
        p.stdin.close()
        if p.wait():
            raise ApiError('openssl failed')


def tag_of(path, key, iv, skip=0):
    h = hmac.new(key, iv, hashlib.sha256)
    with open(path, 'rb') as f:
        f.seek(skip)
        for part in iter(lambda: f.read(1 << 20), b''):
            h.update(part)
    return h.digest()


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def seal(path, folder, theirs):
    mine = private_key(secrets.token_bytes(64))
    first = public_key(mine)
    enc, mac = halves(mine, theirs, first, theirs)
    iv, whole = secrets.token_bytes(8) + bytes(8), sha(path)
    name = f'{whole[:20]}.clip'
    body = os.path.join(folder, name + '.part')
    turn(path, body, enc, iv)
    with open(os.path.join(folder, name), 'wb') as out, open(body, 'rb') as f:
        out.write(MARK + first + tag_of(body, mac, iv) + iv)
        for part in iter(lambda: f.read(1 << 20), b''):
            out.write(part)
    os.remove(body)
    return {'at': name, 'sha': whole, 'size': os.path.getsize(path)}


def unseal(path, target, want):
    with open(path, 'rb') as f:
        head = f.read(len(MARK) + 65 + 32 + 16)
    first, tag, iv = head[5:70], head[70:102], head[102:118]
    private = own_key()
    if head[:5] != MARK or len(iv) != 16:
        raise Refused('this file was not locked by the uploader')
    try:
        enc, mac = halves(private, first, first, public_key(private))
    except ApiError:
        raise Refused('this file was not locked by the uploader') from None
    if not hmac.compare_digest(tag, tag_of(path, mac, iv, len(head))):
        raise Refused('this clip was locked for another key, so it has to be queued again')
    turn(path, target, enc, iv, len(head))
    if want and sha(target) != want['sha']:
        raise Refused('this clip was damaged on the way')


def clock(t):
    return datetime.fromtimestamp(t / 1000, ZONE).strftime('%a %b %-d, %-I:%M %p')


def words(plan):
    lines = [plan['title'], '']
    for p in ORDER:
        x = plan['posts'].get(p)
        if x:
            state = {'posted': 'posted ' + (x.get('link') or ''), 'failed': 'failed: ' + (x.get('why') or ''), 'late': 'skipped, too late', 'posting': 'being posted', 'by hand': 'by hand', 'cancelled': 'cancelled'}.get(x.get('state'), 'still uploading' if plan.get('loading') else 'waiting' if plan.get('go') or RULES['auto'] else 'needs your yes')
            lines.append(f"- {NAMES[p]}: {clock(when(x['at']))}, {state}".rstrip(', '))
    return '\n'.join(lines) + '\n\n```json\n' + json.dumps(plan, ensure_ascii=False, indent=1) + '\n```\n'


def read(body):
    found = re.search(r'```json\n(.*?)\n```', (body or '').replace('\r\n', '\n'), re.S)
    if not found:
        return None
    plan = json.loads(found[1])
    plan['posts'], plan['title'], plan['brand']
    return plan


def label(r):
    tag = str(r.get('tag_name') or '')
    return tag if tag.startswith('post-') else f"post-{r['id']}"


def queue():
    out = []
    for page in range(1, 6):
        rows = hub(f'repos/{REPO}/releases?per_page=100&page={page}')
        for r in rows:
            if r.get('draft'):
                try:
                    plan = read(r.get('body'))
                    if plan:
                        out.append({'id': r['id'], 'tag': label(r), 'files': {a['name']: a for a in r.get('assets') or []}, 'plan': plan})
                except (ValueError, KeyError, TypeError):
                    print(f"::warning::The plan in {r.get('name')} can't be read, so it was left alone.")
        if len(rows) < 100:
            break
    return sorted(out, key=lambda x: min((when(p['at']) for p in x['plan']['posts'].values()), default=0))


def renew(item, mine=None):
    fresh = read(hub(f"repos/{REPO}/releases/{item['id']}").get('body'))
    if not fresh:
        return
    plan = item['plan']
    for p, x in fresh['posts'].items():
        if p != mine:
            have = plan['posts'].setdefault(p, {})
            have.clear()
            have.update(x)
    for k in [k for k in plan if k not in fresh]:
        del plan[k]
    plan.update({k: v for k, v in fresh.items() if k != 'posts'})


def keep(item, mine=None):
    if mine:
        try:
            renew(item, mine)
        except (ApiError, ValueError, KeyError, TypeError):
            pass
    hub(f"repos/{REPO}/releases/{item['id']}", 'PATCH', {'tag_name': item['tag'], 'body': words(item['plan']), 'draft': True})


def due(plan, x):
    if plan.get('loading') or not (plan.get('go') or RULES['auto']) or x.get('state') in DONE:
        return False
    return x.get('state') == 'posting' or when(x['at']) <= NOW


def todo(items):
    out, used, sent = [], set(), {p: 0 for p in ORDER}
    for i in items:
        for p, x in i['plan']['posts'].items():
            if x.get('state') == 'posted' and NOW - (x.get('t') or 0) < DAY:
                sent[p] += 1
    if not RULES['on']:
        return out
    for i in items:
        for p in ORDER:
            x = i['plan']['posts'].get(p)
            if not x or p not in SENDERS or not due(i['plan'], x):
                continue
            if x.get('state') != 'posting' and (p in used or sent[p] >= RULES['per_day'].get(p, 25)):
                continue
            out.append((i, p, x))
            used.add(p)
    return out


def clip(name):
    return send(f'{API}repos/{REPO}/contents/{name}?ref=clips', None, {'Authorization': 'Bearer ' + env('GH_TOKEN', ''), 'Accept': 'application/vnd.github.raw+json', 'User-Agent': 'ytracker'})[2]


def pieces(f):
    return [f"{f['at']}.{k}" for k in range(f['parts'])] if f.get('parts') else [f['at']]


def fetch(item, name):
    sealed = (item['plan'].get('files') or {}).get(name)
    if sealed:
        path = os.path.join(env('RUNNER_TEMP', '/tmp'), sealed['sha'][:20] + '.mp4')
        if not os.path.exists(path):
            with open(path + '.clip', 'wb') as f:
                for n in pieces(sealed):
                    f.write(clip(n))
            unseal(path + '.clip', path + '.open', sealed)
            os.replace(path + '.open', path)
            os.remove(path + '.clip')
        return path
    asset = item['files'].get(name)
    if not asset:
        raise Refused(f'{name} is missing from this draft')
    path = os.path.join(env('RUNNER_TEMP', '/tmp'), f"{asset['id']}-{re.sub(r'[^A-Za-z0-9._-]', '_', name)}")
    if not (os.path.exists(path) and os.path.getsize(path) == asset['size']):
        code, headers, raw = send(asset['url'], None, {'Authorization': 'Bearer ' + env('GH_TOKEN', ''), 'Accept': 'application/octet-stream', 'User-Agent': 'ytracker'}, follow=False)
        if 300 <= code < 400:
            raw = send(headers['Location'], None, {'User-Agent': 'ytracker'})[2]
        with open(path, 'wb') as f:
            f.write(raw)
    if os.path.getsize(path) != asset['size']:
        raise ApiError(f'{name} came down incomplete', retry=True)
    return path


def push(url, path, token):
    size = os.path.getsize(path)
    with open(path, 'rb') as f:
        send(url, f, {'Authorization': 'OAuth ' + token, 'offset': '0', 'file_size': str(size), 'Content-Length': str(size), 'Content-Type': 'application/octet-stream'}, 'POST')


def until(look, good, bad, minutes=12):
    end = time.time() + minutes * 60 * min(1, WAIT)
    while True:
        state, why = look()
        if state in good:
            return state
        if state in bad:
            raise Refused(why or state)
        if time.time() > end:
            raise ApiError('it is still being processed', retry=True)
        time.sleep(WAIT)


def instagram(item, x, brand, save):
    token = env('META_TOKEN', '')
    me = social.find_instagram(token, brand)
    base = social.GRAPH

    def look():
        r = call(base + x['box'] + '?' + q(fields='status_code,status', access_token=token))
        return r.get('status_code'), clean(r.get('status') or '')

    def newest():
        for m in call(f'{base}{me}/media?' + q(fields='id,permalink,caption,timestamp', limit=10, access_token=token)).get('data') or []:
            if when(m.get('timestamp')) >= x['began'] - 5 * MINUTE and (m.get('caption') or '').strip() == (x.get('text') or '').strip():
                return m
        return None

    if x.get('box') and look()[0] in ('EXPIRED', 'ERROR'):
        x.pop('box')
    if x.get('state') == 'posting' and x.get('box') and look()[0] == 'PUBLISHED':
        m = newest()
        return {'id': m and m['id'], 'link': m and m['permalink']}
    if not x.get('box'):
        fields = {'media_type': 'REELS', 'upload_type': 'resumable', 'caption': x.get('text') or '', 'share_to_feed': 'true', 'access_token': token}
        if x.get('cover') is not None:
            fields['thumb_offset'] = int(float(x['cover']) * 1000)
        r = form(f'{base}{me}/media', **fields)
        push(r.get('uri') or f"{META_FILES}ig-api-upload/{VERSION}/{r['id']}", fetch(item, x['file']), token)
        x['box'] = r['id']
        save()
    until(look, ('FINISHED', 'PUBLISHED'), ('ERROR', 'EXPIRED'))
    x.update(state='posting', began=x.get('began') or NOW)
    save()
    try:
        ident = form(f'{base}{me}/media_publish', creation_id=x['box'], access_token=token)['id']
    except ApiError as e:
        if look()[0] != 'PUBLISHED':
            raise
        m = newest()
        if not m:
            raise ApiError(f'it may be up already: {e}', retry=True) from None
        return {'id': m['id'], 'link': m['permalink']}
    return {'id': ident, 'link': call(base + ident + '?' + q(fields='permalink', access_token=token)).get('permalink')}


def facebook(item, x, brand, save):
    base = social.GRAPH
    me = social.find_page(env('META_TOKEN', ''), brand, env('STORE', 'store'))
    token = call(f'{base}{me}?' + q(fields='access_token', access_token=env('META_TOKEN', ''))).get('access_token')
    if not token:
        raise Refused("the key can't post as this Page. Tick pages_manage_posts when you make it")

    def look():
        s = call(base + x['box'] + '?' + q(fields='status', access_token=token)).get('status') or {}
        for phase in ('uploading_phase', 'processing_phase', 'publishing_phase'):
            p = s.get(phase) or {}
            if p.get('status') == 'error':
                return 'error', clean((p.get('errors') or [p.get('error') or {}])[0].get('message') or 'Facebook refused the video')
        return {'complete': 'up', 'in_progress': 'going'}.get((s.get('publishing_phase') or {}).get('status'), 'not sent'), ''

    if x.get('state') == 'posting' and x.get('box') and look()[0] in ('up', 'going'):
        until(look, ('up',), ('error',))
        return {'id': x['box'], 'link': 'https://www.facebook.com/reel/' + x['box']}
    if not x.get('box'):
        r = form(f'{base}{me}/video_reels', upload_phase='start', access_token=token)
        push(r.get('upload_url') or f"{META_FILES}video-upload/{VERSION}/{r['video_id']}", fetch(item, x['file']), token)
        x['box'] = str(r['video_id'])
        save()
    x.update(state='posting', began=NOW)
    save()
    form(f'{base}{me}/video_reels', upload_phase='finish', video_id=x['box'], video_state='PUBLISHED', description=x.get('text') or '', access_token=token)
    until(look, ('up',), ('error',))
    return {'id': x['box'], 'link': 'https://www.facebook.com/reel/' + x['box']}


def youtube(item, x, brand, save):
    kept = signs().get(brand.get('youtube'))
    if not kept:
        raise Refused("YouTube isn't connected for uploads yet")
    r = social.form(social.GOOGLE, client_id=env('YT_OAUTH_CLIENT_ID', ''), client_secret=env('YT_OAUTH_CLIENT_SECRET', ''), refresh_token=kept['refresh'], grant_type='refresh_token')
    sign = {'Authorization': 'Bearer ' + r['access_token']}
    mine = own_channel(sign)
    if mine.get('id') != brand['youtube']:
        raise Refused('this sign-in belongs to a different YouTube channel')
    if x.get('state') == 'posting':
        rows = call(social.YT + 'playlistItems?' + q(part='snippet', playlistId=mine['contentDetails']['relatedPlaylists']['uploads'], maxResults=15), None, sign).get('items') or []
        for v in rows:
            if v['snippet']['title'].strip() == x['title'].strip() and when(v['snippet']['publishedAt']) >= x['began'] - 5 * MINUTE:
                ident = v['snippet']['resourceId']['videoId']
                return {'id': ident, 'link': 'https://www.youtube.com/shorts/' + ident}
    path = fetch(item, x['file'])
    size = str(os.path.getsize(path))
    body = {'snippet': {'title': x['title'], 'description': x.get('text') or '', 'tags': x.get('tags') or [], 'categoryId': str(x.get('category') or 24)}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': bool(x.get('realistic_ai'))}}
    head = send(YT_FILES + 'videos?uploadType=resumable&part=snippet,status', json.dumps(body).encode(), {**sign, 'Content-Type': 'application/json; charset=UTF-8', 'X-Upload-Content-Length': size, 'X-Upload-Content-Type': 'video/mp4'}, 'POST')[1]
    x.update(state='posting', began=NOW)
    save()
    with open(path, 'rb') as f:
        got = json.loads(send(head['Location'], f, {**sign, 'Content-Length': size, 'Content-Type': 'video/mp4'}, 'PUT')[2])
    if (got.get('status') or {}).get('privacyStatus') != 'public':
        print(f"::warning::YouTube set {got['id']} to {(got.get('status') or {}).get('privacyStatus')}.")
    return {'id': got['id'], 'link': 'https://www.youtube.com/shorts/' + got['id']}


SENDERS = {'instagram': instagram, 'facebook': facebook, 'youtube': youtube}


def hub_key():
    try:
        return json.loads(env('HUB_TOKENS', '{}'))['key']
    except (ValueError, KeyError, TypeError):
        raise Refused('the recorder has no key of its own yet') from None


def signs():
    try:
        with open(YT_SIGNS, 'rb') as f:
            return json.loads(social.unlock(hub_key(), f.read()) or '{}')
    except (OSError, ValueError):
        return {}


def own_channel(sign):
    return (call(social.YT + 'channels?' + q(part='id,snippet,contentDetails', mine='true'), None, sign).get('items') or [{}])[0]


def tell(text):
    have = next((r for r in hub(f'repos/{REPO}/releases?per_page=100') if r.get('draft') and r.get('tag_name') == 'youtube-sign-in'), None)
    body = {'tag_name': 'youtube-sign-in', 'name': 'YouTube sign-in', 'body': text, 'draft': True}
    hub(f"repos/{REPO}/releases/{have['id']}" if have else f'repos/{REPO}/releases', 'PATCH' if have else 'POST', body)


def signin(name):
    brand = next((b for b in load('brands.json').get('brands') or [] if b['name'].lower() == name.strip().lower()), None)
    app = {'client_id': env('YT_OAUTH_CLIENT_ID', ''), 'client_secret': env('YT_OAUTH_CLIENT_SECRET', '')}
    if not brand or not brand.get('youtube'):
        raise Refused(f'{name} has no YouTube channel in brands.json')
    if not all(app.values()):
        raise Refused('YT_OAUTH_CLIENT_ID and YT_OAUTH_CLIENT_SECRET are not saved on GitHub yet')
    head = {'Content-Type': 'application/x-www-form-urlencoded'}
    r = json.loads(send(DEVICE, urllib.parse.urlencode({'client_id': app['client_id'], 'scope': 'https://www.googleapis.com/auth/youtube'}).encode(), head)[2])
    gap, end = float(r.get('interval') or 5), time.time() + min(float(r.get('expires_in') or 1800), 1800)
    tell(f"{brand['name']}: open {r.get('verification_url') or 'https://www.google.com/device'}, type {r['user_code']}, and pick the {brand['name']} channel. Good until {clock(end * 1000)}.")
    print('Waiting for the sign-in.')
    while time.time() < end:
        time.sleep(min(gap, WAIT))
        try:
            got = json.loads(send(social.GOOGLE, urllib.parse.urlencode({**app, 'device_code': r['device_code'], 'grant_type': 'urn:ietf:params:oauth:grant-type:device_code'}).encode(), head)[2])
            break
        except ApiError as e:
            if 'slow_down' in str(e):
                gap += 5
            elif 'authorization_pending' not in str(e) and not e.retry:
                tell(f"{brand['name']}: the sign-in was refused. {clean(e)}")
                raise
    else:
        tell(f"{brand['name']}: nobody typed the code in time. Start again.")
        raise Refused('nobody typed the code in time')
    mine = own_channel({'Authorization': 'Bearer ' + got['access_token']})
    if mine.get('id') != brand['youtube']:
        seen = (mine.get('snippet') or {}).get('title') or 'no channel'
        tell(f"{brand['name']}: that signed in {seen}, not {brand['name']}. Start again and pick {brand['name']}.")
        raise Refused(f'that was {seen}')
    if not got.get('refresh_token'):
        raise Refused('Google gave no lasting sign-in')
    write(YT_SIGNS, social.lock(hub_key(), json.dumps({**signs(), brand['youtube']: {'refresh': got['refresh_token'], 't': NOW}}).encode()))
    tell(f"{brand['name']}: connected for uploads.")
    print(f"{brand['name']} is connected for uploads.")


def plain(e):
    text = clean(e, 400)
    if getattr(e, 'denied', False):
        return f'the key may not post. Make a new one with the two posting permissions ticked. It said: {text}'
    if getattr(e, 'auth', False):
        return f'the sign-in no longer works. It said: {text}'
    return text


def run():
    brands, bad = {b['name']: b for b in load('brands.json').get('brands') or []}, 0
    for item, p, x in todo(queue()):
        plan = item['plan']
        label = f"{NAMES[p]}: {plan['title'][:60]}"
        save = lambda: keep(item, p)
        try:
            renew(item)
        except (ApiError, ValueError, KeyError, TypeError) as e:
            print(f"::warning::{label} waits for the next run, because GitHub didn't answer: {plain(e)}")
            continue
        if not due(plan, x):
            print(f'{label} was changed on the Posts page, so it was left alone.')
            continue
        if x.get('state') != 'posting' and NOW - when(x['at']) > RULES['late_hours'] * HOUR:
            x['state'] = 'late'
            save()
            print(f'::warning::{label} was more than {RULES["late_hours"]} hours late, so it was skipped.')
            bad += 1
            continue
        try:
            brand = brands.get(plan['brand'])
            if not brand or p != 'youtube' and not brand.get(p):
                raise Refused(f"{plan['brand']} has no {NAMES[p]} account in brands.json")
            got = SENDERS[p](item, x, brand, save)
            for k in ('box', 'began', 'why', 'tries'):
                x.pop(k, None)
            x.update(state='posted', t=NOW, **got)
            print(f"{label} is up: {got.get('link')}")
        except (Refused, ApiError, KeyError, ValueError, TypeError) as e:
            x['tries'] = x.get('tries', 0) + 1
            x['why'] = plain(e)
            again = isinstance(e, ApiError) and (e.retry or e.limit) and x['tries'] < RULES['tries']
            if not again:
                x['state'] = 'failed'
                bad += 1
            print(f"::{'warning' if again else 'error'}::{label}: {x['why']}{' Trying again in 10 minutes.' if again else ''}")
        save()
    return bad


def links(path):
    out = []
    for i in queue():
        ids = [i['plan']['with']] if i['plan'].get('with') else []
        for p, x in i['plan']['posts'].items():
            if x.get('state') in ('posted', 'by hand') and x.get('link'):
                code = re.search(r'/(?:reel|p)/([\w-]+)', x['link']) if p == 'instagram' else None
                ids.append(f"{p}:{code[1] if code else x['id']}")
        if len(ids) > 1:
            out.append(ids)
    write(path, {'links': out})


def may(token):
    for path, read in (('debug_token?' + q(input_token=token, access_token=token), lambda r: set(r['data']['scopes'])), ('me/permissions?' + q(access_token=token), lambda r: {x['permission'] for x in r['data'] if x.get('status') == 'granted'})):
        try:
            return read(call(social.GRAPH + path))
        except (ApiError, KeyError, TypeError):
            pass
    return None


BOXES = {'instagram': ('instagram_basic', 'instagram_manage_insights', 'instagram_content_publish'), 'facebook': ('pages_show_list', 'pages_read_engagement', 'read_insights', 'pages_manage_posts')}


def status(folder):
    brands, seen, keyed = load('brands.json').get('brands') or [], load(os.path.join(folder, 'social.json')), bool(env('META_TOKEN', ''))
    given, kept, rows = may(env('META_TOKEN', '')) if keyed else set(), signs(), []
    for p, name in {**NAMES, 'x': 'X', 'snapchat': 'Snapchat'}.items():
        mine = load(os.path.join(folder, 'channels.json')).get('channels') or [] if p == 'youtube' else [a for a in seen.get('accounts') or [] if a['platform'] == p]
        if not mine:
            continue
        last, wrong = max(a.get('updated') or 0 for a in mine), next((a['error'] for a in mine if a.get('error')), None)
        *read, need = BOXES.get(p, (None,))
        lacks = [b for b in read if keyed and given is not None and b not in given]
        numbers = [-1, f'The key needs {lacks[0]}', ''] if len(lacks) == 1 else [-1, f'The key needs {len(lacks)} more boxes', ', '.join(lacks)] if lacks else [-1, 'Stopped', clean(wrong.split(' Meta said:')[0], 160)] if wrong else [0, 'By hand', 'last on ' + clock(last)[4:].split(',')[0]] if any(a.get('once') for a in mine) else [1, 'By itself', 'every 10 minutes, last at ' + clock(last).split(', ')[1]]
        ready = [b['name'] for b in brands if b.get(p) and (b[p] in kept if p == 'youtube' else need in (given or ()) and (seen.get('key') or {}).get(f'{p}:{handle(b[p])}', '-') is None)]
        posting = [1, 'By itself', ', '.join(ready)] if ready else [0, 'Not tried yet', ''] if need and keyed and (given is None or need in given) else [-1, 'The key needs ' + need, ''] if need and keyed else [0, 'Waits for the Meta key', ''] if need else {'youtube': [0, 'Waits for a sign-in', ''], 'tiktok': [0, 'In batches', 'scheduled through Chrome']}.get(p, [0, 'Not set up', ''])
        rows.append({'p': p, 'name': name, 'numbers': numbers, 'posting': posting, 'fix': bool(need and (numbers[0] < 1 or posting[0] < 1))})
    posts = [{'p': p, 'brand': i['plan']['brand'], 'title': i['plan']['title'], 'link': x.get('link'), 't': x.get('t') or when(x['at']), 'state': x.get('state') or ('waiting' if i['plan'].get('go') or RULES['auto'] else 'asked')} for i in queue() if not i['plan'].get('loading') for p, x in i['plan']['posts'].items()]
    shown = {'posted': ('posted',), 'waiting': ('waiting', 'posting', 'asked'), 'failed': ('failed', 'late')}
    out = {'v': 1, 't': NOW, 'on': RULES['on'], 'rows': rows, **{k: sorted(({n: x[n] for n in ('p', 'brand', 't', 'state') + (('title', 'link') if k == 'posted' else ())} for x in posts if x['state'] in w), key=lambda x: x['t'] * (1 if k == 'waiting' else -1))[:30] for k, w in shown.items()}}
    write(os.path.join(folder, 'status.json'), out)
    write(os.path.join(folder, 'status.svg'), sketch(out).encode())


def sketch(out):
    inks = {'youtube': ('#2466bd', '#3987e5'), 'instagram': ('#d23f7a', '#d55181'), 'tiktok': ('#b47400', '#c98500'), 'facebook': ('#8f3fd6', '#b07bf2'), 'x': ('#1c1e1f', '#eef1f2'), 'snapchat': ('#00866a', '#00a888')}
    text = lambda x, y, pair: f'<text x="{x}" y="{y}"><tspan class="{("b", "n", "g")[pair[0] + 1]}">{html.escape(pair[1])}</tspan>' + (f'<tspan class="s" dx="8">{html.escape(pair[2][:46])}</tspan>' if pair[2] else '') + '</text>'
    high, body = 62 + 34 * len(out['rows']), []
    for k, r in enumerate(out['rows']):
        y = 56 + 34 * k
        body.append(f'<line x1="0" x2="860" y1="{y - 22}" y2="{y - 22}"/><circle class="{r["p"]}" cx="12" cy="{y - 5}" r="5.5"/><text class="n" x="30" y="{y}">{r["name"]}</text>' + text(150, y, r['numbers']) + text(500, y, r['posting']))
    style = 'text{font:14px -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;fill:#1f2328}.n,.g,.b{font-weight:600}.g{fill:#00642c}.b{fill:#a5200f}.s{fill:#59636e}line{stroke:#d1d9e0}circle{fill:none;stroke-width:3}' + ''.join(f'.{p}{{stroke:{c[0]}}}' for p, c in inks.items())
    dark = 'text{fill:#f0f6fc}.g{fill:#2bd46b}.b{fill:#ff7c60}.s{fill:#9198a1}line{stroke:#3d444d}' + ''.join(f'.{p}{{stroke:{c[1]}}}' for p, c in inks.items())
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 {high}" width="860" height="{high}" role="img" aria-label="What updates and posts by itself"><style>{style}@media(prefers-color-scheme:dark){{{dark}}}</style><text class="s" x="150" y="20">Numbers</text><text class="s" x="500" y="20">Posting</text>{"".join(body)}<text class="s" x="0" y="{high - 6}" style="font-size:12px">Checked {clock(out["t"])[4:]}</text></svg>'


def branch():
    git = lambda *a: tool('git', *a).decode()
    old = git('ls-remote', 'origin', 'refs/heads/clips').split('\t')[0].strip()
    if not old:
        return '', {}
    git('fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', 'refs/heads/clips')
    return old, {line.split('\t', 1)[1]: line.split('\t', 1)[0].split()[2] for line in git('ls-tree', old).splitlines()}


def rewrite(change):
    for left in (3, 2, 1, 0):
        old, table = branch()
        new = change(old, table)
        if new == table:
            return
        tree = tool('git', 'mktree', '--missing', data=''.join(f'100644 blob {h}\t{n}\n' for n, h in sorted(new.items())).encode()).decode().strip()
        commit = tool('git', '-c', 'user.name=uploader', '-c', 'user.email=uploader@users.noreply.github.com', 'commit-tree', tree, '-m', 'Locked clips waiting to be posted').decode().strip()
        try:
            tool('git', 'push', '-q', f'--force-with-lease=refs/heads/clips:{old}', 'origin', f'{commit}:refs/heads/clips')
            return
        except ApiError as e:
            if not left or not re.search('stale|rejected|lock', str(e)):
                raise
            time.sleep(2)


def drop_off(order, files):
    theirs = unb64(call(env('QUEUE_KEY_URL', f"https://{REPO.split('/')[0].lower()}.github.io/{REPO.split('/')[1]}/queue.json"))['key'])
    with tempfile.TemporaryDirectory() as folder:
        fresh = {}
        for f in files:
            x = seal(f, folder, theirs)
            order['plan'].setdefault('files', {})[os.path.basename(f)] = x
            fresh[x['at']] = tool('git', 'hash-object', '-w', os.path.join(folder, x['at'])).decode().strip()
        note = os.path.join(folder, 'order.json')
        with open(note, 'w', encoding='utf-8') as f:
            json.dump(order, f, ensure_ascii=False)
        x = seal(note, folder, theirs)
        fresh[f"order-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{secrets.token_hex(3)}.clip"] = tool('git', 'hash-object', '-w', os.path.join(folder, x['at'])).decode().strip()
        rewrite(lambda old, table: {**fresh, **table})


def check(plan, names):
    for p, x in plan['posts'].items():
        when(x['at'])
        if x.get('file') and x['file'] not in names:
            sys.exit(f"{x['file']} is named in the plan but wasn't given")
        if p == 'youtube' and not 0 < len(x.get('title') or '') <= 100:
            sys.exit('The YouTube title needs 1 to 100 letters')
        if len(x.get('text') or '') > (5000 if p == 'youtube' else 2200):
            sys.exit(f'The {NAMES[p]} text is too long')


def add(plan_path, files):
    plan = load(plan_path)
    check(plan, {os.path.basename(f) for f in files})
    for f in files:
        if os.path.getsize(f) > 95_000_000:
            sys.exit(f'{os.path.basename(f)} is over 95 MB')
    tag = f"post-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{secrets.token_hex(2)}"
    drop_off({'do': 'add', 'tag': tag, 'plan': plan}, files)
    print(f"dropped off as {tag}: " + ', '.join(f"{NAMES[p]} {clock(when(x['at']))}" for p, x in plan['posts'].items()))


def merge(plan, new):
    for k, v in new.items():
        if k == 'posts':
            for p, x in v.items():
                have = plan['posts'].setdefault(p, {})
                if have.get('state') not in ('posted', 'posting', 'by hand'):
                    have.update(x)
                    if have.get('state') in ('failed', 'late', 'cancelled'):
                        for gone in ('state', 'why', 'tries', 'box', 'began'):
                            have.pop(gone, None)
        elif k != 'files':
            plan[k] = v


def take():
    tip, table = branch()
    if not table:
        return
    items, seen = {i['tag']: i for i in queue()}, set()
    with tempfile.TemporaryDirectory() as folder:
        for n in sorted(n for n in table if n.startswith('order-')):
            path = os.path.join(folder, n)
            try:
                with open(path, 'wb') as f:
                    f.write(clip(n))
                unseal(path, path + '.json', None)
                order = load(path + '.json')
                have = items.get(order['tag'])
                if order['do'] == 'add' and not have:
                    r = hub(f'repos/{REPO}/releases', 'POST', {'tag_name': order['tag'], 'name': order['plan']['title'][:80], 'body': words(order['plan']), 'draft': True, 'target_commitish': 'data'})
                    items[order['tag']] = {'id': r['id'], 'tag': order['tag'], 'files': {}, 'plan': order['plan']}
                elif order['do'] == 'change' and have:
                    merge(have['plan'], order['plan'])
                    keep(have)
                elif order['do'] == 'cancel' and have:
                    for x in have['plan']['posts'].values():
                        if x.get('state') not in (*DONE, 'posting'):
                            x['state'] = 'cancelled'
                    keep(have)
                print(f"{order['do']}: {order['tag']}")
            except (Refused, KeyError, ValueError, TypeError) as e:
                print(f'::warning::An order could not be read, so it was dropped: {plain(e)}')
            except ApiError as e:
                print(f'::warning::An order has to wait for the next run: {plain(e)}')
                continue
            seen.add(n)
    wanted = lambda x: x.get('state') not in DONE or x.get('state') in ('failed', 'late') and NOW - when(x['at']) < 7 * DAY
    needed = {n for i in items.values() if any(wanted(x) for x in i['plan']['posts'].values()) for f in (i['plan'].get('files') or {}).values() for n in pieces(f)}
    rewrite(lambda old, now: {n: h for n, h in now.items() if n not in seen and (n in needed or n.startswith('order-') or old != tip)})


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def unb64(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else ''
    if what == 'due':
        print('yes' if todo(queue()) else 'no')
    elif what == 'run':
        sys.exit(1 if run() else 0)
    elif what == 'links' and len(sys.argv) == 3:
        links(sys.argv[2])
    elif what == 'status' and len(sys.argv) == 3:
        status(sys.argv[2])
    elif what == 'key' and len(sys.argv) == 3:
        write(sys.argv[2], {'v': 1, 'key': b64(public_key(own_key()))})
    elif what == 'add' and len(sys.argv) > 3:
        add(sys.argv[2], sys.argv[3:])
    elif what == 'take':
        take()
    elif what == 'signin' and len(sys.argv) == 3:
        try:
            signin(sys.argv[2])
        except (Refused, ApiError) as e:
            sys.exit(f'::error::{plain(e)}')
    elif what == 'change' and len(sys.argv) == 4:
        drop_off({'do': 'change', 'tag': sys.argv[2], 'plan': load(sys.argv[3])}, [])
        print('dropped off')
    elif what == 'cancel' and len(sys.argv) == 3:
        drop_off({'do': 'cancel', 'tag': sys.argv[2], 'plan': {}}, [])
        print('dropped off')
    elif what == 'list':
        for i in queue():
            print(i['tag'] + '\n' + words(i['plan']).split('\n\n```')[0] + '\n')
    else:
        sys.exit('usage: post.py take | due | run | list | links FILE | status FOLDER | key FILE | add PLAN.json FILES... | change TAG PLAN.json | cancel TAG | signin BRAND')


if __name__ == '__main__':
    main()
