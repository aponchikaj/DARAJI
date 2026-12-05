-- D07: app schemas are private. RLS on with no policies (deny all) for every table, nothing granted to the
-- Supabase API roles. The backend connects as postgres, which bypasses RLS.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(40, 'lockdown', $ddl$
alter table %1$I.mandates enable row level security;
alter table %1$I.orders enable row level security;
alter table %1$I.photos enable row level security;
alter table %1$I.audit_log enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
        revoke all on all sequences in schema %1$I from anon, authenticated;
        revoke all on all functions in schema %1$I from anon, authenticated;
        revoke all on schema %1$I from anon, authenticated;
        alter default privileges in schema %1$I revoke all on tables from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

revoke all on schema daraji_admin from anon, authenticated;
revoke all on all tables in schema daraji_admin from anon, authenticated;
revoke all on all functions in schema daraji_admin from anon, authenticated;

select daraji_admin.upgrade_all();
