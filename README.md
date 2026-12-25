# ytracker

Records YouTube every 10 minutes, and Instagram, Facebook Reels and TikTok once they are connected. It runs free in GitHub Actions, with no AI and no paid service.

Pages: [YouTube live](https://bchen000.github.io/ytracker/) and [All platforms](https://bchen000.github.io/ytracker/hub.html), which goes from all brands to a brand, a platform and a video. Every level has its own link, for example `hub.html#/marble-pop` or `hub.html#/marble-pop/tiktok`.

## Each run

`.github/workflows/record.yml` runs these in order. If one fails, the others still save.

1. `record.py` reads public YouTube counts.
2. `social.py` reads the connected accounts through their official APIs. It checks the account name before saving anything.
3. `compare.py` matches the same video across platforms and freezes its numbers at 1h, 6h, 24h, 72h, 7d, 14d and 30d. It makes no web requests.
4. `file-raw.sh` moves finished days of raw answers to the `raw` branch.

## Settings

| File | What it holds |
| --- | --- |
| `brands.json` | Each brand and its account on every platform |
| `collect.json` | How often posts are re-read as they age |
| `links.json` | Matches you set by hand, as `[["youtube:ID", "instagram:CODE", "tiktok:ID"]]` under `links` |
| `metrics.json` | Every metric with its definition, unit, field, permission, history, delay and method |

Sign-ins live in the `HUB_TOKENS` repository secret, which Channel Hub writes for you. Refreshed sign-ins are kept encrypted in the Actions cache, never in a branch or a log.

## Data

On the `data` branch:

| File | What it holds |
| --- | --- |
| `data/*.json` | YouTube history |
| `social/*.json` | Public counts and view history for the other platforms |
| `marks.json` | Same-age snapshots. Once a real reading is saved, it never changes |
| `content.json` | Permanent ID of each video and its post on every platform |
| `compare.json` | Each video with its posts and same-age numbers, which the page reads |
| `private.bin` | Watch time, retention, audience and earnings, encrypted because this repository is public |
| `raw/*.bin` | Every raw answer, encrypted the same way |

To read an encrypted file: `python3 -c "import social,sys; sys.stdout.buffer.write(social.unlock(sys.argv[1], open(sys.argv[2],'rb').read()))" PAGE_KEY private.bin`

## Adding a platform

Write a `pull_name(tok, old, P)` in `social.py` that calls `same()` first, saves each post with `keep()` and returns `who(...)`. Add its name to the table in `main()`, to `PLATFORMS` in `compare.py`, and to `LIVE` in `hub.html`. Then describe its metrics in `metrics.json`.

X costs money per read and Snapchat needs Snap's approval, so neither is switched on.
