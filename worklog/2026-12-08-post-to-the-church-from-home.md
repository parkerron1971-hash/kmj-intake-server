---
title: Pastors and picked posters post to the whole church right from the member app's Home
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "develop the look for people that have permission to post to the entire church setup to have where they can create a post right from home tab along with how the stories are made currently so that it's easier for them ... make sure it look good please"
status: shipped; owner (Love City) from #2325, on for every church in the next PR (2026-12-08-church-home-post-every-church.md)
prs: [kmj-intake-server#2325]
migrations: []
left_undone:
  - "Kevin tries it at Love City on his phone, then a PR moves CHURCH_HOME_POST to on (and a What's New entry goes with that one)."
  - "Seen only in Playwright Chromium (390, 320 and 1280 wide, light and dark); this PC's WebKit build doesn't start with the installed Playwright. Not yet seen on a real iPhone."
  - "The full form (/my/news/write) keeps its older look; the sheet opens it for a headline, a sermon, a link or a phone alert."
decisions:
  - "Who gets the box: member_moments.home_rights == 'church' (pastors and church_news_posters, from what Home already reads: no new read). A group's leader keeps today's Home: the moment card and the members' box. The POST asks church_news.can_post fresh, as the form always has."
  - "One box in place of two: it replaces the moment's card under the greeting and the members' box above the feed. Moment sits on the box beside Photo and Event; the sheet keeps a link to the members' form (a group post, a prayer request)."
  - "A sheet over Home, not a new page: the keyboard opens on the tap, Photo opens the photo picker on the same tap, and the phone's Back closes it (a history entry, as the moments viewer does)."
  - "It posts to the full form's own route with Accept: application/json (member_portal_write._write_json); no new route. Refusals come back in the form's own words with the words and photos still on screen. The kind follows what the post carries (event, photos, else announcement)."
  - "A retry after a lost answer sends retry=1 and the route answers with the same person's post with the same words from the last ten minutes (member_instant_send.RETRY_WINDOW) instead of posting twice; a failed read posts nothing."
  - "Headline, sermon, link and the phone alert stay on the full form (the alert needs the day's count, an extra read for Home). The full form takes the words along through sessionStorage, once."
  - "CHURCH_HOME_POST off | owner | on, default owner: a new feature ships to the platform owner's church first."
related: [2026-11-20-lumen-leader-moments.md, 2026-11-20-lumen-member-posts.md, 2026-11-20-lumen-home-look-5-1.md]
---
`member_home_post.py` (new): the switch, the box, the sheet and its script, its
CSS (joins the Lumen sheet after the moments' block) and Home's "It's up" line.
Wired in `member_portal_lumen.render_home` (box and sheet in place of the moment
card and the members' box), `member_portal` (the line), `member_lumen_ui`
(the CSS), `member_lumen_home.BAND`, and `member_portal_write` (the JSON answer,
the kind from what a post carries, the retry check, the words carried to the
full form).

Before building: both repos' worklogs had the moments (2026-11-20), the members'
composer (2026-11-20) and Home's desk; none put a whole-church post on Home.

Tests: `__tests__/test_member_home_post.py` (who gets it, the switch, the JSON
post, the kind, the refusals, the retry, the line, the CSS). The retry, the
who-may-post check and the "church only" rule each go red when taken out.
