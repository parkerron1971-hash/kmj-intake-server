# M-15: turning Chief's people and roles on for every church

Kevin, 2026-12-01: build it switched on at Love City for his testing; "turn on for every church" happens
when he tests it and says **push for everyone**, not on a schedule. This is the list for that day. Each
switch is a Railway variable, set on **both services** (the web service and the worker), and each has its
rollback beside it. Nothing here needs a migration unless it says so.

## Pushed

**2026-12-02**, on Kevin's "push" after his tenth and eleventh calls (who leads, "you", the five short parts,
and asking before opening a page): code defaults set to `on`, none set in Railway on either service (checked
2026-12-02), so the default is what's live. Rollback: set the variable to `owner` (Love City only) or `off` on
both services.

| Variable | Now | Why it went |
|---|---|---|
| `CHIEF_WHOS_WHO` | **on** | the who's-who itself |
| `CHIEF_ROLE_PLAYBOOKS` | **on** | each role's playbook and "teach me my role" (needs the who's-who) |
| `CHURCH_APP_PLAYBOOKS` | **on** | "Your role" on the member app's Lead tab and My serving (the playbook; its team questions show only where `CHURCH_GUIDE_ANSWERS` is on) |

**2026-12-07**, on Kevin's yes: rows 3 and 4 below. Code defaults set to `on`; neither is set in Railway on
either service (checked 2026-12-07), and both pages' own switches (`GROUP_LEADS`, `SUNDAY_HUB`) are on. Rollback:
`owner` (Kevin's own churches) or `off`, on both services. `CHIEF_FLOW` (row 7) went the same day, in its own PR.

| Variable | Now | Why it went |
|---|---|---|
| `CHIEF_GROUP_LEADS` | **on** | Chief names a group's leaders and co-leaders, and who a group answers to (the page was already on everywhere) |
| `CHIEF_SUNDAY_HUB` | **on** | This Sunday and who does what on Sunday, through Chief (the hub page was already on) |

Not pushed, and not needed for these: `CHURCH_ASSIGNMENTS` (job descriptions: the who's-who and the playbooks
read the role library, the leaders map and the group leads without it, and the turn's block names `job_of` and
`whose_job` only where it's on), `CHIEF_GROUP_LEADS` and `CHIEF_SUNDAY_HUB` (pushed 2026-12-07, above), `CHIEF_CHURCH_SKILLS` (the written
steps; the five parts carry their own instructions), `CHIEF_GUIDEBOOK`, `CHURCH_GUIDE_ANSWERS`,
`CHURCH_ROLE_COURSES`. Held as not ready: `CHIEF_FLOW`, `CHIEF_SERVING_SPOTS`.

## What Kevin tests at Love City first

1. Ask Chief, typed and on a call: "who leads the greeters?", "what does [an admin] do?", "what am I
   responsible for?", "who do I go to about the van?", "who's over the youth?". Each should come from
   one `whos_who` read (the activity line says "reading who does what"), with no "couldn't confirm".
2. Signed in as an office Manager and as a Member-seat leader, ask the same: the Member seat should see
   who leads what, and for "who do I go to about the bulletin?" who handles it by name and role, never
   that person's other duties or tasks (Kevin's D1, 2026-12-04). Asked who serves on a team that isn't
   theirs (the kids team above all), it hears the leader and not the volunteers; the Manager hears
   everyone (D2).
3. Ask "teach me my role" and "what does a greeter do?": a playbook in six parts (in short, yours, your
   week, where it's done and what Chief can do, who you answer to, not yours), from one `whos_who` read
   with `playbook: true`. Chief should only offer what it can do at that church.
4. Give a test login a group to lead, then sign in as them: Chief should offer once to teach the role, and
   "yes" walks five parts, one a turn, each asking before the next. The next chat shouldn't offer again.
   (The written steps also need `CHIEF_CHURCH_SKILLS`, already `owner` in production; the five parts work
   without them.)
5. Ask about something nobody leads ("who handles parking?"): Chief should say nobody is recorded and
   who can name someone, never a guessed name.

## The push, in order

| # | Variable | Now (default) | Push | What it turns on for every church | Rollback |
|---|---|---|---|---|---|
| 1 | `CHIEF_WHOS_WHO` | owner | `on` | the one who's-who lookup and its short directory in the turn | `owner` |
| 2 | `CHURCH_ASSIGNMENTS` | owner | `on` | job descriptions, whose job, someone's job, people under someone (and THE OFFICE's job lines) | `owner` |
| 3 | `CHIEF_GROUP_LEADS` | owner | `on` | Chief names group leads and co-leaders (the page is already on everywhere) | `owner` |
| 4 | `CHIEF_SUNDAY_HUB` | owner | `on` | This Sunday and who does what on Sunday, through Chief (the hub page is on) | `owner` |
| 5 | `CHIEF_SERVING_SPOTS` | owner | `on` | Chief asks people to serve and fills spots (after the M-7 team-leader scope fix) | `owner` |
| 6 | `CHURCH_SCHEDULE` | owner | `on` | who is away, time-off asks, the volunteers' week (its migration must be applied first: check docs/MIGRATIONS.md) | `owner` |
| 7 | `CHIEF_FLOW` | owner | `on` | Chief's natural flow on calls (M-9) | `owner` |
| 8 | `CHIEF_ROLE_PLAYBOOKS` | owner | `on` | each role's playbook through `whos_who {…, playbook: true}`, and "teach me my role" (five parts, `step: 1-5`, offered once on someone's first chat after a role is given); needs #1 on | `owner` |

