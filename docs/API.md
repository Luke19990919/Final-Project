# 後端 API v0.1（架構師）

啟動：`./backend/run.sh`（後端 http://127.0.0.1:8000，互動文件 `/docs`；同時啟動 POC 預覽伺服器 :4173，已在跑就沿用，`NO_PREVIEW=1` 可略過）｜強制全假資料：`IDEA2POC_AGENTS=fake ./backend/run.sh`（假 #2 讀 `backend/agents/uiux/examples/demo_design_spec.json`）｜用真 Agent 但沒有 API 金鑰：加 `LLM_MOCK=1`，否則真節點會因缺金鑰失敗
端到端範例：`./backend/demo.sh`｜測試（預設 69 個、不含 slow；在 repo 根目錄或 backend/ 跑結果一致）：`uv run --project backend python -m pytest`（根目錄）或 `cd backend && uv run python -m pytest`
Base path `/api`；已開 CORS（`*`）。所有交接物欄位以 `shared/schemas/*.schema.json`（Pydantic：`shared/schemas/models.py`）為準。

## 1. 流程與狀態

```
clarify ──(等使用者回答，可多輪)──▶ [把關1 confirm_brief] ─▶ research ─▶ [把關2 select_mvp] ─▶ design
  ─▶ [把關3 select_style] ─▶ develop ─▶ verify ─(fail 且 round<3)─▶ 退回 uiux 或 dev ─▶ develop ─▶ verify …
  verify ─(pass 或 3 輪仍 fail)─▶ [把關4 trial] ─▶ delivered
```

- 專案 `status`：`created | running | waiting | delivered | failed`
- `waiting_for`：`{"type":"message"}`（等使用者回答 #0 的問題）或 `{"type":"checkpoint","checkpoint_id":"cp_…"}`（等把關決定）
- 階段 `stages[]` 固定 5 個：`clarify 釐清需求｜research 研究｜design 設計｜develop 開發｜verify 驗收`，每個 `status`：`pending | running | waiting | done | failed`
- 後端是**非同步**：POST 立刻回 202／201 與目前快照，之後用 SSE 或輪詢 `GET /projects/{id}` 看進度。
  curl／測試可加 `?wait=true`：阻塞到下一個暫停點（最多 30 秒）再回快照。
- 把關 3 之後會自動驗收；預設 **第 1 輪假驗收退回開發一次**（驗收退回分支會被走到）。建立專案時 `options.fake_rejections` 可改（0＝一次過，9＝必定 3 輪後升級給使用者）。

## 2. 端點

### 專案
| 方法 路徑 | 說明 |
| --- | --- |
| `POST /projects` | `{idea, title?, options?}` → **201** 快照。想法會成為第一則 user 訊息，#0 立即開始 |
| `GET /projects` | 專案快照陣列（新→舊） |
| `GET /projects/{id}` | 快照（見下） |
| `GET /projects/{id}/full` | 快照＋`messages`＋`checkpoints`＋`artifacts`（各類最新版），一次拿齊 |
| `POST /projects/{id}/retry` | 僅 `failed` 專案：從失敗節點重跑 |

快照 `GET /projects/{id}`：
```json
{"id":"prj_ab12","title":"…","idea":"…","status":"waiting","stage":"research","round":0,
 "stages":[{"key":"clarify","label":"釐清需求","status":"done"}, …],
 "waiting_for":{"type":"checkpoint","checkpoint_id":"cp_x"},
 "pending_checkpoint":{ …Checkpoint… } ,"error":null,"created_at":"…","updated_at":"…"}
```
`round`＝已完成的驗收輪數（0～3）。

### 對話（#0 一問一答）
| 方法 路徑 | 說明 |
| --- | --- |
| `GET /projects/{id}/messages` | `[{id,role:user\|assistant,agent,content,meta,created_at}]`。#0 的提問訊息 `meta.questions=[{id,text,options[],allow_free_text}]`，前端可畫成選項按鈕 |
| `POST /projects/{id}/messages` | `{content, answers?:{question_id:text}}` → 202。只有 `waiting_for.type=="message"` 才收，否則 **409** |

