-- Perf: one round trip per audit entry. audit_append() takes the chain lock, reads the newest hash, builds the
-- same text Python hashes (audit/log.py _entry_hash: compact JSON array), inserts and returns the row.
-- Python still verifies every hash (verify_chain), so any encoding drift shows up as a broken chain.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(50, 'audit_append_fn', $ddl$
create or replace function %1$I.audit_append(p_order_id text, p_actor text, p_action text, p_detail text)
returns table (seq bigint, ts text, prev_hash text, hash text)
language plpgsql as $fn$
#variable_conflict use_column
declare
    v_prev text;
    v_ts text;
    v_hash text;
    v_seq bigint;
begin
    perform pg_advisory_xact_lock(14305905);  -- = CHAIN_LOCK_KEY 0x0DA4A71 in audit/log.py
    select a.hash into v_prev from %1$I.audit_log a order by a.seq desc limit 1;
    v_prev := coalesce(v_prev, repeat('0', 64));
    v_ts := to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US') || '+00:00';
    v_hash := encode(sha256(convert_to(
        '[' || to_json(v_prev)::text || ',' || to_json(v_ts)::text || ','
            || coalesce(to_json(p_order_id)::text, 'null') || ',' || to_json(p_actor)::text || ','
            || to_json(p_action)::text || ',' || to_json(p_detail)::text || ']',
        'UTF8')), 'hex');
    insert into %1$I.audit_log (ts, order_id, actor, action, detail, prev_hash, hash)
    values (v_ts, p_order_id, p_actor, p_action, p_detail, v_prev, v_hash)
    returning audit_log.seq into v_seq;
    return query select v_seq, v_ts, v_prev, v_hash;
end
$fn$;
revoke all on function %1$I.audit_append(text, text, text, text) from public;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on function %1$I.audit_append(text, text, text, text) from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
