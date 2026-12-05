# DARAJI database test cases

Run: 2026-12-05, branch `lazare`, local Supabase (PostgreSQL 17.11) after `supabase db reset`.
Result of the whole backend suite: **276 passed, 2 skipped (opt-in benchmark), 0 failed** (3 consecutive runs), `smoke.sh` 16/16, ruff clean.
133 of the 275 tests are database tests (files below). Every case is automated; "Test" names the pytest node.

How to run: `supabase db reset` (repo root), then `cd backend && uv run pytest -q`.
One group: `uv run pytest tests/test_db_roundtrips.py -v` (etc.).

## A. Performance

| ID | Goal | Steps | Expected | Test | Result |
| --- | --- | --- | --- | --- | --- |
| TC-DB-01 | An audit entry costs one network round trip | Proxy adds 40 ms RTT; append 6 times, take best | < 2.6 RTT (was 6.1 before optimization, now ~1.1) | `test_db_roundtrips.py::test_audit_append_takes_at_most_two_round_trips` | PASS |
| TC-DB-02 | A state change + its audit entry cost two round trips | Same proxy; `DB.transaction()` with `save_order` + `append` | < 1.6 RTT (was 9.5, now ~1.2) | `test_db_roundtrips.py::test_state_change_with_audit_takes_one_round_trip` | PASS |
| TC-DB-03 | Audit polling costs one round trip and returns the same data | `AuditLog.poll()` vs `verify_chain()` + `entries()` | < 1.6 RTT (was 3.7); identical results | `test_db_roundtrips.py::test_audit_poll_takes_one_round_trip`, `::test_poll_returns_the_same_as_verify_plus_entries` | PASS |
| TC-DB-04 | Hot lookups use their index at volume, and the check has teeth | Seed 3000 orders, 3000 photos, 6000 audit rows; EXPLAIN; drop the index; EXPLAIN again | Index scan before, Seq Scan after the drop (pay_id, audit by order, photo sha256, orders by mandate) | `test_db_query_plans.py::test_hot_query_uses_its_index_and_the_check_has_teeth[*]` (4) | PASS |
| TC-DB-05 | Ticker query and full chain check are fast at volume | Same seed; time `state = ANY(...)` and `verify_chain(full=True)` over 6000 rows | < 50 ms and < 1000 ms | `test_db_query_plans.py::test_ticker_state_filter_is_fast_at_volume`, `::test_full_chain_verify_is_fast_at_volume` | PASS |
| TC-DB-06 | Every foreign key column is indexed | Query `pg_constraint` x `pg_index` for the schema | No unindexed FK | `test_schema_install.py::test_every_foreign_key_column_is_indexed` | PASS |

## B. Security

| ID | Goal | Steps | Expected | Test | Result |
| --- | --- | --- | --- | --- | --- |
| TC-DB-07 | Public API roles cannot read app tables | `SET ROLE anon` / `authenticated`, select each of 4 tables | `InsufficientPrivilege` for all 8 combinations | `test_db_security.py::test_api_roles_cannot_read_app_tables[*]` | PASS |
| TC-DB-08 | RLS is on for every app table; default schema is private | Read `pg_class.relrowsecurity`; read `Settings().DB_SCHEMA` | All true; `daraji` | `test_db_security.py::test_rls_is_on_for_every_app_table`, `::test_default_schema_is_private` | PASS |
| TC-DB-09 | Public roles cannot run the installer | `SET ROLE anon`, call `daraji_admin.install_schema` | `InsufficientPrivilege` | `test_db_security.py::test_api_roles_cannot_use_the_installer[*]` | PASS |
| TC-DB-10 | No function can be hijacked through `search_path`; none is SECURITY DEFINER | Read `pg_proc.proconfig`, `prosecdef` | Every function pins `search_path`; no definer functions | `test_db_hardening.py::test_every_function_has_a_fixed_search_path`, `::test_no_function_is_security_definer` | PASS |
| TC-DB-11 | A remote database must use TLS | `require_tls()` / `connect()` with hosted URLs with no, `prefer`, `disable` sslmode | `ValueError` mentioning sslmode; local and `require`/`verify-full` accepted | `test_db_hardening.py::test_remote_database_without_tls_is_refused[*]`, `::test_local_or_tls_urls_are_accepted[*]`, `::test_connect_checks_tls_before_opening` | PASS |
| TC-DB-12 | Schema names cannot inject SQL | `connect()` with `x"; DROP SCHEMA ...`, uppercase, digits first, 64 chars, `a-b`; `next_id("orders; DROP ...")` | `ValueError` / `KeyError`, nothing executed | `test_db_hardening.py::test_bad_schema_names_are_rejected[*]`, `::test_unknown_sequence_name_is_rejected` | PASS |
| TC-DB-13 | Photo upload accepts images only, bounded count | POST `text/html`; POST 7 JPEGs | 415 and 413; nothing stored | `test_db_hardening.py::test_upload_refuses_non_image_content_type`, `::test_upload_refuses_too_many_files` | PASS |
| TC-DB-14 | Test runs can never touch the hosted database | Set `TEST_DATABASE_URL` to a supabase.co host | Collection stops with "not local" | `test_conftest_guard.py` (2) + manual check in D10 | PASS |
| TC-DB-15 | Cloudinary photos are private | Upload options; signed URL shape | `type=authenticated`, URL `/image/authenticated/s--...--/`, secret not in URL | `test_photo_store.py::test_cloudinary_upload_is_private_and_named_by_hash`, `::test_cloudinary_read_uses_signed_authenticated_url` | PASS (live check needs keys: `scripts.check_cloudinary`) |

