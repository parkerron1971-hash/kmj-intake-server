---
title: After a merge, texts, gifts and sign-ups find the kept record, never the hidden one
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin: yes, do both (the second: texting, email, event sign-ups and search can still show a merged person''s old record)'
status: shipped
prs: [kmj-intake-server#2295]
migrations: []
left_undone:
  - "When the two records had different phones or emails, the old one stays on the hidden record, and a text, gift or sign-in with it still lands there. Kevin decides whether it should reach the kept record (it would also let them sign in as that person)."
  - "Records merged before this keep their phone and email until they are cleared by hand"
decisions:
  - "The merge takes a phone or email the kept record has too off the hidden one, noted in metadata.merged_phone and merged_email. About thirty places match a person by phone or email and take the first; fixing the record fixes them all."
  - "Name searches (Chief's, serving, board, planning, recording a gift), Chief's own list of people and a text to everyone add merged_contacts.NOT_MERGED; a test holds every new name search to it"
  - "inbound_hold is left as it was: it asks who an action is about, and reading one more record only makes it more careful"
related: [2026-12-06-merge-moves-check-ins.md, 2026-12-07-roll-edit-safe-writes.md]
---
The hidden record kept its phone and email, and is often the older of the two,
so a new text or an online gift could be filed on a record nobody sees.
