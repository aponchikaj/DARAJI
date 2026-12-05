-- AI-25: explicit user preferences, keyed by chat session_id (there is no user auth in the demo).
-- The key allowlist is a CHECK, so a bug in app code cannot widen it. Values are typed JSON only
-- (string, number or array of strings); never merchant text or payment data (validated in agent/memory.py).
-- Private like every app table: RLS on, no policies, nothing for anon/authenticated.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(100, 'user_preferences', $ddl$
create table if not exists %1$I.user_preferences (
    session_id text not null check (length(session_id) between 1 and 128),
    key text not null check (key in ('budget_default', 'preferred_brands', 'preferred_colors', 'delivery_city', 'language')),
    value jsonb not null check (jsonb_typeof(value) in ('string', 'number', 'array')),
    source_turn int,
    updated_at timestamptz not null default now(),
    primary key (session_id, key)
);
alter table %1$I.user_preferences enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on table %1$I.user_preferences from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
