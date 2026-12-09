---
title: "Over teachers runs the classes, second part: reading work, slides and the gradebook; the saves that lost work (CLASS_LEADS owner)"
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "The routes to read students' work and saved slides, the gradebook, changing a student's progress or notes, the rest of the review's smaller list, and a small second SQL file (M-21 step 2, after #2321)."
status: waiting on Kevin
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-08-academy-lead-2.sql (not applied; Kevin applies it before this merges)]
left_undone:
  - "Programs (make, change, order) stay the owner's; the app hides that panel for everyone else."
  - "Homework items, students' files, hide and star, and live classes in a class they don't teach: they put themselves on as a Teacher and use the teacher workspace."
  - "The owner's own Students list in Course Studio reads the table directly and shows a dropped student as enrolled: the app half (solutionist-studio) shows the status and offers to enroll them again."
  - "On Kevin's word, a small PR moves CLASS_LEADS to on (with the What's New entry)."
  - "Before CLASS_LEADS goes to on (next PR): the weekly email limit is really about daily. The shared limits' cleanup (rate_limit.purge_shared) deletes rows not touched for a day, and a process's own memory ends at a restart. Keep rows at least as long as the longest limit."
  - "Next PR, from the app review: the treasurer's weekly job \"Pay the bills that are due\" should point at Gifts, then Bills, not Office."
  - "The Groups chapter's words about leaders reading work, keeping the gradebook and ticking lessons wait for part 2, when the app has pages for them, so Chief doesn't promise them sooner."
decisions:
  - "New routes under /academy-lead/{business_id}/classes/{course_id}: GET work (turned-in lesson work, with updated_at for grading), GET homework (never a file's storage path), GET gradebook (academy_gradebook_as), GET and DELETE lessons/{id}/slides (delete only at the revision last seen), PATCH students/{id} (a lesson done, a lesson's homework done, or notes; finishing every lesson completes the class, as Course Studio does)."
  - "A slide save with no revision over saved slides is refused (409): read them first. Removing slides needs the revision too."
  - "The lesson move is one step in the database (academy_move_lesson_as): both places change or neither."
  - "The teacher email is back on, within limits: per login and per church each day, per church each hour, per church and address each day, and once a week per class, address and role. A limit hit, or a limiter that can't decide, still puts the teacher on and answers emailed: false. A link, an address or a web name in the class title or church name is left out of the email."
  - "Smaller fixes: a blank lesson length saves; private is checked only when it changes (Who can join saves); two saves of one lesson at once, the second is told; work waiting is counted in the database for graded classes only; /me answers 503 on a failed read; a typed * no longer lists everyone; someone who had finished comes back finished; a teacher by record leaves out merged records and refuses a child's record."
  - "Review fixes (SQL unchanged): a first slide save sends revision 0, so if someone else's first save lands in between, the database refuses it instead of writing over theirs (a deck starts at 1). A church name or title typed without a space after the dot keeps its words (\"Mt.Zion Baptist\"); a web name still comes out when it has small letters after the dot or ends in a common web ending in any case."
  - "The second SQL file adds two server-only copies (the move and the gradebook), compared with production's live bodies: only the who-is-asking line differs. It stops before commit if anon or a signed-in login could run any of the eight class functions."
related: [2026-12-08-class-leads-server.md]
---
The first part (#2321) went live at the owner's churches on 2026-12-08. This part is what the app half needs to do a
whole class from Course Studio: read before grading, read slides before saving over them, the gradebook, and tick a
student's lessons. Until the second SQL file is applied, the move and the gradebook answer "not ready yet".