## C. Integrity (audit log and order rules)

| ID | Goal | Steps | Expected | Test | Result |
| --- | --- | --- | --- | --- | --- |
| TC-DB-16 | SQL and Python hash identical bytes | Append hostile text (quotes, backslashes, all control chars, U+2028, emoji, Georgian, 5000 chars, SQL-looking text) and 500 random Unicode rows; recompute every hash in Python | Every stored hash equals `_entry_hash`; full chain valid | `test_audit_encoding.py` (11) | PASS |
| TC-DB-17 | Audit log is append-only and chained | UPDATE/DELETE/TRUNCATE; insert a row with a wrong `prev_hash`; tamper with triggers disabled | Refused; refused (`check_violation`); `verify_chain` reports the first broken seq | `test_audit_pg.py` (15) | PASS |
| TC-DB-18 | Concurrent writers keep one chain | 4 connections x 25 appends; 4 threads moving 4 orders through 3 states | 100 / 12 rows, chain valid, no errors | `test_audit_pg.py::test_concurrent_writers_keep_chain`, `test_db_transactions.py::test_concurrent_state_changes_from_separate_connections_keep_one_chain` | PASS |
| TC-DB-19 | Order rules hold in the database | Illegal transition, second active payment, second open checkout, confirmed > total, Python and DB transition tables compared | `CheckViolation` / `UniqueViolation`; tables equal | `test_db_guards.py` (8) | PASS |
| TC-DB-20 | JSONB copy always equals the columns | Insert order whose JSON state differs from the column | `CheckViolation` | `test_schema_install.py::test_jsonb_copy_must_match_columns` | PASS |

## D. Reliability (transactions, connections, migrations)

| ID | Goal | Steps | Expected | Test | Result |
| --- | --- | --- | --- | --- | --- |
| TC-DB-21 | A failed write undoes the whole transaction | In `DB.transaction()`: append, then an illegal `save_order` | Error raised; order unchanged; audit row gone; connection still usable | `test_db_transactions.py::test_constraint_error_inside_rolls_back_everything_and_connection_stays_usable` | PASS |
| TC-DB-22 | Nested transaction failure undoes only itself | Outer append, inner append + raise | Only the outer row stays (bug found and fixed: inner failure used to roll back the outer block) | `test_db_transactions.py::test_nested_transaction_uses_a_savepoint` | PASS |
| TC-DB-23 | State change and audit commit together | Audit write fails during `_move` | Order state unchanged | `test_db_atomic.py`, `test_db_pg.py::test_transaction_rolls_back_order_and_audit_together` | PASS |
| TC-DB-24 | Connection loss is survived | Kill the backend session (`pg_terminate_backend`) outside and inside a transaction | That call fails; the next call reconnects; uncommitted write absent | `test_db_pg.py::test_db_recovers_after_connection_is_killed`, `test_db_transactions.py::test_connection_killed_inside_transaction_then_recovers` | PASS |
| TC-DB-25 | Timeouts are set on every connection | Read settings | `statement_timeout=15s`, idle-in-transaction `30s`, `application_name` | `test_db_pg.py::test_connection_has_timeouts_and_name` | PASS |
| TC-DB-26 | Installer is idempotent, recovers dropped schemas, fails clearly without migrations | Install twice; drop + reinstall; fake missing function | 0 steps second time; tables back; RuntimeError "supabase db reset" | `test_schema_install.py` (installer tests) | PASS |
| TC-DB-27 | Demo reset gives a complete, locked-down schema and keeps history | Reset after a held order | New schema has every step + RLS; old chain intact and linked; same scenario reproduces | `test_demo_reset_db.py` (3) | PASS |
| TC-DB-28 | End-to-end on real processes | `./smoke.sh` | 16/16 | `backend/smoke.sh` | PASS |
| TC-DB-29 | Whole T1 purchase, per step, with hosted-like latency | `BENCH=1 uv run pytest tests/test_bench_flow.py -s` (0 and 50 ms RTT) | Flow completes (CAPTURED); 50 ms: 2.25 s / ~45 RT (was 2.79 s / ~56 RT) | `test_bench_flow.py::test_t1_flow_benchmark[*]` (opt-in) | PASS |

## Proving the tests can fail

- TC-DB-01..03 were written first and failed on the old code (5.7, 8.9, 3.4 RTT) before the optimization made them pass.
- TC-DB-04 drops each index inside the test and asserts the plan degrades to a Seq Scan.
- TC-DB-10 failed until the `pin_function_search_path` migration; TC-DB-11, 13 failed until the code fixes.
- TC-DB-22 failed on the first implementation (it exposed a real nesting bug).
