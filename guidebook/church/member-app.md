---
id: member-app
title: The member app
group: People and care
order: 19
covers: Turning the app on, its look and sign-in, news and celebrations, devotionals, the reading plan, member chat
  and its safety
for:
- pastor
- office
- member
owner: member-app
checked: '2026-12-10'
spoken: 'The member app is your church in members'' pockets: news, devotionals, the reading plan, giving and chat.
  You choose what''s on and how it looks.'
pages:
- build:member-app
- operate:news
- operate:messaging
- build:devotionals
- build:reading-plan
verbs:
- set_member_app
routes:
- /member-portal
- /church/news
- /messaging
- /church/devotionals
- /church/reading-plans
never: []
related:
- messages
- groups
- live
questions:
- id: news-posts
  ask: Who posts news in the app?
  kind: person
  for: church
  saves: ours
- id: chat
  ask: Who may start a chat in the app?
  kind: choice
  for: church
  saves: ours
  options:
  - Members
  - Leaders only
  - No member chat
- id: devotional
  ask: Do you send a daily devotional?
  kind: yesno
  for: church
  saves: ours
- id: celebrate
  ask: Which moments do you celebrate in the app?
  kind: text
  for: church
  saves: ours
not_yet:
- does: Post news or a celebration
  page: operate:news
---

## What it is

Everything members see in the app: turning it on, its look and sign-in, news and celebrations, devotionals, the reading plan, and member chat with its safety rules. Someone who leads a team or serves, with only the app, sees "Your role" at the top of the Lead tab and My serving (their playbook: in short, what's theirs, their week, who they answer to, what isn't theirs) and their team's guided questions until they're answered; their answers show in the chapter's At our church. Members find the church's events in three places: This week on Home, the top of the Connect tab, and Events (Coming up), which lists them all. Connect opens on their week: the seven days across the top, then each day's events, groups, serving and classes going down, five at a time with Show more, each with its own button (I'm coming, You're on) and an event's flyer small beside its time. Coming up lists every event by month and day, with its time, its flyer, and Add to calendar (tap it, or the flyer, to put the event on their phone's calendar or Google Calendar; it's entered as an hour long, since events keep no end time). Find your people, from Connect, lists every group open to join with search, kinds and the days they meet. Your pastors and the people you picked to post write to the whole church from the box under Home's greeting (Post to your church…): words, up to four photos, an event with a Sign me up button, pin it or wait for Sunday at 7 AM, all without leaving Home; Moment, on the same box, makes a moment. An event stays in all three, and takes an answer, until midnight on the church's own clock that day. Messages lists each member's chats with a search, People, Groups and Requests, and your church's own conversation at the top; the round + starts a new message, and is where the member directory lives: a member finds anyone at church by name there, and every adult member with a birthdate on file is listed (name and photo) unless they take themselves out in My details or you take them out in People. Children, teens and visitors are never listed, and a member sees a note on Home once saying they're in it. Press and hold a message to answer with Love, Praying or Amen, to reply, or to report it; a chat's menu mutes or blocks. A group's leader adds any adult at church to their group with Add someone, on the group's Members tab or on My group in Lead; the person is told and can leave any time, and children and teens are still added by the office. In My details (from Me), members keep their own record up to date: their name and what they go by, birthday, gender, marital status, anniversary, phone, address and someone to call in an emergency. What they save shows on their page in People at once, with a line in its history; a child's or a teen's birthday stays the office's to change, and so does a sign-in email. The first time someone opens Home on a phone, a window shows how to put the app on their home screen, with the right steps for their phone (one button on most Android phones, the Share steps on an iPhone); it doesn't come back once they close it, and never shows once the app is installed.

Phone notifications from the app ring and buzz every time, even several from one conversation, and Android shows the church's own small icon in the status bar: its logo's outline when the logo is a mark on a see-through background, otherwise its initials. An iPhone shows the app's home-screen icon.

## Off-limits

- Member chat follows its safety rules.

## Common questions

(Grown from what people ask: the misses list adds them.)
