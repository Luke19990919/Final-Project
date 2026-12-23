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

**Claude path (user 12/22: Haiku 5.5 everyday, Sonnet 5.6 for analysis / design)**
- Settings when switching: `LLM_PROVIDER=anthropic`, `LLM_MODEL_CHEAP` / `LLM_MODEL_DEFAULT=anthropic/claude-haiku-5-5`,
  `LLM_MODEL_STRONG=anthropic/claude-sonnet-5-6`, `IDEA2POC_ANALYSIS_TIER=strong`, `IDEA2POC_DESIGN_TIER=strong`. Vision follows
  default (Haiku). Without `LLM_MODEL_*`, the anthropic defaults are Haiku 5.5 for cheap and default. A leftover global
  `LLM_RPM` (8 in the current `.env`) also caps Claude at 8 calls a minute; set `LLM_RPM_CLAUDE_HAIKU_5_5` /
  `LLM_RPM_CLAUDE_SONNET_5_6` to the account's real limits (Console → Limits) instead.
- Backups: Haiku (cheap / default / vision) overloaded → Sonnet 5.6. Sonnet has none: after the short retries (≤ 15 s) it raises
  `ModelUnavailable` and `analysis_tier` / `design_tier` go back to Haiku with a warning.
- Errors: a 529 `overloaded_error` is an overload (short retries, then the backup). A 429 is a per-minute limit (`RateLimited`);
  Claude has no daily quota. Credit used up (400 "credit balance is too low") → `CreditExhausted` (a `QuotaExceeded`,
  `error_kind="billing"`): no backup and no retry, because every model is on the same account. The message is plain
  (`CREDIT_MSG`: add credit in the Console's Plans & Billing).
- Images: LiteLLM turns our `image_url` data URLs into Claude base64 image blocks. Every upload format (jpeg / png / webp,
  ≤ 1.5 MB) is one Claude reads. `scrub_images` works the same.
- `complete(effort=...)` sets the reasoning effort for one call. `poc_fill` asks Claude for `"low"`: Haiku 5.5 thinks by default,
  and that hidden thinking was most of its 4–5 s. Never `"none"`: Sonnet 5.6 answers 400 to thinking "disabled".
- Real check (12/22, 9 calls, US$0.0032 in all): `poc_fill` on Haiku took 1.4–5.3 s at default effort, 3.6–4.3 s at low (the
  7 s limit holds). Image fill and image reading worked; Sonnet 5.6 answered and cost was recorded at its registered price.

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

## Build-time lookup (`research/lookup.py`)

The POC cannot go online while it runs. So when the design spec has a `lookup_plan`, #1 looks the facts up **before #3 builds** and
saves them as `lookup_data`. #3's `ai_lookup` component then shows them, with their sources.

- **Cost:** for each name, 1 web search, up to 3 page fetches and 1 lite call. No rewrite and no escalation.
- **Honesty, enforced by code:**
  - every value is text from a fetched page, widened to its whole sentence;
  - sentences that read like instructions to an AI are dropped;
  - every value keeps its URL and the day the page was fetched;
  - a fact that was not found stays not found. The model never fills a gap.
- **Sources by topic** (`domain`: medical / food / price / spec / place / general): official and professional sites first. A brand's own
  site counts as a good source for prices and specs. Other sites are used only when nothing better came back, and are marked `other`.
- **Offline** (`LLM_MOCK` / `RESEARCH_OFFLINE`): demo pages that say plainly they are not a real lookup.

### Known limitations

- **Knowledge questions without "online" in them.** In #0 feedback triage, code always catches explicit wording such as 「上網查」
  「爬資料」「參考網路上的行情」. A question like 「可以自動查〈某件事〉要多久一次嗎」 has no such word. Only the model can tell that it
  asks for outside knowledge. The prompt says so, but under `LLM_MOCK` it comes out as a new feature.
- **Marketplace pages are rarely fetchable.** Most auction and shopping pages need JavaScript, so a price lookup usually gets only the
  search snippet. The prices found are therefore scattered (several listings, not one price), and each one is quoted with its own source.
- **Names that are categories.** A name that is a category rather than a product gives general answers, usually from health or
  guide pages. Demo data should use specific names.
- **Food lookups rarely reach the official database.** The national nutrition database is a search form, and its result pages
  are not in web search. In the real check (2026-12-20) a food lookup was answered from a blog and an insurer's article. Each value
  still keeps its source and is marked `other`, so the screen can show that it is not an official figure.

## Never crash on model output (`robust.py`, `pm/coerce.py`)

When a model reply is not quite right, #0, triage and #1 still hand over a usable result and record a warning. The project does
not fail.

- **Post-processing steps run under `guard()`.** This covers simulated capabilities, quality rules, `keep_scope`, sources, the
  short title and the hand-over clean-up. If one raises, it is skipped and the traceback is logged. #0 also adds a plain line to
  `IdeaBrief.quality_warnings`, such as 「自動檢查「模擬功能說明」出錯，已略過這一步」.
- **Almost-right briefs are cleaned up, not rejected.** Strict validation runs first. Only if it fails does `pm/coerce.py`
  fix the shape:
  - unknown keys are dropped;
  - a string where a list belongs becomes a one-item list;
  - invalid source tags are dropped;
  - AC type synonyms are mapped;
  - missing AC ids get the next free number.

  It never adds content: an empty title or one-liner is filled from the user's own idea. Changes the user would notice are
  listed in `quality_warnings`.
- **A failed repair call keeps the brief before it.** That brief is valid, and the failure is recorded as a warning.
- **Before hand-over** (`coerce.handover`):
  - duplicate AC ids are renumbered;
  - an empty `must_have` is filled from the features the ACs map to.
- **Triage and research** treat a reply that is not an object as empty. Triage then decides by code alone, so wording that
  asks for going online still becomes `new_capability`. Lookup treats an item it cannot build as "not found".
- **#0 fails only when it has no usable brief at all.** The error says so in plain words. Quota, rate-limit, overload and
  budget errors keep their own kind.
- **Research hands over what it has.** If the competitor or MVP reply keeps failing the at-least-3 / at-least-1 rule, the usable
  items of the last reply are kept. Fewer than 3 competitors goes into `research_report.warnings` as the card's line,
  「這次只找到 N 家可比較的產品」 or 「沒有找到可比較的產品」. No competitor is ever invented. With no MVP suggestion, the architect's
  `contracts.degrade_research` builds the options from `must_have` (`source="brief_features"`) and adds its own line. Quota,
  rate-limit, overload and budget errors still raise.
- **#0 with no acceptance criterion.** It first sends one targeted retry (`prompts.CRITERIA_USER`, one criterion per feature).
  If there are still none, `coerce.handover` writes 「可以使用「〈功能〉」這項功能」 for each feature. Those criteria are listed in
  `ai_items["acceptance_criteria"]`, `field_sources["acceptance_criteria"]` is `ai_guess`, and a warning is added. With no
  feature either, nothing is invented and the contract fails with its own reason.

`common/tests/test_never_crash.py` runs over 1,000 seeded random mutations of the mock replies with no model calls.

## Raw model replies for failure analysis (`raw_output`)

- **Where it goes.** Every call that gets a reply passes the reply text to the usage sinks as `rec["raw_output"]`. The
  architect's `usage.sink` stores it in `llm_raw`, which keeps the last 20 per project and is copied to `failed/<pid>/llm_raw/`.
  The JSONL log and `state["llm_usage"]` never get it.
- **What is masked.** Only the reply is kept, never the request or headers. `redact()` masks:
  - key-like strings (`AIza…`, `tvly-…`, `sk-…`, `ghp_…`, `BSA…`, bearer tokens);
  - header lines;
  - the values of this process's `*_KEY`, `*_TOKEN` and `*_SECRET` environment variables.

  It then caps the text at 20,000 characters.
- **Failed replies.** When `complete_json` cannot parse or validate a reply, it sends one extra record to the sinks only, with
  `tag="json_invalid"`, the error and the reply text. That record has zero tokens and zero cost, and it is not in the log or
  the ledger. `usage.sink` never counts it as a call: the batch runner counts lite calls by rows.

## Step time limits (`llm.remaining`, `StepDeadline`)

Each graph step has a time limit (`backend/app/runner.DEFAULT_TIMEOUTS`, scaled by `IDEA2POC_TIMEOUT_SCALE`). A model call must
never use more time than the step has left. In the 12/21 morning batch, a strong-model repair with the default 120-second timeout
took down `pm_clarify`, whose own limit was also 120 seconds.

- **Where the time comes from.** `remaining(state)` is the smaller of two values: the backend's provider (`runner.remaining`,
  registered automatically by `usage.try_register_sink` through `set_deadline_provider`) and `state["_step_deadline"]` minus
  now. The state value also reaches threads an agent starts itself. Outside a step it is `None`, and nothing changes.
