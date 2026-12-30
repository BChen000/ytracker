#!/usr/bin/env python3
import base64
import hashlib
import hmac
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
DONE = ('posted', 'failed', 'late', 'by hand')
CURVE = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
PRIVATE = bytes.fromhex('3041020100301306072a8648ce3d020106082a8648ce3d030107042730250201010420')
PUBLIC = bytes.fromhex('3059301306072a8648ce3d020106082a8648ce3d030107034200')
MARK = b'clip1'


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
    enc, mac = halves(private, first, first, public_key(private))
    if head[:5] != MARK or not hmac.compare_digest(tag, tag_of(path, mac, iv, len(head))):
        raise Refused('this clip was locked for another key, so it has to be queued again')
    turn(path, target, enc, iv, len(head))
    if sha(target) != want['sha']:
        raise Refused('this clip was damaged on the way')


def clock(t):
    return datetime.fromtimestamp(t / 1000, ZONE).strftime('%a %b %-d, %-I:%M %p')


def words(plan):
    lines = [plan['title'], '']
    for p in ORDER:
        x = plan['posts'].get(p)
        if x:
            state = {'posted': 'posted ' + (x.get('link') or ''), 'failed': 'failed: ' + (x.get('why') or ''), 'late': 'skipped, too late', 'posting': 'being posted', 'by hand': 'by hand'}.get(x.get('state'), 'waiting' if plan.get('go') or RULES['auto'] else 'needs your yes')
            lines.append(f"- {NAMES[p]}: {clock(when(x['at']))}, {state}".rstrip(', '))
    return '\n'.join(lines) + '\n\n```json\n' + json.dumps(plan, ensure_ascii=False, indent=1) + '\n```\n'


def queue():
    out = []
    for page in range(1, 6):
        rows = hub(f'repos/{REPO}/releases?per_page=100&page={page}')
        for r in rows:
            found = re.search(r'```json\n(.*?)\n```', (r.get('body') or '').replace('\r\n', '\n'), re.S)
            if r.get('draft') and str(r.get('tag_name')).startswith('post-') and found:
                try:
                    plan = json.loads(found[1])
                    plan['posts'], plan['title'], plan['brand']
                    out.append({'id': r['id'], 'files': {a['name']: a for a in r.get('assets') or []}, 'plan': plan})
                except (ValueError, KeyError, TypeError):
                    print(f"::warning::The plan in {r.get('name')} can't be read, so it was left alone.")
        if len(rows) < 100:
            break
    return sorted(out, key=lambda x: min((when(p['at']) for p in x['plan']['posts'].values()), default=0))


def keep(item):
    hub(f"repos/{REPO}/releases/{item['id']}", 'PATCH', {'body': words(item['plan']), 'draft': True})


def todo(items):
    out, used, sent = [], set(), {p: 0 for p in ORDER}
    for i in items:
        for p, x in i['plan']['posts'].items():
            if x.get('state') == 'posted' and NOW - (x.get('t') or 0) < DAY:
                sent[p] += 1
    if not RULES['on']:
        return out
    for i in items:
        if not (i['plan'].get('go') or RULES['auto']):
            continue
        for p in ORDER:
            x = i['plan']['posts'].get(p)
            if not x or x.get('state') in DONE or p not in SENDERS:
                continue
            if x.get('state') != 'posting' and (when(x['at']) > NOW or p in used or sent[p] >= RULES['per_day'].get(p, 25)):
                continue
            out.append((i, p, x))
            used.add(p)
    return out


def fetch(item, name):
    sealed = (item['plan'].get('files') or {}).get(name)
    if sealed:
        path = os.path.join(env('RUNNER_TEMP', '/tmp'), sealed['sha'][:20] + '.mp4')
        if not os.path.exists(path):
            with open(path + '.clip', 'wb') as f:
                f.write(send(f"{API}repos/{REPO}/contents/{sealed['at']}?ref=clips", None, {'Authorization': 'Bearer ' + env('GH_TOKEN', ''), 'Accept': 'application/vnd.github.raw+json', 'User-Agent': 'ytracker'})[2])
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
    tok = next((t for t in signs() if t.get('platform') == 'youtube' and t.get('id') == brand.get('youtube') and t.get('upload')), None)
    if not tok:
        raise Refused("YouTube isn't connected for uploads yet")
    r = social.form(social.GOOGLE, client_id=tok['client_id'], client_secret=tok['client_secret'], refresh_token=tok['refresh'], grant_type='refresh_token')
    sign = {'Authorization': 'Bearer ' + r['access_token']}
    mine = call(social.YT + 'channels?' + q(part='id,contentDetails', mine='true'), None, sign).get('items') or []
    if not mine or mine[0]['id'] != tok['id']:
        raise Refused('this sign-in belongs to a different YouTube channel')
    if x.get('state') == 'posting':
        rows = call(social.YT + 'playlistItems?' + q(part='snippet', playlistId=mine[0]['contentDetails']['relatedPlaylists']['uploads'], maxResults=15), None, sign).get('items') or []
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


