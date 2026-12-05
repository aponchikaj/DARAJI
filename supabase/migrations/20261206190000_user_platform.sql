-- Production user platform (docs/plans/platform/production-plan.md section 3): profiles, ownership columns,
-- address book, masked payment methods, notifications, watchlist, disputes, support tickets, merchant reviews,
-- consents and data requests. Steps 140-200.
-- Private like every app table: RLS on, no policies, nothing for anon/authenticated. Only the backend reads and
-- writes these tables; ownership is enforced in SQL by the backend (where user_id = <token sub>).
-- The role lives in profiles.role (never user_metadata). Nothing here moves money: a dispute is bookkeeping.
-- Inside ddl templates %1$I is the target schema; a literal percent sign is written as %%.

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(140, 'profiles_and_ownership', $ddl$
create table if not exists %1$I.profiles (
    user_id uuid primary key,
    email text check (email is null or length(email) <= 320),
    full_name text check (full_name is null or length(full_name) between 1 and 200),
    phone text check (phone is null or phone ~ '^\+?[0-9 ()-]{5,32}$'),
    locale text not null default 'ka' check (locale in ('ka', 'en')),
    role text not null default 'user' check (role in ('user', 'operator')),
    default_max_amount numeric(12,2) check (default_max_amount is null or default_max_amount > 0),
    default_auto_approve_limit numeric(12,2) check (default_auto_approve_limit is null or default_auto_approve_limit > 0),
    default_auto_refund_limit numeric(12,2) check (default_auto_refund_limit is null or default_auto_refund_limit > 0),
    deleted_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists profiles_created on %1$I.profiles (created_at desc, user_id desc);
create index if not exists profiles_email on %1$I.profiles (lower(email));

-- ownership: null = anonymous demo row (unchanged behaviour); set by sign-in hooks or POST /api/me/claim
alter table %1$I.mandates add column if not exists user_id uuid references %1$I.profiles (user_id) on delete set null;
alter table %1$I.orders add column if not exists user_id uuid references %1$I.profiles (user_id) on delete set null;
alter table %1$I.chat_sessions add column if not exists user_id uuid references %1$I.profiles (user_id) on delete set null;
create index if not exists mandates_user on %1$I.mandates (user_id, created_at desc, mandate_id desc) where user_id is not null;
create index if not exists orders_user on %1$I.orders (user_id, created_at desc, order_id desc) where user_id is not null;
create index if not exists chat_sessions_user on %1$I.chat_sessions (user_id, updated_at desc, session_id desc)
    where user_id is not null;

-- a new order belongs to whoever owns its mandate (no app code path has to remember it)
create or replace function %1$I.orders_inherit_owner() returns trigger
language plpgsql
set search_path = pg_catalog, pg_temp
as $fn$
begin
    if new.user_id is null then
        select m.user_id into new.user_id from %1$I.mandates m where m.mandate_id = new.mandate_id;
    end if;
    return new;
end
$fn$;
revoke all on function %1$I.orders_inherit_owner() from public;
create or replace trigger orders_inherit_owner before insert on %1$I.orders
    for each row execute function %1$I.orders_inherit_owner();

alter table %1$I.profiles enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
        revoke all on function %1$I.orders_inherit_owner() from anon, authenticated;
    end if;
end
$do$;
$ddl$),
(150, 'addresses_payment_methods', $ddl$
create table if not exists %1$I.addresses (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references %1$I.profiles (user_id) on delete cascade,
    label text check (label is null or length(label) between 1 and 60),
    recipient text not null check (length(recipient) between 1 and 120),
    phone text check (phone is null or phone ~ '^\+?[0-9 ()-]{5,32}$'),
    city text not null check (length(city) between 1 and 80),
    line1 text not null check (length(line1) between 1 and 200),
    line2 text check (line2 is null or length(line2) <= 200),
    postal_code text check (postal_code is null or postal_code ~ '^[0-9A-Za-z -]{3,10}$'),
    is_default boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists addresses_user on %1$I.addresses (user_id, created_at desc, id desc);
create unique index if not exists addresses_one_default on %1$I.addresses (user_id) where is_default;

-- masked metadata only. A full card number (13-19 digits, spaces/dashes allowed) can never be stored.
create table if not exists %1$I.payment_methods (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references %1$I.profiles (user_id) on delete cascade,
    provider text not null default 'tbc' check (provider in ('tbc')),
    brand text not null check (brand ~ '^[A-Za-z][A-Za-z ._-]{0,23}$'),
    last4 char(4) not null check (last4 ~ '^[0-9]{4}$'),
    exp_month smallint not null check (exp_month between 1 and 12),
    exp_year smallint not null check (exp_year between 2000 and 2100),
    token_ref text check (token_ref is null or (length(token_ref) <= 200 and token_ref !~ '([0-9][ -]?){12,18}[0-9]')),
    is_default boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists payment_methods_user on %1$I.payment_methods (user_id, created_at desc, id desc);
create unique index if not exists payment_methods_one_default on %1$I.payment_methods (user_id) where is_default;

alter table %1$I.addresses enable row level security;
alter table %1$I.payment_methods enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
    end if;
end
$do$;
$ddl$),
(160, 'notifications', $ddl$
create table if not exists %1$I.notifications (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references %1$I.profiles (user_id) on delete cascade,
    kind text not null check (kind in (
        'order_update', 'approval_needed', 'inspection_result', 'dispute_update', 'price_alert', 'support_reply', 'system'
    )),
    title text not null check (length(title) between 1 and 200),
    body text not null default '' check (length(body) <= 2000),
    order_id text references %1$I.orders (order_id) on delete set null,
    link text check (link is null or (length(link) <= 500 and link ~ '^/[^/]')),  -- in-app path only
    read_at timestamptz,
    created_at timestamptz not null default now()
);
create index if not exists notifications_user on %1$I.notifications (user_id, created_at desc, id desc);
create index if not exists notifications_unread on %1$I.notifications (user_id, created_at desc, id desc)
    where read_at is null;
create index if not exists notifications_order on %1$I.notifications (order_id) where order_id is not null;

create table if not exists %1$I.notification_settings (
    user_id uuid not null references %1$I.profiles (user_id) on delete cascade,
    kind text not null check (kind in (
        'order_update', 'approval_needed', 'inspection_result', 'dispute_update', 'price_alert', 'support_reply', 'system'
    )),
    channel text not null check (channel in ('in_app', 'email')),
    enabled boolean not null,
    updated_at timestamptz not null default now(),
    primary key (user_id, kind, channel)
);

alter table %1$I.notifications enable row level security;
alter table %1$I.notification_settings enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
    end if;
end
$do$;
$ddl$),
(170, 'watchlist', $ddl$
create table if not exists %1$I.watchlist (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references %1$I.profiles (user_id) on delete cascade,
    merchant_id text not null check (merchant_id ~ '^[a-z0-9_]{1,40}$'),
    product_id text not null check (product_id ~ '^[A-Za-z0-9_-]{1,64}$'),
    title text not null check (length(title) between 1 and 300),
    target_price numeric(12,2) check (target_price is null or target_price > 0),
    last_price numeric(12,2) check (last_price is null or last_price >= 0),
    notified_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (user_id, merchant_id, product_id)
);
create index if not exists watchlist_user on %1$I.watchlist (user_id, created_at desc, id desc);

alter table %1$I.watchlist enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
    end if;
end
$do$;
$ddl$),
(180, 'disputes_support', $ddl$
create table if not exists %1$I.disputes (
    id uuid primary key default gen_random_uuid(),
    order_id text not null references %1$I.orders (order_id) on delete restrict,
    user_id uuid not null references %1$I.profiles (user_id) on delete restrict,
    reason text not null check (reason in ('not_delivered', 'damaged', 'wrong_item', 'not_as_described', 'other')),
    description text not null default '' check (length(description) <= 2000),
    status text not null default 'open' check (status in (
        'open', 'under_review', 'resolved_refund', 'resolved_partial', 'resolved_capture', 'rejected', 'cancelled'
    )),
    resolution_note text check (resolution_note is null or length(resolution_note) <= 2000),
    resolved_by uuid,
    resolved_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint disputes_resolved_at check (
        (status in ('resolved_refund', 'resolved_partial', 'resolved_capture', 'rejected')) = (resolved_at is not null)
    )
);
-- one open dispute per order
create unique index if not exists disputes_one_open on %1$I.disputes (order_id) where status in ('open', 'under_review');
create index if not exists disputes_order on %1$I.disputes (order_id);
create index if not exists disputes_user on %1$I.disputes (user_id, created_at desc, id desc);
create index if not exists disputes_status on %1$I.disputes (status, created_at desc, id desc);

create table if not exists %1$I.support_tickets (
    id uuid primary key default gen_random_uuid(),
    user_id uuid references %1$I.profiles (user_id) on delete set null,
    email text check (email is null or (length(email) <= 320 and email ~ '^[^@[:space:]]+@[^@[:space:]]+$')),
    subject text not null check (length(subject) between 1 and 200),
    category text not null default 'other' check (category in ('order', 'payment', 'account', 'bug', 'other')),
    order_id text references %1$I.orders (order_id) on delete set null,
    status text not null default 'open' check (status in ('open', 'waiting_user', 'waiting_support', 'closed')),
    priority text not null default 'normal' check (priority in ('low', 'normal', 'high', 'urgent')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint support_tickets_contact check (user_id is not null or email is not null)
);
create index if not exists support_tickets_user on %1$I.support_tickets (user_id, updated_at desc, id desc)
    where user_id is not null;
create index if not exists support_tickets_status on %1$I.support_tickets (status, updated_at desc, id desc);
create index if not exists support_tickets_order on %1$I.support_tickets (order_id) where order_id is not null;

create table if not exists %1$I.ticket_messages (
    id uuid primary key default gen_random_uuid(),
    ticket_id uuid not null references %1$I.support_tickets (id) on delete cascade,
    author_user_id uuid,
    author_role text not null check (author_role in ('user', 'operator')),
    body text not null check (length(body) between 1 and 4000),
    created_at timestamptz not null default now()
);
create index if not exists ticket_messages_ticket on %1$I.ticket_messages (ticket_id, created_at, id);

alter table %1$I.disputes enable row level security;
alter table %1$I.support_tickets enable row level security;
alter table %1$I.ticket_messages enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
    end if;
end
$do$;
$ddl$),
(190, 'merchant_reviews', $ddl$
create table if not exists %1$I.merchant_reviews (
    id uuid primary key default gen_random_uuid(),
    merchant_id text not null check (merchant_id ~ '^[a-z0-9_]{1,40}$'),
    order_id text not null unique references %1$I.orders (order_id) on delete restrict,
    user_id uuid not null references %1$I.profiles (user_id) on delete restrict,
    rating smallint not null check (rating between 1 and 5),
    comment text check (comment is null or length(comment) <= 1000),
    hidden boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists merchant_reviews_visible on %1$I.merchant_reviews (merchant_id, created_at desc, id desc)
    where not hidden;
create index if not exists merchant_reviews_user on %1$I.merchant_reviews (user_id, created_at desc);

alter table %1$I.merchant_reviews enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
    end if;
end
$do$;
$ddl$),
(200, 'consents_data_requests', $ddl$
create table if not exists %1$I.consents (
    user_id uuid not null references %1$I.profiles (user_id) on delete cascade,
    kind text not null check (kind in ('terms', 'privacy', 'marketing')),
    version text not null check (version ~ '^[A-Za-z0-9._-]{1,32}$'),
    granted boolean not null,
    ip text check (ip is null or length(ip) <= 64),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (user_id, kind, version)
);

create table if not exists %1$I.data_requests (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references %1$I.profiles (user_id) on delete restrict,
    kind text not null check (kind in ('export', 'delete')),
    status text not null default 'pending' check (status in ('pending', 'done', 'rejected')),
    done_at timestamptz,
    created_at timestamptz not null default now(),
    constraint data_requests_done_at check ((status = 'pending') = (done_at is null))
);
create index if not exists data_requests_user on %1$I.data_requests (user_id, created_at desc, id desc);
-- at most one pending deletion request per user
create unique index if not exists data_requests_one_pending_delete on %1$I.data_requests (user_id)
    where kind = 'delete' and status = 'pending';

alter table %1$I.consents enable row level security;
alter table %1$I.data_requests enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on all tables in schema %1$I from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
