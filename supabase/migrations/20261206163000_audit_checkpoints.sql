-- AI-48: signed checkpoints of the audit chain head (AUD-01, tail truncation).
-- A hash chain proves order, not that the newest rows were not cut off. Each checkpoint says "entry <seq> with
-- hash <head_hash> existed at <signed_at>", signed (ES256 JWT) with the payments key; verify_checkpoints()
-- in audit/log.py re-checks the signature and that audit_log still holds that row with that hash.
-- Append-only like audit_log (row and truncate triggers), private: RLS on, nothing for anon/authenticated.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(120, 'audit_checkpoints', $ddl$
create table if not exists %1$I.audit_checkpoints (
    seq bigint primary key check (seq > 0),
    head_hash text not null check (head_hash ~ '^[0-9a-f]{64}$'),
    signed_at text not null,
    signature text not null check (length(signature) between 1 and 4096)
);

create or replace function %1$I.audit_checkpoints_append_only() returns trigger
language plpgsql set search_path = pg_catalog, pg_temp as $fn$
begin
    raise exception 'audit_checkpoints is append-only';
end
$fn$;
create or replace trigger audit_checkpoints_no_update before update or delete on %1$I.audit_checkpoints
    for each row execute function %1$I.audit_checkpoints_append_only();
create or replace trigger audit_checkpoints_no_truncate before truncate on %1$I.audit_checkpoints
    for each statement execute function %1$I.audit_checkpoints_append_only();

alter table %1$I.audit_checkpoints enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on table %1$I.audit_checkpoints from anon, authenticated;
        revoke all on function %1$I.audit_checkpoints_append_only() from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
