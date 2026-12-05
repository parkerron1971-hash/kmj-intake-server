-- Church documents (church_documents.py; M-17, Kevin 2026-12-04 on the
-- Church documents design, artifact EPABofNuLStyP34qRoJPpC: "build it").
-- The bylaws, the policies, what the church signed and the board's record,
-- each knowing who may see it, which version is in effect and who has read
-- it. Three tables and one storage bucket, all server-only (RLS on, no
-- policies, browser roles revoked); church_documents.py reads and writes
-- them and hands out a short signed link to a file only after it has
-- checked who is asking.
--
--   church_documents          one document: its kind (governing, policy,
--                             agreement, board), title, the office's "In
--                             short", who sees it (everyone at church,
--                             teams, office & staff, one board), what
--                             people are asked to do (just have it, read it
--                             and say so, sign it), where else it shows up
--                             (with room requests, in role courses),
--                             whether a team must read it before serving,
--                             and its yearly review: how often, by when,
--                             who reviews
--   church_document_versions  each version: the file (a path in the
--                             private church-documents bucket) or typed
--                             words (a sample, or written in the app), the
--                             words read out of it for the reader and for
--                             search, its headings (the contents), what
--                             changed, the day it takes
--                             effect, and the board decision that adopted
--                             it
--   church_document_reads     who has read which version and said so: one
--                             of the church's people (from the members
--                             app) or a login (in the office); how (a tick,
--                             an e-signature, with a room request) and when
--
-- Every child carries business_id with a foreign key on (business_id,
-- parent id), so nothing points across churches; a read's person is its
-- own church's, and so is a version's adopting decision (triggers).
-- Idempotent; no drops.
begin;

create table if not exists public.church_documents(
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  kind text not null check (kind in ('governing', 'policy', 'agreement', 'board')),
  title text not null check (char_length(title) between 1 and 160),
  short text not null default '' check (char_length(short) <= 2000),
  audience text not null default 'staff' check (audience in ('everyone', 'teams', 'staff', 'board')),
  audience_teams uuid[] not null default '{}',
  audience_board uuid,
  ask text not null default 'have' check (ask in ('have', 'read', 'sign')),
  places text[] not null default '{}',
  must_read boolean not null default false,
  chief_answers boolean not null default true,
  review_months int check (review_months is null or review_months between 1 and 120),
  review_by date,
  reviewer text not null default '' check (char_length(reviewer) <= 120),
  status text not null default 'draft' check (status in ('draft', 'in_effect', 'retired')),
  sample_key text,
  created_by uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint church_documents_places check (places <@ array['room_requests', 'role_course']::text[]),
  constraint church_documents_teams_need_teams check (audience <> 'teams' or cardinality(audience_teams) > 0),
  constraint church_documents_board_needs_board check (audience <> 'board' or audience_board is not null),
  unique (business_id, id)
);

create table if not exists public.church_document_versions(
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  document_id uuid not null,
  n int not null check (n between 1 and 999),
  file_path text,
  file_name text not null default '' check (char_length(file_name) <= 200),
  mime text not null default '' check (char_length(mime) <= 120),
  size_bytes bigint not null default 0 check (size_bytes >= 0),
  pages int check (pages is null or pages >= 0),
  body text not null default '' check (char_length(body) <= 400000),
  outline jsonb not null default '[]'::jsonb check (jsonb_typeof(outline) = 'array'),
  source text not null default 'typed' check (source in ('pdf', 'docx', 'typed', 'sample')),
  scanned boolean not null default false,
  what_changed text not null default '' check (char_length(what_changed) <= 2000),
  effective_on date,
  adopted_decision uuid,
  created_by uuid,
  created_at timestamptz not null default now(),
  constraint church_document_versions_document foreign key (business_id, document_id)
    references public.church_documents(business_id, id) on delete cascade,
  constraint church_document_versions_file_or_words check (file_path is not null or source in ('typed', 'sample')),
  unique (document_id, n),
  unique (business_id, id)
);

