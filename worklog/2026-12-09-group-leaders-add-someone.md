---
title: A group's leader adds someone from the member app (preview for the platform owner, with Messages, redesigned)
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: '"we need to allow for group leaders to add people from the group in the church app." His answers: leaders can add any adult at church (names only; kids and teens are added by the office); people are added straight in, and told; show the page first. On the show page (Add someone as a fourth Quick tile on My group): "love the upgrades! this is awesome. and yes that is okay."'
status: preview (the platform owner at their own church), with Messages, redesigned (MSG_LOOK), until Kevin says push to everyone
prs: [kmj-intake-server#2336]
migrations: []
left_undone:
  - "Push for everyone with Messages, redesigned: MSG_LOOK's code default to on, the guidebook lines (guidebook/church/member-app.md: My group's Add someone, Home's You're in) and the app's What's New entry, in the same pass."
  - "Only adults with a birthday on file can be added (about a fifth of records at the churches with the directory on, 12/09): someone without one is the office's to add, and the page says so."
  - "Seen in Playwright Chromium (390 and 320 wide, Light and Dark, the search typed, Added after a save), not yet on a real iPhone."
decisions:
  - "One new module, group_add.py: who can be added, the add, telling, Home's card and the page. The page is New message's sheet (member_messages_look classes, its search script NEW_JS with the same ids): Cancel, Add someone, To <group>, Search by name, the note (Only names show here; told; can leave; children and teens by the office), People at the church A to Z with an A-Z rail, each with Add, or Added for the one just added."
  - "Who: a member or a guest on the records (status active, vip or lead; never inactive), 18 or older by a birthdate on file, never a minor by member_directory's rule (children table, a teen linked to a parent, a youth or kids tag), never someone blocked either way, never someone the office took out of the directory, not already in the group. Someone who took themselves out of the directory can still be added: that choice is about being found to message. Names and Member / Guest only; never phone, email or photo."
  - "Who adds: a leader of the group (group_members.role leader: the lead and co-leaders), in a running group, not a youth group (groups.youth: the office adds people there; the tile is hidden and the route says so). Capacity holds (member_portal_church.add_member). Rate-limited per member. The owner's preview never writes."
  - "Told: a note to their phone (member_push kind groups, to /my/groups/<id>) when they have the app, otherwise an email when they have one ('Tasha Williams added you to Sisters in the City', Open the group). And a card on Home, You're in <group>, with Open and Got it (POST /my/groups/added/seen), for CARD_DAYS (14) or until Got it, only while they're still in the group: contacts.metadata.groups_added, the newest five, written guarded by updated_at like the directory's record. No SQL."
  - "My group's Quick row gets the fourth tile, Add someone (violet, user-plus), only under the redesign (member_messages_look.here()); with five tiles on a phone the row wraps to three across."
  - "Routes: GET /my/lead/groups/<id>/add (member_portal_lead.serve_add; anyone else, or with the redesign off, sees My group), POST /my/lead/groups/add (decides MSG_LOOK itself, as a POST has no page), POST /my/groups/added/seen."
related: [2026-12-09-messages-redesigned.md, 2026-10-20-group-lead.md]
---
A group's leader had no way to bring someone in from the app: people asked to
join, or the office added them. Now My group has Add someone: a name search
over the church's adults, Add, and the person is in, told on their phone or by
email and once on Home, and free to leave from the group's page. Children and
teens stay the office's to add, and so does a youth group.
