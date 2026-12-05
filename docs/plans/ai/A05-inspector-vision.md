# A05 Inspector (vision) reliability

> **For agentic workers:** use subagent-driven-development or executing-plans; steps use checkboxes.

**Goal:** never capture money for a damaged or wrong item (false capture is the costly error), and prove accuracy with numbers instead of claims.

**Architecture:** the Inspector still only describes; `policy/settlement.py` decides. Changes: send the catalog reference image before the delivery photos; run 3 samples and aggregate (capture only on 3/3 "match + none + clear", release only when 2 agree on major/mismatch, dissent -> ask for more evidence); perceptual hash (pHash, Hamming <= 5) next to SHA-256 for reused or edited photos; a `text_instructions_visible` flag that routes photos with written instructions to a human; a labeled photo set with a metrics script.

**Spec:** `docs/research/ai-agent/04-evals-observability-and-vision.md` section 2, `03-...` section 2 (IMG-01..04), tasks AI-56..AI-62 and AI-13.

## Global constraints

- Verbalized confidence is poorly calibrated: agreement across samples, not `confidence >= 0.8`, gates capture.
- Any change in `policy/settlement.py` is reviewed by Jaba; `Verdict` is in the frozen `contracts.py`.
- Code checks (duplicate photo, delivered state, first complaint) run before any LLM call, as today.
- No faces or personal data in the labeled photo set (public repo).

## Tasks

- [ ] **AI-56** Reference catalog image: add an image per catalog product; prompt "REFERENCE (catalog)" then "DELIVERY".
- [x] **AI-57** 3-sample agreement (parallel calls, each with the per-call timeout); aggregated verdict into the unchanged settlement table; tests with a disagreeing fake LLM; scenarios T1, T6, T7, T8 stay green.
- [ ] **AI-58** Labeled set `backend/tests/vision/` (30+ photos across ok / minor / major / wrong / blurry + 5 reused variants) and `eval_inspector.py` (confusion matrix, false-capture rate, wrongful-release rate, consistency; report the 3/n bound).
- [ ] **AI-13** Backup-provider verdicts fail closed.
- [ ] **AI-59** pHash duplicate + catalog-photo reuse signals -> HUMAN_REVIEW (migration adds `photos.phash`).
- [ ] **AI-60** Text-in-image flag -> HUMAN_REVIEW (contract change needs approval).
- [ ] **AI-61** EXIF soft signals (P2). **AI-62** Cross-model second opinion above `auto_approve_limit` (P2).

## Verify

```bash
cd backend && uv run pytest -q tests/scenarios
uv run python tests/vision/eval_inspector.py            # needs LLM key; prints the metrics table
```