### 把關點（checkpoint）
| 方法 路徑 | 說明 |
| --- | --- |
| `GET /projects/{id}/checkpoints` | 全部（含已決），`status: pending\|decided` |
| `POST /projects/{id}/checkpoints/{cid}/decision` | `{option_ids:[…], text?}` → 202。選項不合法 **422**；專案尚未停在此把關 **409**。**冪等**：相同決定重送只算一次（回快照），不同決定 **409** |

`options[].recommended/recommend_reason`：#0 的推薦（前端顯示「建議」badge）；`preview`：select_style 為 StyleOption.tokens（畫色票），其他為 null。

Checkpoint：`{id, stage, kind, seq, question, options:[{id,label,description,recommended,recommend_reason,preview}], multi_select, allow_text, status, context, user_decision, created_at, decided_at}`

| kind | 選項 | 備註 |
| --- | --- | --- |
| `confirm_brief` | `approve`／`revise` | `revise` 必須帶 `text`，回到 #0 重整需求 |
| `select_mvp` | 研究建議的功能（`mvp-1`…），**多選** | 至少選 1 |
| `select_style` | 風格 id（`clean`…），單選 | `allow_text=false` |
| `trial` | `accept`／`revise`；3 輪驗收仍未過時多 `back_uiux`／`back_dev` | `revise` 必須帶 `text`，回到 MVP 範圍確認；`context`：`preview_url, poc_version, acceptance_verdict, acceptance_round, escalated` |

### 撤回決策（reopen）
已決定的把關點可以修改：流程回到該把關點重新等使用者決定，下游交接物標成過期（保留舊版可比對）。四種把關點都可撤回。
| 方法 路徑 | 說明 |
| --- | --- |
| `GET /projects/{id}/checkpoints/{cid}/reopen-preview` | **撤回前必須先給使用者看**：`{rerun_stages:[{stage,label,tasks,past_cost_usd}], estimated_cost_usd, will_mark_stale:[type…], budget, blocked_reason, note}`。預估＝這些階段上一次的實際花費；`blocked_reason` 非空代表預算用完不能撤回。**trial 把關點另有 `scenarios`**（其他把關點為 null）：`[{choice:"fix"｜"new_feature", label, tasks:[…], human_gates, estimated_cost_usd, estimated_seconds, never_run:[…], note}]`＝「要調整」兩種走法各自的任務、人工把關數、預估花費與機器耗時（上次成功的實際值）；實際走哪條由系統依回饋判斷 |
| `POST /projects/{id}/checkpoints/{cid}/reopen` | `{acknowledge_cost:true, reason?}` → 202。沒帶 `acknowledge_cost:true` → 422；預算用完／專案執行中／把關點未決或已作廢 → **409**（`detail` 寫明原因）。成功後專案回 `waiting`，停在新建的同類把關點（`reopened_from` 指向舊的） |
撤回後：舊把關點與其後的把關點 `superseded=true`；其後產出的交接物 `stale=true`（`GET /artifacts` 每筆帶 `stale`，快照 `stale_artifacts[]`＝最新版為過期的類型；交接物本身內容不變）。下游重跑後新版本號續編、不是 stale。SSE：`checkpoint_reopened {checkpoint_id,kind,reason,superseded_checkpoints[]}`、`artifact_stale {type,version}`（每個被標過期的版本一筆）。
內部機制：LangGraph SqliteSaver 歷史快照分叉（把關節點進入前的快照 id 存在 `checkpoints.lg_checkpoint_id`）。

### 交接物
| 方法 路徑 | 說明 |
| --- | --- |
| `GET /projects/{id}/artifacts` | 版本清單 `[{type,version,created_by,created_at}]` |
| `GET /projects/{id}/artifacts/{type}?version=N` | 最新版或指定版。`type`：`idea_brief｜research_report｜design_spec｜poc_build｜acceptance_report`；沒產出前 **404** |

每份都帶 `project_id, version, created_by, created_at`。`poc_build.version` 就是 POC 版本號；`acceptance_report.poc_version` 對應它。

