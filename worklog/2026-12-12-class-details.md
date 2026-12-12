---
title: Every class says what kind of class it is
date: 2026-12-12
agent: Claude Code (Claude Opus 5.5)
asked: "when classes are seen through the link, there is details of the type of class it is make sure that the system is properly flowing to reveal that level of information"
status: done
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-12-class-about.sql]
left_undone: []
decisions:
  - "one small object, academy_courses.about {type, meets, where, for}, for the three things the church picks; everything else is read from the class itself (lessons, minutes, workbook pages, checks, grading, teacher, how people join)"
  - "how it meets fills itself in when nothing is picked: no live nights and no gatherings is Online, at your own pace; live nights is Live online; a class with gatherings waits for the church's pick rather than guess in person"
  - "the About this class box takes the place of the old facts strip and the one-line meta under it; When and Along the way stay as cells in it"
  - "a texted or posted class link carries the class's own og:title and og:description (academy_frame.social), never the home page's or the brand kit's"
  - "Email their link (Students): only to the email on the person's own record, only for a published class, within daily limits per login, church and student"
  - "every church and every academy at once (Kevin 2026-12-12: make sure it can be pushed to other churches): church words for churches, the practitioner's own words elsewhere; no switch, the class pages fall back to reading without the column"
related: [2026-12-11-classes-page-in-the-site.md, 2026-12-10-class-looks.md]
---
Kevin approved the mock (artifact S3nbiRNvm56U3xhmEEESRK): the class page leads with tags (Discipleship class,
Online at your own pace, 4 lessons, Free) and an About this class box; the Classes list cards lead with the type
and how it meets; a shared link says the same; the class link email carries one line; and a person added to a
private class (New Members) gets that email from Students.

academy_site.py: about_of, meets_of, meets_words, type_tag, runtime_words, lesson_kind, learns, length_words,
each_lesson_words, finish_words, joining_words, details, tags_html, about_html, share_line, email_line, ABOUT_CSS.
week_rows/weeks_html add each lesson's kind, minutes and what it teaches (learning_design.objective).
public_site._serve_academy: the class page and catalog read `about` (and fall back to reading without it before
the column exists), draw the tags and the box, and pass the share words to page(). academy_frame.social swaps
the share tags. academy_join: about_line and the added-by-the-church wording. academy_lead: _about checks the
shape for Course setup's save; email_link + POST /academy-lead/{biz}/classes/{course}/students/{enrollment}/email-link.
rate_limit: class_link_email_* buckets.

Tests: test_academy_site +8, test_academy_join +2, test_academy_lead +4 (+7 shapes refused).
