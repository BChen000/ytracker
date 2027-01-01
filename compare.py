#!/usr/bin/env python3
import bisect
import hashlib
import json
import math
import os
import re
import statistics
import sys
import time

NOW = int(os.environ.get('RECORDER_NOW_MS') or time.time() * 1000)
HOUR = 3_600_000
MARKS = [('1h', 1), ('6h', 6), ('24h', 24), ('72h', 72), ('7d', 168), ('14d', 336), ('30d', 720)]
NEAR = 30
NEAR_MIN = 8
PLATFORMS = ['youtube', 'instagram', 'facebook', 'tiktok', 'x', 'snapchat']


def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def load(path, blank):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return blank


def write(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)


def between(pts, age):
    i = bisect.bisect_left([p[0] for p in pts], age)
    if i < len(pts) and pts[i][0] == age:
        return pts[i][1], 0
    if i == 0 or i == len(pts):
        return None
    a, b = pts[i - 1], pts[i]
    return round(a[1] + (b[1] - a[1]) * (age - a[0]) / (b[0] - a[0])), min(age - a[0], b[0] - age)


def hourly(H, t):
    if not H or not H.get('first') or not H.get('last') or not H['first'][0] <= t <= H['last'][0]:
        return None
    v, blind = H['first'][1], 0
    if not num(v):
        return None
    for hs, seen, guess in H['b']:
        if hs >= t:
            break
        part = min(1, (t - hs) / HOUR)
        v += (seen + guess) * part
        if guess and t - hs < 12 * HOUR:
            blind += 1
    return round(v), 5 * 3600 if blind > 3 else 0


def step(rows, t, i):
    if not rows or rows[0][0] > t:
        return None
    return rows[bisect.bisect_right([r[0] for r in rows], t) - 1][i]


def marks(born, now_views, points, H, reacts, late=0):
    out = {}
    if not born:
        return out
    for name, hours in MARKS:
        t = born + hours * HOUR
        if t > NOW:
            break
        if hours <= late:
            continue
        age = hours * 3600
        got = between(points, age) if points else None
        if got is None:
            got = hourly(H, t)
        if got is None:
            continue
        v, gap = got
        if gap > max(900, age * .25):
            continue
        if now_views is not None:
            v = min(v, now_views)
        out[name] = [v, step(reacts, t, 1), step(reacts, t, 2), int(gap > max(900, age * .05))]
    return out


def words(text):
    text = (text or '').split('\n')[0]
    text = re.sub(r'#\w+', ' ', text.lower())
    drop = {'marble', 'marbles', 'play', 'plays', 'played', 'playing', 'the', 'and', 'with', 'but', 'its', 'for', 'this', 'that', 'one', 'can', 'you', 'little', 'by', 'on', 'of', 'in', 'to', 'it', 'is', 'as', 'a', 'an', 'vs', 'song', 'high'}
    return {w for w in re.findall(r"[\wäöüéèê]+", text.replace("'", '')) if len(w) > 1 and w not in drop}


def alike(a, b):
    lines = [[words(p['title'])] + ([words(p['text'])] if p['p'] == 'youtube' and p.get('text') else []) for p in (a, b)]
    return max(len(x & y) / (len(x | y) or 1) for x in lines[0] for y in lines[1])


def code(platform, v):
    if platform == 'instagram':
        m = re.search(r'/(?:reel|p|tv)/([\w-]+)', v.get('url') or '')
        return m.group(1) if m else str(v['id'])
    return str(v['id'])