- **Every attempt is capped.** The first call, every retry, the longer retry after truncation, every backup model and the
  escalation to the strong model each use `min(timeout, time left - 5 s)`. The cap is checked again after a rate-limit wait. A
  retry is not started if waiting for it would run past the limit.
- **Too little time means no call.** `StepDeadline` (`error_kind="timeout"`) is raised before anything is sent: under 8 seconds
  for an ordinary call, under 30 seconds for the strong model, both after the 5-second margin. To change them, set
  `LLM_DEADLINE_MIN_CALL_S`, `LLM_DEADLINE_MIN_STRONG_S` and `LLM_DEADLINE_MARGIN_S`. `time_for(tier, state)` asks first, and
  `complete_json` does not escalate without time for it.
- **#0 never fails because of it.** If the step has no time to escalate, or the escalation times out or fails, the lite brief
  is handed over with a plain sentence in `quality_warnings`.

## Acceptance fixes from the 12/21 morning batch (`research/`)

- **A value the run typed is never a spec gap** (`ownership.typed_values`, `is_typed`). The values of plan `fill` steps and every
  「輸入／填入…「X」」 in the criterion are typed by the check itself. If one was saved and never appeared, the developer fixes it,
  and the judge is told the same (`acceptance._presence_txt`). A real gap, such as a button the spec lacks, still goes to UIUX
  first. An auto-filled value (「自動填入」) is not typed by the run.
