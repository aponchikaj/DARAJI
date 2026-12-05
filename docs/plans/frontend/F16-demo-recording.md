# F16 Demo recording support Implementation Plan

> **For agentic workers:** checklist task; no code unless a fix comes out of the rehearsal (then: bug fix only, code freeze is 4:15).

**Goal:** The 2-minute video and README screenshots, handed to whoever submits by Sun 6 Dec 15:00.

**Architecture:** Run the stack on the demo laptop (`supabase start`, `cd backend && ./run.sh` with the real LLM, `cd frontend && npm run dev`), reset with the F13 toolbar, record the three story beats, keep a backup recording on emulator + `LLM_PROVIDER=mock` fallback path.

**Spec:** `docs/01-hackathon-brief.md` (video + public repo), `docs/plans/database/demo-day-checklist.md`, ClickUp F16, DS11.

## Checklist

- [ ] Rehearse with a stopwatch: step 1 mandate (20 s), step 2 liar merchant (40 s: fake stock / fake discount / injection blocked), step 3 honest merchant + approval + TBC hold page (30 s), step 4 cracked item photo -> release (20 s), step 6 audit chain verified (10 s).
- [ ] Record at 1920x1080, browser zoom so Georgian Mtavruli is readable; hide bookmarks bar; demo toolbar visible only when used.
- [ ] Backup take with `LLM_PROVIDER=mock` (mandate form + comparison buy buttons) in case the LLM is slow.
- [ ] Screenshots for README: chat with live steps, comparison (-43% vs -5%), policy panel with red rule, order timeline HELD, verdict + offer, human console, audit with chain badge. Save to `docs/screenshots/` (no secrets, no real card data visible).
- [ ] State in README which steps ran on the TBC sandbox vs the emulator.
- [ ] Hand off: video file + screenshots folder path posted in the team chat.
