-- APPLY-2026-11-28-support-calls.sql
-- Book a call with the Solutionist support team (support_calls.py).
--
-- Each support person's own available hours, on the platform-level,
-- service-role-only support_team table (APPLY-2026-11-28-support-team.sql
-- must be applied first):
--   {"timezone": "America/New_York",
--    "weekly": {"mon": [{"start": "09:00", "end": "17:00"}], ...}}
-- A person with no hours takes no calls. The owner sets them in Mission
-- Control (PUT /platform/support/team/{id}/hours).
--
-- Idempotent; apply after merge, after the support-team file.

alter table public.support_team
  add column if not exists hours jsonb;