Later entries in this list (playbooks, teach me my role, the guided setup) add their own switch as they
merge. After a push, the What's New entries that wait on these switches reach every church by themselves.

## Making it stick (after #2219)

Since #2219, a launched switch's **code default is what is live**: a Railway variable alone can be deleted
or mistyped and quietly roll a church back. So the push is two steps: set the variables above (on at once,
both services), then one small PR that changes each pushed switch's code default from `owner` to `on`,
with `__tests__/conftest.py` keeping the suite at the old value and each switch's own test pinning that
unset is now `on` (the #2219 pattern). After that PR merges, the Railway variables can be removed.

## Before the push

- **Every switch is set the same on both services.** A switch on in one service and not the other
  gives different answers on different turns.
- **The answer check follows each switch already.** Every verb above carries `open_here`, so Chief never
  claims an ability that's off. `chief_serving_spots` gains it in M-15's loose-ends PR.
- **Watch for a week:** the `[whos_who] not recorded` lines in the logs (things nobody is named for)
  and the answer check's held replies on people questions. Re-count them a week after the push.

## The guidebook (M-15 build order, Kevin approved 12-02)

Each guidebook PR adds its switch here. All are `owner` (Love City) until Kevin says "push for everyone".

| Variable | Now (default) | Push | What it turns on for every church | Rollback |
|---|---|---|---|---|
| `CHIEF_GUIDEBOOK` | owner | `on` | the guidebook's table of contents in Chief's instructions and the `guidebook` lookup (a chapter or one section, walled like the screens) | `owner` |
| `CHURCH_GUIDE_ANSWERS` | owner | `on` | each chapter's guided questions and the church's answers in At our church, saved by the pastor, the office or a team's leader, and Chief's `guide_answer` (APPLY-2026-12-02-church-guide-answers.sql must be applied first); needs `CHIEF_GUIDEBOOK` on | `owner` |

| `CHURCH_APP_PLAYBOOKS` | owner | `on` | "Your role" (the playbook) on the member app's Lead tab and My serving, and their team's guided questions until answered, for people with only the app; needs `CHIEF_GUIDEBOOK` and `CHURCH_GUIDE_ANSWERS` on | `owner` |
| `CHURCH_ROLE_COURSES` | owner | `on` | a short course from each role's playbook (five parts, the first week's checklist, three easy questions) in Classes for whoever is given a leader role, a group or a serving place, and trained on that place when it's finished (APPLY-2026-12-02-church-role-courses.sql must be applied first); needs `CHIEF_ROLE_PLAYBOOKS` on | `owner` |

| `CHURCH_LANGUAGES` | **off** | `owner` when a Spanish-speaking test church is found, then `on` | a church's languages (English, or English and Spanish, and each service's) and a person's language, Chief answering in the language it's spoken to and writing a message once per language, the guidebook's Spanish chapters | `off` |

The Help Center reading the guidebook (PR 4) rides `CHIEF_GUIDEBOOK`: one book, one switch. Off, `GET /church/guidebook` says `{"on": false}` and the app keeps today's Help Center.

What Kevin tests at Love City:

1. Ask "how do I offer a spot to the whole team?", "what can you do in Giving?" and "what's the Live room
   for?". Each should come from one `guidebook` read (the activity line says "reading the guidebook"),
   with the place door first and an offer to open the page.
2. Signed in as a kids-area login, ask "how do giving statements work?": Chief should say that isn't
   part of their areas and that the pastor or an Admin handles it, without describing the page.
3. After the answers' SQL is applied, as a team leader: say yes to Chief's offer after "teach me my role", answer two of your team's questions, then ask "what time do greeters arrive?": Chief should say your answer and whose it is. A Member seat that leads no team should get no questions.
4. Open Help as yourself and as a team leader (once the Help Center screens ship): the leader's front page leaves out Giving and the books, "Start here" lists their chapters, their team's questions and "Teach me my role", and Serving's "What Chief can do here" is in plain words.
5. In the member app as someone who leads a team (no office login): the Lead tab opens with "Your role" and "Your <team>, in your words"; save two answers, "Not now" hides the card for a week on that phone, "Change our answers" opens them all, and the answers show in the office's Serving chapter. A co-leader answer offers "make them a co-leader" and only that makes it so.
6. After the role courses' SQL is applied: give a test person a serving place they're learning, wait half an hour,
   and open Classes: "Your role: serving as <place>" is there with them enrolled (and in their app's Classes).
   Finish it as them (the questions pass with one right): they show as trained on that place. Give a second
   person the same place: same course, not a new one. Edit a lesson, and GET /church/role-courses says edited.
