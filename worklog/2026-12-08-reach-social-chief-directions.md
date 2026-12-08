---
title: Chief's directions, its Help answers and the guidebook's Reach chapter follow REACH_SOCIAL, per login and church
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, for Kevin''s social media work (M-18): "When REACH_SOCIAL is on for a business, three things on the server must match the new Social media page, and with it off they must stay exactly as they are today: Chief''s directions (church_findway.json); Chief''s own copy of the Help Center answers (write a post, make a flyer, and any others that name the old Create, Social Media or Outreach places); the guidebook''s Reach chapter. Take the real names and places from the app on module-system. Follow how earlier switches did this, per business and login, so one church being switched on doesn''t change another church''s answers. Test it both ways. Open the PR; don''t merge it. W9 will review it."'
status: PR open for W9's review. Not to merge before that
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The app's export (solutionist-studio scripts/export-church-map.mjs) writes the menu with every switch off. church_findway_reach.json was made from two exports of module-system 13aeb92c (#1824): the app's own export, and a copy of it that calls noteReachSocial(true), reads the doors from doorSpecs() and names the marketing row Social media as the sidebar does. A small app PR should give the export that option (REACH=1), so the next person runs it instead of a copy. Until then, re-run as the PR says."
  - "Video studio and Clips: the app's menu shows them, with the switch on, to whoever has Create (Website & outreach, or the posts job) and Video studio also to whoever opens Sermons or Live (churchStructure LEFT_CREATE). The export's `sees` and `duties` for them come from churchPageAudience and churchPageDuties, which don't know that rule, so Chief's tag for them names fewer logins than the app shows. Chief never points a login at a page it lacks, so the gap only makes Chief say who handles it a little more often."
  - "Places that read the map outside a Chief turn or a guidebook request (church_plan_course's menu, church_playbooks, church_room_lookups) keep today's map."
  - "church_findway.json itself is a little behind the app in places that have nothing to do with Reach (Notes and Songs, a Texts answer, Media Library's words). Left alone on purpose: with the switch off nothing may change here. A plain re-export is its own PR."
decisions:
  - "An overlay, not a second copy of the map: church_findway_reach.json holds only what the switch changes (the Reach and Messages doors laid out again, and four pages: Social media, Outreach, Video studio, Clips). scripts/reach_social_map.py writes it and checks that laying it over the app's off export gives the app's on export exactly."
  - "Per login and church, per turn: church_findway.REACH is a context variable. chief_chat binds it from reach_social.open_for(the login, the business) for the turn and resets it after; the guidebook's two Help Center routes do the same per request. Nothing sets it for the process, so one church switched on never changes another's answers (a test runs two turns side by side)."
  - "Off is today's, byte for byte: with REACH unbound or false, church_findway reads church_findway.json alone, the menu text is the same cached string, and the guidebook reads each chapter's own words."
  - "An old address names the Social media tab the app opens (reachRoutes LANDS): Create, Calendar (Posts), Accounts (Build's Social Media)."
  - "The guidebook: a chapter's optional `reach_social:` part replaces its title, covers, spoken, what, pages, not_yet or checked with the switch on. Reach gets its switch-on words, pages and not-yet; Media adds Video studio and Clips to its pages, so every page on the switch-on menu is in exactly one chapter. The chapters' own checked dates stay, since their switch-off text did not change."
related: [2026-12-07-reach-social-switch.md, 2026-12-07-social-publish-posts-job.md]
---
Read first: the REACH_SOCIAL switch's log (reach_social.open_for) and, in the
app, worklog 2026-12-07-reach-one-place.md and 2026-12-07-reach-make-a-post.md,
whose left-undone lines are this PR. No open PR in either repo touches the
map or the Reach chapter.

What changes with the switch on, for that login at that church:
- The menu in Chief's prompt: Reach is Social media, Testimonies, Get found;
  Outreach is on Messages; Video studio and Clips are rows of Media; one line
  names Social media's five tabs and says where the old pages went.
- The Help Center answers a turn is handed: write a post (Start blank), make a
  flyer, connect the accounts (Accounts), words for a post (Need words?), and
  where a post went, all on Social media, in the app's words.
- What navigate says it opened: "Reach › Social media › Create" for the old
  Create address, "› Accounts" for Build's Social Media, "Messages › Outreach".
- The guidebook's Reach chapter, for Chief's lookup and the Help Center's page.

Tests: `__tests__/test_reach_social_chief.py` (both ways, owner mode per
login and church, two turns side by side, the change file, the wiring).
To re-make the change file after the app's Reach pages change: export the map
from the app twice (as above), then
`python scripts/reach_social_map.py off.json on.json church_findway_reach.json "<app commit>"`.
