# AI agent research (2026-12-05)

Research and task plan for improving DARAJI's AI layer: the Shopper agent, the Inspector, retrieval, security, evals and the Gemini + Groq provider setup.

| File | What |
| --- | --- |
| `00-current-state.md` | Baseline: what the AI code does today, gaps, constraints, provider decision |
| `01-agent-architecture-and-context.md` | Single vs multi-agent, context engineering, state block, caching, memory, Georgian |
| `02-rag-and-retrieval.md` | Product search, embeddings for Georgian, pgvector hybrid search, knowledge base |
| `03-agent-security-and-agentic-payments.md` | Prompt-injection patterns, threat table, red-team suite, OWASP, AP2/ACP/UCP |
| `04-evals-observability-and-vision.md` | Agent evals (pass^k), llm_calls telemetry, Inspector reliability, fallback routing |
| `05-groq-fallback.md` | Groq as backup: models, limits, GroqLLM, FallbackLLM, tests, demo runbook |
| `tasks.json` | Single source of truth for the 62 tasks (AI-01 to AI-62) |
| `TASKS.md` | Rendered plan: tiers, critical path, every task with steps and acceptance criteria |
| `tasks_tool.py` | `render` rebuilds TASKS.md; `clickup` pushes the tasks to ClickUp |

Research was done with web sources (cited inline); items marked "(unverified)" need a check before relying on them. Re-check Groq model ids and limits on console.groq.com right before building.

## ClickUp import

```bash
cd docs/research/ai-agent
python3 tasks_tool.py clickup --dry-run                      # preview
export CLICKUP_API_TOKEN=pk_...                              # ClickUp > Settings > Apps; never commit it
python3 tasks_tool.py clickup                                 # lists your spaces, then:
CLICKUP_SPACE_ID=<id> python3 tasks_tool.py clickup           # creates folder, 6 lists, 62 tasks
```

Tasks are assigned to Lazare (ClickUp user 188489912), with priority from the tier, due dates for the demo tiers, time estimates, tags, an acceptance checklist and dependencies. Re-running skips tasks that already exist.