### 其他
- `GET /projects/{id}/evidence/{path}`：驗收截圖檔。`acceptance_report.results[].evidence_screenshot` 若是本機檔，調度器存檔時會改寫成 `/api/projects/{id}/evidence/<相對路徑>`（前端接上 API base 即可顯示；來源目錄 `ACCEPTANCE_OUT_DIR`）
- `GET /projects/{id}/tasks`：Agent 執行紀錄（agent、task、stage、round、status、時間）
- `GET /projects/{id}/usage`：`{calls:[…], total:{prompt_tokens,completion_tokens,cost_usd}}`
- `GET /health`：`{ok, schema_version, mode}`；`mode`＝`live｜replay`（沒有 `mode` 視為 live）。`IDEA2POC_MODE=replay` 時所有寫入端點（新建專案、送訊息、把關決定、retry、reopen）回 **403** `{detail:{code:"replay_mode", message:"回放模式：…"}}`，reopen-preview 的 `blocked_reason` 寫明原因；讀取與 SSE 照常。

### 試用前告訴使用者：`checkpoint.context.trial_notes`（trial 把關點）
trial 把關點的 `context.trial_notes`（schema：`shared/schemas/models.py` 的 `TrialNotes`，`extra=forbid`，`version=1`），對應建立該把關點當時的 POC 版本：
`{version, usable:[Item], not_implemented:[Item], simulated:[Item], smoke:{works,total}|null}`；`Item={id, name, detail, source, page|null}`。`id` 穩定（feat-n／gap-n／smoke-n／sim-n），可當畫面 key。`source`：`feature`（①可試用）｜`vocabulary_gap`／`custom_gap`／`no_effect`／`error`／`dead_link`／`fake_page`（②尚未實作；fake_page＝巡檢發現的空殼頁面，頁面層級問題，不計入 smoke 的 works/total）｜`constraint`（需求書「POC 以模擬方式呈現：」）／`component`（voice_input／photo_capture／ai_result 元件，③模擬）。`smoke`＝功能巡檢「可用功能 works/total」，沒有巡檢資料時為 null（畫面就不要顯示可用率）。來源：①`poc_build.features_implemented` 扣掉②③已列的名稱；②POC 目錄 `poc_meta.json` 的 `vocabulary_gaps`＋驗收報告 `SMOKE-n` 條目（note 格式 `<outcome>｜<控制項名稱>｜<說明>`，outcome＝works／no_effect／error／dead_link／nav_only_action／fake_page；nav_only_action 計入 total、不算可用、不列入②）；③`idea_brief.constraints` 與設計規格元件。驗收報告的 `SMOKE-n` 不需要在需求書出現（contracts 放行）。deliverable.zip 的 README 有同樣三份清單（「試用前請知道」）。


**v2 補充（trial_notes.version=2）**
- `feedback`（`LastFeedback|null`）：上一次使用者回饋的處理結果＝`{n, quote, kind: fix|new_feature|unknown, targets:["uiux"|"dev"], summary, steps:[{agent: pm|uiux|dev, what, changed: bool|null}], deferred:[原話], repeated}`。`steps[0]` 是 PM 分流；之後 uiux 的 `changed` ＝設計規格頁面／元件是否真的有變、dev 的 `changed` ＝修正是否真的套用到程式（讀版本目錄 poc_meta.json 的 fix_patch_files）；`repeated`＝同樣的要求連續出現在多次回饋。沒回饋過就是 null。
- `not_implemented` 多一種 `source:"unmet_request"`：「使用者要求但這次沒有做到：<原話>」（同樣要求連續兩次出現，或 UIUX／開發的修正沒有改到東西）。
- `simulated` 多兩種 source：`mvp_flag`（MVP 選項標了「加分：前端 POC 做不到」）、`mechanism`（功能名稱碰到 PM scope 的硬體／推播／擴充功能／地圖／登入，或 AI／金流等元件模擬的能力）；這類功能不再出現在 `usable`。
- trial checkpoint 的 `context.no_progress`：`null` 或 `{rounds, criteria:[{id, description, owner}]}`；非 null 時 `question` 會是「自動修正沒有進展…請你決定下一步」。判斷在 graph：同一組驗收項目連續兩輪失敗且中間修正有套用（或 AI 工程師的 `state["acceptance"]["ineffective_fixes"]` 涵蓋所有失敗項目）→ 第一次改派另一方（dev→uiux／uiux→dev），改派後仍沒進展、兩方都有問題或已滿 3 輪 → 進 trial。