def gather(store, brands, notes):
    posts, texts = {}, load(os.path.join(store, 'social', 'youtube-text.json'), {})
    for b in brands:
        cid = b.get('youtube')
        d = load(os.path.join(store, 'data', f'{cid}.json'), None) if cid else None
        for r in (d or {}).get('latest', {}).get('videos') or []:
            vid, title, thumb, born, short, views, likes, comments = r[:8]
            if not short:
                continue
            posts[f'youtube:{vid}'] = {
                'brand': b['name'], 'p': 'youtube', 'id': vid, 'title': title, 'text': (texts.get(vid) or [0, None])[1], 'thumb': thumb, 't': born, 'dur': r[8] if len(r) > 8 else None, 'url': f'https://www.youtube.com/shorts/{vid}',
                'n': [views, likes, comments, None, None],
                'm': marks(born, views, [p[:2] for p in d.get('vh', {}).get(vid) or []], d.get('vhour', {}).get(vid), d.get('vlc', {}).get(vid)),
            }
        for p in PLATFORMS[1:]:
            name = str(b.get(p) or '').lower().lstrip('@')
            d = load(os.path.join(store, 'social', f"{p}-{re.sub(r'[^a-z0-9._-]', '_', name)}.json"), None) if name else None
            late = (d or {}).get('late') or 0
            for v in (d or {}).get('videos') or []:
                if v.get('gone'):
                    continue
                born, text, key = v.get('t') or 0, (v.get('title') or '').strip(), f'{p}:{code(p, v)}'
                seen = [[(t - born) / 1000, n] for t, n in d.get('vh', {}).get(v['id']) or [] if t >= born]
                if seen and born:
                    seen.insert(0, [0, 0])
                posts[key] = {
                    'brand': b['name'], 'p': p, 'id': str(v['id']), 'title': text.split('\n')[0], 'text': text, 'thumb': v.get('thumb'), 't': born, 'dur': v.get('dur'), 'url': v.get('url'),
                    'n': [v.get(k) for k in ('views', 'likes', 'comments', 'shares', 'saves')], 'm': marks(born, v.get('views'), seen, None, None, late),
                }
    for key, extra in notes.items():
        if key in posts:
            posts[key]['cut'] = {k: extra[k] for k in ('parts', 'zoom', 'cut') if extra.get(k)}
            posts[key]['dur'] = posts[key]['dur'] or extra.get('seconds')
    return posts


def link(posts, old, fixed):
    groups, owner = [], {}

    def join(keys, how):
        hit = next((owner[k] for k in keys if k in owner), None)
        g = groups[hit] if hit is not None else None
        if g is None:
            g = {'id': None, 'keys': [], 'how': how}
            groups.append(g)
            hit = len(groups) - 1
        for k in keys:
            if k not in owner:
                g['keys'].append(k)
                owner[k] = hit
        return g

    for keys in fixed:
        join([k for k in keys], 'you')
    for item in old:
        keys = [k for k in item['posts'] if k not in owner]
        if item.get('how') == 'you':
            for k in keys:
                g = join([k], 'alone')
                g['id'] = g['id'] or item['id']
            continue
        if keys:
            g = join(keys, item.get('how') or 'alone')
            g['id'] = g['id'] or item['id']
    ids = {k: item['id'] for item in old for k in item['posts']}
    for key, p in sorted(posts.items(), key=lambda kv: kv[1]['t'] or 0):
        if key in owner:
            continue
        g = None
        if p['p'] != 'youtube':
            best = []
            for i, c in enumerate(groups):
                mates = [posts[k] for k in c['keys'] if k in posts]
                if not mates or mates[0]['brand'] != p['brand']:
                    continue
                again = any(m['p'] == p['p'] for m in mates)
                score = (.6 if again else 1) * max(alike(p, m) for m in mates)
                best.append((score, i))
            best.sort(reverse=True)
            if best and best[0][0] >= .5 and (len(best) == 1 or best[0][0] >= 1.4 * best[1][0]):
                g = groups[best[0][1]]
                g['keys'].append(key)
                g['how'] = 'you' if g['how'] == 'you' else 'title'
                owner[key] = best[0][1]
        if g is None:
            join([key], 'alone')
    tubes = [g for g in groups if g['how'] != 'you' and g['keys'] and all(k.startswith('youtube:') for k in g['keys']) and g['keys'][0] in posts]
    for g in groups:
        here = [posts[k] for k in g['keys'] if k in posts]
        if g['how'] == 'you' or not here or any(k.startswith('youtube:') for k in g['keys']):
            continue
        best = []
        for c in tubes:
            y = posts[c['keys'][0]]
            if c['keys'] and len(c['keys']) == 1 and y['brand'] == here[0]['brand']:
                best.append((max(alike(p, y) for p in here), -min(abs((p['t'] or 0) - (y['t'] or 0)) for p in here), id(c), c))
        best.sort(reverse=True)
        near = len(best) > 1 and best[1][0] >= .8 and best[0][1] > -3 * 24 * HOUR and best[1][1] < 3 * best[0][1]
        if best and best[0][0] >= .8 and (len(best) == 1 or best[0][0] >= 1.4 * best[1][0] or near):
            c = best[0][3]
            c['keys'], c['how'], g['keys'] = c['keys'] + g['keys'], 'title', []
    groups = [g for g in groups if g['keys']]
    for g in groups:
        g['id'] = g['id'] or next((ids[k] for k in g['keys'] if k in ids), None) or 'v' + hashlib.sha1(sorted(g['keys'], key=lambda k: (not k.startswith('youtube:'), k))[0].encode()).hexdigest()[:9]
    return groups


