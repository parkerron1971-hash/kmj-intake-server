---
title: "Turned-in homework tells the teacher"
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "look at if people can turn in homework and it get to the teacher ... yes do that"
status: shipped
prs: [kmj-intake-server#2240, solutionist-studio (classroom calls it + to-read counts)]
migrations: []
left_undone:
  - "The private test class 'Test: turning in homework' (course da5094bf) on Love City is deleted after the live alert test; check it is gone."
decisions:
  - "Checked 12-02: academy_item_work had 0 rows ever; Latoya's two workbook saves (Sun nights, the due dates) were empty and unsubmitted. A live test (private test class, Kevin's contact, the real classroom page) turned work in and it arrived."
  - "POST /academy-work/<link>/<item>/turned-in and /academy-work/<link>/lessons/<lesson>/submitted re-read the work with the service role: this link's enrollment, a published class, turned in within 15 minutes. Then the owner's phone + email and each academy_teachers email."
  - "The answer is never in the alert or the email; it stays in the app."
  - "Once per turn-in: Resend idempotency key, the push tag, and a per-replica memory. Sample churches send nothing. Failures are quiet (the work is already saved)."
related: [solutionist-studio:2026-12-02-homework-to-read.md]
---
Before this, nothing told anyone that work came in: it waited in the class's Schedule tab.
