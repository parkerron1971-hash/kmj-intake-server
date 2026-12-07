---
id: web
title: The website and brand
group: Messages and reach
order: 21
covers: Building and editing the site, the website assistant, links, the meetings page, the events page, colors
  and voice
for:
- pastor
- office
owner: websites
checked: '2026-12-02'
spoken: The website chapter covers your site, your link page and the events page, and your colors and voice. I can
  change words on the site.
pages:
- build:my-site
- build:link-page
- build:brand
- build:booking-share
- build:events-page
- build:website-concierge
verbs:
- edit_site_text
- revert_site_text
- restore_previous_site
- publish_to_site
- check_site
- site_health
- view_website
- set_site_capability
- add_faq
- publish_booking_page
- study_website
- propose_brand_kit_from_context
- capture_website_references
- start_design_session
- create_booking
- reschedule_booking
- cancel_booking
- create_recurring_booking
- cancel_recurring_booking
- list_availability
- set_availability_day
- set_availability_override
- set_lead_time
- set_slot_granularity
- add_block_range
- remove_block_range
- rehearse_booking_plan
routes:
- /composer
- /sites
- /brand
- /publish
- /slots
- /director
- /booking-page
- /events-public
- /availability
- /concierge
never: []
related:
- reach
- member-app
- account
questions:
- id: site-keeper
  ask: Who keeps the website up to date?
  kind: person
  for: church
  saves: ours
- id: visit-first
  ask: What should a first-time visitor find first?
  kind: text
  for: church
  saves: ours
- id: events
  ask: Which events go on the public events page?
  kind: choice
  for: church
  saves: ours
  options:
  - All of them
  - Only church-wide ones
- id: colors
  ask: Do you have church colors?
  kind: text
  for: church
  saves: ours
not_yet:
- does: Move the site to the church's own domain
  page: build:my-site
---

## What it is

The website and brand: building and editing the site, the website assistant, the link page, the meetings page, the events page, and the church's colors and voice.

## Off-limits

- Nothing beyond the screens' own walls.

## Common questions

(Grown from what people ask: the misses list adds them.)
