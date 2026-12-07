-- Mission Control → Money: bills that come once a year (platform_money.py,
-- YEARLY_MIGRATION). Money desk step 2, M-10 section 4 item 5: "The bills
-- are monthly only. Yearly bills (domains, Apple) and the quarterly tax
-- dates can't go on the calendar."
--
--   every       'month' (every bill so far) or 'year'
--   due_month   the month a yearly bill renews (1-12); its day is the
--               existing billing_day
--
-- A yearly bill counts a twelfth of itself in each month's costs and shows
-- its whole amount on its renewal day. The tax dates are in the code (Jan 15,
-- Apr 15, Jun 15, Sep 15), not in this table.
--
-- Two seed rows for Kevin to fill in, each with a note saying what's
-- missing: Apple's developer program ($99 a year, month not known yet) and
-- the domains (amount and month not known yet). Seeds on conflict do
-- nothing, so a bill Kevin already added under that key is left alone.
--
-- Until this is applied every bill reads as monthly and saving a yearly
-- one answers 503 naming this file. Safe twice. Ends with NOTIFY pgrst.
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.platform_money_bills
  ADD COLUMN IF NOT EXISTS every text NOT NULL DEFAULT 'month',
  ADD COLUMN IF NOT EXISTS due_month integer;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'platform_money_bills_every_check') THEN
    ALTER TABLE public.platform_money_bills
      ADD CONSTRAINT platform_money_bills_every_check CHECK (every IN ('month', 'year'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'platform_money_bills_due_month_check') THEN
    ALTER TABLE public.platform_money_bills
      ADD CONSTRAINT platform_money_bills_due_month_check CHECK (due_month IS NULL OR due_month BETWEEN 1 AND 12);
  END IF;
END $$;

INSERT INTO public.platform_money_bills (key, vendor, what, kind, amount_cents, billing_day, every, due_month, note, sort)
VALUES
  ('apple', 'Apple', 'The developer program (the iPhone app)', 'flat', 9900, NULL, 'year', NULL,
   'Set the month it renews', 200),
  ('domains', 'Domains', 'Every web address you own', 'flat', 0, NULL, 'year', NULL,
   'Add each domain''s yearly price and the month it renews (one bill per domain is fine)', 210)
ON CONFLICT (key) DO NOTHING;

COMMIT;

-- PostgREST caches the schema: without this it can keep answering PGRST204
-- for the new columns (and the room keeps saying 503) until its next reload.
NOTIFY pgrst, 'reload schema';

-- Check after:
-- select key, every, due_month, amount_cents from public.platform_money_bills where every = 'year';
--   apple | year | null | 9900   and   domains | year | null | 0

-- Rollback:
-- BEGIN;
-- DELETE FROM public.platform_money_bills WHERE key IN ('apple', 'domains') AND every = 'year';
-- ALTER TABLE public.platform_money_bills DROP CONSTRAINT IF EXISTS platform_money_bills_due_month_check;
-- ALTER TABLE public.platform_money_bills DROP CONSTRAINT IF EXISTS platform_money_bills_every_check;
-- ALTER TABLE public.platform_money_bills DROP COLUMN IF EXISTS due_month, DROP COLUMN IF EXISTS every;
-- COMMIT;