### 試用回饋分流（trial 選「要調整」）
`gate_trial`（revise）→ `triage_feedback`（`pm.triage`，lite 一次）→
- **fix**（現有功能壞了／缺了，能對應到現有頁面或已確認的 MVP）：不重選 MVP／風格。若 targets 含 uiux → `uiux_revise`，之後**頁面結構（頁面數／路由）有變 → `dev_rebuild`（task=build，依新規格重產）**，沒變 → `dev_fix`（patch）；targets 只有 dev → 直接 `dev_fix`；接著 `verify`（驗收退回循環與 3 輪上限不變）→ 再回到 trial。使用者原話放在 `state.feedback_for = {issues:[{criterion_id:"USER-FB", status:"fail", owner:"uiux"|"dev", note:<原話（對應：maps_to）>}], user_note:<原話>}`。
- **new_feature**：照舊走 `pm_mvp` → 選 MVP …（`state.user_feedback` 給 pm_mvp 讀）。
- 分類失敗／逾時／預算／輸出不合格：不卡住，退回 new_feature 路徑並在對話說明（失敗的 triage 任務仍留在 tasks）。
- `feedback_triage` 格式：`{kind, targets, summary, quote, items?:[{kind, targets, quote, maps_to, summary}]}`；有 fix 項目就 `kind=fix`（`targets`＝所有 fix 項目的聯集）。同一則回饋同時有 new_feature 項目時，這一輪只修 fix 的，並在對話列出未處理的新功能（`state.pending_new_features`）。
- SSE 新事件 `feedback_triaged {kind, targets, summary}`；PM 會發一則說明判斷的訊息（含「撤回這個決定」提示）。測試開關：`options.fake_triage`（`fix`｜`new_feature`，預設 new_feature）、`fake_triage_targets`、`fake_revise_add_page`（模擬頁面結構變動）。

## 3. 進度推送（SSE）

`GET /projects/{id}/events`（`text/event-stream`）。每筆 `id: <遞增整數>`、`event: <type>`、`data: <JSON>`。
斷線重連帶 `Last-Event-ID` header（或 `?last_event_id=`）會從該 id 之後重播，**從頭連就能拿到完整歷史**。

| event | data |
| --- | --- |
| `status` | `{status}` |
| `stage_changed` | `{stage, round}` |
| `agent_progress` | `{agent, task, message}`（Agent 的 `run(state, on_progress)` 有第二參數才會推，例如研究進度） |
| `agent_started` / `agent_finished` | `{agent, task, real?}`（`real=false` 表示仍是假資料） |
| `agent_failed` / `error` | `{agent?, task?, error}` |
| `message` | 一則 assistant 訊息（同 messages 的項目） |
| `artifact` | `{type, version}` → 前端再 GET 該交接物 |
| `checkpoint_created` | 完整 Checkpoint |
| `waiting` | `{type:"checkpoint", checkpoint_id, kind}`（等訊息時看快照 `waiting_for`） |
| `checkpoint_decided` | 完整 Checkpoint |
| `delivered` | `{preview_url, poc_version}` |

## 4. curl 範例（建立 → 交付）
```bash
B=http://127.0.0.1:8000/api
P=$(curl -s -X POST "$B/projects?wait=true" -H 'content-type: application/json' -d '{"idea":"大學生二手教科書交換平台"}' | jq -r .id)
curl -s -X POST "$B/projects/$P/messages?wait=true" -H 'content-type: application/json' -d '{"content":"同校大學生、兩者都要"}'
curl -s -X POST "$B/projects/$P/messages?wait=true" -H 'content-type: application/json' -d '{"content":"校內面交"}'
CID=$(curl -s $B/projects/$P | jq -r .pending_checkpoint.id)
curl -s -X POST "$B/projects/$P/checkpoints/$CID/decision?wait=true" -H 'content-type: application/json' -d '{"option_ids":["approve"]}'
# …select_mvp / select_style / trial 同理；完整版見 backend/demo.sh
```

## 5. Agent 介面（給 AI 工程師／UIUX／Dev B）

