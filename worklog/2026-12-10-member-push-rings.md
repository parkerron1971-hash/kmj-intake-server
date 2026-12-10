---
title: Member app notifications ring and buzz every time, go out at high priority, and carry the church's own status-bar icon
date: 2026-12-10
agent: Claude Code (Claude Opus 5.5)
asked: "check out notifications. i get them but they don't actually vibrate my phone or ping. can we make sure that is fully working. and can we figure out a way for churches icon appear in notification areas of phone?"
status: done
prs: ["kmj-intake-server (this PR)"]
migrations: []
left_undone:
  - "The install sheet that pops up when someone first opens the app on a phone is its own PR."
  - "A phone's own settings still win: a member who silenced the app's notifications in Android or iPhone settings, or has Do Not Disturb on, hears nothing. Nothing on the server can change that."
decisions:
  - "Every push shows with renotify (it rings even when it replaces one with the same tag), silent false and a short vibrate. The tags stay, so a conversation's notifications still stack as one in the tray."
  - "Every web push goes out with Urgency high: each one shows a notification, which is what high is for, and Android delivers it now instead of holding it while the phone sleeps. Staff pushes share the sender, so they get it too."
  - "The badge (Android's status-bar icon) is drawn white on nothing at 96px: the brand kit logo's outline when it is a mark (between 0.6 and 1.67 wide per tall) with at least 15% see-through, else the church's initials in Anton (the flyers' face), as large as fit. Love City's logo is a wordmark, so it gets LC."
  - "A badge that can't be drawn is a 404, so the phone falls back to its own small icon rather than a broken one."
---

## What was wrong

- **No ring or buzz.** The service worker showed every push with a tag (`chat-<thread>`, `group-<id>`, or `church`) and no `renotify`. A notification whose tag matches one still in the tray replaces it silently, so only the first of a conversation alerted; after that they arrived quietly until the tray was cleared.
- **Late while asleep.** pywebpush sent no Urgency header (normal), so Android could hold a push in Doze.
- **No church icon in the status bar.** The badge was `/my/icon-192.png`, a full-colour opaque square. Android keeps only a badge's shape, so it drew a blank square or the browser's own icon.

## What changed

- `member_app_install.SW_JS`: `renotify: true, silent: false, vibrate: [180, 90, 180], timestamp`, badge `/my/badge-96.png`. The worker is served `no-cache`, so phones pick it up on their next open.
- `member_app_icon.badge_png` and `/my/badge-96.png` (in ASSETS, kept a day like the icons).
- `push_notifications._send_one`: `headers={"Urgency": "high"}`.
- Guidebook (member-app.md): one sentence.

## Checked

- `__tests__/test_member_push_ring.py` (9): ring/buzz options in the worker, the badge served, a see-through mark's outline, a square or wordmark logo and a failed read giving the initials, heavy letters, a 404 when it can't be drawn, Urgency high on the send. Plus test_member_app_install, test_member_app_icon, and every push test (61).
- Love City's real logo through `badge_png`: a wordmark, so LC, readable at 24px.
