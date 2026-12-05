-- Security: pin search_path on every DARAJI function (Supabase advisor: function_search_path_mutable).
-- With a fixed search_path a caller cannot make a function resolve a name (e.g. sha256, to_json) to a lookalike
-- object in another schema or pg_temp. All app objects inside the functions are schema-qualified already.
alter function daraji_admin.install_schema(text) set search_path = pg_catalog, pg_temp;
alter function daraji_admin.upgrade_all() set search_path = pg_catalog, pg_temp;
alter function daraji_admin.check_order_transition() set search_path = pg_catalog, pg_temp;

insert into daraji_admin.schema_steps (step_no, name, ddl) values
(60, 'pin_function_search_path', $ddl$
alter function %1$I.audit_log_append_only() set search_path = pg_catalog, pg_temp;
alter function %1$I.audit_log_chain_link() set search_path = pg_catalog, pg_temp;
alter function %1$I.audit_append(text, text, text, text) set search_path = pg_catalog, pg_temp;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
