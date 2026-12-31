# ytracker

Records YouTube every 10 minutes, and TikTok, Instagram, Facebook Reels and X once they are connected. It runs in GitHub Actions with no AI. Everything is free except X, which stays off until you add credits. Snapchat has no open way to read its numbers. It shows up in Money Hub once a brand has a `snapchat` name in `brands.json`.

Pages: [YouTube live](https://bchen000.github.io/ytracker/), [Money Hub](https://bchen000.github.io/ytracker/hub.html), [Posts](https://bchen000.github.io/ytracker/posts.html) and [Status](https://bchen000.github.io/ytracker/hub.html#/status).

## Right now

[![What updates and posts by itself on each platform](https://bchen000.github.io/ytracker/status.svg)](https://bchen000.github.io/ytracker/hub.html#/status)

This picture is redrawn on every run. [What changed](CHANGES.md) lists every update by day.

## Money Hub

Money Hub opens on every channel together, then goes to one channel, then to one video. Each level adds up every platform. Point at the chart to read any moment. Every view has its own link:

- `hub.html#/social/marble-pop` is a brand on all platforms
- `hub.html#/social/marble-pop/instagram` is that brand on Instagram only
- `hub.html#/social/marble-pop/VIDEO` is one video and every version of it
- `hub.html#/social/marble-pop/VIDEO/tiktok` is its TikTok version

## Each run

`.github/workflows/record.yml` runs these in order. If one fails, the others still save.

1. `record.py` reads public YouTube counts.
2. `social.py` reads the connected accounts through their official APIs. It checks the account name before saving anything.
3. `compare.py` matches the same video across platforms and freezes its numbers at 1h, 6h, 24h, 72h, 7d, 14d and 30d. It makes no web requests.
4. `hub.py` writes `hub.json`, one small file with everything the first screen of Money Hub needs.
5. `post.py` takes in new clips, starts the uploader when one is due, and writes `status.json` and `status.svg`: what updates and posts by itself, what went out and how many clips wait. Titles of clips that aren't out yet stay in the private drafts.
6. `file-raw.sh` moves finished days of raw answers to the `raw` branch.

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

The key belongs to a system user, never expires, and lives in the `META_TOKEN` repository secret. Each run looks for the Instagram accounts and Pages named in `brands.json`. It checks the name of the Instagram account, and the ID, link or a known Reel of the Page, before it records anything. Meta may list no Instagram accounts when the app and the account share a business portfolio, so `instagram_id` names the account to try.

To add another account later, put it in the same portfolio, assign it to the system user, and add its name to `brands.json`. The key stays the same.

Facebook's normal sign-in screen isn't used, because it is switched off for this Meta app.

## Posts

[Posts](https://bchen000.github.io/ytracker/posts.html) is where clips are scheduled. Drop videos on the page, on a day, on a free time, or on one platform's version. Each video shows its YouTube, Instagram, Facebook and TikTok versions side by side. Each version can have its own caption, time, cover and video file. Drag a waiting video to another time, or open it to change, approve, cancel or retry it. The table below the week shows what's where, and a plus sign marks a platform that's missing a video.

Each browser connects once with a GitHub key that only reaches this repository (Contents and Actions, read and write). It stays in that browser. The page locks a video before it leaves the computer, sends it to the `clips` branch in parts, and saves the plan as a draft release.

TikTok only lets approved apps post, so its version is by hand. The page copies the caption and opens TikTok.

## Posting by itself

`post.py` posts queued clips at their set times, with no computer of yours on. Each queued clip has a draft release in this repository, which only people with access can see. It holds the plan: which platforms, when, and with what words, plus a small picture. The video itself waits on the `clips` branch, locked so only the uploader can open it (P-256, AES-256, HMAC). You can also drop a video file straight into the draft. Every 10 minutes `record.yml` checks for something due and starts `post.yml`.

- **Yes first:** a plan is only posted once it says `"go": true`. Setting `"auto": true` in `posting.json` posts every plan without asking. `"on": false` stops everything.
- **Limits:** one clip per platform per run, and at most `per_day` in 24 hours. A clip more than `late_hours` late is skipped.
- **Last-minute changes:** the draft is read again right before each post, so a change on the Posts page counts until the post starts.
- **No doubles:** the draft is marked before each post goes out. If an answer gets lost, the next run looks on the platform first.
- **Trouble:** a post that fails says why on the Posts page, and GitHub emails you. Its clip is kept for 7 days, so you can try again.

Instagram and Facebook use `META_TOKEN`, which needs `instagram_content_publish` and `pages_manage_posts` for this. YouTube needs `YT_OAUTH_CLIENT_ID` and `YT_OAUTH_CLIENT_SECRET` (a Google client of the type TVs and Limited Input devices). Then `signin.yml` runs once per channel. It writes a code into the draft called YouTube sign-in, and you type that at google.com/device. TikTok hides posts from unapproved apps, so it isn't posted from here.

`python3 post.py list` shows the queue. `python3 post.py add PLAN.json FILES...` locks a clip and its plan and drops both on the `clips` branch. The next run turns the plan into a draft. `change TAG PLAN.json` edits a waiting plan and `cancel TAG` stops it. What was posted together is matched in Money Hub by itself.

## Data

On the `data` branch:

| File | What it holds |
| --- | --- |
| `data/*.json` | YouTube history |
| `social/*.json` | Public counts and view history for the other platforms |
| `marks.json` | Same-age snapshots. Once a real reading is saved, it never changes |
| `content.json` | Permanent ID of each video and its post on every platform |
| `hub.json` | Totals and thinned history of every account, for the first screen of Money Hub |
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
