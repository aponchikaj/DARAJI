-- AI-33 / AI-35: retrieval indexes. Off by default (SEARCH_MODE=lexical); the tables only feed retrieval.
-- product_index: typed product fields only (name, category, color, model, tags). Merchant description and
-- promo prose never enter it: there is no column for them.
-- kb_chunk: the team-reviewed knowledge base in docs/kb/*.md (never merchant or user text).
-- Extensions live in Supabase's `extensions` schema; the app's search_path is the app schema only, so every
-- pgvector / pg_trgm type, operator class, operator and function is schema-qualified (`extensions.`).
-- Private like every app table: RLS on, no policies, nothing for anon/authenticated.
create extension if not exists vector with schema extensions;
create extension if not exists pg_trgm with schema extensions;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(90, 'product_index', $ddl$
create table if not exists %1$I.product_index (
    merchant_id text not null,
    product_id text not null,
    name text not null,
    category text not null,
    color text,
    model text,
    price numeric(10,2) not null check (price >= 0),
    search_text text not null check (char_length(search_text) <= 400),
    embedding extensions.halfvec(768),
    embedding_model text,
    dims int check (dims = 768),
    indexed_at timestamptz not null default now(),
    primary key (merchant_id, product_id),
    constraint product_index_embedding_meta check ((embedding is null) = (embedding_model is null))
);
create index if not exists product_index_trgm on %1$I.product_index
    using gin (search_text extensions.gin_trgm_ops);
alter table %1$I.product_index enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on table %1$I.product_index from anon, authenticated;
    end if;
end
$do$;
$ddl$),
(95, 'kb_chunk', $ddl$
create table if not exists %1$I.kb_chunk (
    chunk_id text primary key check (chunk_id ~ '^[a-z0-9-]{3,60}$'),
    doc_id text not null,
    lang text not null check (lang in ('ka', 'en')),
    title text not null,
    body text not null check (char_length(body) <= 1500),
    source text not null,
    verified boolean not null default false,
    search_text text not null,
    embedding extensions.halfvec(768),
    embedding_model text,
    dims int check (dims = 768),
    indexed_at timestamptz not null default now(),
    constraint kb_chunk_embedding_meta check ((embedding is null) = (embedding_model is null))
);
create index if not exists kb_chunk_trgm on %1$I.kb_chunk
    using gin (search_text extensions.gin_trgm_ops);
alter table %1$I.kb_chunk enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on table %1$I.kb_chunk from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
