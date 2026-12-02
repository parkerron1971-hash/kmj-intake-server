-- APPLY-2026-12-02-care-respond.sql
--
-- The pastor and the office answer a prayer request from Prayer & care
-- (care_respond.py). Kevin, 2026-12-02: "Is there a specific place where
-- the pastor or the prayer team can RESPOND to a prayer request that's been
-- sent? I looked and didn't see one." The prayer team could already say "I
-- prayed" and send a note from the member app's Lead tab
-- (leader_prayed_at, leader_noted_at); the office could only mark a request
-- prayed, with no record of who did, and had no way to write to the person
-- or to say a prayer was answered.
--
-- ministry_care_requests gets:
--   prayed_by     the login that marked it prayed in Prayer & care
--   noted_at      when the office last sent the person a note (an email
--                 from the church; never the request's words)
--   noted_by      the login that sent it
--   noted_kind    which note: prayed | praying | answered
--   answered_at   when someone marked the prayer answered
--   answered_by   the login that marked it
--
-- The code reads these in a read of their own and leaves them out when
-- they aren't there, so the inbox loads the same before and after; only
-- "Send a note" and "Mark answered" wait for this (they say so).
--
-- Additive: one transaction, safe to run twice, nothing dropped.
begin;

set local lock_timeout = '5s';

alter table public.ministry_care_requests
  add column if not exists prayed_by uuid,
  add column if not exists noted_at timestamptz,
  add column if not exists noted_by uuid,
  add column if not exists noted_kind text,
  add column if not exists answered_at timestamptz,
  add column if not exists answered_by uuid;

alter table public.ministry_care_requests
  drop constraint if exists ministry_care_requests_noted_kind_check;
alter table public.ministry_care_requests
  add constraint ministry_care_requests_noted_kind_check
  check (noted_kind is null or noted_kind in ('prayed', 'praying', 'answered'));

comment on column public.ministry_care_requests.prayed_by is
  'care_respond.py: the login that marked it prayed in Prayer & care.';
comment on column public.ministry_care_requests.noted_at is
  'care_respond.py: when the office last emailed the person a note. The note never repeats the request.';
comment on column public.ministry_care_requests.noted_by is
  'care_respond.py: the login that sent the note.';
comment on column public.ministry_care_requests.noted_kind is
  'care_respond.py: prayed | praying | answered.';
comment on column public.ministry_care_requests.answered_at is
  'care_respond.py: when the prayer was marked answered.';
comment on column public.ministry_care_requests.answered_by is
  'care_respond.py: the login that marked it answered.';

commit;

notify pgrst, 'reload schema';

-- Check after (expect 6):
--   select count(*) from information_schema.columns
--    where table_schema = 'public' and table_name = 'ministry_care_requests'
--      and column_name in ('prayed_by','noted_at','noted_by','noted_kind','answered_at','answered_by');
--
-- Rollback (drops who answered and the notes' record; the requests stay):
--   alter table public.ministry_care_requests
--     drop constraint if exists ministry_care_requests_noted_kind_check,
--     drop column if exists prayed_by, drop column if exists noted_at, drop column if exists noted_by,
--     drop column if exists noted_kind, drop column if exists answered_at, drop column if exists answered_by;
--   notify pgrst, 'reload schema';
