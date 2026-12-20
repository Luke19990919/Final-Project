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

Model provider: Google Gemini free tier (`GEMINI_API_KEY`); with `ANTHROPIC_API_KEY`, Claude is used instead (force one with `LLM_PROVIDER`).

**Tiers (lite-first; pinned model IDs, not -latest aliases)**
| tier | model | used for |
|---|---|---|
| cheap / default / vision | `gemini/gemini-3.5-flash-lite` (RPM 15 / RPD 500) | everything day to day: #0, #1 research and acceptance reading, #2, #3 fix |
| strong | `gemini/gemini-3.8-flash` (RPM 5 / **RPD 20**) | **escalation only**: lite fails a step's check |

History: smoke on 2026-12-13 used the `-latest` aliases (actual versions 3.8-flash / 3.5-flash-lite). Quota is counted per underlying model, so IDs are now pinned; the 3.5-flash-lite ID and its image reading were confirmed with 1 call.

**Shared escalation rule** (`complete_json`, used by every agent):
- The 1st rewrite (sending the validation error back) still uses lite; **only the 2nd rewrite** escalates to strong (with retries=1, one strong attempt is added at the end)
- Retries caused by truncation always stay on lite (the prompt already asks for shorter output)
- Escalated calls get usage tag `escalated_from=<tier>` (the scoring sheet counts the substring `escalat`)
- Before escalating, `can_use("strong")` is checked: if strong has no general-use quota left, do not escalate. Push 「強模型今日額度已用完…」; #0 keeps the lite brief and sets `pm.quality_warning`
- #0: brief fails `validate_brief` → escalate straight to strong for one fix (pushes 「正在補強需求摘要」)

**Cross-process rate limiting / daily quota ledger** (`quota.py`, SQLite `backend/data/llm_quota.db`)
- Every attempt really sent to the provider (retries, failures, 429s included) is recorded first under BEGIN IMMEDIATE; all processes share one count
- Per-model RPM (lite 12, flash 4) and RPD (lite 500, flash 20 of which **5 are reserved**). Ordinary work cannot use the reserve; the Demo sets `LLM_USE_RESERVE=1`
- RPD used up → `QuotaExceeded` (`error_kind="quota"`, message contains "per day"); nothing is sent
- Daily reset: midnight Pacific time (`LLM_QUOTA_RESET_TZ`, Taiwan 16:00 in winter)
- `quota_status()`: per-model used today / remaining / general-use remaining / RPM / reset time; `python -m backend.agents.common.smoke --status` checks it without calling
- **Every real call must go through `llm.complete`** (smoke too); nothing may call litellm directly. Under pytest, real calls are blocked and the ledger uses a temp file
- 429: retry up to `LLM_MAX_RETRIES` times, Retry-After / `retryDelay` first, otherwise exponential backoff; every wait pushes agent_progress

**Overload fallback (503 / UNAVAILABLE / "high demand")** (added 2026-12-20 after #2 failed 4 times in a row on test8)
- Same model: at most `LLM_UNAVAILABLE_RETRIES` (2) short retries, total wait ≤ `LLM_UNAVAILABLE_MAX_WAIT` (15 s); a `retryDelay` past that switches at once
- Then the next backup of the **same tier**; Flash (`strong`, 20/day) is the **very last** backup and only when `can_use("strong")` passes (its reserve is never used). The strong tier itself has no backups
- Default backups (`FALLBACK_DEFAULTS` in `llm.py`, each checked with one real #2 design call):

| order | model | real #2 design call (12/20) |
|---|---|---|
| 1 | `gemini/gemini-3.1-flash-lite` | 3.6 s, valid JSON (only content issues the rewrite fixes) |
| 2 | `gemini/gemini-3.1-flash-lite-preview` | 4.4 s, valid JSON (same) |
| 3 | `gemini/gemma-4-26b-a4b-it` (not for vision) | 31.7 s, valid JSON wrapped in `[...]`; `complete()` unwraps it. Overloaded itself on a later check |
| last | `LLM_MODEL_STRONG` (`gemini-3.8-flash`) | not called in the check (Flash is kept for escalation) |

  Not usable: `gemini-2.5-flash-lite` (404 for new users), `gemini-2.5-flash` and `gemini-flash-lite-latest` (route to / may alias 3.5-flash-lite), `gemini-3.7-flash` (routes to 3.8-flash), `gemma-4-31b-it` (503 when checked). Google's docs do not publish free-tier RPD for these; see AI Studio → Rate limit.
- A backup that is out of quota (429 per day / the ledger) or errors (e.g. 404) is skipped; 429 on the tier's own model is unchanged (`QuotaExceeded`)
- All failed → one `ModelUnavailable` listing every model, e.g. 「gemini-3.5-flash-lite 和所有備援模型都過載或不能用（503 UNAVAILABLE）：gemini-3.5-flash-lite：過載 503（重試 2 次）；…」
- A model that just stayed overloaded is tried after the others for `LLM_UNAVAILABLE_COOLDOWN` (60 s) in this process, so the next call does not wait on it again
- Override: `LLM_FALLBACK_<TIER>=a,b` (or `none` = old long retries), `LLM_FALLBACK_STRONG=0`. `quota_status()["fallbacks"]` shows the chains
- Usage records: `model` = the model really called, `fallback_from` = the tier's model, `fallback_tried` = what happened to each model given up on (JSONL log and `state["llm_usage"]`; the DB `llm_usage` table has no column for them yet)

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

## Taiwanese text for read-aloud (`taigi.py`)

The Taiwanese engine is **Guā-hâng TTS**: it reads UIUX's `text_nan` (Taiwanese Han characters) directly, with its own front end. The **MMS nan** engine is optional. `taigi.py` provides three things:

1. **The 道地 check.** It gates which sentences are pre-recorded, whatever the engine.
2. **The pre-recording cache key.**
3. **The POJ conversion.** Only the MMS engine uses it.

The module depends only on the standard library and taibun. Dev B's TTS tools load it by file path.

| Function | Used by | What it does |
|---|---|---|
| `check(text)` → `(leftover, mandarin)` or `None` | UIUX #2 | Reports characters or letters that cannot be read, and Mandarin-only words. `None` means taibun is missing, so the check is skipped. |
| `suggest(word)` | UIUX #2 | Returns the Taiwanese way to write a reported Mandarin word, for the repair prompt. |
| `leftover(text)` | Dev B | The pre-record gate. An empty list means the sentence may be pre-recorded. Arabic digits never block. |
| `cache_key(text_nan, engine, version)` | Dev B | Returns a sha1 of the text (NFC, spaces collapsed), the engine name and the engine version. |
| `to_poj(text)` and `to_mms(text)` | MMS engine | Convert to POJ, reading numbers aloud in Taiwanese. `TAIGI_NASAL=nn\|drop` sets how ⁿ is written. |

Accuracy:

- taibun got 3.9% of syllables wrong on 10 elder-care sentences, before the overrides below.
- `OVERRIDES` and `PHRASES` fix the polyphones found so far.

The evaluation and the engine comparison are in `tts/TAIGI_EVAL.md` (local only; `tts/` is not committed).

Tests: `agents/common/tests/test_taigi.py`.
