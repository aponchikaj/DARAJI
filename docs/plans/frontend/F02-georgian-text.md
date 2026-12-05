# F02 Georgian text Implementation Plan (DONE)

> **Update 2026-12-05:** the UI is now bilingual (ka default + en). `src/lib/strings.ts` became `src/i18n/ka.ts` + `en.ts`; `useT()`, `<T>`, `useHtmlLang()` and the header `LanguageSwitch` live in `src/i18n/index.tsx` / `src/components/language-switch.tsx`. `<Ka>` stays for backend Georgian text. The header no longer shows the Georgian name or the `payment_mode · llm` badge; `BackendAlert` shows a red bar only when the server is down or the audit chain is broken.

> **For agentic workers:** this task is implemented. The file records what was built and how it was verified.

**Goal:** Every Georgian string renders as Mkhedruli in Google Sans, comes from one dictionary, and carries `lang="ka"`.

**Decision (2026-12-05, Lazare):** Georgian stays Mkhedruli (ა-ჰ); no Mtavruli conversion. Font is Google Sans. There is no "Google Sans Mkhedruli" family on Google Fonts; plain Google Sans serves a `georgian` subset (`unicode-range: U+0589, U+10A0-10FF, U+1C90-1CBA, U+1CBD-1CBF, U+205A, U+2D00-2D2F, U+2E31`, checked against fonts.googleapis.com).

**Architecture:** `index.html` loads Google Sans from the Google Fonts CSS API. `index.css` defines `--font-ka` and applies it with `:lang(ka)`, so any element with `lang="ka"` (and its children) uses Google Sans while English keeps Geist. `<Ka>` renders text with `lang="ka"`. Strings live in `src/lib/strings.ts`.

**Spec:** `CLAUDE.md` "Georgian UI text" (updated with this decision); ClickUp F02.

## Files

| File | Responsibility |
| --- | --- |
| `frontend/index.html` | Google Sans `<link>` (wght 400..700), preconnects, title `DARAJI`. `<html lang="en">` stays: Georgian nodes are marked one by one. |
| `frontend/src/index.css` | `--font-ka: 'Google Sans', var(--font-sans)` in `@theme inline`; `@layer base { :lang(ka) { font-family: var(--font-ka) } }`. |
| `frontend/src/components/ka.tsx` | `<Ka as? className?>{string}</Ka>`: tag of choice (`span`, `p`, `h1-h3`, `label`, `div`) with `lang="ka"`. |
| `frontend/src/lib/ka.ts` | `hasGeorgian(text)`. |
| `frontend/src/lib/strings.ts` | `S`: app name/tagline, nav, backend status, page titles/leads, 12 order state labels (`satisfies Record<OrderState, string>`), P1-P10 rule names. Final copy comes from DS10. |
| `frontend/src/lib/ka.test.ts`, `strings.test.ts` | `hasGeorgian`; every rule code P1-P10 named; dictionary has no Mtavruli capitals. |

## Interfaces later tasks rely on

```tsx
import { Ka } from "@/components/ka";
import { S } from "@/lib/strings";
<Ka as="h2">{S.state[order.state]}</Ka>
<Ka>{rule.reason_ka}</Ka>           // backend Georgian text too
```

Latin product names, amounts and codes go outside `<Ka>` (they keep Geist).

## Verification (2026-12-05)

- [x] `npm test`: Georgian tests pass (5); build + lint green.
- [x] Browser (Playwright, 375 px and 1280 px): `<h1 lang="ka">` computed `font-family` is `"Google Sans", "Geist Variable", sans-serif`; `document.fonts.check('16px "Google Sans"', 'დარაჯი')` is true; the Georgian subset face is loaded; no fallback boxes in screenshots.
