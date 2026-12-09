---
title: My details asks for everything the office keeps, and saves it where the office reads it
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: '"Make sure that people can put there birthday and other information from the app. It seems like some places to put certain information is missing. Check that out and make the fix. And make sure it updates in the system from what they put in the app."'
status: shipped (every church, no switch)
prs: [kmj-intake-server#2337]
migrations: []
left_undone:
  - "A member with no birthday on file and no sign of being a child (not on a family as a child, not linked to a parent, no youth tag) can give any birthday 13 or older, and it counts like one the office typed (messaging, the directory, Add someone). The office sees it on their page and in its history."
  - "The 240 addresses an import kept in parts (line1, city, state, zip) still read as parts everywhere; church_families' household matching reads an address as one line, so those don't match by street. A save from the app writes the office's one line."
  - "Seen in Playwright Chromium (390 and 320 wide, Light and Dark, and a teen's Youth look), not yet on a real phone."
decisions:
  - "What was wrong: My details had only phone and a mailing address. The office's person page (church_roll_edit) keeps name, goes by, birthday, gender, marital status, anniversary, address and an emergency contact. And the app saved its address to metadata.mailing_address, which the office never read, while showing blank fields to the 326 people whose address the office or an import had put in metadata.address."
  - "My details now has three parts: About you (first and last name, goes by, birthday, gender, marital status, wedding anniversary), How to reach you (the sign-in email as a note, phone, the address fields), In an emergency (who to call). Both looks share one field list (_detail_fields); the field names and ids the old tests pin stay."
  - "Each field is written where the office reads it: contacts.name with metadata.first_name / last_name (as apply_edit does), contacts.birthdate, contacts.phone, metadata.goes_by, gender, marital_status, anniversary, emergency_contact. Gender and marital status take only the office's own choices (or Prefer not to say, which clears them)."
  - "The address is metadata.address as one line in the office's form ('12 Oak St, Apt 4, Dayton, OH 45402'), the way the office writes it and church_families reads it. The form shows what's on file: the office's line split back into fields (street, second line, city, state and ZIP), the import's parts, or what an older app kept. It is rewritten only when the member changes a field, so an office's own spelling is never re-spelled by a save that didn't touch it; an older app's mailing_address moves to address on the next save."
  - "Birthday: a date input. A child's or a teen's birthday is the office's (birthday_kept: under 18 on file, or a minor by member_directory.is_minor, or the read failed): the page shows it with 'To change it, ask the church office.' and a save ignores it. A birthday that makes someone under 13 is refused as a likely typo; a future date or a year before 1900 is refused. Empty keeps the one on file (the office removes one)."
  - "A field the form didn't send stays as it is, so a page opened before this deploy still saves its phone and address alone."
  - "Each save that changed something writes a contact_edited event (edited_by member_app, the fields changed) for the person's history, and clears church_roll's people cache so the office's list reads fresh. The save stays guarded by updated_at, as before."
related: [2026-11-20-roll-edit-in-place.md, 2026-11-24-messaging-everyone-adults.md]
---
Kevin found places to put information missing from the app. My details had
a phone and an address, and the address went somewhere the office never
looked. Now a member can fill in what the office's person page keeps, and
what they save is on that page at once, with a line in its history.