def signs():
    try:
        box = json.loads(env('HUB_TOKENS', '{}'))
        with open(env('VAULT_FILE', 'vault/tokens'), 'rb') as f:
            return json.loads(social.unlock(box['key'], f.read()) or '[]')
    except (OSError, ValueError, KeyError, TypeError):
        return []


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
        save = lambda: keep(item)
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
        ids = []
        for p, x in i['plan']['posts'].items():
            if x.get('state') in ('posted', 'by hand') and x.get('link'):
                code = re.search(r'/(?:reel|p)/([\w-]+)', x['link']) if p == 'instagram' else None
                ids.append(f"{p}:{code[1] if code else x['id']}")
        if len(ids) > 1:
            out.append(ids)
    write(path, {'links': out})


def store_clips(files, theirs, waiting):
    origin, work = tool('git', 'remote', 'get-url', 'origin').decode().strip(), tempfile.mkdtemp(prefix='clips_')
    git = lambda *a: tool('git', *a, cwd=work)
    git('init', '-q', '.')
    git('remote', 'add', 'origin', origin)
    new = {os.path.basename(f): seal(f, work, theirs) for f in files}
    for turn_no in range(4):
        old = git('ls-remote', 'origin', 'refs/heads/clips').decode().split('\t')[0].strip()
        have = {}
        if old:
            git('fetch', '-q', '--depth', '1', 'origin', 'clips')
            for line in git('ls-tree', 'FETCH_HEAD').decode().splitlines():
                info, name = line.split('\t', 1)
                have[name] = info.split()[2]
        table = {n: have[n] for n in waiting & set(have)}
        for x in new.values():
            table.setdefault(x['at'], git('hash-object', '-w', x['at']).decode().strip())
        tree = tool('git', 'mktree', data=''.join(f'100644 blob {h}\t{n}\n' for n, h in sorted(table.items())).encode(), cwd=work).decode().strip()
        commit = git('-c', 'user.name=uploader', '-c', 'user.email=uploader@users.noreply.github.com', 'commit-tree', tree, '-m', 'Locked clips waiting to be posted').decode().strip()
        try:
            git('push', '-q', f'--force-with-lease=refs/heads/clips:{old}', 'origin', f'{commit}:refs/heads/clips')
            return new
        except ApiError as e:
            if turn_no == 3 or not re.search('stale|rejected|lock', str(e)):
                raise
            time.sleep(2)


def add(plan_path, files):
    plan = load(plan_path)
    names = {os.path.basename(f) for f in files}
    for p, x in plan['posts'].items():
        when(x['at'])
        if x.get('file') and x['file'] not in names:
            sys.exit(f"{x['file']} is named in the plan but wasn't given")
        if p == 'youtube' and not 0 < len(x.get('title') or '') <= 100:
            sys.exit('The YouTube title needs 1 to 100 letters')
        if len(x.get('text') or '') > (5000 if p == 'youtube' else 2200):
            sys.exit(f'The {NAMES[p]} text is too long')
    for f in files:
        if os.path.getsize(f) > 95_000_000:
            sys.exit(f'{os.path.basename(f)} is over 95 MB')
    waiting = {x['at'] for i in queue() if any(p.get('state') not in DONE for p in i['plan']['posts'].values()) for x in (i['plan'].get('files') or {}).values()}
    plan['files'] = store_clips(files, unb64(call(env('QUEUE_KEY_URL', f"https://{REPO.split('/')[0].lower()}.github.io/{REPO.split('/')[1]}/queue.json"))['key']), waiting)
    tag = 'post-' + time.strftime('%Y%m%d-%H%M%S', time.gmtime())
    hub(f'repos/{REPO}/releases', 'POST', {'tag_name': tag, 'name': plan['title'][:80], 'body': words(plan), 'draft': True})
    print(f"queued as {tag}: " + ', '.join(f"{NAMES[p]} {clock(when(x['at']))}" for p, x in plan['posts'].items()))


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
    elif what == 'key' and len(sys.argv) == 3:
        write(sys.argv[2], {'v': 1, 'key': b64(public_key(own_key()))})
    elif what == 'add' and len(sys.argv) > 3:
        add(sys.argv[2], sys.argv[3:])
    elif what == 'list':
        for i in queue():
            print(words(i['plan']).split('\n\n```')[0] + '\n')
    else:
        sys.exit('usage: post.py due | run | list | links FILE | key FILE | add PLAN.json FILES...')


if __name__ == '__main__':
    main()
