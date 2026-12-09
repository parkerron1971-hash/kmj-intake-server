---
title: What's New can show the class news (class_leads), and the treasurer's bills job points at Gifts, then Bills
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: "A small server PR from the latest main: 1. What's New can't show the class news to anyone, because platform_updates.py doesn't know the class_leads switch and treats it as off. Add class_leads to SWITCHES (academy_lead), with a test that a church sees an entry tagged with it now that the default is on. 2. The treasurer's weekly job \"Pay the bills that are due\" points at Office, where Bills is money owed TO the church. Point it at Gifts, then Bills (on a computer). Find where that job's link lives."
status: waiting on Kevin
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The What's New entry for class leads itself comes from the app (solutionist-studio); with this PR its `needs: class_leads` reaches churches."
  - "Gifts' Help Center answers (church_findway.json, the app's export) don't name the Bills tab yet, so the place says it in words after the page instead of as a button. When the app adds an answer that names it, the tab can become a button (chief_office.INSIDE)."
decisions:
  - "platform_updates.SWITCHES: class_leads → academy_lead (its mode() and business_open(), which is open_for). With CLASS_LEADS on, an update that waits on class_leads reaches every church and the platform owner's own businesses, not a business that isn't a church; off hides it again."
  - "The treasurer's pay job (church_duties \"pay\", Bills and pay-backs) lived in three places: My week's door (church_my_week.DOOR, which opened Check requests in Office), Chief's place words (chief_office.place, built from that door) and the job's own opens list (\"Bills\", with no place). The door now opens Gifts; Chief says \"Giving › Gifts, then the Bills tab, on a computer; also Office › Money out › Check requests\" (chief_office.TAB, a tab said after its page, and ALSO); the opens list says \"Bills in Gifts, on a computer\". Office's Bills (operate:invoices) is money people owe the church, so the job never points there."
related: [2026-12-08-class-leads-reads.md]
---
Two small follow-ups to classes going to every church (#2322): its news can show now, and the treasurer's Wednesday
job sends them to the bills the church owes, not to the ones owed to it.
