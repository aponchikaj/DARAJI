-- Sort-order indexes for the unfiltered list queries (step 210). Measured on a seeded throwaway schema
-- (20k profiles, 100k orders, 20k disputes, 50k tickets; docs/DATABASE.md "Query indexes"):
-- - disputes_created backs the operator dispute queue without a status filter (GET /api/admin/disputes):
--   seq scan + top-N sort 15-30 ms -> index scan 0.1-0.3 ms.
-- - support_tickets_updated backs the operator support queue without a status filter (GET /api/admin/tickets):
--   15-25 ms -> 0.03 ms.
-- - orders_created backs GET /api/orders?limit=... (newest first, keyset paging; DB.list_orders_page).
-- The per-user and per-status lists already have their own indexes (step 140-200).

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(210, 'list_order_indexes', $ddl$
create index if not exists disputes_created on %1$I.disputes (created_at desc, id desc);
create index if not exists support_tickets_updated on %1$I.support_tickets (updated_at desc, id desc);
create index if not exists orders_created on %1$I.orders (created_at desc, order_id desc);
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