def relative(posts):
    lanes = {}
    for p in posts.values():
        lanes.setdefault((p['brand'], p['p']), []).append(p)
    for lane in lanes.values():
        lane.sort(key=lambda p: p['t'] or 0)
        for name, _ in MARKS:
            have = [p for p in lane if name in p['m']]
            for i, p in enumerate(have):
                lo = max(0, min(i - NEAR // 2, len(have) - NEAR - 1))
                near = [q['m'][name][0] for q in have[lo:lo + NEAR + 1] if q is not p]
                if len(near) < NEAR_MIN:
                    continue
                mid = statistics.median(near)
                if mid > 0:
                    p.setdefault('r', {})[name] = round(p['m'][name][0] / mid, 2)


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: compare.py path/to/store')
    store = sys.argv[1]
    brands = load('brands.json', {}).get('brands') or []
    mine = load('links.json', {})
    fixed, notes = (mine.get('links') or []) + (load(os.path.join(store, 'posted.json'), {}).get('links') or []), mine.get('notes') or {}
    path = os.path.join(store, 'content.json')
    old = load(path, {}).get('items') or []
    posts = gather(store, brands, notes)
    if not posts:
        print('::warning::No videos to compare yet.')
        return
    marks_path = os.path.join(store, 'marks.json')
    saved = load(marks_path, {}).get('posts') or {}
    for key, p in posts.items():
        mine_too = saved.setdefault(key, {})
        for name, v in p['m'].items():
            had = mine_too.get(name)
            if had is None or had[3] > v[3]:
                mine_too[name] = v
            else:
                mine_too[name] = [had[0], had[1] if had[1] is not None else v[1], had[2] if had[2] is not None else v[2], had[3]]
        p['m'] = {name: mine_too[name] for name, _ in MARKS if name in mine_too}
    write(marks_path, {'v': 1, 'updated': NOW, 'posts': saved})
    relative(posts)
    items, kept = [], []
    for g in link(posts, old, fixed):
        here = [posts[k] for k in g['keys'] if k in posts]
        kept.append({'id': g['id'], 'how': g['how'], 'posts': g['keys']})
        if not here:
            continue
        main_post = next((p for p in here if p['p'] == 'youtube'), min(here, key=lambda p: p['t'] or 0))
        items.append({
            'id': g['id'], 'how': g['how'], 'brand': main_post['brand'], 'title': main_post['title'], 'thumb': main_post['thumb'], 't': min(p['t'] or NOW for p in here), 'dur': main_post['dur'],
            'posts': [{'p': p['p'], 'k': k.split(':', 1)[1], 'id': p['id'], 'u': p['url'], 't': p['t'], 'title': p['title'], 'text': p['text'], 'thumb': p['thumb'], 'dur': p['dur'], **(p.get('cut') or {}), 'n': p['n'], 'm': p['m'], 'r': p.get('r') or {}}
                      for k, p in sorted(((k, posts[k]) for k in g['keys'] if k in posts), key=lambda kp: (PLATFORMS.index(kp[1]['p']), kp[1]['t'] or 0))],
        })
    items.sort(key=lambda x: -(x['t'] or 0))
    write(path, {'v': 1, 'updated': NOW, 'items': kept})
    write(os.path.join(store, 'compare.json'), {'v': 2, 'updated': NOW, 'marks': [m[0] for m in MARKS], 'items': items})
    multi = sum(len({p['p'] for p in x['posts']}) > 1 for x in items)
    print(f'{len(items)} videos, {multi} on more than one platform.')


if __name__ == '__main__':
    main()
