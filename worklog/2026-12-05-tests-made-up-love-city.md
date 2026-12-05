---
title: The tests use made-up people and a made-up street for Love City
date: 2026-12-05
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after the M-15 review fixes: clean up the test files that still use Love City''s real names and street address. Swap in made-up names and an address, keep the tests passing, open it as its own Fix-lane PR, and don''t merge it.'
status: waiting on Kevin
prs: [kmj-intake-server#2276]
migrations: []
left_undone:
  - "Production code still names Love City's staff by first name in comments and docstrings that quote Kevin (chief_call_check, chief_truth, church_duties, church_assignments and others, about 20 files). This PR was the tests only"
  - "Kept as they are, on purpose: test_inworld_voices.py (the name there is a stock Inworld voice's, not a person's), fixtures/redaction_vectors.json (it must match its source byte for byte) and test_site_love_city.py (it checks the church's own public site, which shows its address by design)"
  - "Kevin's own name stays: he is the platform owner, named in the legal pages and the owner default (OWNER_NAME)"
decisions:
  - "Six real people from Love City's office (the Executive Pastor and the admins) are now Jenessa McCloud, Nayla Clark, Tilda Adams, Laurette Baird-Weston, Shoshanna McClary and Mirela Tabor in the tests, and a nickname is now Jena. This entry doesn't name the real ones: the repo is public"
  - "The church's street is now 2210 Cedar Ave, with ZIP 49440. The city stays: Muskegon is used all over the tests as an ordinary town (weather, searches)"
  - "Each made-up name has the same length and the same place in alphabetical order as the one it replaces, so a test that sorts names or measures text stays put. Case is kept (Nayla, nayla@, C_NAYLA)"
  - "One script did it all, word by word, so every form changed together: emails, keys, constants, signatures and possessives"
related: [2026-12-04-m15-review-m4-manual-names.md]
---
The repo is public. Since M4 (#2272), the shared manual names only made-up people. The tests still used six real
people from Love City's office and the church's street address as test data. They never reached a prompt, but anyone
could read them.

## What changed

- 120 files under `__tests__`, names and address only. No test was changed in what it checks.
- The Love City fixture (`church_three.py`), the mail room, the office, the duties and assignments tests, the six
  database checks that used the names, and the rest.

## Proof

- Searching the tests for any of the six real names, their surnames, the street or the ZIP finds only the three files
  kept on purpose.
- Every test file that changed, plus every test that imports the Love City fixture: 4,192 pass in 133 files on this
  PC (the 60 tests the M3 and M1 + D2 code reaches were re-run after #2273 and #2274 landed). CI runs the whole suite.
- The six database checks that changed run in CI's database-check jobs (PGlite isn't installed on this PC).