- **A skipped click is added by code before running** (`coverage.insert_missing_clicks`). When the criterion names a click the
  plan does not perform and the spec page has a control with that text, a click step goes in before the criterion's next
  action. The control can be a button, a form submit, a row or card action, the back button or a nav entry. A section heading
  with that text needs no click, because its content is already on the page. Only what is left after that counts as
  `missing_actions`. This runs before the re-plan, so the re-plan model call is often not needed.
- **SMOKE field checks** (`smoke.tool_miss`). When the audit tool's locator lands on something that is not an input (「Node is
  not an <input>, <textarea> or <select> element」), the POC is not at fault. The field gets no SMOKE entry and is listed in
  `smoke_summary["skipped_fields"]` with the reason. Input fallbacks in `locators.candidates` are now only real inputs
  (`role=textbox`, `role=searchbox` and `role=combobox`, and `input`, `textarea` and `select` elements), never a bare
  `[aria-label]`.

Tests: `common/tests/test_batch_am_fixes.py`.

## After the 12/21 hands-on test (prj_e99542537a): differentiators, speech, analysis tier

- **AI differentiators** (`research/differentiators.py`). The synthesis call also writes `research_report.differentiators`: 3 to 5
  things the competitors lack that AI does for the user. The schema is the architect's `Differentiator`. Code keeps an item only
  when:
  - it has a feature and an AI part (`ai_automation`);
  - it does not need a real outside system (such as syncing a bank account or an e-invoice carrier), push, hardware, login or
    maps;
  - it does not describe how the demo is built (「點擊模擬」).

  Other rules:
  - `which_competitors` keeps only names that are in the competitor table.
  - `evidence` is only a sourced competitor's own feature, weakness or complaint line, written as 「競品名：原句」. An
    AI-inferred competitor is never evidence; with no evidence, `unsupported=true`.
  - Every kept differentiator ends up as an MVP option. A suggestion the model linked gets `source="differentiator"` and
    `differentiator_ref`; one that nothing covers is added with priority `should`.
  - `pm/mvp.py` lists musts first, then the differentiators (tagged ［AI 差異化］, unchecked, saying what competitors lack and
    what AI does), then the rest. It carries `source` and `differentiator_ref`, which graph shows as the option's preview.
  - With no differentiators, or fewer than 3, the report gets a plain warning; nothing fails. Opportunities that describe the
    demo's build are dropped.
- **Saying something during acceptance** (`coverage.speech_lines`, `coverage.use_speech`). A criterion with 「說／講／語音輸入「X」」
  runs `{"action": "speak", "value": X}`. Dev B's `shot.mjs` passes X to `window.__i2pSimulateSpeech`, which follows the same
  path as a real recognition; a `?speech=` link also works.
  - The speak step replaces mic clicks and holds, the plan typing X itself, and the chat's 送出 right after them.
  - A canned sample sentence that already holds the result is dropped, because it would pass by itself.
  - The speak step covers both 「點擊麥克風」 and 「輸入「X」」 in `missing_actions`.
  - Lines the app says (「AI 會說」「朗讀」) are not input.
  - `testid=chat-mic` now counts as the mic.
- **The mic is never a spec gap when the spec has one** (`ownership.mic_in_spec`). A `chat_home`, a `voice_input` or an
  `ai_result` with voice on, anywhere in the spec, means 「麥克風」 is present. A failed press, or a failed speak step, is then
  the developer's to fix. A spec with no mic still goes to UIUX.
