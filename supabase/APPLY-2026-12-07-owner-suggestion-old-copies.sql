-- APPLY 2026-12-07 (for Kevin to decide) — old copies of the owner's own suggestions, reworded
--
-- Optional, and it CAN'T BE UNDONE: nothing keeps the words it replaces. Separate from
-- APPLY-2026-12-07-owner-only-suggestions.sql (#2306): either order, or not at all.
--
-- Until #2306, a rule the nightly pass suggested from the owner's own conversations could be quoted outside the
-- Approval Queue, where every login at the business reads: the reminder after 6 hours and the expiry after 48, the
-- morning, midday and evening briefs, the weekly briefing at a business that isn't a church, and Chief's receipts.
-- The code now says "A suggested rule for you to look at" there. This file puts the same words where those old
-- copies quote one.
--
-- What it looks at, and nothing else (the kinds of rows that held copies):
--   chief_notifications  the morning, midday and evening briefs (type morning_brief, midday_ping, evening_summary),
--                        the reminder (dedup_key needs_hand:...) and the expiry (dedup_key proposal_expired:...):
--                        title, body, suggested_action
--   chief_activity       the expiry and Chief's receipts (action_type proposal_expired, approve_draft,
--                        dismiss_draft, edit_draft, save_draft, rewrite_draft): label, summary
--   insights             the weekly briefing (evidence kind weekly_briefing): body
-- A row changes only where its text holds a suggestion made BEFORE the row, at the same business: the subject, the
-- subject's first 100 characters (as the reminder cut it), or the rule's own words (after the subject's opening
-- curly quote). A title or label the code cut at 120 characters counts as cut off only when it is exactly 120
-- characters long and ends partway through one. Anything else is left as it is.
--
-- Left out on purpose:
--   - History (audit_log), which can never be edited.
--   - A rule the owner approved: it is already a rule every login's Chief follows.
--   - A brief that put a rule in other words, and, for a rule longer than the 200 characters a subject keeps, the
--     words past that cut.
-- Nothing here returns anyone's words: part 1 returns counts by kind of row, part 2 the same counts after.
-- Safe twice: a second part 1 says 0 everywhere, and part 2 stops (changing nothing) unless its numbers match.
--
-- Before part 1, list the triggers on the three tables (names and definitions only, no rows). If one copies a row
-- somewhere else or writes History on update, stop and say so:
--   select tgrelid::regclass as table_name, tgname, pg_get_triggerdef(oid) as definition from pg_trigger
--    where tgrelid in ('public.chief_notifications'::regclass, 'public.chief_activity'::regclass,
--                      'public.insights'::regclass)
--      and not tgisinternal order by 1, 2;
--
-- Part 1 and part 2 each make a function and a view in pg_temp, which last only as long as the SQL editor's session.

-- ═══ Part 1: how many, by kind of row. Run it by itself first (select it, then Run). It changes nothing. ════

create or replace function pg_temp.owner_suggestion_reworded(t text, subjects text[], cut_at int) returns text
language plpgsql immutable as $f$
declare
  words constant text := 'A suggested rule for you to look at';
  subj text;
  needle text;
  p int;
begin
  if t is null or t = '' or subjects is null then
    return t;
  end if;
  foreach subj in array subjects loop
    foreach needle in array array[subj, left(subj, 100), rtrim(substring(subj from '“(.*)$'), '”')] loop
      -- Nothing short enough to be an ordinary phrase, and never something the new words hold (twice stays put).
      continue when needle is null or length(needle) < 12 or strpos(words, needle) > 0;
      if strpos(t, needle) > 0 then
        t := replace(t, needle, words);
      elsif cut_at is not null and length(t) = cut_at then
        p := strpos(t, left(needle, 24));     -- the code cut this text here, partway through the suggestion
        if p > 0 and starts_with(needle, substr(t, p)) then
          t := left(t, p - 1) || words;
        end if;
      end if;
    end loop;
  end loop;
  return t;
end $f$;

create or replace temp view owner_suggestion_copies as
with marked as (
  select business_id, created_at, subject
    from public.agent_queue
   where channel = 'action' and action_type = 'chief_action'
     and body like '%"actor":"chief:nightly","surface":"reflection"%'
     and coalesce(subject, '') <> '' and status is distinct from 'approved')
