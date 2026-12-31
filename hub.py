#!/usr/bin/env python3
import json
import os
import sys

HOUR, DAY = 3_600_000, 86_400_000
LINKS = {'tiktok': 'https://www.tiktok.com/@', 'instagram': 'https://www.instagram.com/', 'facebook': 'https://www.facebook.com/', 'x': 'https://x.com/', 'snapchat': 'https://www.snapchat.com/@'}
MAIN = ['youtube', 'instagram', 'tiktok', 'facebook', 'x']


def load(path, blank):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return blank


def at(points, t, col):
    k = -1
    for i, p in enumerate(points):
        if p[0] > t:
            break
        k = i
    if 0 <= k < len(points) - 1:
        p, q = points[k], points[k + 1]
        if q[0] - p[0] > 2 * HOUR and p[col] is not None and q[col] is not None:
            return round(p[col] + (q[col] - p[col]) * (t - p[0]) / (q[0] - p[0]))
    for i in range(max(k, 0), -1, -1):
        if points[i][col] is not None:
            return points[i][col]
    return next((p[col] for p in points if p[col] is not None), None)


def thin(rows):
    if len(rows) < 300:
        return rows
    end, out = rows[-1][0], []
    marks = [end - d * DAY for d in (1, 7, 28)]
    for i, r in enumerate(rows):
        after = rows[i + 1][0] if i + 1 < len(rows) else None
        age = end - r[0]
        last = after is None or after // HOUR != r[0] // HOUR
        night = after is None or after // HOUR % 24 in (4, 5) or after // (6 * HOUR) != r[0] // (6 * HOUR)
        edge = i == 0 or after is None or after - r[0] > 2 * HOUR or r[0] - rows[i - 1][0] > 2 * HOUR
        if edge or age < 26 * HOUR or last and (age < 40 * DAY or night) or any(r[0] <= m < after for m in marks):
            out.append(r)
    return out


def youtube(d):
    now, day = d['latest'], {}
    since = now['t'] - DAY
    for v in now['videos']:
        bars = ((d.get('vhour') or {}).get(v[0]) or {}).get('b')
        day['youtube:' + v[0]] = v[5] if v[3] > since else round(sum((b[1] + b[2]) * max(0, min(1, (b[0] + HOUR - since) / HOUR)) for b in bars)) if bars else None
    rows = [r[:5] for r in d['samples']] + [[now['t'], now['total'], now['subs'], now['likes'], now['comments']]]
    return {'platform': 'youtube', 'handle': (d['channel'].get('handle') or '').replace('@', ''), 'link': 'https://www.youtube.com/channel/' + d['channel']['id'], 'updated': d['updated'], 'samples': thin(rows),
            'stats': {'views': now['total'], 'followers': now['subs'], 'likes': now['likes'], 'comments': now['comments'], 'uploads': len(now['videos'])}}, day


def other(d, e):
    day, since = {}, d['updated'] - DAY
    for v in d['videos']:
        rows = (d.get('vh') or {}).get(v['id']) or []
        views = v.get('views')
        day[f"{d['platform']}:{v['id']}"] = None if d.get('once') or views is None else views if (v.get('t') or 0) > since else views - at(rows, since, 1) if rows and rows[0][0] <= since else None
    keep = {k: d.get(k) for k in ('platform', 'handle', 'via', 'updated', 'once', 'stats')}
    return {**{k: v for k, v in keep.items() if v is not None}, 'link': LINKS[d['platform']] + d['handle'], 'samples': thin(d['samples']), **({'error': e['error']} if e.get('error') else {})}, day


def main(folder):
    at_ = lambda name: os.path.join(folder, name)
    index, seen = load(at_('channels.json'), {'channels': []})['channels'], load(at_('social.json'), {'brands': [], 'accounts': []})
    brands, entries, accounts, day = list(seen.get('brands') or []), seen.get('accounts') or [], [], {}
    brands += [{'name': c['title'], 'youtube': c['id']} for c in index if not any(b.get('youtube') == c['id'] for b in brands)]
    live = MAIN + (['snapchat'] if any(b.get('snapchat') for b in brands) else [])
    for b in brands:
        for p in live:
            if not b.get(p):
                continue
            if p == 'youtube':
                d = load(at_(f'data/{b[p]}.json'), None) if any(c['id'] == b[p] for c in index) else None
                got = d and youtube(d)
            else:
                e = next((a for a in entries if a['platform'] == p and a['handle'] == b[p].lower().replace('@', '')), None)
                d = load(at_(e['file']), None) if e and e.get('stats') else None
                got = other(d, e) if d else e and ({'platform': p, 'handle': e['handle'], 'error': e.get('error'), 'samples': [], 'stats': {}}, {})
            if got:
                accounts.append({**got[0], 'brand': b['name']})
                day.update({k: v for k, v in got[1].items() if v is not None})
    out = {'v': 1, 'updated': max([a.get('updated') or 0 for a in accounts], default=0), 'live': live, 'brands': brands, 'entries': entries, 'accounts': accounts, 'day': day}
    with open(at_('hub.json.new'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(at_('hub.json.new'), at_('hub.json'))
    print(f"{len(accounts)} accounts, {os.path.getsize(at_('hub.json')) // 1024} KB")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'store')