- **`IDEA2POC_ANALYSIS_TIER=strong|cheap`** (default `cheap`, the everyday tier these calls always used). It applies to the
  competitor table and the differentiation call (`research.agent._analysis`).
  - `strong` uses one rewrite only.
  - If there is no strong quota or not enough step time, or the strong call fails with quota, overload, rate limit or step
    deadline, the same call runs on the everyday tier and the report gets a warning such as 「…，競品分析改用輕量模型」.

- **A picked differentiator gets an acceptance criterion** (`pm/feedback_acs.criterion_for_differentiator(diff, pages, nav)`,
  called by the architect's `graph._differentiator_acs`).
  - The criterion comes from the differentiator's `demo`, checked by `differentiators.clean_demo`. It says what to input and
    what appears: 「用語音說「X」後，畫面出現「a」、「b」」, 「在「欄位」輸入「X」並按「鈕」後…」 or 「點擊「鈕」後…」.
  - The demo must show something the AI added; item and amount are split.
  - The page is named only when the spec already says where it is.
  - Without a usable demo, it gives an outcome-only criterion with `exact=False`; with no feature name, an empty description.
  - `Differentiator.demo` is written only once the architect's schema has the field.
- **One differentiator is ticked by default** (`pm/mvp._default_differentiator`): the first with evidence, else the first.
  Nothing is added when a ticked must item already links to one, or when every differentiator was set aside.

Tests: `common/tests/test_voice_and_differentiators.py`. It uses test8's real AC-1 and AC-2 plans from all 3 rounds and the
real spec.

## One sentence → field values: `poc_fill.fill_fields` (12/21, prj_2445a4c8ad)

The POC's voice and chat entries send what the user said to the architect's `POST /api/poc/fill`, which calls
`fill_fields(text, fields, today, lang, page=None, image=None) -> {values, records, heard}`. The route owns the mock switch,
the daily cap, the "lite left < 100" check (lite plus its first backup), the 8 s limit and `missing`.

- **One call:** one lite call (tier `default`) through `complete(once=True, overload_retry_s=3)`. The whole call is limited
  to 7 s. It never waits for the per-minute limit and never makes a second try with more tokens. Usage is tagged `poc_fill`
  (agent and tag), so the batch's per-idea lite count includes it and shows it separately.
  - **One more try, on the backup lite model (12/22):** only when the first attempt
    - gets a 503 within 3 s, or
    - finds the main model's day quota used up (a 429 from the provider, or the ledger says so; the backup has its own quota,
      PM 478790f). A model the provider called used up is skipped for the rest of the quota day.

    The backup is the first of `fallback_chain`, or the same model when no backup is set (overload only). That try gets only
    what is left of the 7 s. The usage record shows the backup model, `fallback_from`; the quota ledger records both attempts.
  - **Never tried again:** a timeout, the per-minute limit, a 500, a reply cut short or not JSON, a second failure, or an
    overload that took longer than 3 s. A `once` call without `overload_retry_s` is still one attempt.
- **Honesty, checked in code:** a value that fails its check is dropped, never repaired.
  - Text must be words the user said.
  - Numbers must come from the sentence, with the right unit: a money field does not take the 11 of 「11月」, and a field with
    unit 「元」 does not take the 4 of 「四次」.
  - Dates must be named in the sentence (明天、下週三、週一三五、12月5日、11月).
  - Times must be a clock time the user said, or fall inside a period they named (三餐飯後、睡前…).
  - Options must be in `options`.
  - A record holding only options the user never said is invented and dropped.
  - `heard` is rebuilt from the kept values when it names a dropped word, or a number with the wrong unit.
- **Several values:** a field that holds one value but got several (four times, three days) becomes one record per value,
  with the other values copied into each. Different things said in one sentence are separate records. At most 6; one record
  means `records: []`.
