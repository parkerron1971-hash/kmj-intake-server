---
title: "Sermon pictures, server step 2: one rule for which picture shows (the website's Sermons page, a page per series, link previews, the member app)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin on the mock: "This mock is good. Let''s build it." (mission M-13, through KAI: covers and pictures show wherever sermons appear: the website, the members app, Chief''s answers, og:image; mobile at 390px)'
status: merged 2026-11-30 (kmj-intake-server#2186); on for the owner's own churches; checked live on the site and in the members' app
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "This PR only reads. A cover or a picture is placed by server step 1 (kmj-intake-server#2185: the SQL file, the upload, Chief's verbs). The two PRs share no file and merge in either order; until #2185's SQL file is applied nothing here asks for the new columns."
  - "The switch is read here too (sermon_art.mode, the same SERMON_PICTURES env sermon_pictures reads), so the two PRs don't depend on each other. Once both are merged, sermon_pictures can call sermon_art's switch and drop its own copy."
  - "The member app uses the square cut only for the mini player and the lock screen. Its tiles and rails lay a wide picture into their own shape, as they do the video picture today."
  - "A hand-built site that owns its own /sermons page (Love City) keeps that page as it is. Its hosted message pages and the new series pages get the pictures and the link previews."
  - "The 'new message' alert doesn't carry the picture yet."
  - "What's New and the switch to on for every church come with the app PR, on a Thursday."
decisions:
  - "The order, in one place (sermon_art): the message's own picture, its series' cover, then as before (the hand-built site's series file, a church photo named for the series), its video's own picture, the church's own picture for messages, then the church's colour with the title. member_portal_sermons._art, member_lumen_share, member_mini and member_pictures_office now ask it for the first two steps and the church's picture, and keep their own steps in between."
  - "A second lock on the address: a screen draws a placed picture only when it is in the church's own folder of our public pictures bucket. Anything else in a column is treated as no picture."
  - "Off, or before the SQL file is applied, every select is today's and every page is drawn as it was: the public renderers take the pictures as an argument (art=None is the old page, byte for byte), and the member app's library is its two reads and two lists."
  - "On, the member app's library is one small read more (the church's own picture for messages) and says whose it is. load_library keeps its one-argument call."
  - "A series' tile shows the series' cover even when its newest message has a picture of its own."
  - "The public Sermons page with pictures: the latest message's picture leads (the player is on the message's own page, one tap on), series are a shelf of covers with the current series first, eight recent messages as tiles, and every older message stays one tap away (on its series' page, or listed). A series gets its own page at /sermons/series/<id>, part 1 first. A tile with no picture is the church's colour with the title on it."
  - "A shared link's picture is the message's or the series' picture as a whole https address (og:image and the large card). A message with no picture keeps the church's logo, as before."
  - "The church's own picture for messages is one more spot in Settings, Member page, Pictures ('Messages with no picture'), listed only with sermon pictures on."
  - "Chief impact: not needed here. No new action a login can take: the placing verbs are in #2185, and publish_sermon's link is unchanged."
related: [2026-11-30-sermon-pictures-place.md, 2026-11-21-watch-video-pictures.md, 2026-11-20-lumen-watch.md]
---
`sermon_art.py` (new) holds the order and the switch. `sermons_public.py` gains the pictured library, a series
page and link previews (old pages untouched when `art` is None); `public_site._serve_sermons_page` adds the
columns to its two selects and serves `/sermons/series/<id>` only with pictures on. In the member app,
`member_portal_sermons` (`load_library`, `_art`, the mini player's picture), `member_lumen_watch` (a series'
tile), `member_lumen_share` (the share sheet and the story picture), `member_mini`, `member_pictures_office`
(the automatic pictures now say "placed in Sermons") and `member_app_pictures` (the "messages" spot).

Checked: `__tests__/test_sermon_art.py` (33) and the suites of every file touched (310 passed together). The
pictured pages were drawn with the mock's sample church and looked at in a browser at 1280 and 390 wide, light
and dark, no sideways scroll; shots in `kai/reviews/sermon-thumbnails/build/`.
