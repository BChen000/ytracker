#!/usr/bin/env python3
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

COUNTS = ('views', 'likes', 'comments', 'shares', 'saves')
FIND = {'instagram': r'/(?:reels?|p|tv)/([\w-]+)', 'facebook': r'/(?:reel|videos)/(?:[^/]+/)?(\d+)', 'tiktok': r'/video/(\d+)', 'x': r'/status/(\d+)', 'snapchat': r'/spotlight/([\w-]+)'}
LINK = {'instagram': 'https://www.instagram.com/reel/{}/', 'facebook': 'https://www.facebook.com/reel/{}', 'tiktok': 'https://www.tiktok.com/@{name}/video/{}', 'x': 'https://x.com/{name}/status/{}', 'snapchat': 'https://www.snapchat.com/spotlight/{}'}
NOW = int(os.environ.get('RECORDER_NOW_MS') or time.time() * 1000)


def count(x):
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 else None


def when(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return int(x if x > 1e11 else x * 1000)
    if not x:
        return None
    d = datetime.fromisoformat(str(x).replace('Z', '+00:00'))
    return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp() * 1000)


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def add(old, platform, name, new, source):
    t = when(new.get('time')) or NOW
    if t > NOW + 600_000 or t <= (old.get('updated') or 0):
        sys.exit(f'Nothing saved. A reading from {datetime.fromtimestamp(t / 1000, timezone.utc):%F %H:%M} UTC is not newer than the last one.')
    videos, vh, fresh, odd = {v['id']: dict(v) for v in old.get('videos') or []}, dict(old.get('vh') or {}), 0, []
    for p in new.get('posts') or []:
        found = re.search(FIND[platform], str(p.get('url') or ''))
        ident = found.group(1) if found else str(p.get('id') or '')
        if not ident:
            odd.append(str(p.get('title') or p)[:60])
            continue
        v = videos.get(ident)
        if v is None:
            fresh += 1
            v = videos[ident] = {'id': ident, 'title': str(p.get('title') or '')[:2200], 'url': LINK[platform].format(ident, name=name), 't': when(p.get('posted')), 'kind': 'VIDEO'}
        got = {k: count(p.get(k)) for k in COUNTS}
        if got['views'] is not None and got['views'] < (v.get('views') or 0) * .8:
            odd.append(f"{ident} fell from {v['views']} to {got['views']} views")
            continue
        v.update({k: x for k, x in got.items() if x is not None})
        for k in COUNTS:
            v.setdefault(k, None)
        if p.get('title') and not v.get('title'):
            v['title'] = str(p['title'])[:2200]
        if p.get('cover') and not str(v.get('thumb') or '').startswith('covers/'):
            v['thumb'] = p['cover']
        if count(p.get('seconds')):
            v['dur'] = round(float(p['seconds']), 2)
        v['checked'] = t
        if v['views'] is not None:
            vh.setdefault(ident, []).append([t, v['views']])
    total = lambda k: sum(v.get(k) or 0 for v in videos.values()) if any(v.get(k) is not None for v in videos.values()) else None
    stats = {**{k: total(k) for k in COUNTS}, 'followers': count(new.get('followers')), 'uploads': count(new.get('uploads')) or len(videos)}
    if stats['followers'] is None:
        stats['followers'] = (old.get('stats') or {}).get('followers')
    out = {'v': 1, 'platform': platform, 'id': old.get('id') or new.get('id'), 'handle': name, 'name': new.get('name') or old.get('name') or name, 'avatar': old.get('avatar'), 'updated': t, **({'via': source} if source else {'once': t}),
           'stats': stats, 'samples': (old.get('samples') or []) + [[t, stats['views'], stats['followers'], stats['likes'], stats['comments'], stats['shares']]], 'videos': sorted(videos.values(), key=lambda v: -(v.get('t') or 0)), 'vh': vh}
    return out, fresh, odd


def main():
    if len(sys.argv) not in (5, 6) or sys.argv[1] not in FIND:
        sys.exit('usage: reading.py PLATFORM HANDLE reading.json FOLDER [SOURCE]')
    platform, name, path, folder = sys.argv[1], sys.argv[2].lower().lstrip('@'), sys.argv[3], sys.argv[4]
    file = f"{platform}-{re.sub(r'[^a-z0-9._-]', '_', name)}.json"
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'seed-social', file)
    old = max(load(os.path.join(folder, file)), load(here), key=lambda d: d.get('updated') or 0)
    with open(path, encoding='utf-8') as f:
        new = json.load(f)
    before = (old.get('stats') or {}).get('views') or 0
    out, fresh, odd = add(old, platform, name, new, sys.argv[5] if len(sys.argv) == 6 else None)
    os.makedirs(folder, exist_ok=True)
    spare = os.path.join(folder, file + '.tmp')
    with open(spare, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(spare, os.path.join(folder, file))
    print(f"{platform} @{name}: {out['stats']['views']} views ({(out['stats']['views'] or 0) - before:+}), {len(out['videos'])} posts, {fresh} new")
    for x in odd:
        print('Skipped:', x)


if __name__ == '__main__':
    main()