`run(state: dict) -> dict`。調度器找 `backend/agents/...` 的 `run`，**找不到才用假資料**（`backend/app/fakes/`），換好就自動生效。詳見 `backend/app/agent_interface.py`。

| 節點 | 模組（`run`） | 讀 | 寫 |
| --- | --- | --- | --- |
| #0 釐清 | `agents/pm/agent.py` | `idea, messages, pm.answers` | `pm.pending_questions[{id,text,options,allow_free_text}]`＋`awaiting_user=True`（調度器發問並暫停）；夠了就寫 `idea_brief`＋`awaiting_user=False` |
| #0 MVP 整理 | `agents/pm/mvp.py` | `research_report, user_feedback` | `mvp_candidates[{id,title,description}]`（＝把關 2 的選項） |
| #1 研究 | `agents/research/agent.py` | `idea_brief` | `research_report` |
| #2 UIUX | `agents/uiux/agent.py` | `task=design`：`idea_brief, research_report, selected_mvp`｜`finalize`：另有 `chosen_style`（**完整 StyleOption dict**）｜`revise`：`feedback_for.issues`（CriterionResult 列表，另可能有 `user_note`） | `design_spec`（design 時 `chosen_style=null`、附 `style_options`） |
| #3 開發 | `agents/dev/agent.py` | `task=build\|fix`、`design_spec, idea_brief, selected_mvp`、fix 時 `feedback_for.issues` | `poc_build` |
| #1 驗收 | `agents/research/acceptance.py` | `idea_brief, design_spec, poc_build, round` | `acceptance_report`（`round = state.round + 1`；fail 項要填 `owner: uiux\|dev`） |

規則：
- 交接物**只需填內容欄位**，`project_id/version/created_by/created_at` 由調度器蓋章；不符合 `shared/schemas` 會讓節點失敗（`status=failed`，修好後 `POST /retry`）。
- 要對使用者說話：`state["messages"].append({"role":"assistant","agent":"pm","content":"…"})`。**提問不必自己 append**，寫 `pending_questions` 即可。
- 退回流程：驗收 fail 且 `round<3` → 有任一 fail 的 `owner=="uiux"` 走 `uiux(revise) → dev(fix) → verify`，否則 `dev(fix) → verify`；`round>=3` 仍 fail → 把關 4 升級給使用者。
- LLM 用量：`from backend.app.usage import record_usage`，或 `common.llm.set_usage_sink(backend.app.usage.sink)`（啟動時自動嘗試註冊）→ 寫進 `llm_usage`。

## 6. 可靠性
- **產出驗證**：Agent 回傳後先過 `shared/schemas`，再過語意檢查（`backend/app/contracts.py`：提問 ≤3 題、驗收條件不可空、競品 ≥3 且痛點有來源、MVP/風格選項不可空、finalize 必須填 chosen_style、驗收須涵蓋所有條件／fail 要有 owner／verdict 與 results 一致／round 與 poc_version 正確）。**全部通過才存檔**；不合格 → 該 task `failed`（`tasks.error_kind=validation`）、專案 `status=failed`、`error` 列出所有問題、SSE `agent_failed`（含 `problems[]`）。修好後 `POST /retry`。
- **逾時**：每個 Agent 有時限（預設 pm 120s／uiux 300s／research、verify 600s／dev 900s；`IDEA2POC_AGENT_TIMEOUT` 全域或 `IDEA2POC_TIMEOUT_<PM_CLARIFY|PM_MVP|RESEARCH|UIUX|DEV|VERIFY>` 覆寫）。逾時 → `error_kind=timeout`，可 retry。
- **限速分類**：Agent 的錯誤若是 429／RateLimit／RESOURCE_EXHAUSTED／quota，`tasks.error_kind` 與 SSE `agent_failed.kind` 為 `rate_limit`（每分鐘限速，等一下重試即可），若是每日額度（訊息含 per day／PerDay，或 llm.py 的 `QuotaExceeded`）則為 `quota`（今天不會好，前端顯示「今日額度用完」並建議改開預錄）；服務端過載（Gemini 503，與額度無關，退避重試用完仍失敗）為 `unavailable`（前端顯示「雲端模型暫時過載，稍後重試或改開預錄」）；`IDEA2POC_TIMEOUT_SCALE` 可一次放大所有 Agent 逾時（免費額度的退避重試很慢時用）。
- **失敗訊息**：Agent 拋的例外訊息（例如 Dev B 的 build log）原樣放進 `error` 與 `agent_failed.error`。
- **預算**：`llm_usage` 加總 ≥ 上限就不再啟動新 Agent 任務（專案 `failed`、`error_kind=budget`、SSE `budget_exceeded {limit_usd,spent_usd,…}`）；達 80% 先推一次 `budget_warning`。上限：專案 `options.budget_usd` > 環境變數 `IDEA2POC_BUDGET_USD` > 預設 5。`GET /usage` 另回 `budget`。調高後 `POST /retry` 繼續。
- **重啟**：後端啟動時，上次還在 `running` 的專案會被標成 `failed`（error＝「後端重啟，執行被中斷…」），可 `POST /retry` 從中斷步驟續跑。
- 重複送出：訊息與把關決定都是原子 claim，重送不會重複推進流程。

