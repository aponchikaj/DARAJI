-- Query indexes for the purchase path and the trust scan (measured at 20k orders / 100k audit rows,
-- docs/DATABASE.md "Query indexes").
-- orders.spend_at: when the order's money was committed (data.payment_created_at, else data.created_at). A trigger
-- keeps it equal to the JSONB on every write (any writer, old code included); existing rows are backfilled here.
-- V1 velocity (DB.recent_spend) sums the last hour/day through orders_spend_at instead of loading every order.
-- orders_checkout_key backs DB.checkout_in_use (one signed checkout backs one payment).
-- audit_log_action_seq backs research.trust_from_audit (action filter inside a seq window).
-- The state lists must stay equal to service.SPEND_STATES and db.CHECKOUT_FREE_STATES (tests/test_query_indexes.py).
create or replace function daraji_admin.set_order_spend_at() returns trigger
language plpgsql
set search_path = pg_catalog, pg_temp
as $$
begin
    new.spend_at := coalesce(new.data ->> 'payment_created_at', new.data ->> 'created_at')::timestamptz;
    return new;
end
$$;
revoke all on function daraji_admin.set_order_spend_at() from public;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(130, 'query_indexes', $ddl$
alter table %1$I.orders add column if not exists spend_at timestamptz;
update %1$I.orders
    set spend_at = coalesce(data ->> 'payment_created_at', data ->> 'created_at')::timestamptz
    where spend_at is null;
create or replace trigger orders_spend_at before insert or update on %1$I.orders
    for each row execute function daraji_admin.set_order_spend_at();
create index if not exists orders_spend_at on %1$I.orders (spend_at)
    where state in ('PAYMENT_CREATED', 'HELD', 'INSPECTING', 'HUMAN_REVIEW', 'CAPTURED', 'PARTIAL_CAPTURED');
create index if not exists orders_checkout_key on %1$I.orders ((data ->> 'merchant_id'), (data ->> 'checkout_id'))
    where state not in ('DENIED', 'PAYMENT_FAILED');
create index if not exists audit_log_action_seq on %1$I.audit_log (action, seq);
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
