---
title: "A church's announcement picks who gets it, Everyone, Members, Guests or Leaders"
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: '"create a way for mass group messages can be sent to just members, guest, etc... buy a toggle this was for text blast." Then, after the proposal: approved (Members includes leaders; inactive left out of every announcement), and "yes start it".'
status: server PR open; the app's sheet in its own PR
prs: [kmj-intake-server#2341]
migrations: []
left_undone:
  - "Who's a member, guest or leader is what each person is marked in People (contacts.status), nothing else: someone who leads a group but is marked Member is a member here, not a leader. Leaders = the roll's Leader mark (vip), as approved."
  - "A person with no status on file gets Everyone and none of the three choices."
decisions:
  - "The rule (sms_routing AUDIENCES / in_audience): everyone; members = active + vip (Members includes leaders); guests = lead; leaders = vip, the roll's own words (church_roll.STATUS). Inactive people (inactive, churned) never get a church's announcement, Everyone included. With a group, only that group's people of that kind. Still only the numbers that said yes (sms_alerts.said_yes_to_texts), unchanged."
  - "Churches only (_church_of, the business row's type). Any other business keeps today's list exactly (inactive included) and is refused Members, Guests or Leaders (400). When the business row can't be read, nothing is counted or sent (503), never a guess."
  - "Carried everywhere an announcement goes: GET /sms/broadcast/reach takes audience (and answers it, with church); POST /sms/broadcast takes audience; a later one keeps it in chief_scheduled_actions.action.audience (left out for Everyone, so rows read as they always did) and run_scheduled_announcement sends to it; GET /sms/scheduled says it; the sms_broadcast event logs it. GET /sms/groups' counts leave out inactive people, as every church announcement does."
  - "Scheduling one for Everyone needs no church check (who's on the list is read when it goes); a later one for Members, Guests or Leaders is checked when it's saved."
related: [2026-12-09-messages-every-church.md]
---
Kevin asked for a toggle on the church's text blast to send to just
members, guests and so on. An announcement now goes to Everyone, Members,
Guests or Leaders, alone or with one group, and inactive people are left out
of every one.