select '1 notifications'::text as rows_in, k.kind, n.id::text as id, s.subjects
  from public.chief_notifications n
 cross join lateral (select case when n.type in ('morning_brief', 'midday_ping', 'evening_summary') then n.type
                                 when n.action_payload->>'dedup_key' like 'needs\_hand:%' then 'reminder'
                                 when n.action_payload->>'dedup_key' like 'proposal\_expired:%' then 'expiry'
                            end as kind) k
 cross join lateral (select array_agg(q.subject order by q.created_at) as subjects from marked q
                      where q.business_id = n.business_id and q.created_at <= n.created_at) s
 where k.kind is not null and s.subjects is not null
   and (pg_temp.owner_suggestion_reworded(n.title, s.subjects, case when k.kind = 'expiry' then 120 end)
          is distinct from n.title
        or pg_temp.owner_suggestion_reworded(n.body, s.subjects, null) is distinct from n.body
        or pg_temp.owner_suggestion_reworded(n.suggested_action, s.subjects, null) is distinct from n.suggested_action)
union all
select '2 activity', a.action_type, a.id::text, s.subjects
  from public.chief_activity a
 cross join lateral (select array_agg(q.subject order by q.created_at) as subjects from marked q
                      where q.business_id = a.business_id and q.created_at <= a.created_at) s
 where a.action_type in ('proposal_expired', 'approve_draft', 'dismiss_draft', 'edit_draft', 'save_draft', 'rewrite_draft')
   and s.subjects is not null
   and (pg_temp.owner_suggestion_reworded(a.label, s.subjects, 120) is distinct from a.label
        or pg_temp.owner_suggestion_reworded(a.summary, s.subjects, null) is distinct from a.summary)
union all
select '3 weekly briefings', 'weekly_briefing', i.id::text, s.subjects
  from public.insights i
 cross join lateral (select array_agg(q.subject order by q.created_at) as subjects from marked q
                      where q.business_id = i.business_id and q.created_at <= i.created_at) s
 where i.evidence->>'kind' = 'weekly_briefing' and s.subjects is not null
   and pg_temp.owner_suggestion_reworded(i.body, s.subjects, null) is distinct from i.body;

select k.rows_in, coalesce(k.kind, 'all of these') as kind, count(c.id)::int as rows_to_reword
  from (values ('1 notifications', 'morning_brief'), ('1 notifications', 'midday_ping'),
               ('1 notifications', 'evening_summary'), ('1 notifications', 'reminder'), ('1 notifications', 'expiry'),
               ('2 activity', 'proposal_expired'), ('2 activity', 'approve_draft'), ('2 activity', 'dismiss_draft'),
               ('2 activity', 'edit_draft'), ('2 activity', 'save_draft'), ('2 activity', 'rewrite_draft'),
               ('3 weekly briefings', 'weekly_briefing')) k(rows_in, kind)
  left join owner_suggestion_copies c on c.rows_in = k.rows_in and c.kind = k.kind
 group by grouping sets ((k.rows_in, k.kind), (k.rows_in))
 order by k.rows_in, grouping(k.kind), k.kind;

-- ═══ Part 2: the change. Put part 1's three "all of these" numbers on the lines marked ←, then run part 2. ═══
-- If a number is missing, or the rows it would change aren't exactly that many, it stops and changes nothing.

begin;
set local lock_timeout = '5s';
set local statement_timeout = '30s';

create or replace function pg_temp.owner_suggestion_reworded(t text, subjects text[], cut_at int) returns text
language plpgsql immutable as $f$
declare
  words constant text := 'A suggested rule for you to look at';
  subj text;
  needle text;
  p int;
begin
  if t is null or t = '' or subjects is null then
    return t;
  end if;
  foreach subj in array subjects loop
    foreach needle in array array[subj, left(subj, 100), rtrim(substring(subj from '“(.*)$'), '”')] loop
      continue when needle is null or length(needle) < 12 or strpos(words, needle) > 0;
      if strpos(t, needle) > 0 then
        t := replace(t, needle, words);
      elsif cut_at is not null and length(t) = cut_at then
        p := strpos(t, left(needle, 24));
        if p > 0 and starts_with(needle, substr(t, p)) then
          t := left(t, p - 1) || words;
        end if;
      end if;
    end loop;
  end loop;
  return t;
end $f$;

create or replace temp view owner_suggestion_copies as
with marked as (
  select business_id, created_at, subject
    from public.agent_queue
   where channel = 'action' and action_type = 'chief_action'
     and body like '%"actor":"chief:nightly","surface":"reflection"%'
     and coalesce(subject, '') <> '' and status is distinct from 'approved')
