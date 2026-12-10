---
title: The install sheet pops up on a phone's first open of Home, with the right steps for that phone
date: 2026-12-10
agent: Claude Code (Claude Opus 5.5)
asked: "can we figure out how can we get where when people sign up for the app, the ability to install on their phone pops right up for any phone."
status: done
prs: ["kmj-intake-server (this PR)"]
migrations: []
left_undone:
  - "No browser lets a page install itself: on Android the browser's own install window opens from the sheet's one button (a tap is required), and an iPhone has no install window at all, so the sheet shows the Share steps."
  - "Someone who opens the app inside Facebook, Instagram or a text message preview is told to open it in their browser first; the sheet shows again there, since a browser keeps its own memory."
decisions:
  - "The sheet opens over Home only (the page every sign-in and join lands on), once per phone: the first open for a new member, and the next open for everyone else. Closing it any way (Not now, Got it, the back gesture, a tap outside) keeps it closed on that phone (localStorage mb-install-sheet). Dismissing the Me card counts too."
  - "Never on a computer, and never once the app runs from the home screen. Chrome on Android that never offers its install window (most often: the app is already installed) shows nothing rather than steps that don't apply."
  - "Steps per phone: Android with the install window: one Install button. Samsung Internet: menu, Add page to, Home screen. Firefox on Android: menu, Install. iPhone Safari: Share (or ••• first on iOS 26), Add to Home Screen, Add. iPhone Chrome: Share at the top right. Other iPhone browsers: menu, Share. In-app browsers: open in your browser first."
  - "An iPhone is told notifications only come through the app on the home screen, and where to turn them on (their picture at the top opens Me)."
  - "The Me card's iPhone steps now say where Share is in Chrome and the other iPhone browsers, not only Safari."
  - "Home's older test that nothing about installing shows on Home now sets the sheet aside: the card and notifications stay on Me; the sheet is a window over Home, not a section of it."
---

## What changed

- `member_app_install.install_sheet(name)`: a `<dialog>` with each phone's steps hidden, its style (the new look's colours: `--bg`, `--fg`, `--fg2`, `--s1`, `--acc`, `--mb-serif`, `.lm-btn`) and `SHEET_JS`, which picks the phone's steps and opens it 0.9 s after Home draws (Samsung and Firefox wait up to 4 s for Android's install window first).
- `member_portal_lumen.render_home` appends it to Home.
- `install_card` (Me): the iPhone's first step names where Share is in Chrome and the other browsers.
- Guidebook (member-app.md): one sentence.

## Checked

- `__tests__/test_member_install_sheet.py` (7) and a Home test that the sheet is on Home once. The member-app suites: 1054 pass.
- Rendered in Chromium at phone sizes with each phone's browser signature and Love City's real colours, light and dark: iPhone Safari, iPhone Chrome, Android with the install window, Samsung Internet, Instagram's in-app browser; a computer and an installed Android app show nothing. After a tap it closes, Android's install window was asked for, and a reload doesn't bring it back.