create table if not exists public.church_document_reads(
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  document_id uuid not null,
  version_n int not null check (version_n between 1 and 999),
  contact_id uuid references public.contacts(id) on delete cascade,
  user_id uuid,
  name text not null default '' check (char_length(name) <= 120),
  how text not null default 'tick' check (how in ('tick', 'esign', 'room_request')),
  at timestamptz not null default now(),
  constraint church_document_reads_document foreign key (business_id, document_id)
    references public.church_documents(business_id, id) on delete cascade,
  constraint church_document_reads_who check (contact_id is not null or user_id is not null)
);

-- Once per person per version (and once per login): whole-column unique
-- indexes, not partial ones, so the server's upsert (on_conflict) can name
-- them; a NULL never collides, so a person's row and a login's row coexist.
create unique index if not exists church_document_reads_person
  on public.church_document_reads(document_id, version_n, contact_id);
create unique index if not exists church_document_reads_login
  on public.church_document_reads(document_id, version_n, user_id);
create index if not exists church_documents_business on public.church_documents(business_id, kind, status);
create index if not exists church_document_versions_document on public.church_document_versions(business_id, document_id, n desc);
create index if not exists church_document_reads_document on public.church_document_reads(business_id, document_id, version_n);
create index if not exists church_document_reads_contact on public.church_document_reads(business_id, contact_id);

-- A read's person is one of its own church's people, and a version's
-- adopting decision is one of its own church's board decisions, whatever
-- the caller passes.
create or replace function public.church_document_same_business() returns trigger
language plpgsql set search_path = public as $$
begin
  if tg_table_name = 'church_document_reads' then
    if new.contact_id is not null and not exists (
        select 1 from public.contacts c where c.id = new.contact_id and c.business_id = new.business_id) then
      raise exception 'That person is not in this church';
    end if;
  elsif new.adopted_decision is not null then
    if to_regclass('public.church_board_decisions') is null or not exists (
        select 1 from public.church_board_decisions d
         where d.id = new.adopted_decision and d.business_id = new.business_id) then
      raise exception 'That decision is not this church''s';
    end if;
  end if;
  return new;
end $$;
create or replace trigger church_document_reads_same_business before insert or update of contact_id, business_id
  on public.church_document_reads for each row execute function public.church_document_same_business();
create or replace trigger church_document_versions_same_business before insert or update of adopted_decision, business_id
  on public.church_document_versions for each row execute function public.church_document_same_business();
revoke all on function public.church_document_same_business() from public, anon, authenticated;

alter table public.church_documents enable row level security;
alter table public.church_document_versions enable row level security;
alter table public.church_document_reads enable row level security;
revoke all on public.church_documents from anon, authenticated;
revoke all on public.church_document_versions from anon, authenticated;
revoke all on public.church_document_reads from anon, authenticated;
grant all on public.church_documents to service_role;
grant all on public.church_document_versions to service_role;
grant all on public.church_document_reads to service_role;

-- The files: a private bucket with no policy at all, so no browser can read
-- one straight from storage. The server checks who is asking, then mints a
-- link that lasts minutes. (business-documents lets every office login read
-- every file, board papers included; this one doesn't.)
do $$
begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public, file_size_limit)
    values ('church-documents', 'church-documents', false, 26214400)
    on conflict (id) do update set public = false;
  end if;
  -- And a boundary, as the other private buckets have: should a broad
  -- storage policy ever be added, no browser login reaches this bucket.
  if to_regclass('storage.objects') is not null then
    drop policy if exists church_documents_bucket_boundary on storage.objects;
    create policy church_documents_bucket_boundary on storage.objects as restrictive for all
      to anon, authenticated
      using (bucket_id <> 'church-documents') with check (bucket_id <> 'church-documents');
  end if;
end $$;

commit;

-- Check after applying (three rows, RLS on, no policies on the tables; the
-- bucket private, with its restrictive boundary on storage.objects):
--   select c.relname, c.relrowsecurity,
--          (select count(*) from pg_policies p where p.tablename = c.relname) as policies
--     from pg_class c where c.relname like 'church_document%' and c.relkind = 'r' order by 1;
--   select id, public from storage.buckets where id = 'church-documents';
--   select policyname, permissive from pg_policies where policyname = 'church_documents_bucket_boundary';
