---
title: "Over teachers runs the classes (server and database half, M-21 step 2; CLASS_LEADS owner)"
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin: "i want anyone over teachers to be able to do this" (start a class, publish it, enroll people), "and also we oversee teachers so being able to do what I am doing is important."'
status: waiting on Kevin
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-08-academy-lead.sql (not applied; Kevin applies it)]
left_undone:
  - "The app half: Course Studio for logins /academy-lead/{business_id}/me says yes to, calling these routes instead of writing the class tables (another worker, solutionist-studio)."
  - "Kevin applies the SQL; until then Chief's course writer and reader, slide saves and grading for someone over teachers answer 'not ready yet'. Everything else works without it."
  - "On Kevin's word a small PR moves CLASS_LEADS to on (with the What's New entry)."
  - "Second PR: read a student's work, saved slides and the gradebook; change a student's progress or notes; one-step lesson move; the teacher email's sending limits (it sends nothing until then); a slide save with no revision over a saved deck; the rest of the review's smaller list; a small second SQL file."
  - "Homework items (the schedule) and live classes in a class they don't teach: they put themselves on as a Teacher (POST .../teachers with me: true) and use the teacher workspace, as any teacher does."
  - "Chief has no verb to put a teacher on or take a student off; both are in chief_impact.json's not_for_chief with why."
decisions:
  - "Over teachers = the owner; at a church an Admin, or a Manager whose areas include Groups & classes or who sees the whole church (church_areas.my_areas, read as church_guests and church_handovers read it). A role or areas that can't be read is a no (503: try again). A business that isn't a church: its owner only, as before."
  - "Server routes with the service role after the check, not wider policies. The database change is four server-only copies (academy_author_as, academy_inspect_as, academy_save_deck_as, academy_grade_work_as) for the parts that lean on the database's own checks; execute revoked from anon and authenticated. The database still refuses anyone who isn't the owner or an active Admin or Manager seat at the class's own church, and a private class the login doesn't teach."
  - "Private stays as it is: the owner and the class's own teachers. Someone over teachers sees a private class only when they teach it, and only the owner or its own Teacher makes a class private or not."
  - "Money: no route sets a price or links a product. On a class with a price, publishing, unpublishing, enrolling and taking off are the owner's and Admins'."
  - "Taking someone off sets the enrollment to dropped (their work stays; enrolling again brings it back) where Course Studio deletes the row."
  - "Finding people to enroll returns id and name only, and the month an adult was added when names match; a child's row is the name alone. A child is enrolled like anyone, as today."
  - "Starting a class puts its starter on it as Teacher. A new teacher gets a short email from the church's name with the sign-in link (sample churches send nothing; never to yourself)."
  - "Switch off: every route 404s and Chief's verbs run the old code with no new reads. The owner's Chief path is the old one at every setting. The default is owner (Kevin's own churches); the SQL is applied before it merges."
  - "Review fixes in the same PR: a Manager's picked areas are read on their own first and a failed read is a no; only the owner can set an enrollment for later through Chief, whatever the switch says; nobody is emailed when a teacher is put on, for now (emailed: false); a buyer who had been taken off a class is put back in (completed if they had finished); a class an earlier Chief request answers with is checked for reach first; making a class with a price private is the owner's and Admins'."
related: [2026-11-08-private-class.md, 2026-12-02-homework-tells-teacher.md]
---
Before this every class write was the owner's alone (the academy_*_owner policies), and Chief refused anyone else
with "Course content was not saved". academy_lead.py holds the rule, the class actions and the routes under
/academy-lead/{business_id}; Chief's create_course, save_course_content, inspect_course, save_lesson_slides,
enroll_student and publish_course call the same functions when the switch is open, so the verbs and the routes
can't disagree (__tests__/test_academy_lead.py runs each against the other for every role).

Routes: GET me, classes, classes/{id}, people; POST classes, classes/{id}/publish, lessons, lessons/{id}/move,
lessons/{id}/slides, students, teachers, grade, feedback; PATCH classes/{id}, lessons/{id}; DELETE lessons/{id},
students/{id}, teachers/{id}. Every write is in the audit log (academy.* verbs, authorized_by over_teachers:<role>).

`__tests__/academy_lead_db.mjs` applies the SQL on PGlite and checks no signed-in login can call the new functions,
the seat check, the private-class check and that writes carry the login.
