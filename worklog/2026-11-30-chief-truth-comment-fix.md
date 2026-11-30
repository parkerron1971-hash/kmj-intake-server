---
title: Main's CI is green again: a comment quoted the line a test says no server file may contain
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Nobody asked: I broke it. #2180 added a comment quoting the "couldn''t confirm the rest" line; #2181 added a test that no server file contains that line. Each passed CI on its own base, and main failed once both were in.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: []
decisions:
  - "The comment is reworded; the test stays as it is. It is doing its job."
  - "Lesson for me: two PRs of mine that touch the same rule get one local run together before the second merges, even when GitHub says they merge cleanly."
related: [2026-11-30-chief-ability-not-receipt.md, 2026-11-30-chief-no-stopped-there-line.md]
---
`__tests__/test_chief_no_stopped_there_line.py::test_the_line_is_in_no_server_file` failed on main from
commit ae5cfcf8 on (CI red on 5f77b793). The cause was one comment line in `chief_truth.py` from #2180.
Production was never affected: it is a comment.

Changed: that comment. Tests: the three files of today's fixes pass together on main (99 tests).
