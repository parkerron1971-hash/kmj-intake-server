-- APPLY-2026-11-30-sermon-pictures.sql
--
-- A cover for a sermon series, a picture for a sermon (mission M-13; Kevin
-- 2026-11-30: "Under the Sermons tab there's no way to place an image for a
-- sermon series or the sermon itself", then on the mock
-- https://claude.ai/artifact/UXrcSaTLLbduKbfSC8hVaL: "This mock is good.
-- Let's build it."). Written by sermon_pictures.py; read by every screen
-- that shows a sermon.
--
-- Adds columns only. No new table, no new policy, no change to who reads
-- or writes a sermon (APPLY-2026-09-30-sermons.sql: the owner and writing
-- seats write, any seat reads, anon is revoked).
--
--   sermon_series.cover_url          the wide cover (16:9), '' for none
--   sermon_series.cover_square_url   the same picture cut square
--   sermon_series.cover_has_title    the picture already carries the
--                                    series' name, so no screen prints it
--                                    over the picture again
--   sermon_series.is_current         "this is our current series": it
--                                    leads the Sermons page and the app.
--                                    At most one per church (the partial
--                                    unique index below)
--   sermons.picture_url              a sermon's own wide picture, '' for
--                                    none (it then wears its series' cover)
--   sermons.picture_square_url       the same picture cut square
--   sermons.picture_has_title        as cover_has_title
--
-- THE GUARD. Both tables are written straight from the app under the seat
-- rules, and a published sermon's picture is drawn on the church's public
-- site and handed to Facebook, iMessage and the rest as the link's preview.
-- Left open, any writing seat could point those at any address on the
-- internet: a tracking pixel on every visitor, or somebody else's picture
-- under the church's name. So these seven columns are the server's.
--
--   trigger sermon_series_guard_pictures / sermons_guard_pictures, BEFORE
--   INSERT OR UPDATE. For the app's own logins (anon, authenticated): an
--   INSERT that sets one of them, or an UPDATE that changes one, is refused
--   (42501, naming the column, never its value). A column sent back
--   unchanged passes, so the app's `select=*` then PATCH of a whole row
--   still saves. The server (service_role) and the SQL editor (postgres)
--   are not held. Same test as the repo's other client guards
--   (businesses_guard_server_columns, businesses_guard_sample):
--   current_user, which a client JWT cannot change. SECURITY INVOKER,
--   reads no table, is no policy: nothing here can recurse
--   (docs/RLS_MODEL.md, the 42P17 rule). It fires before
--   sermons_same_business (triggers fire by name), which changes none of
--   these columns.
--
--   Refused, not kept: nothing the app sends names these columns (the
--   Sermons page writes title, day, speaker, series, scripture, links,
--   summary, questions, published), so a write that does is a forgery or a
--   writer nobody knows about, and it should hear so at once.
--
-- The server stores only addresses in the church's own folder of our public
-- pictures bucket (sermon_pictures.py), and the screens draw only those
-- (the read side checks the address again). The check constraints here are
-- the floor under that: https and a sane length.
--
-- Additive: constant defaults (no table rewrite), one transaction,
-- lock_timeout 5s, safe to run twice. Apply BEFORE setting SERMON_PICTURES
-- to owner or on; until then nothing reads or writes these columns
-- (sermon_pictures.ready asks first).
--
-- ROLLBACK (the pictures themselves stay in storage). FIRST set
-- SERMON_PICTURES=off on both Railway services and let them restart: a
-- running server that has seen these columns keeps asking for them until it
-- restarts, and the member app's sermon library would fail to load.
--   begin;
--   drop trigger if exists sermons_guard_pictures on public.sermons;
--   drop trigger if exists sermon_series_guard_pictures on public.sermon_series;
--   drop function if exists public.sermons_guard_pictures();
--   drop function if exists public.sermon_series_guard_pictures();
--   drop index if exists public.sermon_series_one_current;
--   alter table public.sermons drop column if exists picture_url,
--     drop column if exists picture_square_url, drop column if exists picture_has_title;
--   alter table public.sermon_series drop column if exists cover_url,
--     drop column if exists cover_square_url, drop column if exists cover_has_title,
--     drop column if exists is_current;
--   commit;
--   notify pgrst, 'reload schema';
begin;
set local lock_timeout = '5s';

alter table public.sermon_series
  add column if not exists cover_url text not null default '',
  add column if not exists cover_square_url text not null default '',
  add column if not exists cover_has_title boolean not null default true,
  add column if not exists is_current boolean not null default false;

alter table public.sermons
  add column if not exists picture_url text not null default '',
  add column if not exists picture_square_url text not null default '',
  add column if not exists picture_has_title boolean not null default true;

do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'sermon_series_cover_addresses') then
    alter table public.sermon_series add constraint sermon_series_cover_addresses check (
      (cover_url = '' or (cover_url ~ '^https://[^[:space:]]+$' and char_length(cover_url) <= 600))
      and (cover_square_url = '' or (cover_square_url ~ '^https://[^[:space:]]+$' and char_length(cover_square_url) <= 600)));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'sermons_picture_addresses') then
    alter table public.sermons add constraint sermons_picture_addresses check (
      (picture_url = '' or (picture_url ~ '^https://[^[:space:]]+$' and char_length(picture_url) <= 600))
      and (picture_square_url = '' or (picture_square_url ~ '^https://[^[:space:]]+$' and char_length(picture_square_url) <= 600)));
  end if;
