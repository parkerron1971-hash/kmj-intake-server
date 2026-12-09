---
id: groups
title: Groups and classes
group: People and care
order: 13
covers: Every group and class, who leads and who comes, co-leaders, lessons, enrollment and how far each has come
for:
- pastor
- office
- team leader
owner: member-app
checked: '2026-12-09'
spoken: Groups and classes is where the church gathers in smaller rooms. Every group has a leader, up to four co-leaders
  and one person it answers to. I can tell you who leads a group, name a new leader, add a co-leader, or set who a
  group answers to.
pages:
- operate:groups
- build:course-studio
verbs:
- group_leaders
- set_group_lead
- add_group_co_leader
- set_group_answers_to
- everyone_who_leads
- create_course
- save_course_content
- save_lesson_slides
- publish_course
- enroll_student
- inspect_course
routes:
- /church/groups
- /academy-slides
- /academy-lead
never: []
related:
- people
- member-app
- roles
questions:
- id: meets
  ask: When and where does your group meet?
  kind: text
  for: group
  saves: ours
- id: co-leader
  ask: Who helps you lead?
  kind: person
  for: group
  saves: add_group_co_leader
- id: open
  ask: Can anyone join, or by invitation?
  kind: choice
  for: group
  saves: ours
  options:
  - Anyone
  - By invitation
- id: childcare
  ask: Is there childcare during your group?
  kind: yesno
  for: group
  saves: ours
not_yet: []
---

## What it is

Every group and class: small groups, serving teams, classes and ministries, with Course Studio for the church's own
classes, their lessons, enrollment and how far each person has come.

Each group shows who leads it, who belongs, and when and where it meets. Log meeting records who came and how many
visitors, so a leader sees who has missed the last three. Each group sets how people join (open, ask a leader, or
invite only) and who writes in its chat. Add someone puts the person in the group, and they show on its list right
away.

New group and a group's edit ask Who leads it? (a class asks Who teaches it?): the leader, up to four co-leaders, and
the one person the group answers to, someone who holds a role here and doesn't lead the group. A class can point to
its class in Course Studio. The people named are in right away, get a note ("You now lead Parking Team") and show
under Leaders & roles. A new leader takes the lead, and whoever led before stays on as a co-leader. The pastor, the
admins and office logins that look after groups name leaders; a group's own leader adds co-leaders from the Lead tab.

The office view shows how each group is doing, people waiting to join (with a reminder to the leader), and a word
from the pastors to every group or to the leaders only.

Who runs the classes: the pastor, in Course Studio, and so do the people over
teachers: Admins, and Managers whose areas include Groups & classes. They start a class (and teach it), write its
lessons, publish it, enroll people found by name, and put teachers and assistants on it (each gets a short email
with the sign-in link). They run the rest of any class too, whether or not they teach it, on a phone as well:

- **See who teaches what**, under Teachers on the classes page: each teacher's classes, their students and the work
  waiting for a grade (most waiting first), and the classes with no teacher yet. A class opens on its Students tab.
- **In a class's Students tab:** read each student's turned-in work and grade it, see the gradebook, tick a
  student's lessons and homework done, and keep private notes about them.
- **Slides:** change and save a class's slides. If someone else saved them first, they're told and nothing of
  theirs is written over; Drop my edits and open the saved slides shows the newer ones.

Presenting slides, planning homework and live classes stay with a class's own teachers: press Teach this class to
join them. Who can join a class is changed by the pastor, or by someone over teachers who is also its Teacher.
Picture slides, programs and prices stay with the pastor. A class's own teachers write, grade and teach in their
own classes. A private class is seen only by the pastor and its own teachers.

Ask Chief who leads a group, or to name or replace a leader, add a co-leader, or set who a group answers to: "Who
leads the greeters?" or "Make Maria the leader of the Parking Team." Chief makes the same change the Groups page
does, for the same people allowed to make it there. Asked who leads across the church, Chief lists every leader and
the groups with no leader yet.

## Off-limits

- A group's leader sees their own group, never the church's giving or prayer.
- A group's own leader changes only their co-leaders, never who leads the group or who it answers to.
- The office sees how much a group's chat talked, as a count, never a word of it.
- A class's price stays with the pastor. On a class with a price, only the pastor and Admins publish it and add or
  take off its students.
- Finding people to enroll shows names only: never a birthdate, contact details, notes, giving or care.

## Common questions

(Grown from what people ask: the misses list adds them.)

### Can someone besides the pastor start classes and add people to them?
Yes: an Admin, or a Manager whose areas include Groups & classes (give a Teachers
Leader that area under Logins & areas). They start, write, publish and enroll in Course Studio, and Chief does the
same for them. In any class, whether or not they teach it, they also grade the work, keep the gradebook and tick a
student's lessons and homework done, in its Students tab. A teacher who isn't over teachers writes and grades only in
their own classes.

### How do I see who teaches each class, and what's waiting to be graded?
If you're over teachers (an Admin, or a Manager whose areas include Groups & classes), open the classes page and
press See who teaches what, under Teachers. It shows each teacher's classes, their students and the work waiting
for a grade, most waiting first, and the classes with no teacher yet. Press a class to open it on its Students tab,
where you read and grade the work. A private class you don't teach isn't listed.