- **A pasted image (12/22):** the architect's route passes `image=(mime, bytes)` only when the user pasted one (a data URL
  works too); `text` may be empty. Without an image the call is exactly as before.
  - Same call on tier `vision` (lite, same quota, same 7 s and retry rules); usage agent `poc_fill_img`, tag `poc_fill`.
  - The model also copies out `seen`: the text it can really read on the image, word for word. Every value must be in the
    user's words or in `seen`, with the same checks as above, so a value on neither is dropped. Names, doses, amounts and
    dates are never guessed from a blurry image.
  - Nothing readable → nothing filled, `heard` 「圖上看不清楚，沒有填任何欄位」; readable but unrelated → 「圖上沒有找到可以填的資料」.
  - The image goes to the model only: `llm.scrub_images` masks data URLs and long base64 in errors, usage records and llm_raw.
  - Q&A screenshots (#0 PM, #1 research) are a different path: `common/image_notes.py` reads each pasted image once
    (vision tier), keeps only the text in `state["image_notes"]`, and gives it to the prompts as extra material, never as a
    cited source (unless the user says it is evidence). An unreadable image gets an honest 「讀不出來」 reply.
- **Acceptance:** in live mode, a plan that speaks runs with `window.__I2P_FILL__ = true`, so the POC asks the AI.
  - A spoken check that fails while the POC's rules understood the line (mock/CI, or the AI was off) becomes `unknown`
    ("judge it live"), not `fail`.
  - Dead controls and missing pages still fail.

Tests: `common/tests/test_poc_fill.py` (images included) and `test_image_notes.py` use a fake model, including a TestClient run
through the architect's route.

## POC 「問 AI」 real answers: `poc_ask.answer` (user + PM 12/23)

The architect's `POST /api/poc/ask` (backend/app/poc_ask.py, docs/API.md) calls this; Dev B's `/_ask` proxy and `AiResult` show it. It works for any idea, and no prompt names one.

- **Kind by code (`kind_of`, no call):**
  - `own_data`: the user asks about their own records (「這個月花多少」). No AI and no search; the reply points at `records_page`.
  - `lookup`: a *question* whose words are in research `lookup.DOMAINS`. That covers health/food, price, place/hours, law, subsidy and transport, plus an intake pattern such as 「可以喝…嗎」.
  - `advice`: everything else, including every *statement*. PM 12/23: a user's own sentence is never sent to a search engine. UIUX uses the same `kind_of` to set `search_notice`.
- **Only a box whose spec has `search_notice` searches:** the page sends this as `search_ok`. Without it, a real-data question gets the fixed sentence `NO_SEARCH_HERE` and no model call.
- **Lookup:**
  - 1 web search; official / hospital sites come first (`lookup.source_of`).
  - Page 1, cut to a 2000-character window around the question's words (`focus`), goes to 1 Haiku call (effort low) that copies at most 3 sentences.
  - Page 2 is read only when page 1 answers nothing. It downloads alongside page 1, which costs no tokens.
  - `_kept` checks every quote verbatim, widens it to its sentence inside its own lines, skips copied menu lines and leading markup, and drops instruction-like sentences.
  - The reply is composed by code, so a name or dose can only come from a cited page.
  - Fixed disclaimer by group: health; official (law, price, place, subsidy, transport); other. Medicine questions get the extra line 「網路資料不能代替藥師比對你所有的藥。」
  - Nothing found → said plainly. It never says 「查了 0 個網頁」: there are separate sentences for no results, search down, and pages that won't open.
- **Advice:**
  - 1 Haiku call; at most 150 characters, or 80 when the box reads aloud (`speak`).
  - `needs_lookup`, or a price / dose in the answer to a question, sends it to lookup.
  - For a statement, either one gives a fixed hint instead (`STATEMENT_HINT` / `NUMBER_HINT`).
- **Texts:**
  - Fixed texts are UIUX-reviewed and each has a 台語 version (`*_nan`).
  - `say` has no Latin letters (「AI」 → 人工智慧), no badge and no source list, but does include the disclaimer.
  - `text` / `text_nan` have no disclaimer, because the page shows the `disclaimer` field on its own line (PM 12/23, end-to-end). `plain` is the full text including source URLs and the disclaimer; `say` includes the disclaimer too.
- **Cost guards:**
  - Same normalized question + project + speak + search_ok within 24 h → cached, with no slot taken (`needs_slot`).
  - An outage or an `off` is never cached.
  - The route caps each project at 30 a day and the site at 150 a day.
- **Never raises:** errors become `source: "off"` with a plain reason (billing, quota, rate, overload, slow).
- **Article date (PM 12/23):** each source has `published` (YYYY-MM-DD or null). It comes from the page's meta / JSON-LD date, which websearch saves as `pubdate:<url>` when it downloads the page; otherwise from a 「發布日期」-style date written on the page (民國 years converted). Dates before 1995 or after today are dropped. `plain` shows 「文章日期 …，查詢日期 …」, or only the lookup date when there is no article date.
- **Real check 12/23:** 9 calls, US$0.0027.
  - Each lookup call used about 1.5–2.5k input and 40–960 output tokens: about US$0.0002–0.0006, 2.3–10.7 s.
  - Each advice call used about 0.43k in and 20–100 out: about US$0.0001, 1.0–1.6 s.
  - Scripts: scratchpad `ask_live/`.
