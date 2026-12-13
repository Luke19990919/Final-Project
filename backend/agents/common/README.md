# AI engineer: #0 PM Agent, #1 Research / Acceptance, LiteLLM

| Module | Entry point | Reads → writes |
| --- | --- | --- |
| `pm/agent.py` | `run(state)` | `idea, pm.answers` → `pm.pending_questions` + `awaiting_user`, or `idea_brief` |
| `pm/mvp.py` | `run(state)` | `research_report, user_feedback` → `mvp_candidates` |
| `research/agent.py` | `run(state, on_progress=None)` | `idea_brief` → `research_report` (+ `research.log/stats`) |
| `research/acceptance.py` | `run(state, tool=None)` | `idea_brief, design_spec, poc_build, round` → `acceptance_report` |
| `common/llm.py` | `complete()` / `complete_json()` | model tiers, usage records, budget cap, mock |

## Setup

```bash
cp backend/agents/common/.env.example .env   # repo root; fill in ANTHROPIC_API_KEY (do not commit)
```

Model provider: defaults to **Google Gemini free tier** (`GEMINI_API_KEY`); with `ANTHROPIC_API_KEY`, Claude is used instead (force one with `LLM_PROVIDER`).
Model tiers are set by `LLM_MODEL_CHEAP / DEFAULT / VISION`: `cheap` (keyword expansion, complaint extraction, first question round), `default` (brief, clustering, competitors, MVP, acceptance planning), `vision` (reading screenshots; defaults to `default`). Gemini model names are filled into `.env.example` only after a real call confirms them.

Free-tier rate limiting (llm.py, shared by every thread in the process):
- `LLM_RPM` sliding-window calls-per-minute cap, `LLM_MAX_CONCURRENCY` concurrency cap
- 429: retry up to `LLM_MAX_RETRIES` (default 5) times; wait time is Retry-After / Gemini `retryDelay` first, otherwise 2→4→8→16→32s (max 60s)
- Every wait pushes agent_progress (e.g. 「模型限速，等待 20 秒後重試（第 1 次）」), so the front end can show why
- Daily quota used up (message contains PerDay / per day) → `QuotaExceeded` (`error_kind="quota"`), not retried; still limited after all retries → `RateLimited` (`error_kind="rate_limit"`); budget → `BudgetExceeded` (`error_kind="budget"`)
- JSON: Gemini uses JSON mode; parsing tolerates ```json fences, surrounding text, trailing commas; on truncation (finish_reason=length or unclosed brackets) it retries once with a "keep it short" prompt and 1.5x max_tokens

Usage: every call writes one record (tokens, latency_ms, cost_usd, retries, rate_limited_ms, error_kind, cost_basis) → `common/logs/llm_usage.jsonl` + `state["llm_usage"]` + the orchestrator's DB `llm_usage` table (via `set_usage_sink`).
**Cost: records "equivalent cost"** (`LLM_COST_MODE=equivalent`, computed from the LiteLLM price list). The Gemini free tier really costs $0, but recording the equivalent cost keeps the budget meaningful as a "runaway loop" guard; the front end should label it "equivalent cost (free tier actually $0)". `LLM_COST_MODE=zero` records 0 (the budget then never triggers).
Budget: inside the backend the architect's budget is the only standard (project `options.budget_usd` > `IDEA2POC_BUDGET_USD` > 5 USD, spend = DB llm_usage total), checked before every LLM call; `LLM_BUDGET_USD` is only for standalone CLI runs (in-memory count).

## How to run (from the repo root)

```bash
# #0: answer the questions yourself / always pick the first option / let a model play the user
PYTHONPATH=. uv run --project backend python -m backend.agents.pm.cli "大學生二手教科書交換平台" --auto persona --out /tmp/brief.json
# #1 research (real crawling + LLM)
PYTHONPATH=. uv run --project backend python -m backend.agents.research.cli --brief /tmp/brief.json
# Fully offline (no key, no network)
LLM_MOCK=1 PYTHONPATH=. uv run --project backend python -m backend.agents.research.cli --demo
# Tests (offline, through the orchestrator API; each file runs in its own subprocess so env does not leak into other people's tests)
PYTHONPATH=. uv run --project backend pytest backend/agents/common/tests -q
#   test_ai_agents.py       #0 / research / MVP gate / brief quality check
#   (the full-flow e2e moved to backend/tests/test_real_agents.py, maintained by the architect)
```

Mock data uses the 4 shared Demo features (刊登書籍, 依課程／書名搜尋, 預約面交, 以書換書配對), matching backend/app/fakes and the UIUX mock, so each agent's offline output fits together.

## Progress (SSE agent_progress)

`research.agent.run(state, on_progress)` and `research.acceptance.run(state, on_progress, tool=None)` take on_progress as the **2nd positional parameter**
(the orchestrator passes it positionally). Messages are in Chinese, e.g. 「蒐集資料 2/4：PTT 完成（12 筆）」「分析原始資料 3/5」「驗收 3/8：AC-3 通過」.

## Research data sources

- PTT: board search + full-text crawl of posts and comments (`over18` cookie)
- App Store: iTunes Search API to find competitor apps + review RSS (low-rated first)
- Web / Dcard: Tavily (`TAVILY_API_KEY`) → Brave (`BRAVE_API_KEY`) → keyless ddgs. The Dcard API is blocked by Cloudflare, so Dcard comes in through `site:dcard.tw` search results (uses the snippet when the full text cannot be fetched; marked `搜尋`)
- Fetched data is cached in `research/.cache/` (gitignored); keeps Demo results stable and avoids repeated crawling

Evidence rule: the model only picks the quote. The program checks that the quote appears **verbatim** in the source text, and drops it if not. URL / source_type come from the data, not the model. Pain points with no source are marked `AI推測`; competitors with no source URL get `ai_inferred=true`.

## Acceptance

Plan steps with the LLM (reads the POC source routes / testid + DesignSpec) → Dev B's `pocrt.screenshot.run_steps` runs them and screenshots every step → VLM decides pass/fail/unknown.
Owner: POC differs from the DesignSpec → dev; POC follows the spec but the criterion still fails → uiux; unsure → functional→dev, visual→uiux. If evidence is not enough → unknown.

### What the program decides (no VLM; cheaper and more stable)

| Case | Verdict |
| --- | --- |
| Visual criterion that only checks V3 (main color, corner radius) | theme.css vs chosen_style.tokens: match = pass, mismatch = fail (dev) |
| `plan.deterministic=true` and every `assert_text` / `assert_url` holds | pass (text present, nav labels, state-page copy, success message + redirect, search results containing / not containing a book) |
| Last screen is blank and there are console errors | fail (dev) |
| Any assertion fails | **not** auto-failed: the VLM looks at the screenshots and decides fail / unknown (the plan itself may be wrong) |

`assert_url` is handled by acceptance itself (Dev B's tool has no such action): it is removed from the steps sent to the tool, and afterwards the url of the step before it is checked.
`state["acceptance"]["stats"]` = `{"program": n, "vlm": n, "stub": n}`.

### Test stub (W3 reject loop)

Project `options.acceptance_stub` (or env `ACCEPTANCE_STUB`, JSON):
`{"default": "pass", "fail": {"AC-2": {"owner": "dev", "rounds": [1]}, "AC-6": {"owner": "uiux"}}}`. Omit rounds = fail every round.
Only the verdict is replaced; planning and real screenshots still run. E2E: `backend/tests/real_agents_reject_loop_e2e.py` (dev fix / uiux revise / escalate after 3 rounds; maintained by the architect, run with `pytest -m slow`).
