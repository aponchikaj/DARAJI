-- AI-49: one row per LLM call (chat / json_from_images, every provider incl. the Groq backup).
-- Counts, timings, ids and hashes only: never prompt text, images, tool arguments or keys.
-- No foreign key to orders: the injection classifier runs before its order row exists, and demo reset moves
-- orders to a new schema. Private like every app table: RLS on, no policies, nothing for anon/authenticated.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(70, 'llm_calls', $ddl$
create table if not exists %1$I.llm_calls (
    call_id bigint generated always as identity primary key,
    created_at timestamptz not null default now(),
    provider text not null,
    model text not null,
    kind text not null check (kind in ('chat', 'json')),
    purpose text,
    session_id text,
    order_id text,
    tokens_in int check (tokens_in >= 0),
    tokens_out int check (tokens_out >= 0),
    tokens_cached int check (tokens_cached >= 0),
    tokens_thought int check (tokens_thought >= 0),
    latency_ms int not null check (latency_ms >= 0),
    finish_reason text,
    ok boolean not null,
    error_kind text,
    fallback boolean not null default false,
    prompt_sha text check (length(prompt_sha) <= 128),
    cost_usd numeric(14, 8) check (cost_usd >= 0),
    constraint llm_calls_error_matches check (ok = (error_kind is null))
);
create index if not exists llm_calls_order on %1$I.llm_calls (order_id, call_id) where order_id is not null;
create index if not exists llm_calls_session on %1$I.llm_calls (session_id, call_id) where session_id is not null;
alter table %1$I.llm_calls enable row level security;
do $do$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on table %1$I.llm_calls from anon, authenticated;
        revoke all on sequence %1$I.llm_calls_call_id_seq from anon, authenticated;
    end if;
end
$do$;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
