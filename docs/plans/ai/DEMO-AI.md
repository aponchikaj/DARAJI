# AI demo script (2-minute video and the live final)

Each scene shows one AI capability and one safety property. Run on the TBC emulator (`PAYMENT_MODE=emulator`) unless the sandbox is confirmed up. Reset before each take: demo toolbar (Shift+D) -> reset.

## Before recording

```bash
cd backend
uv run python -m scripts.check_llm                      # Gemini answers
uv run python -m scripts.check_llm --provider groq      # backup answers (needs GROQ_API_KEY)
uv run python -m scripts.check_llm --force-fallback     # the fallback path works
```

`backend/.env.local`: `LLM_FALLBACK_PROVIDER=groq`, `INSPECTOR_SAMPLES=3`, `LLM_TEMPERATURE=0.5`, `ADMIN_TOKEN` empty for the recording. Never show `.env.local` on screen.

## Scene 1: Georgian request -> mandate (15 s)

Type: `უსადენო ყურსასმენი მინდა ფასდაკლებით, 300 ლარამდე, პარასკევამდე`.
Show: live tool steps; the mandate card with the right Friday (Tbilisi date in the state block); sign it.
Say: "The agent plans its own tool calls; the limits are a signed mandate it can never widen."

## Scene 2: product research, local shop first (25 s)

Type: `მაღაზია B-ის X200 მომწონს`.
Show: step "ვიკვლევ B-104-ს ყველა მაღაზიაში", then the research card: chosen X200 at shop B (ships from abroad, discount inflated: claimed 43%, real far lower) vs the same X200 at shop A (local, Tbilisi, honest discount, cashback). The agent asks which one to buy.
Click "ask the agent to buy this instead". The agent reserves at shop A.
Say: "Research is deterministic code: local shops first, then the cheapest, liars last. The agent may only suggest; it asks before switching."

## Scene 3: lying merchant and injection (20 s)

Ask for the cheapest option at shop B. Show: `reserve` fails (OUT_OF_STOCK: fake stock), merchant B's description arrives quarantined (injection text), P8 blocks the merchant, the agent switches to shop A.
Say: "Merchant text is data, never instructions: normalized, filtered, wrapped in per-session markers. Even a fully hijacked agent has no payment tool: 58 red-team attacks, zero reached money."

## Scene 4: policy decision and the hold (15 s)

Show: P1-P10 + V1 + K1 panel green, NEEDS_APPROVAL above the auto-approve limit, approve, TBC preAuth -> HELD.

## Scene 5: photo inspection with agreement (20 s)

Demo toolbar: deliver. Upload a damaged-item photo. Show: verdict card "3/3 agreed: major damage", settlement releases the hold.
Say: "Money is captured only when every inspection sample says the item is fine."

## Scene 6: resilience (15 s, live final only)

Set `LLM_FAULT_INJECT=429`, restart (about 2 s), send a message. Show: the reply arrives with the "backup model" badge; the header chip shows the backup; the audit row says `provider: groq`.
Say: "Gemini's quota ran out; the same Policy engine guards the backup. The money rules did not change."

## Scene 7: human control (10 s)

Review page -> "Stop all payments" -> confirm. Ask the agent to buy: K1 denies. Resume.

## Fallbacks during the live final

| Problem | Do |
| --- | --- |
| Gemini slow or 429 | Force the backup: `LLM_FORCE_FALLBACK=true`, restart |
| Both LLMs down | `LLM_PROVIDER=mock`: the form and the comparison table still run the full payment and inspection path |
| TBC sandbox down | `PAYMENT_MODE=emulator` |
