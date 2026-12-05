# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
- Georgian online shoppers during sales who want a deal without the risk of fake discounts, fake stock or a broken item.
- Demo-day judges (GAIA National AI Hackathon, 5-6 Dec 2026) who must see, in minutes, that the agent is safe with money.
- Operators (human reviewers) who resolve disputed deliveries and read the audit log.

## Product Purpose
DARAJI (დარაჯი, "guard") is an AI shopping agent that buys on the user's behalf but only HOLDS the money (TBC Checkout preAuth) until the delivered item passes a vision photo check. Success: the user gets the item they asked for at a real price, or their money back, without trusting the agent or the shop.

## Positioning
The LLM never moves money. Its only purchase tool is `request_purchase`; a deterministic Policy engine (P1-P10, V1, K1) is the only path to the payment adapter, and every decision lands in a SHA-256 hash-chained audit log. Money is held, not paid, until a photo proves the delivery.

## Operating Context
Mandate (budget, category, deadline, limits) -> agent searches two MCP merchants (A honest, B lies: fake stock, inflated discount, injection text) -> policy decision (ALLOW / NEEDS_APPROVAL / DENY) -> TBC preAuth hold -> delivery photo -> inspector verdict -> capture, partial capture (15% off) or release. Human console resolves HUMAN_REVIEW cases.

## Capabilities and Constraints
- Real: LLM tool calling (Gemini, Groq backup), MCP, policy engine, audit log, vision inspection. Mocked: merchants, catalogs, delivery, price history, cashback terms; AP2 is an imitation; TBC runs on sandbox or emulator. No real money, ever.
- Accounts: Supabase Auth from the browser, auth only (decision 2026-12-06); profile in user metadata; roles `user` / `operator` are a UI gate, the backend admin token is the real protection.
- Bilingual: Georgian (default, Mkhedruli) and English.

## Brand Commitments
- Name DARAJI / დარაჯი. Georgian text in Google Sans (georgian subset), English in Geist.
- Light backgrounds, dark buttons and controls (user decision 2026-12-06).
- Must not imitate TBC Bank or any real merchant's branding.

## Evidence on Hand
Real product UI (frontend/src/features), policy rules and scenarios (docs/00-source-mvp-doc.md), knowledge base (docs/kb/). No customers, testimonials, press or usage numbers exist: never fabricate them.

## Product Principles
1. Hold, verify, then pay: the money state is always visible and honest.
2. Show the machinery: rules, reasons and audit entries are first-class, not hidden.
3. Failure is a feature: blocked lies and refunds are shown as proudly as success.
4. Humans have the last word on anything unclear.

## Accessibility & Inclusion
WCAG 2.2 AA; prefers-reduced-motion disables movement; Georgian strings run longer than English, layouts must absorb it.