## 7. 測試用開關與已知限制
- `options.fake_fail`（POST /projects）：故障注入（`kind`：`exception｜validation｜timeout｜rate_limit｜quota｜unavailable`；後兩者產生與真實相同的 `error_kind`，quota 的訊息含 per day／PerDay），見 `backend/app/faults.py`；`options.fake_rejections`：假驗收前 N 輪退回（預設 1）；`options.budget_usd`：專案預算。
- **已知限制**：Agent 逾時只是「放棄等待」，Python 無法強殺執行緒，逾時的 Agent 可能在背景跑完（結果丟棄、可能仍耗用 LLM 費用）。期末 Demo 可接受。
- 真 Agent 整合測試（slow，預設不跑）：`cd backend && uv run python -m pytest -m slow -q -s`（根目錄：`uv run --project backend python -m pytest -m slow -q -s`）（LLM_MOCK=1，真的 vite build＋Playwright 截圖；在子程序執行、環境隔離；內層測試 `backend/tests/real_agents_e2e.py`）。

## 8. Demo 保險：匯出／匯入與一鍵啟動
- **專案包** `.i2p.zip`：`manifest.json`（format／schema_version／每檔 sha256）＋ `db/*.jsonl`（project、messages、artifacts、tasks、checkpoints、llm_usage、events）＋ `poc/<vN>/`（原始碼＋dist，無 node_modules）＋ `evidence/`（驗收截圖）＋ `graph/`（LangGraph 快照，匯入後可撤回／續跑；`--no-graph` 可不帶）。不含 .env／環境變數／金鑰；llm_usage 只留 token、耗時、成本；打包後掃描疑似金鑰（`sk-`、`AIza`、`ghp_`、私鑰…），命中就中止。
- **安全（匯入視為不可信輸入）**：拒收絕對路徑、`..`、反斜線、symlink；項目數 ≤5000、解壓後總量 ≤50MB（以實際讀到的量為準，防 zip bomb）；每檔 sha256 必須符合 manifest、manifest 外多出的檔案整包拒收（422）。
- **指令**：`python -m backend.app.bundle export <id> -o x.i2p.zip [--no-graph]`｜`import a.zip b.zip [--force|--new-id]`｜`list`。預設保留原 project_id（已存在則略過）；`--new-id` 會改寫 id，且不帶 LangGraph 快照（只能展示）。匯入時 `preview_url` 的主機埠改成目前的預覽伺服器。
- **完整成果包（給人看的 ZIP，不是匯入用的專案包）**：`GET /projects/{id}/deliverable.zip`。外層資料夾 `idea2poc_<pid>/`：`README.md`（怎麼打開 POC、版本、驗收摘要）、`需求書.md`、`研究報告.md`、`驗收報告.md`（附 screenshots 相對連結）、`設計規格.json`、`poc/`（最新版原始碼＋`dist/`，不含 node_modules）、`screenshots/`（最新一輪驗收截圖，相同內容只放一份）。**有 POC 就能下載**（不必已交付）；回放模式可下載（只讀）。回應 `application/zip`，`Content-Disposition: attachment; filename="idea2poc_<pid>_poc-vN.zip"; filename*=UTF-8''…`（CORS 已 expose）。不可下載 → **409 `{detail:"中文說明"}`**（還沒有 POC／POC 檔案不見／疑似含金鑰）；專案不存在 404。不含 .env、金鑰、資料庫、llm_usage、流程快照，打包後掃描疑似金鑰。中文檔名有 UTF-8 旗標（macOS unzip、Finder 使用的 ditto 實測正常）。dist 用相對路徑，解壓後 `cd poc/dist && python3 -m http.server` 即可（直接雙擊 index.html 會因 file:// 限制而空白，README 有說明）。
- **API**：`GET /projects/{id}/export`（下載；專案執行中 409、疑似金鑰 409）、`POST /projects/import?force=&new_id=`（body＝zip 位元組，`Content-Type: application/zip`；回 `{project_id,status:imported|skipped,graph,…}`）。
- **預錄**：`python -m backend.app.demo_record --topic textbook|petsitting|coffee | --all | --idea "…" [--out x.i2p.zip] [--cooldown 60] [--force] [--resume <project_id>]`（自動走完所有把關後匯出，預設輸出到 `backend/demo_bundles/`）。`--all` 會跳過已是真 LLM 版的預錄檔、題目間等待 `--cooldown` 秒；被限速（429）或逾時自動退避後 `POST /retry` 續跑；每日額度用完則停下（exit 2）並保留專案，隔天 `--resume` 續錄。沒有金鑰加 `LLM_MOCK=1`——**目前 demo_bundles/ 內是 LLM_MOCK 預錄的佔位檔**（寵物、咖啡兩題的內容其實是 mock 的二手教科書資料），拿到金鑰後要用真 LLM 重錄。
- **一鍵啟動**：`./backend/demo_up.sh`（預覽伺服器 :4173、後端 :8000、前端 :5173，匯入 `backend/demo_bundles/*.i2p.zip`，用獨立 DB `backend/data/demo.db`）。`MODE=replay`（預設，不呼叫模型）｜`MODE=live`（可現場新建、撤回；`LLM_MOCK=1` 可離線）。`PORT`、`FRONT_PORT`、`POC_PREVIEW_PORT` 可改埠，`NO_FRONTEND=1` 只起後端；Ctrl-C 只收自己啟動的行程。

