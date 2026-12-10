---
title: A look for each class (Paper, Stained glass, Gold, brand colors)
date: 2026-12-10
agent: Claude Code (Claude Opus 5.5)
asked: "keep these options you made as what a church can choose from as style and then they can change colors if they want. for our church specific, use paper for new members"
status: in progress
prs: [kmj-intake-server (this PR), solutionist-studio (class-looks)]
migrations: [supabase/APPLY-2026-12-10-class-look.sql (not applied)]
left_undone:
  - "apply supabase/APPLY-2026-12-10-class-look.sql"
  - "set Love City's New Members Orientation to Paper in Course setup once the file is applied"
  - "push for every church: CLASS_LOOKS_FOR_EVERY_CHURCH in solutionist-studio course/ClassLookSettings.tsx, with the What's New entry"
decisions:
  - "the look lives on the class (academy_courses.look); the brand kit is untouched, so the member app, slides and Sunday screens don't change"
  - "a separate academy_class_look(token) read beside academy_classroom, so the big classroom function isn't rewritten and a missing look never stops a class opening"
  - "slides and the class cover stay dark on a light page (they match the TV); certificates keep the brand"
related: [2026-12-10-class-looks.md (solutionist-studio)]
---
The four looks drawn on the class upgrades canvas (GwY4LKp5Dh5krPgen4jhmM, boards 6 and 7) become a Course
setup choice: Your brand colors (today's), Paper, Stained glass (a glass color per lesson) and Gold. Each is
built from the church's brand kit; the church can put its own accent or background on top, and the derivation
keeps the words readable (solutionist-studio `npm run check:class-looks`, 1,404 combinations). Large text for
students, and each student can flip the class light or dark on their own device.

This repo carries only the SQL: a nullable jsonb column and a token read. The picker shows only for the platform
owner's churches until the push.
