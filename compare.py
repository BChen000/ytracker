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
from datetime import datetime
from zoneinfo import ZoneInfo

NOW = int(os.environ.get('RECORDER_NOW_MS') or time.time() * 1000)
TZ = ZoneInfo(os.environ.get('TZ_NAME') or 'America/New_York')
HOUR = 3_600_000
MARKS = [('1h', 1), ('6h', 6), ('24h', 24), ('72h', 72), ('7d', 168), ('14d', 336), ('30d', 720)]
NEAR = 30
NEAR_MIN = 8
PLATFORMS = ['youtube', 'instagram', 'facebook', 'tiktok', 'x', 'snapchat']
SONGS = {
    'Christmas': ['jingle bells', 'silent night', 'merry christmas', 'deck the halls', 'carol of the bells', 'joy to the world', 'first noel', 'christmas tree', 'angels we have', 'hark', 'manger', 'god rest', 'wenceslas', 'o come', 'housetop', 'twelve days', 'ding dong'],
    'Nursery': ['twinkle', 'old macdonald', 'mary had', 'frère jacques', 'frere jacques', 'row your boat', 'row row', 'itsy bitsy', 'three blind mice', 'london bridge', 'baa baa', 'pop goes', 'wheels on the bus', 'hot cross buns', 'this old man', 'abc song', 'yankee doodle', 'skip to my lou', 'farmer in the dell', 'happy birthday'],
    'Classical': ['für elise', 'fur elise', 'canon in d', 'ode to joy', 'mozart', 'kleine nachtmusik', 'turkish march', 'swan lake', 'blue danube', 'vivaldi', 'habanera', 'minuet', 'gymnop', 'william tell', 'greensleeves', 'brahms'],
    'Folk': ['susanna', 'amazing grace', 'my bonnie', 'the entertainer', 'korobeiniki'],
}
FORMATS = [
    ('Last one left', r'\blast\b.*\b(left|wins?|on the table|standing|spinning)|outlasts|who survives|every round the marbles|marbles double'),
    ('Marble stairs', r'stair|\bsteps?\b|\bhop(s|ping)?\b|terrace|slalom|stepping stones'),
    ('Spiral or tower', r'spiral|helix|tower|zig-?zag'),
    ('Instrument', r'xylophone|piano|music box|organ|jukebox|cannon|\bbells? played'),
    ('Explainer', r'explained|\bwhy\b|\brule\b|average|pythagoras|odd or even|sort|entropy|percent|is the same as|flipped a coin|in minecraft|start saving'),
    ('Race or game', r'\brace|red light|hide and seek|musical chairs|olympics|grand prix|wins\b|winner|closest|which (lane|ramp|marble|side|path|bin|glass)|pick (one|your)|will (it|this)|how many|red or blue|round \d|stay inside|(spins|be) last|heavier|should win'),
    ('Builds a picture', r'\b(make|makes|made|build|builds|wrap|become)\b'),
    ('Fills or drains', r'hourglass|falls? last|\bfill|drain|void|\brain'),
    ('Squishy or smash', r'squish|smash|crack|blanket|solid'),
    ('Plays a song', r'play(s|ed|ing)?\b|song|melod|carol|bells|sing'),
]
HOOKS = [
    ('It escalates', r'every (round|jump|bounce|step)|gets? (faster|bigger|longer)|double|but it|disappear|crumble|until'),
    ('One vs many', r'\bvs\b'),
    ('Pick or guess', r'pick|guess|can you|name this|i bet|which'),
    ('Winner at the end', r'\bwins?\b|\blast\b|who survives'),
    ('Asks a question', r'\?'),
]
PAYOFFS = [
    ('Someone wins', r'\bwins?\b|winner|\blast\b.*left|who survives|outlasts'),
    ('Colors change', r'turn(s)?\b|paint|chang(e|es|ing) color|rainbow|gold'),
    ('Picture appears', r'\b(make|makes|made|build|builds|wrap|become)\b'),
    ('An answer', r'explained|\bwhy\b|\?'),
]
LOOKS = [
    ('Glass', r'glass|crystal'), ('Glow or neon', r'glow|neon|lights? out|in the dark|midnight'), ('Metal or gold', r'gold|steel|silver|chrome|metal'),
    ('Candy', r'candy|gum|peppermint|mint'), ('Wood', r'wood'), ('Rainbow', r'rainbow|colou?rs?\b'), ('Christmas', r'christmas|ornament|snow|red vs green|tree'),
]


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
    text = re.sub(r'#\w+', ' ', (text or '').lower())
    drop = {'marble', 'marbles', 'play', 'plays', 'played', 'playing', 'the', 'and', 'with', 'but', 'its', 'for', 'this', 'that', 'one', 'can', 'you', 'little', 'by', 'on', 'of', 'in', 'to', 'it', 'is', 'as', 'a', 'an', 'vs', 'song', 'high'}
    return {w for w in re.findall(r"[\wäöüéèê]+", text.replace("'", '')) if len(w) > 1 and w not in drop}


def first(rules, text, other):
    return next((name for name, rx in rules if re.search(rx, text)), other)