## 9. DB（SQLite，`backend/data/app.db`，`IDEA2POC_DB` 可改）
`projects`、`messages`、`artifacts(project_id,type,version,data JSON)`、`tasks`、`checkpoints`、`llm_usage`、`events`（SSE 來源）。LangGraph 狀態另存 `app.db.langgraph`（重啟後可續跑）。

### v3 補充：`trial_notes.unmet_criteria`（還沒通過的驗收條件）

驗收整體 verdict 不是 `pass` 時（不論是三輪用完或 `no_progress`），`checkpoint.context.trial_notes.unmet_criteria` 帶清單；verdict=pass 為 `[]`。
`no_progress.criteria` 是同一批資料的子集（舊欄位保留）。畫面請放在試用卡最上面：`fail` 用紅框、`unknown` 用另一種顏色（例如琥珀）。

```
unmet_criteria: [{
  id: "AC-2",                       // 需求書編號（不含 SMOKE-*，巡檢問題仍在 not_implemented）
  description: "需求書的驗收條件描述",
  status: "fail" | "unknown",       // fail＝未通過；unknown＝無法判定（要你親自確認）
  owner: "uiux" | "dev" | null,     // uiux＝介面問題、dev＝功能問題；unknown 為 null
  reason: "白話原因（取自驗收 note；空的時候有預設文字）",
  evidence_screenshot: "…" | null
}]   // 排序：先 fail、後 unknown，各依編號
```

ZIP 的 README「試用前請知道」最上方也有「還沒通過的驗收條件」。`TrialNotes.version` 升為 3。

### `feedback_for.keep_passing`（給 UIUX／Dev 的修正限制）

驗收退回、改派、使用者 back_uiux／back_dev、回饋分流為 fix 時，`state["feedback_for"]` 另帶 `keep_passing: [{id, description, evidence_screenshot}]`
＝最近一輪驗收已通過的需求驗收條件（不含 SMOKE-*）。修正時不可改壞這些條件。上一輪完整驗收結果也一直在 `state["acceptance_report"]`。
