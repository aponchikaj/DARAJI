-- DARAJI: admin schema + step registry + core tables + audit log.
-- App code never runs DDL: it calls daraji_admin.install_schema(<schema>).
-- Inside ddl templates %1$I is the target schema; write a literal percent sign as %%.

create schema if not exists daraji_admin;
revoke all on schema daraji_admin from public;

create table if not exists daraji_admin.schema_steps (
    step_no int primary key,
    name text not null unique,
    ddl text not null
);

create table if not exists daraji_admin.installed_steps (
    schema_name text not null,
    schema_oid oid not null,    -- a dropped and re-created schema gets a new oid: its old rows are stale
    step_no int not null references daraji_admin.schema_steps (step_no),
    applied_at timestamptz not null default now(),
    primary key (schema_name, step_no)
);

create or replace function daraji_admin.install_schema(target text)
returns int
language plpgsql
as $$
declare
    s record;
    target_oid oid;
    applied int := 0;
begin
    if target !~ '^[a-z_][a-z0-9_]{0,62}$' then
        raise exception 'invalid schema name %', target;
    end if;
    perform pg_advisory_xact_lock(hashtext('daraji_admin.install_schema'));
    if to_regnamespace(target) is null then
        execute format('create schema %I', target);
    end if;
    target_oid := to_regnamespace(target)::oid;
    delete from daraji_admin.installed_steps where schema_name = target and schema_oid <> target_oid;
    for s in
        select st.step_no, st.ddl
        from daraji_admin.schema_steps st
        where not exists (
            select 1 from daraji_admin.installed_steps i
            where i.schema_name = target and i.step_no = st.step_no
        )
        order by st.step_no
    loop
        execute format(s.ddl, target);
        insert into daraji_admin.installed_steps (schema_name, schema_oid, step_no) values (target, target_oid, s.step_no);
        applied := applied + 1;
    end loop;
    return applied;
end
$$;

create or replace function daraji_admin.upgrade_all()
returns void
language plpgsql
as $$
declare
    t text;
begin
    delete from daraji_admin.installed_steps i
    where to_regnamespace(i.schema_name) is null or to_regnamespace(i.schema_name)::oid <> i.schema_oid;
    for t in select distinct schema_name from daraji_admin.installed_steps loop
        perform daraji_admin.install_schema(t);
    end loop;
end
$$;

revoke all on all functions in schema daraji_admin from public;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(10, 'core_tables', $ddl$
create sequence if not exists %1$I.mandate_seq start 1001;
create sequence if not exists %1$I.order_seq start 1001;

create table if not exists %1$I.mandates (
    mandate_id text primary key,
    status text not null check (status in ('draft', 'active', 'closed')),
    data jsonb not null check (jsonb_typeof(data) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint mandates_data_matches check (data ->> 'mandate_id' = mandate_id and data ->> 'status' = status)
);

create table if not exists %1$I.orders (
    order_id text primary key,
    mandate_id text not null references %1$I.mandates (mandate_id) on delete restrict,
    state text not null check (state in (
        'MANDATE_SET', 'CHECKOUT_READY', 'APPROVAL_PENDING', 'PAYMENT_CREATED', 'HELD', 'INSPECTING',
        'CAPTURED', 'PARTIAL_CAPTURED', 'RELEASED', 'HUMAN_REVIEW', 'PAYMENT_FAILED', 'DENIED'
    )),
    pay_id text unique,
    data jsonb not null check (jsonb_typeof(data) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint orders_data_matches check (
        data ->> 'order_id' = order_id
        and data ->> 'mandate_id' = mandate_id
        and data ->> 'state' = state
        and (data ->> 'pay_id') is not distinct from pay_id
    )
);
create index if not exists orders_mandate on %1$I.orders (mandate_id);
create index if not exists orders_state on %1$I.orders (state);

create table if not exists %1$I.photos (
    photo_id bigint generated always as identity primary key,
    order_id text not null references %1$I.orders (order_id) on delete restrict,
    sha256 text not null check (length(sha256) > 0),
    path text not null,
    created_at timestamptz not null default now()
);
create index if not exists photos_order on %1$I.photos (order_id, photo_id);
create index if not exists photos_sha on %1$I.photos (sha256);
$ddl$),
(20, 'audit_log', $ddl$
create table if not exists %1$I.audit_log (
    seq bigint generated always as identity primary key,
    ts text not null,           -- text on purpose: the hash covers these exact bytes
    order_id text,
    actor text not null,
    action text not null,
    detail text not null,       -- canonical JSON text, same reason as ts
    prev_hash text not null check (prev_hash ~ '^[0-9a-f]{64}$'),
    hash text not null unique check (hash ~ '^[0-9a-f]{64}$')
);
create index if not exists audit_log_order_seq on %1$I.audit_log (order_id, seq);

create or replace function %1$I.audit_log_append_only() returns trigger
language plpgsql as $fn$
begin
    raise exception 'audit_log is append-only';
end
$fn$;
create or replace trigger audit_no_update before update or delete on %1$I.audit_log
    for each row execute function %1$I.audit_log_append_only();
create or replace trigger audit_no_truncate before truncate on %1$I.audit_log
    for each statement execute function %1$I.audit_log_append_only();
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
