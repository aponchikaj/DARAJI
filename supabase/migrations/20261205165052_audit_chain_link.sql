-- D04: an audit row must link to the last row (prev_hash = hash of the newest entry, or 64 zeros when empty).
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(25, 'audit_chain_link', $ddl$
create or replace function %1$I.audit_log_chain_link() returns trigger
language plpgsql as $fn$
declare
    last_hash text;
begin
    select a.hash into last_hash from %1$I.audit_log a order by a.seq desc limit 1;
    if new.prev_hash is distinct from coalesce(last_hash, repeat('0', 64)) then
        raise exception 'audit_log: prev_hash does not link to the last entry'
            using errcode = 'check_violation';
    end if;
    return new;
end
$fn$;
create or replace trigger audit_chain_link before insert on %1$I.audit_log
    for each row execute function %1$I.audit_log_chain_link();
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
