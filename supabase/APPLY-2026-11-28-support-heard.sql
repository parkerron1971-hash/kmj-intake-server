-- APPLY-2026-11-28-support-heard.sql
-- A new ticket is heard: the instant "We got this" and the team alert,
-- sent once (support_heard.py).
--
-- Two columns on support_triage (operator-only; RLS on, no tenant policy):
--   acknowledged_at  when the church was told "We got this". The pass that
--                    sends it takes the ticket with a PATCH that only
--                    matches while this is null, so it is sent exactly once
--                    however many replicas run the pass.
--   promised_by      the time that message promised (support_promise.py,
--                    by plan level). The queue shows it as the clock, and
--                    "promises kept" is first_response_at <= promised_by.
--
-- Idempotent; apply after merge. Until it is applied the pass's claim
-- fails on the missing column and nothing is sent (no double sends).

alter table public.support_triage
  add column if not exists acknowledged_at timestamptz,
  add column if not exists promised_by     timestamptz;

-- The pass reads recent tickets by created_at, then their triage rows by
-- id; this keeps "still waiting on its first reply, by when" cheap for the
-- queue's clock.
create index if not exists support_triage_promised_idx
  on public.support_triage (promised_by)
  where promised_by is not null and first_response_at is null;
