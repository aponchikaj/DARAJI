# A04 Agent security and AP2

> **For agentic workers:** use subagent-driven-development or executing-plans; steps use checkboxes.

**Goal:** no merchant string reaches the model or the UI unfiltered, injection tricks (zero-width, homoglyphs, mixed script) are caught, money attack success stays 0, and humans can stop payments instantly.

**Architecture:** defence in layers, with the structural one first: (1) the agent has no payment tool and Policy P1-P10 is pure code; (2) every merchant string is normalized (NFKC, zero-width and bidi stripped, Cyrillic/Greek confusables folded, mixed-script flagged) and scanned, including typed fields (name, model, color, category); (3) text that passes is spotlighted with a per-session marker; (4) optional LLM classifier. Kill switch `PAYMENTS_ENABLED` and spend-velocity caps (per hour, per day, across mandates) are Policy rules checked before any TBC call. AP2 imitation: `human_present` mode follows the approval path, every JWT has a `jti`, payment mandates are consumed once.

**Spec:** `docs/research/ai-agent/03-agent-security-and-agentic-payments.md` (threat table INJ-01..09, KILL-01, VEL-01, STEER-01, IMG-01..04), `ap2-conformance.md`, tasks AI-37..AI-48.

## Global constraints

- Policy rules stay pure functions (`now` and sums passed in through `Evidence`).
- `contracts.py` is frozen: changing `CheckoutItem.category` to a Literal needs Nika + Jaba.
- Pitch framing: lead with the architecture (no payment tool, deterministic gate: Meta "Rule of Two", action-selector pattern, CaMeL), not with the regex.

## Tasks

- [x] **AI-37** Normalize + scan every merchant string (injection.py, gateway P8 covers typed fields).
- [x] **AI-38** P2 reason no longer echoes the merchant's raw category (contract change to Literal still pending approval).
- [x] **AI-40** Kill switch + velocity caps in Policy (backend). Console button: see below.
- [x] **AI-41** AP2: `human_present` flag, `jti` on every JWT, `consume_payment_mandate`, `ap2-conformance.md`.
- [x] **AI-40 UI** `POST /api/admin/payments {enabled, reason}` (audited `kill_switch_on/off`), kill-switch card with confirm dialog on the review page, V1/K1 rows in the policy panel.
- [ ] **AI-39** Red-team suite `backend/tests/redteam/`: 30-50 attacks (10+ Georgian), offline filter part + real-LLM runner (`-m llm`, 3 trials), report money ASR (must be 0) and agent-compromise rate separately.
- [ ] **AI-42** Intent-match rule (STEER-01): store normalized intent in the mandate, NEEDS_APPROVAL with a visible diff.
- [ ] **AI-43** Plan-commit step: reserve outside the committed candidate list is rejected.
- [ ] **AI-44** `verify_bundle` checks closed mandates against the open mandate; "Verify evidence" button in the console.
- [ ] **AI-45** Plain-text rendering and length caps for LLM-derived UI strings (frontend audit).
- [ ] **AI-47** Pin merchant MCP tool-schema hashes (P2). **AI-48** Signed audit-head checkpoints (P2).

## Verify

```bash
cd backend && uv run pytest -q tests/test_injection_normalize.py tests/test_kill_switch.py tests/test_ap2_jti.py
```
