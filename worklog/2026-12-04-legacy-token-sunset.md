---
title: Old root-signed customer links and agent keys are refused (sunset 2026-12-04)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI brief, System desk: every backend PR is red today, two date-guard tests expired; remove the old root-signed token fallbacks safely.'
status: PR open, merge on green once Kevin confirms
prs: [kmj-intake-server#2255]
migrations: []
left_undone: ["auditor_links keeps its own root fallback until its sunset, 2027-03-04; its date guard (test_auditor_link_sunset_is_later_than_its_max_ttl) trips that day"]
decisions: ["removed both fallbacks rather than extend the date: production held no live root-signed agent key and no root-signed customer link can still be unexpired"]
related: []
---
Since 2026-09-04 customer widget links (`customer_token`) and agent keys
(`mcp_tokens`) sign with a key derived per business (`v: 2`). Tokens with no
`v` were signed by the root secret directly and kept verifying against it
until a sunset date, 2026-12-04, with a test set to fail that day. It did, and
every backend PR went red.

Checked production first, read-only:
- Agent keys: `mcp_tokens` held 3 keys minted before the 2026-09-04 deploy.
  All 3 are revoked or expired; none used since 2026-09-04 13:00 UTC. The 2
  live keys (the ones behind today's `/mcp` traffic) are `v: 2`. Worth knowing:
  before 2026-09-04 an owner could mint an agent key for up to 365 days, so
  "90-day TTL" was not a guarantee for agent keys; the table was.
- Customer links: no table holds them, but the only minting calls use the
  90-day default and the last root-signed one was made before the 2026-09-04
  deploy, so all had expired by 2026-12-03 (the `exp` claim is signed). No
  `/widgets` traffic in Railway's HTTP log window either.

Removed the `version is None` branch from `verify_customer_token` and
`verify_mcp_token`, and `LEGACY_SUNSET` from both modules. Replaced the two
date guards with tests that an unexpired token in the old shape is refused
(signed by the root or by the business key), that an old link at the widget
door is a 401 before any row is read, that an old agent key at `/mcp` is
refused and not passed to the owner-JWT path, and that the fallback is gone
from the source.
