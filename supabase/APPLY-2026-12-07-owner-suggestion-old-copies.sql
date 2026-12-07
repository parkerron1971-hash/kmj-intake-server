-- APPLY 2026-12-07 (for Kevin to decide) — old copies of the owner's own suggestions, reworded
--
-- Optional. Separate from APPLY-2026-12-07-owner-only-suggestions.sql: either order, or not at all.
--
-- Until #2306, a rule the nightly pass suggested from the owner's own conversations could be quoted outside the
-- Approval Queue, where every login at the business reads: the reminder after 6 hours and the expiry after 48
-- (notifications, and the expiry's line in Chief's activity list), the morning, midday and evening briefs
-- (notifications), and Chief's receipts when one was approved, dismissed or edited (the activity list). The code
-- now says "A suggested rule for you to look at" there. This file puts the same words where those old copies
-- quote one. History (audit_log) can never be edited, and is left as it is.
--
-- What it touches: only chief_notifications (title, body) and chief_activity (label, summary) rows at a business
-- that has such a suggestion, made after its first one, whose text holds a suggestion's subject, the subject's
-- first 100 characters (as the reminder cut it), the rule's own words (between the subject's curly quotes), or
-- one of those with its end cut off where a label or title stopped. A row changes only when its text does.
-- Nothing here returns any row's words: part 1 returns two counts, part 2 the same two counts after (0 and 0).
-- Not caught: a brief that put the rule in other words.
--
-- Safe twice: a second part 1 says 0 and 0, and part 2 stops (changing nothing) unless its numbers match.
--
-- Uses a function in pg_temp, which lasts only as long as the SQL editor's session; nothing stays behind.

-- ═══ Part 1: how many. Run it by itself first (select it, then Run). It changes nothing. ════════════════

create or replace function pg_temp.owner_suggestion_reworded(t text, subjects text[]) returns text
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
    foreach needle in array array[subj, left(subj, 100), substring(subj from '“(.*)”')] loop
      -- Nothing short enough to be an ordinary phrase, and never something the new words hold (twice stays put).
      continue when needle is null or length(needle) < 12 or strpos(words, needle) > 0;
      if strpos(t, needle) > 0 then
        t := replace(t, needle, words);
      else
        p := strpos(t, left(needle, 24));        -- the text stops partway through it (a label cut at 120)
        if p > 0 and starts_with(needle, substr(t, p)) then
          t := left(t, p - 1) || words;
        end if;
      end if;
    end loop;
  end loop;
  return t;
end $f$;

with marked as (
  select business_id, min(created_at) as since, array_agg(subject order by created_at) as subjects
    from public.agent_queue
   where channel = 'action' and action_type = 'chief_action'
     and body like '%"actor":"chief:nightly","surface":"reflection"%'
     and coalesce(subject, '') <> ''
   group by business_id)
select
  (select count(*) from public.chief_notifications n join marked m on m.business_id = n.business_id
    where n.created_at >= m.since
      and (pg_temp.owner_suggestion_reworded(n.title, m.subjects) is distinct from n.title
           or pg_temp.owner_suggestion_reworded(n.body, m.subjects) is distinct from n.body))::int
    as notifications_to_reword,
  (select count(*) from public.chief_activity a join marked m on m.business_id = a.business_id
    where a.created_at >= m.since
      and (pg_temp.owner_suggestion_reworded(a.label, m.subjects) is distinct from a.label
           or pg_temp.owner_suggestion_reworded(a.summary, m.subjects) is distinct from a.summary))::int
    as activity_to_reword;

-- ═══ Part 2: the change. Put part 1's two numbers on the two lines marked ←, then run part 2. ═════════
-- If the numbers are missing, or the rows it would change aren't exactly that many, it stops and changes nothing.

begin;
set local lock_timeout = '5s';
set local statement_timeout = '30s';

create or replace function pg_temp.owner_suggestion_reworded(t text, subjects text[]) returns text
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
    foreach needle in array array[subj, left(subj, 100), substring(subj from '“(.*)”')] loop
      continue when needle is null or length(needle) < 12 or strpos(words, needle) > 0;
      if strpos(t, needle) > 0 then
        t := replace(t, needle, words);
      else
        p := strpos(t, left(needle, 24));
        if p > 0 and starts_with(needle, substr(t, p)) then
          t := left(t, p - 1) || words;
        end if;
      end if;
    end loop;
  end loop;
  return t;
end $f$;

do $$
declare
  expected_notifications int := null;   -- ← part 1's notifications_to_reword
  expected_activity      int := null;   -- ← part 1's activity_to_reword
  n int;
  a int;
begin
  if expected_notifications is null or expected_activity is null then
    raise exception 'Run part 1 first, and put its two numbers on the two lines marked in part 2. Nothing was changed.';
  end if;

  create temp table owner_suggestion_marked on commit drop as
    select business_id, min(created_at) as since, array_agg(subject order by created_at) as subjects
      from public.agent_queue
     where channel = 'action' and action_type = 'chief_action'
       and body like '%"actor":"chief:nightly","surface":"reflection"%'
       and coalesce(subject, '') <> ''
     group by business_id;

  update public.chief_notifications x
     set title = pg_temp.owner_suggestion_reworded(x.title, m.subjects),
         body  = pg_temp.owner_suggestion_reworded(x.body, m.subjects)
    from owner_suggestion_marked m
   where m.business_id = x.business_id and x.created_at >= m.since
     and (pg_temp.owner_suggestion_reworded(x.title, m.subjects) is distinct from x.title
          or pg_temp.owner_suggestion_reworded(x.body, m.subjects) is distinct from x.body);
  get diagnostics n = row_count;

  update public.chief_activity x
     set label   = pg_temp.owner_suggestion_reworded(x.label, m.subjects),
         summary = pg_temp.owner_suggestion_reworded(x.summary, m.subjects)
    from owner_suggestion_marked m
   where m.business_id = x.business_id and x.created_at >= m.since
     and (pg_temp.owner_suggestion_reworded(x.label, m.subjects) is distinct from x.label
          or pg_temp.owner_suggestion_reworded(x.summary, m.subjects) is distinct from x.summary);
  get diagnostics a = row_count;

  if n <> expected_notifications or a <> expected_activity then
    raise exception 'Part 1 said % and %, but % and % rows matched now. Nothing was changed; run part 1 again.',
      expected_notifications, expected_activity, n, a;
  end if;
  raise notice 'Reworded % notifications and % activity rows.', n, a;
end $$;

commit;

-- What is left to reword: both should say 0.
with marked as (
  select business_id, min(created_at) as since, array_agg(subject order by created_at) as subjects
    from public.agent_queue
   where channel = 'action' and action_type = 'chief_action'
     and body like '%"actor":"chief:nightly","surface":"reflection"%'
     and coalesce(subject, '') <> ''
   group by business_id)
select
  (select count(*) from public.chief_notifications n join marked m on m.business_id = n.business_id
    where n.created_at >= m.since
      and (pg_temp.owner_suggestion_reworded(n.title, m.subjects) is distinct from n.title
           or pg_temp.owner_suggestion_reworded(n.body, m.subjects) is distinct from n.body))::int
    as notifications_left,
  (select count(*) from public.chief_activity a join marked m on m.business_id = a.business_id
    where a.created_at >= m.since
      and (pg_temp.owner_suggestion_reworded(a.label, m.subjects) is distinct from a.label
           or pg_temp.owner_suggestion_reworded(a.summary, m.subjects) is distinct from a.summary))::int
    as activity_left;