def auto_tags(title, dur, born):
    t = re.sub(r'#\w+', ' ', (title or '').lower())
    counts = [int(x.replace(',', '')) for x in re.findall(r'(\d[\d,]*)\s+(?:\w+\s+){0,2}marbles?\b', t)] + [int(x.replace(',', '')) for x in re.findall(r'(\d[\d,]*)\s+colors', t)]
    n = max(counts) if counts else None
    song = next((k for k, names in SONGS.items() if any(s in t for s in names)), None)
    out = {
        'format': first(FORMATS, t, 'Plays a song' if song else 'Other'),
        'hook': first(HOOKS, t, 'Says what happens'),
        'payoff': first(PAYOFFS, t, 'Song finishes' if song else 'Other'),
        'music': song or 'None named',
        'look': first(LOOKS, t, 'Not in the title'),
        'marbles': 'Not in the title' if n is None else '1 to 8' if n <= 8 else '9 to 30' if n <= 30 else '31 to 150' if n <= 150 else 'Over 150',
    }
    if num(dur):
        out['length'] = 'Under 15s' if dur < 15 else '15 to 25s' if dur < 25 else '25 to 35s' if dur < 35 else '35 to 60s' if dur <= 60 else 'Over 60s'
    if born:
        d = datetime.fromtimestamp(born / 1000, TZ)
        out['posted'] = ['Midnight to 6am', '6am to noon', 'Noon to 6pm', '6pm to midnight'][d.hour // 6]
        out['day'] = d.strftime('%A')
    return out


def code(platform, v):
    if platform == 'instagram':
        m = re.search(r'/(?:reel|p|tv)/([\w-]+)', v.get('url') or '')
        return m.group(1) if m else str(v['id'])
    return str(v['id'])


def gather(store, brands):
    posts = {}
    for b in brands:
        cid = b.get('youtube')
        d = load(os.path.join(store, 'data', f'{cid}.json'), None) if cid else None
        for r in (d or {}).get('latest', {}).get('videos') or []:
            vid, title, thumb, born, short, views, likes, comments = r[:8]
            if not short:
                continue
            posts[f'youtube:{vid}'] = {
                'brand': b['name'], 'p': 'youtube', 'id': vid, 'title': title, 'thumb': thumb, 't': born, 'dur': r[8] if len(r) > 8 else None, 'url': f'https://www.youtube.com/shorts/{vid}',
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
                born = v.get('t') or 0
                seen = [[(t - born) / 1000, n] for t, n in d.get('vh', {}).get(v['id']) or [] if t >= born]
                if seen and born:
                    seen.insert(0, [0, 0])
                posts[f'{p}:{code(p, v)}'] = {
                    'brand': b['name'], 'p': p, 'id': str(v['id']), 'title': v.get('title') or '', 'thumb': v.get('thumb'), 't': born, 'dur': v.get('dur'), 'url': v.get('url'),
                    'n': [v.get(k) for k in ('views', 'likes', 'comments', 'shares', 'saves')], 'm': marks(born, v.get('views'), seen, None, None, late),
                }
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
            mine, best = words(p['title']), []
            for i, c in enumerate(groups):
                mates = [posts[k] for k in c['keys'] if k in posts]
                if not mates or mates[0]['brand'] != p['brand'] or any(m['p'] == p['p'] for m in mates):
                    continue
                score = max(len(mine & words(m['title'])) / (len(mine | words(m['title'])) or 1) for m in mates)
                best.append((score, i))
            best.sort(reverse=True)
            if best and best[0][0] >= .5 and (len(best) == 1 or best[0][0] >= 1.4 * best[1][0]):
                g = groups[best[0][1]]
                g['keys'].append(key)
                g['how'] = 'you' if g['how'] == 'you' else 'title'
                owner[key] = best[0][1]
        if g is None:
            join([key], 'alone')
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
    fixed = load('links.json', {}).get('links') or []
    mine = load('tags.json', {}).get('tags') or {}
    path = os.path.join(store, 'content.json')
    old = load(path, {}).get('items') or []
    posts = gather(store, brands)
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
        auto = auto_tags(main_post['title'], main_post['dur'], main_post['t'])
        own = next((mine[k] for k in [g['id'], *g['keys']] if k in mine), {})
        items.append({
            'id': g['id'], 'how': g['how'], 'brand': main_post['brand'], 'title': main_post['title'], 'thumb': main_post['thumb'], 't': main_post['t'], 'dur': main_post['dur'],
            'tags': {**auto, **own}, 'yours': sorted(own),
            'posts': {p['p']: {'k': k.split(':', 1)[1], 'id': p['id'], 'u': p['url'], 't': p['t'], 'n': p['n'], 'm': p['m'], 'r': p.get('r') or {}} for k in g['keys'] if k in posts for p in [posts[k]]},
        })
    items.sort(key=lambda x: -(x['t'] or 0))
    write(path, {'v': 1, 'updated': NOW, 'items': kept})
    write(os.path.join(store, 'compare.json'), {'v': 1, 'updated': NOW, 'marks': [m[0] for m in MARKS], 'items': items})
    multi = sum(len(x['posts']) > 1 for x in items)
    print(f'{len(items)} videos, {multi} on more than one platform.')


if __name__ == '__main__':
    main()
