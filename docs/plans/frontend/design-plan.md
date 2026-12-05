# Website design plan (2026-12-06)

Decisions from the design grill (Lazare):

| # | Topic | Decision |
|---|---|---|
| 1 | Accounts | Supabase Auth in the browser (auth only, publishable key). Profile + role in user metadata. daraji schema stays RLS-locked; data still via /api. |
| 2 | Routes | Landing on `/` with a Test lab section; full agent workspace on `/test` (old `/?order=` links redirect). |
| 3 | Theme | Mostly light backgrounds; dark (ink) buttons and controls. |
| 4 | Motion | Lenis smooth scroll on public pages + GSAP ScrollTrigger scenes, hover/press microinteractions; app pages stay snappy; reduced motion = no movement. |
| 5 | Roles | `user` / `operator`; operators see Review + Audit; demo switch on the account page; UI gate only. |
| 6 | Direction | 3 runnable Home prototypes in `frontend/design-demos/`, user picks before the build. |

## Pages
Public: `/` home, `/how-it-works`, `/ai`, `/rules`, `/test`, `/terms`, `/privacy`.
Auth: `/signup`, `/login`, `/forgot-password`, `/reset-password`.
Account: `/account`, `/account/settings`.
Operator: `/review`, `/audit`.
System: 404, route error, backend offline.

Cut order if time runs out: `/how-it-works` (fold into home), `/terms` + `/privacy`, forgot/reset password.