select '1 notifications'::text as rows_in, k.kind, n.id::text as id, s.subjects
  from public.chief_notifications n
 cross join lateral (select case when n.type in ('morning_brief', 'midday_ping', 'evening_summary') then n.type
                                 when n.action_payload->>'dedup_key' like 'needs\_hand:%' then 'reminder'
                                 when n.action_payload->>'dedup_key' like 'proposal\_expired:%' then 'expiry'
                            end as kind) k
 cross join lateral (select array_agg(q.subject order by q.created_at) as subjects from marked q
                      where q.business_id = n.business_id and q.created_at <= n.created_at) s
 where k.kind is not null and s.subjects is not null
   and (pg_temp.owner_suggestion_reworded(n.title, s.subjects, case when k.kind = 'expiry' then 120 end)
          is distinct from n.title
        or pg_temp.owner_suggestion_reworded(n.body, s.subjects, null) is distinct from n.body
        or pg_temp.owner_suggestion_reworded(n.suggested_action, s.subjects, null) is distinct from n.suggested_action)
union all
select '2 activity', a.action_type, a.id::text, s.subjects
  from public.chief_activity a
 cross join lateral (select array_agg(q.subject order by q.created_at) as subjects from marked q
                      where q.business_id = a.business_id and q.created_at <= a.created_at) s
 where a.action_type in ('proposal_expired', 'approve_draft', 'dismiss_draft', 'edit_draft', 'save_draft', 'rewrite_draft')
   and s.subjects is not null
   and (pg_temp.owner_suggestion_reworded(a.label, s.subjects, 120) is distinct from a.label
        or pg_temp.owner_suggestion_reworded(a.summary, s.subjects, null) is distinct from a.summary)
union all
select '3 weekly briefings', 'weekly_briefing', i.id::text, s.subjects
  from public.insights i
 cross join lateral (select array_agg(q.subject order by q.created_at) as subjects from marked q
                      where q.business_id = i.business_id and q.created_at <= i.created_at) s
 where i.evidence->>'kind' = 'weekly_briefing' and s.subjects is not null
   and pg_temp.owner_suggestion_reworded(i.body, s.subjects, null) is distinct from i.body;

do $$
declare
  expected_notifications int := null;   -- ← part 1's "1 notifications, all of these"
  expected_activity      int := null;   -- ← part 1's "2 activity, all of these"
  expected_briefings     int := null;   -- ← part 1's "3 weekly briefings, all of these"
  n int;
  a int;
  b int;
begin
  if expected_notifications is null or expected_activity is null or expected_briefings is null then
    raise exception 'Run part 1 first, and put its three "all of these" numbers on the lines marked in part 2. Nothing was changed.';
  end if;

  create temp table owner_suggestion_todo on commit drop as select * from owner_suggestion_copies;

  update public.chief_notifications x
     set title = pg_temp.owner_suggestion_reworded(x.title, c.subjects, case when c.kind = 'expiry' then 120 end),
         body = pg_temp.owner_suggestion_reworded(x.body, c.subjects, null),
         suggested_action = pg_temp.owner_suggestion_reworded(x.suggested_action, c.subjects, null)
    from owner_suggestion_todo c
   where c.rows_in = '1 notifications' and c.id = x.id::text;
  get diagnostics n = row_count;

  update public.chief_activity x
     set label = pg_temp.owner_suggestion_reworded(x.label, c.subjects, 120),
         summary = pg_temp.owner_suggestion_reworded(x.summary, c.subjects, null)
    from owner_suggestion_todo c
   where c.rows_in = '2 activity' and c.id = x.id::text;
  get diagnostics a = row_count;

  update public.insights x
     set body = pg_temp.owner_suggestion_reworded(x.body, c.subjects, null)
    from owner_suggestion_todo c
   where c.rows_in = '3 weekly briefings' and c.id = x.id::text;
  get diagnostics b = row_count;

  if n <> expected_notifications or a <> expected_activity or b <> expected_briefings then
    raise exception 'Part 1 said %, % and %, but %, % and % rows matched now. Nothing was changed; run part 1 again.',
      expected_notifications, expected_activity, expected_briefings, n, a, b;
  end if;
  raise notice 'Reworded % notifications, % activity rows and % weekly briefings.', n, a, b;
end $$;

commit;

-- What is left to reword: every row should say 0.
select k.rows_in, coalesce(k.kind, 'all of these') as kind, count(c.id)::int as rows_left
  from (values ('1 notifications', 'morning_brief'), ('1 notifications', 'midday_ping'),
               ('1 notifications', 'evening_summary'), ('1 notifications', 'reminder'), ('1 notifications', 'expiry'),
               ('2 activity', 'proposal_expired'), ('2 activity', 'approve_draft'), ('2 activity', 'dismiss_draft'),
               ('2 activity', 'edit_draft'), ('2 activity', 'save_draft'), ('2 activity', 'rewrite_draft'),
               ('3 weekly briefings', 'weekly_briefing')) k(rows_in, kind)
  left join owner_suggestion_copies c on c.rows_in = k.rows_in and c.kind = k.kind
 group by grouping sets ((k.rows_in, k.kind), (k.rows_in))
 order by k.rows_in, grouping(k.kind), k.kind;
