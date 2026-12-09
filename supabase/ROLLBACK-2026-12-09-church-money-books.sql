-- ROLLBACK-2026-12-09-church-money-books.sql
--
-- Undoes APPLY-2026-12-09-church-money-books.sql: drops the forty policies it
-- added to the ten tables, and nothing else. The tables, their rows, their
-- other policies and the guards (ministry_finance_*, from the 2026-09-29 and
-- 2026-11-18 files) are untouched. After this, each of the ten tables reads
-- and writes by the rules it had before the file.
--
-- One transaction, safe to run twice, safe to run when the apply never ran.
begin;

set local lock_timeout = '5s';

do $$
declare
  t text;
  p text;
begin
  foreach t in array array['chart_of_accounts','coa_external_mappings','accounting_periods','period_edit_overrides',
                           'category_rules','gl_divergence_alarms','quickbooks_pushed_entries','outbound_transfers',
                           'business_budgets','grant_budget_lines'] loop
    if to_regclass('public.' || t) is null then
      continue;
    end if;
    foreach p in array array['church_money_books_read','church_money_books_insert','church_money_books_update',
                             'church_money_books_delete'] loop
      execute format('drop policy if exists %I on public.%I', p, t);
    end loop;
  end loop;
  if exists (select 1 from pg_policies where schemaname = 'public' and policyname like 'church_money_books_%') then
    raise exception 'church_money_books rollback: a church_money_books policy is still there; nothing was undone';
  end if;
end $$;

commit;

-- Check:
--   select count(*) from pg_policies where schemaname = 'public' and policyname like 'church_money_books_%';
--   -- 0
