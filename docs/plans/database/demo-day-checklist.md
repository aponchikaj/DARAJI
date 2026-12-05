# Demo-day database checklist

Run 30 minutes before the final, and before recording the video. Commands run from `backend/` unless noted.

1. Supabase dashboard: the project is Active (not Paused). If paused: Restore, wait for green.
2. `uv run python -m scripts.check_db` with the demo `DATABASE_URL` -> `OK postgres ... round trip ... migrations: True`.
   Then `uv run python -m scripts.db_bench`: demo on hosted only if write p50 < 150 ms and poll p50 < 80 ms,
   otherwise (or if the connect fails) switch to local (step 7).
3. Only when `PHOTO_STORE=cloudinary`: `uv run python -m scripts.check_cloudinary` -> `signed GET OK`,
   `public URL 401` or `404 (private, good)`, `cleaned up`. If it fails, set `PHOTO_STORE=local` in
   `backend/.env.local` and restart the backend; photos then stay on the laptop disk.
4. Start the backend, `curl -s localhost:8000/api/health` -> ok.
5. `curl -s "localhost:8000/api/audit?full=true" | head -c 200` -> `"chain_ok":true`.
6. Press "demo reset" once in the UI so the run starts from empty tables.
7. Fallback to local: `supabase start` (repo root) -> `supabase db reset` -> in `backend/.env.local` swap
   `DATABASE_URL` to `postgresql://postgres:postgres@127.0.0.1:54322/postgres` -> restart the backend -> repeat
   steps 2, 4, 5 and 6.

Rehearse step 7 once with a stopwatch (target under 2 minutes) and write the time into ClickUp D11.
