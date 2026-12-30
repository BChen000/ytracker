# ytracker

Records YouTube every 10 minutes, and TikTok, Instagram, Facebook Reels and X once they are connected. It runs in GitHub Actions with no AI. Everything is free except X, which stays off until you add credits. Snapchat has no open way to read its numbers. It shows up in Money Hub once a brand has a `snapchat` name in `brands.json`.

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
| `collect.json` | How often posts are re-read as they age, and the most X may spend in a month |
| `links.json` | Matches you set by hand, as `["youtube:ID", "instagram:CODE", "tiktok:ID", "facebook:ID", "x:ID", "snapchat:ID"]` under `links`, and what each version kept of the original under `notes` |
| `seed-social/`, `covers/` | Readings of accounts that aren't connected, with their covers. When an account is connected, its own numbers take over and these stay in its history |
| `metrics.json` | Every metric with its definition, unit, field, permission, history, delay and method |

Sign-ins live in the `HUB_TOKENS` repository secret, which Channel Hub writes for you. Refreshed sign-ins are kept encrypted in the Actions cache, never in a branch or a log.

## Connecting Instagram and Facebook

Both come from one key made in Meta's business settings. [Connect Instagram and Facebook](https://bchen000.github.io/ytracker/connect.html) has the steps and shows whether the key works.

The key belongs to a system user called Money Hub, never expires, and lives in the `META_TOKEN` repository secret. Each run looks for the Instagram accounts and Pages named in `brands.json`. It checks the name of the Instagram account, and the ID, link or a known Reel of the Page, before it records anything. Meta may list no Instagram accounts when the app and the account share a business portfolio, so `instagram_id` names the account to try.

To add another account later, put it in the same portfolio, assign it to Money Hub, and add its name to `brands.json`. The key stays the same.

Facebook's normal sign-in screen isn't used, because it is switched off for this Meta app.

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

## The squares

`board()` in `hub.html` draws them as plain SVG. Each square lights up with the views on its last 8 videos, or with one video's views at each age. A colored cable means the account updates by itself, and a grey one means it doesn't yet.

## Adding a platform

Write a `pull_name(tok, old, P)` in `social.py` that calls `same()` first, saves each post with `keep()` and returns `who(...)`. Add its name to the table in `main()`, to `PLATFORMS` in `compare.py`, and to `MAIN`, `GLOW` and `PLAYER` in `hub.html`. Then describe its metrics in `metrics.json`.

## Readings without a connection

An account that isn't connected can still be recorded. Write the reading as JSON and add it with `reading.py`:

`python3 reading.py instagram marblepop3d reading.json seed-social`

The file looks like `{"time": "2026-12-29T16:00:00Z", "followers": 4, "posts": [{"url": "https://www.instagram.com/reel/CODE/", "views": 260, "likes": 5, "comments": 1, "shares": 2, "saves": 3}]}`. A new post also takes `title`, `posted` and `seconds`. Leave out what you don't have. The next run picks it up.

Automatic readings go in the same files on the `feed` branch, with the name of the service at the end of the command. Each run reads that branch first, and those accounts count as live.

## What X costs

X bills $0.001 for each of your posts on each day it is read, $0.005 for the details of each video, and $0.01 a day for the profile. Posts are read every 20 minutes for 3 days, then at 7, 14 and 30 days, then once a month. Video details are read when a post first shows up and again at 7 days. That comes to about $1 a month at one post a day. The recorder keeps its own count and stops at `x_dollars_per_month`. Set the same limit in X's console too.