end $$;

-- One current series per church.
create unique index if not exists sermon_series_one_current
  on public.sermon_series(business_id) where is_current;

create or replace function public.sermon_series_guard_pictures() returns trigger
language plpgsql security invoker set search_path = public as $$
begin
  if current_user not in ('anon', 'authenticated') then
    return new;
  end if;
  if tg_op = 'INSERT' then
    if new.cover_url <> '' or new.cover_square_url <> '' then
      raise exception 'A series cover is placed from Sermons, not written here (cover_url)' using errcode = '42501';
    end if;
    if new.cover_has_title is distinct from true then
      raise exception 'A series cover is placed from Sermons, not written here (cover_has_title)' using errcode = '42501';
    end if;
    if new.is_current then
      raise exception 'The current series is chosen from Sermons, not written here (is_current)' using errcode = '42501';
    end if;
    return new;
  end if;
  if new.cover_url is distinct from old.cover_url or new.cover_square_url is distinct from old.cover_square_url then
    raise exception 'A series cover is placed from Sermons, not written here (cover_url)' using errcode = '42501';
  end if;
  if new.cover_has_title is distinct from old.cover_has_title then
    raise exception 'A series cover is placed from Sermons, not written here (cover_has_title)' using errcode = '42501';
  end if;
  if new.is_current is distinct from old.is_current then
    raise exception 'The current series is chosen from Sermons, not written here (is_current)' using errcode = '42501';
  end if;
  return new;
end $$;
revoke all on function public.sermon_series_guard_pictures() from public, anon, authenticated;
drop trigger if exists sermon_series_guard_pictures on public.sermon_series;
create trigger sermon_series_guard_pictures before insert or update on public.sermon_series
  for each row execute function public.sermon_series_guard_pictures();

create or replace function public.sermons_guard_pictures() returns trigger
language plpgsql security invoker set search_path = public as $$
begin
  if current_user not in ('anon', 'authenticated') then
    return new;
  end if;
  if tg_op = 'INSERT' then
    if new.picture_url <> '' or new.picture_square_url <> '' then
      raise exception 'A sermon''s picture is placed from Sermons, not written here (picture_url)' using errcode = '42501';
    end if;
    if new.picture_has_title is distinct from true then
      raise exception 'A sermon''s picture is placed from Sermons, not written here (picture_has_title)' using errcode = '42501';
    end if;
    return new;
  end if;
  if new.picture_url is distinct from old.picture_url or new.picture_square_url is distinct from old.picture_square_url then
    raise exception 'A sermon''s picture is placed from Sermons, not written here (picture_url)' using errcode = '42501';
  end if;
  if new.picture_has_title is distinct from old.picture_has_title then
    raise exception 'A sermon''s picture is placed from Sermons, not written here (picture_has_title)' using errcode = '42501';
  end if;
  return new;
end $$;
revoke all on function public.sermons_guard_pictures() from public, anon, authenticated;
drop trigger if exists sermons_guard_pictures on public.sermons;
create trigger sermons_guard_pictures before insert or update on public.sermons
  for each row execute function public.sermons_guard_pictures();

commit;
notify pgrst, 'reload schema';

-- CHECK AFTER (read-only):
--   select table_name, column_name from information_schema.columns
--    where table_schema = 'public' and (
--      (table_name = 'sermon_series' and column_name in ('cover_url','cover_square_url','cover_has_title','is_current'))
--      or (table_name = 'sermons' and column_name in ('picture_url','picture_square_url','picture_has_title')))
--    order by 1, 2;                                       -- 7 rows
--   select tgname from pg_trigger where tgname in
--     ('sermon_series_guard_pictures','sermons_guard_pictures') order by 1;   -- 2 rows
--   select count(*) from public.sermon_series where is_current;                -- 0
