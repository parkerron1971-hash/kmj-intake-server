---
id: messages
title: Texting and email
group: Messages and reach
order: 18
covers: Texts to one or everyone who said yes, church email and addresses, approvals, texting setup and hours
for:
- pastor
- office
owner: messaging
checked: '2026-12-09'
spoken: Texting and email is how you reach people. Texts go only to people who said yes, and I show you anything
  before it goes out. I can draft a text or an email for you to look at.
pages:
- operate:sms
- operate:email
- operate:queue
- build:email-templates
- build:email-setup
- operate:notifications
verbs:
- send_sms
- batch_email
- draft_email
- draft_and_send
- save_draft
- edit_draft
- rewrite_draft
- approve_draft
- dismiss_draft
- bulk_approve
- bulk_dismiss
- church_email
- give_church_email
- take_back_church_email
- switch_on_church_mail
- email_setup_status
- sms_status
- provision_sms_number
- release_sms_number
- restore_sms_number
- set_sms_keyword
- set_sms_alerts
- mark_sms_read
- mark_reply_read
- save_email_template
- cancel_scheduled
- list_scheduled
- undo_inbound_decision
routes:
- /church-mail
- /sms
- /texting
- /texting-hours
- /email
- /email-domain
- /church-threads
- /mailbox
never: []
related:
- member-app
- reach
- guests
questions:
- id: approves-sends
  ask: Who approves a text to the whole church?
  kind: person
  for: church
  saves: ours
- id: quiet-hours
  ask: What hours should texts never go out?
  kind: text
  for: church
  saves: ours
- id: sign-off
  ask: How should church texts be signed?
  kind: text
  for: church
  saves: ours
- id: weekly-email
  ask: Do you send a weekly email?
  kind: choice
  for: church
  saves: ours
  options:
  - 'Yes'
  - 'No'
  - Monthly
not_yet:
- does: Read and answer church email
  page: operate:email
---

## What it is

Texts and email: one person or everyone who said yes, church email and addresses, approvals before anything goes out, and texting setup and hours. An announcement (Texting, Announcement) goes to Everyone, your Members, Guests or Leaders, by what each person is marked in People (Members includes leaders), and can go to one group as well; the count of who said yes follows what you pick. People marked Inactive never get an announcement, even one to Everyone, and it still goes only to people who said yes to your texts. One sent later goes to the same choice.

Who reads the church's texts: the owner, an Admin, People & care, the Office, whoever does the weekly text or the first-time guests, and whoever is over the lanes. Worship & media see their volunteers' conversations on the Texts page (the people on a Sunday serving team), and no one else's. A text that was added to the prayer list is hidden from Worship & media, and it stays unread for People & care until they read it. Replies to the church's email are read by the owner, an Admin, People & care, the Office and Messages & safety, and whoever does the church's email. A login with no area picked yet still sees everything.

## Off-limits

- Texts go only to people who agreed to get them.

## Common questions

(Grown from what people ask: the misses list adds them.)
