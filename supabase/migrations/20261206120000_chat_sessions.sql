-- AI-20: one row per chat session (messages as JSON blocks, mandate link, checkouts, UI turn log).
-- Provider raw objects (Gemini Content, thought signatures) are never stored. No foreign key to mandates:
-- a session may exist before any mandate. Private like every app table: RLS on, no policies, nothing for
-- anon/authenticated. Demo reset moves to a new schema, so old sessions stay with the old schema.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(80, 'chat_sessions', $ddl$
create table if not exists %1$I.chat_sessions (
    session_id text primary key check (length(session_id) between 1 and 128),
    data jsonb not null check (jsonb_typeof(data) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
alter table %1$I.chat_sessions enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on table %1$I.chat_sessions from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
