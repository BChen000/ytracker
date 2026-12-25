# ytracker

Records YouTube every 10 minutes, and Instagram, Facebook Reels and TikTok once they are connected. It runs free in GitHub Actions, with no AI and no paid service.

Pages: [YouTube live](https://bchen000.github.io/ytracker/) and [Money Hub](https://bchen000.github.io/ytracker/hub.html).

Money Hub goes from Social media to a brand to a video. Each level adds up every platform, lists its videos, and can be narrowed to one platform. Every view has its own link:

- `hub.html#/social/marble-pop` is a brand on all platforms
- `hub.html#/social/marble-pop/instagram` is that brand on Instagram only
- `hub.html#/social/marble-pop/VIDEO` is one video and every version of it
- `hub.html#/social/marble-pop/VIDEO/tiktok` is its TikTok version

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
| `links.json` | Matches you set by hand, as `["youtube:ID", "instagram:CODE", "tiktok:ID"]` under `links`, and what each version kept of the original under `notes` |
| `seed-social/`, `covers/` | Instagram and TikTok numbers read by hand once, with their covers. Each is dropped when that account is connected |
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
| `compare.json` | Each video with every version of it and their same-age numbers, which the page reads |
| `private.bin` | Watch time, retention, audience and earnings, encrypted because this repository is public |
| `raw/*.bin` | Every raw answer, encrypted the same way |

To read an encrypted file: `python3 -c "import social,sys; sys.stdout.buffer.write(social.unlock(sys.argv[1], open(sys.argv[2],'rb').read()))" PAGE_KEY private.bin`

## The cubes

`cubes.js` is built from `cubes.src.js`. After changing it: `npm install three@0.188.0 esbuild && npx esbuild cubes.src.js --bundle --minify --format=esm --outfile=cubes.js`. If a browser can't show 3D, the page works as plain links.

## Adding a platform

Write a `pull_name(tok, old, P)` in `social.py` that calls `same()` first, saves each post with `keep()` and returns `who(...)`. Add its name to the table in `main()`, to `PLATFORMS` in `compare.py`, and to `LIVE`, `GLOW` and `PLAYER` in `hub.html`. Then describe its metrics in `metrics.json`.

X costs money per read and Snapchat needs Snap's approval, so neither is switched on.
