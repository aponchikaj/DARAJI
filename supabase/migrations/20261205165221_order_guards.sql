-- D05: database backstops for rules that live in Python (state.TRANSITIONS, P10, one open checkout).
create table if not exists daraji_admin.order_transitions (
    from_state text not null,
    to_state text not null,
    primary key (from_state, to_state)
);

-- Mirror of backend/src/daraji_backend/orchestrator/state.py TRANSITIONS (a test keeps them equal).
insert into daraji_admin.order_transitions (from_state, to_state) values
    ('MANDATE_SET', 'CHECKOUT_READY'),
    ('CHECKOUT_READY', 'APPROVAL_PENDING'), ('CHECKOUT_READY', 'PAYMENT_CREATED'), ('CHECKOUT_READY', 'DENIED'),
    ('APPROVAL_PENDING', 'PAYMENT_CREATED'), ('APPROVAL_PENDING', 'DENIED'),
    ('PAYMENT_CREATED', 'HELD'), ('PAYMENT_CREATED', 'PAYMENT_FAILED'),
    ('HELD', 'INSPECTING'), ('HELD', 'CAPTURED'), ('HELD', 'RELEASED'),
    ('INSPECTING', 'CAPTURED'), ('INSPECTING', 'PARTIAL_CAPTURED'), ('INSPECTING', 'RELEASED'), ('INSPECTING', 'HUMAN_REVIEW'),
    ('HUMAN_REVIEW', 'CAPTURED'), ('HUMAN_REVIEW', 'PARTIAL_CAPTURED'), ('HUMAN_REVIEW', 'RELEASED'),
    ('PAYMENT_FAILED', 'CHECKOUT_READY'),
    ('DENIED', 'MANDATE_SET')
on conflict do nothing;

create or replace function daraji_admin.check_order_transition() returns trigger
language plpgsql as $$
begin
    if new.state = old.state then
        return new;
    end if;
    if exists (
        select 1 from daraji_admin.order_transitions t where t.from_state = old.state and t.to_state = new.state
    ) then
        return new;
    end if;
    if not exists (
        select 1 from daraji_admin.order_transitions t where new.state in (t.from_state, t.to_state)
    ) then
        return new;  -- unknown state: the orders.state CHECK constraint reports it
    end if;
    raise exception 'order %: % -> % is not an allowed transition', new.order_id, old.state, new.state
        using errcode = 'check_violation';
end
$$;
revoke all on function daraji_admin.check_order_transition() from public;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(30, 'order_guards', $ddl$
create or replace trigger orders_transition before update of state on %1$I.orders
    for each row execute function daraji_admin.check_order_transition();
-- P10: at most one order per mandate holds or is creating a payment (service.ACTIVE_PAYMENT_STATES)
create unique index if not exists orders_one_active_payment on %1$I.orders (mandate_id)
    where state in ('PAYMENT_CREATED', 'HELD', 'INSPECTING', 'HUMAN_REVIEW');
-- AP2: one checkout per mandate waiting for a decision
create unique index if not exists orders_one_open_checkout on %1$I.orders (mandate_id)
    where state in ('CHECKOUT_READY', 'APPROVAL_PENDING');
alter table %1$I.orders add constraint orders_amounts_valid check (
    (data ->> 'total')::numeric > 0
    and ((data ->> 'confirmed_amount') is null or (data ->> 'confirmed_amount')::numeric <= (data ->> 'total')::numeric)
);
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
