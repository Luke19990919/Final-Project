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
**外殼用的派生欄位（不入庫，`GET /projects` 每筆也有；向下相容）**：`mode`（目前固定 `"0to1"`）、`status_label`（一句完整小字，例「0→1・等你選方案」「0→1・已結案」「0→1・研究中」）、`pending_action`（`null` 或 `{type:"answer"|"decide", kind, label:"等你回答"|"等你決定", short, question, checkpoint_id|null, index|null, total|null}`；answer＝#0 在等回答，`index/total`＝第幾題／共幾題；decide＝`pending_checkpoint`，`kind`＝checkpoint kind）。右上「繼續『xxx』」膠囊＝清單裡第一個 `pending_action != null` 的專案，文字用 `short`。對照表與所有 `short` 見 `docs/ProdVigator_9步對照表.md` §3。

### 對話（#0 一問一答）
| 方法 路徑 | 說明 |
| --- | --- |
| `GET /projects/{id}/messages` | `[{id,role:user\|assistant,agent,content,meta,created_at}]`。#0 的提問訊息 `meta.questions=[{id,text,options[],allow_free_text}]`，前端可畫成選項按鈕 |
| `POST /projects/{id}/messages` | `{content, answers?:{question_id:text}}` → 202。只有 `waiting_for.type=="message"` 才收，否則 **409** |
| （略過）`answers` 的值是 `"__skip__"` | 該題＝「還沒說」，**不是答案**：不會出現在 `pm.answers`，改放 `pm.skipped=[{id,text}]`；使用者訊息 `meta.skipped=[qid]`；全部略過時 `content` 可為空字串（存成「（略過）」）且流程照常往下走。#0 可以先假設，但要把該欄位標 `field_sources[…]="ai_guess"`，不得再問同一題 |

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
| `select_pain` | 研究報告的痛點（`pain-1`…），**多選**，`allow_text=true`；`research` 之後、`select_mvp` 之前（第 3 步） | 至少選 1（畫面預設全勾，`context.default_selected`）。**預設開**（新介面 `#/` 與舊介面 `#/classic` 都會顯示這一關）：建立專案 `options.pain_gate=false` 或環境變數 `IDEA2POC_PAIN_GATE=0` 可關（測試的 conftest 預設設成 0）。`context.pain_points[]`＝`{id, summary, evidence_count, by_source:{爬蟲,搜尋,AI推測}, quotes:[{quote,url|null,source_type}], frequency_estimate, frequency_label:"AI 估計"}`：`evidence_count`／`by_source` 是程式數的真實引用；`frequency_estimate` 是模型估的，畫面一律標「AI 估計」，不要當「N 則貼文」。決定後 `state.selected_pain_points`（摘要陣列）、`state.selected_pain_ids`（`["pain-2",…]`，順序＝`research_report.pain_points`、從 1 起，對 `MvpSuggestion.pain_refs`）與 `state.pain_note`（文字）給 `pm_mvp` 讀 |
| `debate_decide` | 第 4 步：`focus-<persona_id>`（先服務誰，可複選，`preview.group:"focus"`）、`hyp-N`（要排進驗證的假設，`preview.group:"hypothesis"`）、`skip`（略過驗證，**不能和其他選項併選**），**多選**，`allow_text=true`；`research` 之後（有選痛點則在其後）、`select_mvp` 之前 | **預設關**：建立專案 `options.validation:"on"`（或環境變數 `IDEA2POC_VALIDATION=1`）才會有第 4～6 步。`context`＝`{artifact:"persona_debate", source:"ai_simulated", disclaimer, personas[], questions[], hypotheses[]}`。**畫面一律標「AI 模擬，不是真人」**（`disclaimer` 由程式寫死，模型不能改；`personas[].is_synthetic` 固定 true；`grounded_in` 只留研究報告裡真的有的引用，沒有就空陣列；`pro_turns`／`con_turns` 由程式從 `turns` 算；`stance_before/after` 是模型估的，標「AI 估計」）。決定後 `state.debate_choice={focus,hypotheses[],note}`；選 `skip` → `state.validation="skipped"`，直接進 `select_mvp` |
| `expert_decide` | 第 5 步：`export`（複製／下載題目）、`interview`（label「用訪談補資料（下一步直接進行訪談）」，仍是決定，下一步卡片上有「進行訪談」）、`skip`，單選 | `context`＝`{artifact:"gap_questionnaire", matrix, opportunities[], gaps[], questions[], delivery, competitor_meta[], questionnaire_url, interview_url}`。`matrix.cells[競品][功能]` ∈ has｜partial｜none｜unknown，由程式從研究報告組（模型沒提到＝`unknown`，不是 `none`）；`opportunities[].evidence_count` 程式數的；`invites` 一定是空陣列（本機沒有寄出功能，`delivery.mode:"copy"`，畫面寫「複製或下載後自己寄出」）；`competitor_meta[].ai_inferred=true`＝沒有網址、來源是 AI 推測。選 `skip` → 直接進 `select_mvp`；選 export／interview **不會**自動等回覆，流程進第 6 步等使用者補資料 |
| `evidence` | 第 6 步：`adopt`（採納目前的真人資料結論）、`interview`（進行訪談，**開頁面，不是決定**，見下）、`skip`，單選 | `context`＝`{artifact:"evidence_report", empty, counts{files,respondents,verified,pending}, evidence_url, max_bytes, allowed_types, empty_text, interview_page_url}`。`interview` 選項的 `preview={group:"interview", action:"open_page"}`：前端按下去**只開訪談頁、不要送 decision**（誤送回 422「進行訪談要先到訪談頁完成，之後再選採納或略過」，卡不會被吃掉）。**沒有審核通過（verified）的證言時，決定 `adopt` 回 409**（「還沒有審核通過的真人資料…」）；畫面在 `counts.verified==0` 時把採納按鈕停用。`empty:true` 顯示 `empty_text`。資料在等待期間由下面的 `/real-evidence` 端點更新，畫面請重新 GET，不要靠 `context` |
| `select_mvp` | 研究建議的功能（`mvp-1`…），**多選** | 至少選 1 |
| `select_style` | 風格 id（`clean`…），單選 | `allow_text=true`（選風格＋可選的一句「調整」，例如「字再大一點」）。決定後 `state.chosen_style`、`state.style_note`（沒寫就空字串）；對話會說「你選了「X」，並要求調整：…」；**不會**重跑風格提案、也沒有多一個關卡，UIUX finalize 讀 `style_note`。`context.style_previews`（選配，預設關：`options.style_previews=true` 或 `IDEA2POC_STYLE_PREVIEWS=1` 才建，要真的建置＋截圖所以慢；放背景執行，最多等 60 秒（`STYLE_PREVIEWS_TIMEOUT`），超時或失敗就照常出提案、每個提案 `error:"這個提案還沒有實際截圖"`、`screens:[]`，不擋流程）＝`{風格id:{preview_url, screens:[{route,name,image_url}], metrics:{contrast,button_contrast,body_px}, error|null}}`；`error` 非 null 的提案卡片就顯示那句 `error`（「這個提案還沒有實際截圖」或建置失敗的原因），仍可選，`metrics` 缺的鍵＝算不出來，不顯示 |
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
- **驗收結果的原因類別**（`acceptance_report`）：`results[].cause`＝沒通過（`fail`／`unknown`）那項的原因，`poc｜tool｜ai_unavailable｜template_limit`（POC 本身有問題｜驗收工具自己的錯，例如計畫網址不對、404｜AI 暫時不能用｜基礎模板做不到）；通過項一律 `null`。`cause_counts`＝`{poc, tool, ai_unavailable, template_limit}` 四個鍵一定都有，**程式照 results 重算**（不信模型填的），`cause` 為 null 的沒通過項算 `poc`。**舊資料沒有這兩欄**（`cause` 讀起來是 null、`cause_counts` 是 `{}`）：畫面請當成全部 `poc`。`verdict` 不變。**只有 `poc` 類會進自動修正迴圈與「沒有進展」判斷**（`_decide_after_verify`）；沒通過的全是其他類別時不派 dev／uiux 修，直接進試用把關點。目前 #1 驗收會把非 poc 類的項目標成 `status=unknown`（`owner` 清空、`cause` 保留），所以「fail」的數字只會是 poc 類；全是非 poc 類時整份 `verdict` 是 `unknown`（不是 `fail`），試用卡不會顯示「自動驗收未通過」的升級樣式。試用卡的 `trial_notes.unmet_criteria` 仍列出全部沒過的項目。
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
- **付費額度（billing）**：Claude 帳戶預付額度（credit）用完（llm.py 的 `CreditExhausted`，`error_kind="billing"`）→ `kind="billing"`，`retryable=false`，白話「Claude 帳戶的預付額度用完了，要先到 Anthropic Console 加值，重試才有用」；前端請當成「要加值」顯示，不要建議重試。**限速分類**：Agent 的錯誤若是 429／RateLimit／RESOURCE_EXHAUSTED／quota，`tasks.error_kind` 與 SSE `agent_failed.kind` 為 `rate_limit`（每分鐘限速，等一下重試即可），若是每日額度（訊息含 per day／PerDay，或 llm.py 的 `QuotaExceeded`）則為 `quota`（今天不會好，前端顯示「今日額度用完」並建議改開預錄）；服務端過載（Gemini 503，與額度無關，退避重試用完仍失敗）為 `unavailable`（前端顯示「雲端模型暫時過載，稍後重試或改開預錄」）；`IDEA2POC_TIMEOUT_SCALE` 可一次放大所有 Agent 逾時（免費額度的退避重試很慢時用）。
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

### 把關點的「選項＋補充文字」（不會再被丟掉）

- `confirm_brief`：按 `approve` 但 `text` 非空白＝視同要求修改：PM 依補充改需求書，再出一張新的 `confirm_brief`；新卡的 `question` 開頭是「你的補充已經加進需求書，請再確認一次」，`context.revision = {text, source: "approve_with_text"|"revise"}`（沒有修改過為 `null`）。
- `select_mvp`：`text` 非空白時，selected_mvp 多一筆 `{id:"user-note", title:"使用者補充：…", description:text, user_note:true}`，UIUX／Dev／triage 讀 selected_mvp 就看得到。
- `trial`：按 `accept` 但 `text` 非空白＝當成 `revise`（調整要求）交給分流；PM 會在對話裡說明，之後再單純按接受（不寫文字）才交付。
- `select_style`：`allow_text=true`；文字記成 `state.style_note` 並在對話說一句，finalize 套用時一併考慮；不重跑風格提案。
- 把關點套用決定時說的話會立刻存成對話訊息（`graph._say`）。

### 第 2 步：需求草稿、略過、就照這樣開始、選項說明（v0.2 補充）
- **草稿表格**（`rows` 格式只有一種）：`{"rows":[{field,label,value|null,source:"user"|"ai_guess"|null,editable}], "missing":n}`。`value=null`＝「還沒說」；`source=null`＝不知道來源，畫面**不貼標籤**（不要猜成 AI 推測）。9 列固定順序：想解決的問題(`pain_points`)、目標客群(`target_users`)、現有替代方案(`alternative`)、需求假設(`demand`)、商業假設(`business`)、研究方法(`research_method`)、判定條件(`decision_rule`)、必要功能(`must_have`)、限制與假設(`constraints`)。問答期間由 #0 放在提問訊息 `meta.draft`；需求書產生後（confirm_brief 待決）程式組好放 `checkpoint.context.draft`（`backend/app/brief_draft.py`）。
- **判定條件**用 `assumptions` 裡 `kind="decision_rule"` 的文字，**不是** `acceptance_criteria`（AC 是 POC 驗收用的，另外在「必要功能」那列旁邊顯示條數即可）。
- `IdeaBrief` 新增選填：`field_sources:{欄位名:"user"|"ai_guess"}`、`assumptions:[{id,kind:"alternative"|"demand"|"business"|"research_method"|"decision_rule",text,source:"user"|"ai_guess"}]`。舊需求書沒有這兩欄照常。
- **略過**：`answers` 值 `"__skip__"`（見上）。**「就照這樣開始」**（問答期間）：`POST /messages {content:"", answers:{<目前每一題>:"__skip__"}, start_now:true}`——#0 不再追問，缺的先假設並標 `ai_guess`，直接出需求書（接著出現 confirm_brief 卡，再按一次「確認」）。
- **選項說明**：`messages.meta.questions[].options` 每項可以是字串（舊）或 `{label, desc}`（新，desc 是第二行說明）；前端一律當 `{label, desc}` 讀（字串＝label、desc 空）。`questions[].field`（選填）＝這題在補哪一欄（`pain_points`／`target_users`／`alternative`／`demand`…），草稿表格據此亮起那一列。
- **專案短名稱**：快照與清單多 `short_title`＝需求書 `title`（還沒有需求書就退回 `title`＝使用者原句截斷）。

### 第 4～6 步：驗證（`options.validation:"on"`）
流程：`research → [select_pain] → persona_debate → debate_decide → gap_analysis → expert_decide → evidence → pm_mvp → select_mvp → …`。預設關（舊流程、預錄包都不變）；`select_mvp` 的 `context.concept_url` 是概念書端點。Persona 辯論呼叫 1 次模型，缺口分析＋問卷 1 次，擷取證言每個檔案 1 次。新交接物（`GET /projects/{id}/artifacts/<type>`，Schema 在 `shared/schemas/`）：`persona_debate`、`gap_questionnaire`、`evidence_report`。
- `GET /api/projects/{id}/questionnaire.md`（`text/markdown`）、`GET /api/projects/{id}/interview-outline.md`：可複製／下載的題目，開頭註明「AI 草擬、不會寄出」。還沒有缺口分析 → 404。
- **真人資料**（路徑是 `/real-evidence`，因為 `/evidence/…` 已經是驗收截圖；回放模式的寫入一律 403）：
  - `GET /api/projects/{id}/real-evidence` → `EvidenceReport{files[], testimonies[], findings[], counts{files,respondents,verified,pending}, empty, dropped, extract_status:"idle"|"running"|"error", extract_error}`；沒有資料時 `empty:true`（200，不是 404）。`counts`、`respondent_count`、`status` 全由程式算（驗證過的證言數、不同受訪者數）。
  - `POST /api/projects/{id}/real-evidence/files`，**JSON** `{name, text, consent_scope, reviewer?, respondent_label?}`（沒有用 multipart：前端把檔案讀成文字送出）。只收 `.txt/.md/.csv`、≤ 1 MB（413）；音訊／影片／圖片／PDF／docx 回 **415**「請先轉成逐字稿文字檔」；`consent_scope` 必填（422）。回 `EvidenceFile`。
  - **訪談頁**（第 6 步「進行訪談」；題目就是 `/interview-outline.md` 那一份，沒有缺口分析 → 404）：
    - `GET /api/projects/{id}/interview` → `{title, hypotheses:[{text, needs}], questions:[{id:"q1", text, helps_with}], consent_suggestions:[…], sessions:[{file_id, respondent_label, at, answered, total}], evidence_url, counts}`。`consent_suggestions` 只是預填用的建議字，使用者要自己確認同意範圍。
    - `POST /api/projects/{id}/interview/sessions`，JSON `{respondent_label, consent_scope, reviewer?, answers:[{question_id, answer, input:"text"|"voice"}], notes?}`。回 `EvidenceFile`（`source:"interview_form"`，檔名 `interview-<代號>.txt`），之後擷取、審核流程和上傳的檔完全一樣（`POST …/extract`、`…/testimonies/{tid}/review`；擷取會花模型呼叫，由使用者按，後端不自動觸發）。先驗證再寫檔，不合格什麼都不留：代號必填且 ≤40 字、`consent_scope` 必填、至少一題有回答、題號要存在且不重複、`input` 只能 text／voice（422）；逐字稿 >1 MB 回 413。空白回答不收。沒有後端草稿（前端自己暫存）。
    - 逐字稿格式（每個回答固定一行，換行轉空白，原文行號穩定；回答照使用者原話，不改寫）：`訪談逐字稿｜受訪者：A01｜同意範圍：…`、空行、每題 `訪談者問（Q1）：題目` ＋ `受訪者答：回答`；語音來的是 `受訪者答（語音轉文字，可能有錯字）：回答`；有備註則最後 `訪談者備註：…`。**證言只能引用「受訪者答」的內容**（題目、備註、標頭不是證言；假擷取已照做，真擷取由 AI 工程師的 prompt 負責）。
  - `DELETE …/real-evidence/files/{fid}`（連同它的證言）；`GET …/real-evidence/files/{fid}/raw?line=N`（回查：回第 N 行前後各 2 行 `{from, lines:[{n,text}]}`；不給 line 回全文）。
  - `POST …/real-evidence/extract` → 202，背景擷取（每檔 1 次模型呼叫），進度看 `extract_status`。**模型回的每句 `quote` 必須是原檔的子字串（程式比對），找不到的丟棄並累加 `dropped`；`locator{line_start,line_end}` 由程式填**；擷取出來的證言全是 `review_status:"pending"`。
  - `POST …/real-evidence/testimonies/{tid}/review` `{review_status:"verified"|"rejected"}`：使用者逐則審核；`rejected` 的證言不算進結論。結論（`findings[]`）要**全部證言都 verified** 才是 `verified`，否則 `pending_review`；沒有證言＝`unverified`。
- **一面倒提醒（程式判斷，畫面必須顯示，不能看起來像共識）**：`persona_debate.questions[].one_sided`＋`one_sided_note`（最後一輪沒有任何人反對或保留時＝「這次模擬沒有出現反對意見，不代表真人也同意」）；`evidence_report.one_sided`＋`one_sided_note`（有結論且全是支持時＝「這次擷取到的結論都是支持的；AI 可能漏掉反對或保留的話，請對照原文檢查」）。
- 透明檢查欄位（選填，可不顯示或放在「看細節」）：`persona_debate.dropped[]`、`evidence_report.dropped[]`＝被程式擋掉的發言／假設／引述 `{kind,text,reason}`（例如統計數字、原檔找不到的引述）；`gap_questionnaire.matrix.cell_basis`＝每格依據的研究原文（與 `cells` 同形狀，可當 tooltip；`none` 一定要有否定字的依據，否則降為 `partial`）。
- 送到雲端模型前，上傳畫面要先告知「這份逐字稿會送到雲端模型整理」（PM 規則，由前端顯示）；擷取每約 1 萬字 1 次呼叫。
- 概念書：沒有審核通過的真人資料時 `unverified[]` 一定有 `no_human_evidence`；`persona_debate` 有資料時 audience 的 persona 項目 `source:"ai_simulated"`。

### POC 動態句語音：預覽伺服器 `POST /_tts`（Dev B 已實作：`pocrt/ttsd.py`、`preview.py`）
不在後端 8000，而在預覽伺服器（與 POC 同源，免 CORS）。請求 `{"text": str, "lang": "zh"|"nan"}`（text ≤ 300 字；格式不對回 400）。
- 成功 → `200 audio/wav`，標頭 `X-Tts-Cache: hit|miss`、`X-Tts-Engine: breeze2|guahang`；台語另有 `X-Tts-As-Is`（照原字唸的專有名詞，url 編碼、逗號分隔）。
- 引擎沒裝／失敗／逾時 → **仍回 `200 application/json {"ok":false,"fallback":"browser"|"none","why":"…"}`**（不用 4xx／5xx：瀏覽器會把失敗請求記成 console 錯誤，驗收會誤判成缺陷）。頁面看 `Content-Type` 區分：`audio/wav`＝音檔、`application/json`＝退回。`zh` 的 fallback 是 `"browser"`（瀏覽器內建朗讀）、`nan` 是 `"none"`（不唸；頁面改念國語並顯示「台語語音尚未支援，先用國語念」）。
- 快取：`<versions>/.tts-cache/<sha256(text|lang|engine)>.wav`（`poc-runtime/versions/.tts-cache/`，已被 git 忽略；`engine` 含引擎、版本與尾端靜音設定）。國語 Breeze2、台語外行（Guā-hâng）。
- `poc_meta.json` 的 `speech.seconds`＝預錄（國語＋台語）總耗時。`ai_result` 有 speak 的回覆缺台語版（`text_nan`）而 POC 開了 `lang_switch` 時，`known_limitations` 會多一行說明。
- **ZIP 離線版沒有這個端點**（頁面偵測不到端點就退回原本做法，`file://` 不會發請求）：預錄句仍可唸，動態句退回瀏覽器朗讀或不唸；成果包 README 已照實說明。
- 實測（Dev B）：第一句含載入，國語 0.7～0.8 秒、台語 4.3～5.5 秒；暖機後每句國語 0.4～0.8 秒、台語 0.17～0.27 秒；常駐記憶體國語約 350 MB、台語約 650 MB，閒置 15 分鐘釋放。開了 `lang_switch` 的 POC 頁面載入時會背景暖機。

### 需求草稿的逐項來源：`IdeaBrief.ai_items`
`ai_items: {欄位名: [AI 自己補、使用者沒說過的項目]}`（選填，預設空）。一欄裡只要有一項是 AI 補的，`field_sources[欄位]` 整欄就是 `ai_guess`；`ai_items` 再逐項標示。草稿（`meta.draft`／`context.draft`）的列多一個選填 `ai_items:[…]`（只有這一列有 AI 補的項目時才有，該列 `source` 一定是 `ai_guess`）；畫面可把這幾項標成「AI 補的」，其餘照 value 顯示，不認得就忽略。

### 複選（第 2 步問答、第 4 步先服務誰）
- `ChatQuestion.multi: bool`（預設 false）：true＝這題可以複選，前端畫勾選。第 8 步選風格、第 9 步試用決定維持單選（一次只 build 一個原型）。
- `POST /projects/{id}/messages` 的 `answers` 值可以是**字串**（單選或自由文字）或 **字串清單**（複選：選項文字，清單裡可以混使用者自己打的字）。空清單＝略過。後端存成：`pm.answers[qid]`＝清單用「、」串成的字串（舊 Agent 照讀）、`pm.answers_multi[qid]`＝原始清單、`pm.skipped`＝略過的題；使用者訊息 `meta.answers_multi` 也有。舊格式（全是字串）照常。
- `debate_decide` 的 `focus-<persona_id>` 可以多選（和 `hyp-N` 一起）；`skip` 仍不能和其他併選。決定後 `state.debate_choice={focus（第一個，相容）, focus_ids[], hypotheses[]（artifact 的假設 id，如 "H1"）, note}`。

### 第 7 步概念書：`GET /api/projects/{id}/concept`（唯讀、即時組、0 次 LLM）
需求書還沒產生 → **404**。回傳：
```json
{"version":1,"project_id":"prj_…",
 "built_from":{"brief_version":1,"research_version":1,"mvp_selected":["刊登書籍"]|null,"persona_debate_version":null,"evidence_version":null},
 "five_w1h":[{"key":"who|when|where|what|why|how","text":str|null,"source":…}],
 "sections":[{"id":"one_liner|audience|value|feasibility|roadmap|mvp|risks","title":"…","status":"ready|partial|unverified|not_generated",
              "items":[{"label","text","source":"user|research|ai_guess|ai_simulated|human_verified|null","kind?","group?"}]}],
 "unverified":[{"text","reason":"ai_guess|no_human_evidence|open_question|simulated"}],
 "stats":{"items":n,"user":n,"research":n,"ai_guess":n,"ai_simulated":n,"human_verified":n,"unknown_source":n}}
```
- `sections` 固定 7 段、固定順序（設計取捨清單不產生）；`feasibility`、`risks` 本專案**不產生**（要多一次模型呼叫）→ `status:"not_generated"`、`items:[]`，前端畫「這一段這次沒有產生」。`audience` 沒有 persona_debate 時只有 target_users 文字（`partial`）；有的話多 personas，`source:"ai_simulated"`（畫面要標「AI 模擬，不是真人」）。
- `five_w1h` 的 `text:null`（需求書沒有 when／where）＝「還沒驗證」，不得填預設字。`source:null`＝不知道來源，不貼標籤。
- item 的 `kind`／`group`：`value` 段 `kind:"statement"|"highlight"`；`mvp` 段 `kind:"do"|"dont"|"ac"`（做什麼／明確不做／驗收條件）；`roadmap` 段 `group:"must"|"should"|"could"`（＝`mvp_suggestions.priority`）。還沒選 MVP 時 `mvp` 段是研究報告的建議（`text:"研究報告建議（還沒選）"`、`status:"partial"`）。
- `unverified`＝「還沒驗證的地方」：AI 先假設的欄位／假設、沒有真實引用的痛點、`open_questions`、模擬的內容、以及（沒有真人資料時一定有一筆）`no_human_evidence`。
- `stats` 只是各 `source` 的筆數（程式數的），畫面上「N/M 項有證據」只能用這些數字算，不得另寫數字。

### 第 9 步：`trial_notes.by_feature`（`TrialNotes.version=4`）與 `GET /projects/{id}/poc/controls`
- `trial_notes.by_feature: [{feature, pages:[畫面名稱], routes:[…], status:"works"|"screen_only"|"demo_data"|"no_screen", note, checked}]`：每個 MVP 功能一列（用已選的 MVP；沒有就用需求書必做功能）。畫面對應＝`design_spec.pages[].maps_to_feature`；狀態同一功能多種狀況取最差：`no_screen`（沒有任何畫面對應）＞`screen_only`（只有畫面：功能清單說還不能操作，或那頁有按鈕按了沒反應／出錯，或畫面上沒有可操作的地方）＞`demo_data`（用示範資料代替：在「模擬」清單裡）＞`works`（點得動）。`checked=true`＝有巡檢控制項資料（`audit_controls`）支持；false＝只是依可用功能清單判斷，畫面不要宣稱「已逐一檢查」。「6 項 4 項點得動」＝前端數 `status=="works"`。
- `GET /api/projects/{id}/poc/controls?version=N`（預設最新版）→ `{available, version, controls:[{route,label,to_route,outcome,kind,testid,detail}], summary:{usable,total,skipped,truncated,fake_feature_pages}|null}`；`available:false`（200）＝這一版沒有巡檢資料。資料來源：驗收（#1）把巡檢完整結果放在 `state["acceptance"]["audit_result"]`，graph 在 verify 之後呼叫 Dev B 的 `pocrt.audit.save_audit` 存進 `poc_meta.json`（`audit_controls`／`audit_summary`），之後讀檔不重跑巡檢。**目前 #1 還沒有放 `audit_result`**（需要 AI 工程師在 `_smoke` 成功時加一行 `acc["audit_result"] = res`），在那之前 `available` 一律 false、`by_feature` 的 `checked` 一律 false。

### 系統補上的元件（`added_by:"system"`）
`design_spec.pages[].components[]` 的 dict 元件若帶 `"added_by":"system"`（#2 本地補救補上、模型沒有產出），`trial_notes.simulated` 會多一項：`name` 例「AI 對話元件（由系統補上）」、`source:"component"`、`detail:"這個 AI 對話元件由系統補上（模型沒有產出）"`；試用卡與 ZIP README 的「以模擬方式呈現」是同一份資料，所以說法一致。不影響 `usable`／`smoke`（可用功能 N/M）。DesignSpec schema 沒變（元件是自由格式 dict）。

### 試用回饋的新功能 → 驗收條件（`AcceptanceCriterion.source="feedback"`）

使用者試用後提的新功能（分流 kind=new_feature）被選進 MVP（候選 id `mvp-new-N`）時，程式（`graph._feedback_acs`）為每一項補 1 條 AC 並存成**新版 idea_brief**（版本 +1），沒有模型呼叫：
`{id: "AC-<下一號>", description（agents/pm/feedback_acs.criterion_for 產生，原話不放進「」）, type, maps_to_feature: 原話前 40 字, source: "feedback"}`；`must_have` 也加一筆；對話裡 PM 會說「已經寫進需求書的驗收條件（AC-n）」。
`AcceptanceCriterion.source`：`"feedback"`｜`null`（新欄位，向下相容）。

## 主題個性 token 與新元件欄位（視覺差異度）

`chosen_style.tokens`／`StyleOption.tokens` 仍是自由 dict，以下鍵全為**選填**，沒給就維持預設外觀，舊資料照常能讀；不認得的值 Dev B 略過並寫警告，不會讓 build 失敗。

| 鍵 | 值 |
|---|---|
| `card_style` | `outline`（預設）｜`flat`｜`raised`｜`bold` |
| `density` | `cozy`（預設，`comfortable` 同義）｜`compact`｜`roomy` |
| `header` | `bar`（預設）｜`solid`｜`glass`｜`minimal` |
| `button_shape` | `rounded`（預設）｜`pill`｜`square` |
| `font_heading` | CSS font-family 值 |
| `shadow` | CSS box-shadow 值（沒有 `card_style` 時套在卡片） |
| `font_size` | 14～32px |

`Page.components` 的元件本來就是自由 dict，新元件／屬性不需改 schema（格式以 `design/prodvigator_0to1/SPEC.md` 為準）：`threshold_alert`、`card_grid`／`list` 的 `tone`／`icon`、欄位的 `derive`／`takes_rest`／`item_keywords`。`layout` 沒有新欄位。

### 證據擷取的漏抽提醒（第 6 步）
`EvidenceFile.lines`：原文行數（與原文檢視器行號同一套；舊資料為 0＝不知道）。`EvidenceReport.recall_note`：「這次擷取 N 段，AI 可能漏掉，原文共 M 行：請回頭對照原文」，程式算；N＝AI 擷取的證詞數（不論審核狀態），M＝各檔 `lines` 加總（沒有就省略行數、不編數字），多檔加「（K 個檔案）」，沒有檔案為 null。

### 需求書品質提醒 `quality_warnings`
`IdeaBrief.quality_warnings: list[str] = []`（選填，舊資料為空）：#0 自查後仍存在的品質問題，一條一句白話。把關 1 的 `context.draft.quality_warnings` 和 `GET /concept` 的 `quality_warnings` 都原樣帶出（去掉空字串）；沒有就是空陣列，畫面不要顯示。

## build 前查資料（ai_lookup）

POC 執行時不連網，所以「AI 去網路查資料自動填入」改成 **build 前查好**。流程：`uiux_finalize →（spec 有 lookup_plan 才進）lookup → dev_build`。

**1. spec（UIUX 寫）** `DesignSpec.lookup_plan: [{id, domain?, subjects:[名稱], topics:[{key,label}]}]`；元件 `{type:"ai_lookup", plan_id}`。`subject_field`（選填）＝表單裡讓使用者填名稱的欄位名稱，元件用它的值去比對 `subjects`／`aliases`；`subjects` 去重、最多 5 個；`topics` 最多 6 個；`topics[].key` **必須等於表單要填的欄位名稱**（例「副作用」），按鈕才知道填哪一格；`domain` 可填 `medical｜food｜price｜spec｜place｜general`：只有 `medical`（含寵物）用「僅供參考，請以醫師、藥師、獸醫師等專業人員說明為準」，其他為「資料是建置時從網路查得，可能已過時，請以官方來源為準」；沒填時才用 topics 的字猜（含藥、副作用、禁忌…猜醫療）。寵物疫苗等也寫 `medical`。

**2. 資料 `lookup_data`**（交接物，GET /artifacts 與 state 都有；`LookupData`）
`{status: ok|partial|off|offline|failed, searched_at, items:[{plan_id, subject, aliases:[], topics:{<key>:{found, text, sources:[{url,title,retrieved_at}]}}}], not_found:[名稱], disclaimer, note, searches}`
- 程式強制的誠實規則：沒有 http(s) url＋日期的 topic 一律 `found:false`、`text:""`；`not_found`（一個主題都沒查到的名稱）、`status`、`disclaimer` 全由程式算，不信模型。
- `disclaimer` 固定：醫療類（含寵物）「僅供參考，請以醫師、藥師、獸醫師等專業人員說明為準」，其他「資料是建置時從網路查得，可能已過時，請以官方來源為準」；元件照抄。`sources[]` 另有選填 `site`（來源名稱，例「食藥署」「品牌官網」）和 `kind`（official｜professional｜brand｜market｜other），畫面可顯示。
- `off`＝`options.lookup=off` 或 `IDEA2POC_LOOKUP=0`（預設開）；`offline`＝沒網路／沒有搜尋工具（LLM_MOCK 的假 Agent 就是這個，不編資料）；`failed`＝搜尋失敗或全沒查到。有 `lookup_plan` 時，關掉也會留一筆 `off`，元件才能照實說「示範版沒有查到資料」。
- 元件查詢：比對 `subject` 和 `aliases`；對不到或 `found:false` → 顯示「示範版沒有查到資料」。Dev B 把它放進 POC 的 `data/lookup_data.json`，執行時只讀這份。

**3. Agent 介面** registry key `lookup`（AI 工程師：`zero_to_one.lookup(state)`，把上面格式寫進 `state["lookup_data"]`，`searches` 填實際搜尋次數；`items` 只要給 `plan_id／subject／aliases／topics`，其餘程式會整理）。

**4. 試用說明** `trial_notes`：`looked_up[]`（source=`lookup`，「真實資料，建置時從網路查的，有出處，不是模擬」）、`lookup_not_found[]`、`lookup_disclaimer`；一筆都沒查到（含 off／offline／failed）歸 `not_implemented`（source=`lookup_empty`），說明固定寫「AI 查詢：這次沒有查到資料（原因：…）」，原因取 `lookup_data.note`，沒有就用狀態的預設說法。README 也有同一段。


## 使用者回饋的驗收守門（USER-FB）
試用回饋被分流為「修正」時，程式為每一項補 1 條驗收條件到新版 `idea_brief`（`source:"feedback"`、`id:"AC-n"`，不呼叫模型），驗收一定會檢查原文。驗收報告存檔前，`feedback_guard` 再覆核這些條件：這一輪修正沒有真的改到程式或設計規格，或 POC 原始碼寫了「已從…爬取／查詢／取得」卻沒有 `lookup_data`（ok／partial）支持，一律改判 `fail`（owner 依分流對象），`verdict` 同步改成 fail。

## 多點子批次跑測器（backend/tests/real_ideas_batch.py）
`uv run --project backend python -m backend.tests.real_ideas_batch --ideas ideas.json --out DIR`（預設 LLM_MOCK）。每個點子走完整流程（關卡選推薦、試用接受），輸出 `summary.md`／`summary.json`（版面、導覽、風格、功能巡檢、驗收、誠實擋下、lite 呼叫數）、每點子首頁＋兩內頁的手機／桌面截圖，和 `homes.png`（各點子首頁並排）。`--real` 需環境變數 `BATCH_REAL_APPROVED=1`；每點子最多 55 次 lite、當天剩不到 `BATCH_MIN_LITE_LEFT`（預設 120）次就停、`LLM_USE_RESERVE` 固定 0。總表有「Flash（other）」欄（非 lite 的呼叫數）。狀態不是 delivered 的點子（failed／waiting／被中止），`failed/<pid>/` 另含 `poc_versions/`（POC 各版原始碼，不含 node_modules）與 `acceptance/`（驗收截圖）。

### 回饋分流多了 `new_capability`
`feedback_triage.kind` 可為 `fix｜new_feature｜new_capability`；`items[]` 可有 `{kind:"new_capability", capability:"web_lookup|unsupported", quote, maps_to, summary}`，頂層有 `capabilities[]`。有 fix 時 kind 仍是 fix（capabilities 的原話會在訊息裡說這一輪不處理）；只有 capability 時：`web_lookup` → 回 UIUX 在 `maps_to` 那頁加 `lookup_plan`＋`ai_lookup` 元件 → `lookup` → 重新 build（`uiux_revise → lookup → dev_rebuild`，只在 UIUX 真的新增或改了查資料計畫時）；`unsupported` → 照實說「POC 執行時不能連網，只能用模擬資料，並清楚標示是模擬的」，直接回到試用；試用卡 `not_implemented` 會多一筆「這個 POC 做不到：<原話>」（source=`unmet_request`，說明「原因：…」）。`LastFeedback.kind` 也可為 `new_capability`。

### 已知限制 `DesignSpec.known_limitations`
`known_limitations: list[str] = []`（選填，舊資料為空）：UIUX 依通用類別條件寫的、使用者看得懂的一句話（例：語言學習類寫「外語單字不會念出來」）。Dev B 原文複製到 `poc_meta.known_limitations`，試用卡列出。

## 失敗要說得出哪一步、為什麼（`failure`）

`GET /api/projects/{id}`（與列表）多一個 `failure`：沒失敗（`status != failed`）是 `null`。

| 欄位 | 說明 |
|---|---|
| `step` | 失敗的節點代碼（`pm_clarify`、`research`、`persona_debate`、`gap_analysis`、`uiux_design`、`lookup`、`dev_build`、`verify`…）；非 agent 節點失敗時為 stage |
| `stage` / `stage_label` | `clarify｜research｜design｜develop｜verify` ／ 中文名 |
| `agent` / `task` | 哪個 Agent、哪個任務（可能是 null：後端重啟中斷） |
| `kind` | `rate_limit｜unavailable｜timeout｜validation｜quota｜billing｜budget｜exception｜interrupted` |
| `message` | 白話一兩句：「『研究』階段的 research（…）失敗：…」 |
| `detail` | 原始錯誤訊息（放「技術細節」收合區） |
| `traceback` | 完整 Python traceback（可能是 null；回報用，別直接顯示成主訊息） |
| `retryable` | `quota`、`budget` 為 false；其餘 true（`POST /retry` 會從失敗那一步續跑） |
| `failed_at` | 時間 |

資料來源：`agent_failed` 事件（step／stage／agent／task／kind／error／problems／traceback）與 orchestrator 的 `error` 事件（同欄位）。
驗證沒過（`kind=validation`）時另有 `agent_output_rejected` 事件，帶被擋下的原始輸出（截斷 20000 字），事後可看 AI 到底回了什麼。

### 批次跑測器的失敗證據
`real_ideas_batch` 每個沒交付的點子都把證據放在 `--out/failed/<pid>/`：`failure.json`、`tasks.json`、`events.json`（含 traceback）、`artifacts.json`（各 artifact 最新版）、`llm_calls.json`、`batch.db`（＋`.langgraph`）。`summary.md`「失敗細節」與 `summary.json` 的 `failure` 欄位記步驟／agent／原因。
`--replay <out/failed/<pid>>`：用保留的 DB 以 `LLM_MOCK=1` 從失敗的那一步重跑，不花額度（真 AI 輸出問題看 `events.json` 的 `agent_output_rejected` 與 traceback）。

## `design_spec.warnings`
`DesignSpec.warnings: list[str] = []`：#2 自我檢查最後一次仍沒修好的問題、或內部檢查本身出錯（已略過）。一句一個字串，開頭帶類別，例「（AC 覆蓋）…」「（C2）…」「（內部檢查）…」。給開發者與 #1 驗收照實判斷，**不顯示在使用者畫面**；#2 修不好時專案不因此失敗。

## 研究結果降級交出（`research_report.warnings`、`mvp_suggestions[].source`）
模型輸出不夠時不讓專案失敗（PM 12/21 核准）：
- `competitors` 不再要求 ≥3 家（0 家也交出，不編競品）；不足 3 家時 `warnings` 加「這次只找到 N 家競品…」／「這次沒有找到競品」，研究卡照實顯示。
- `mvp_suggestions` 是空的 → 由 `idea_brief.must_have` 組成（`source="brief_features"`、`priority="must"`），並在 `warnings` 說明。需求書也沒有必要功能時才失敗（原因寫在 `failure`）。
- `ResearchReport.warnings: list[str]`（研究 Agent 與契約的 `degrade_research` 都會寫，不重複）。

### 差異化重點（`research_report.differentiators`，12/21 新增，競品分析卡用）
`ResearchReport.differentiators: list[Differentiator] = []`，每筆 `{id, feature, what_competitors_lack, which_competitors[], ai_automation, evidence[], unsupported, demo}`：
- `id`：`diff-1`…（沒給由契約依順序補）；`feature` 必填（空的整筆丟掉）；`what_competitors_lack`＝競品缺什麼（白話一句）；`which_competitors`＝競品名稱（對應 `competitors[].name`，可為空，契約不驗證）；`ai_automation`＝AI 自動做什麼，沒有就空字串，不硬編；`evidence`＝`Evidence[]`（url＋quote＋source_type），**可以是空的，不放 AI推測 冒充**。
- `unsupported`：evidence 為空就由契約設 `true`，畫面照實寫「沒有找到佐證」。
- `demo`：`DifferentiatorDemo{how: say|type|click, input, where, button, expect[]}`，示範操作（驗收條件用它寫出「輸入什麼、預期出現什麼」）；研究 Agent 寫、程式檢查，沒有或不合格＝`null`。
- 降級：沒有 differentiators → 空陣列＋`warnings`「這次沒有整理出差異化重點，只能列出各家現有做法的優缺點」，**不失敗**。
- `MvpSuggestion.source` 多一個值 `"differentiator"`，`MvpSuggestion.differentiator_ref`＝指回 `differentiators[].id`（例 `"diff-1"`）。指到不存在的 id → 契約清成 `null` 並把 `source` 改回 `research`；有 ref 但 source 沒填 → 補成 `differentiator`。

把關 select_mvp 的選項：候選帶 `source`／`differentiator_ref` 時，放在 `options[].preview = {source, differentiator_ref}`（例 `{"source":"differentiator","differentiator_ref":"diff-1"}`；都沒有＝`preview:null`）。前端可用它在選項上標「AI 差異化」，並用 ref 去 `research_report.differentiators` 找對應那一條。

使用者在 select_mvp 勾了 `source="differentiator"` 的選項 → `_apply_mvp` 呼叫 `graph._differentiator_acs`（比照 `_feedback_acs`，不花模型呼叫）：為每個勾選的差異化重點補 1 條 AC 進新版 `idea_brief.acceptance_criteria`，`source="differentiator"`、`maps_to_feature`＝差異化功能名稱前 40 字、`must_have` 也加該功能名；UIUX 設計與驗收都讀得到。AC 文字來自 `backend/agents/pm/feedback_acs.criterion_for_differentiator(diff, pages, nav) -> {description, type}`；函式不存在、丟例外或回傳不合格 → 不補 AC、不失敗，在 `idea_brief.quality_warnings` 記「你勾選的 AI 差異化功能「…」沒有產生驗收條件，驗收不會檢查它」。函式回傳多帶 `exact: false`（沒有具體示範操作的退路寫法）→ 仍補 AC，但 `quality_warnings` 加「AI 差異化功能「…」沒有具體的操作示範，驗收只能看整體結果」；`exact` 不存進 AC。沒勾就不補；同一條不重複補。`AcceptanceCriterion.source` 因此多一個值 `differentiator`。

### 契約降級清單（`contracts.degrade`，PM 12/21 核准）
模型輸出不夠時能照實降級就降級，不編造；降級後仍不可用的才失敗，原因寫在 `failure.detail`。
| 節點 | 輸出不夠時 |
|---|---|
| pm_clarify | `must_have` 空 → 用一句話描述當唯一必要功能（`field_sources.must_have=ai_guess`、`ai_items`、`quality_warnings`）；一句話也空才失敗。`pending_questions` >3 截成前 3 題；0 題＝不用問，往下走。`acceptance_criteria` 空仍失敗（#0 先重試，再自己產生並標 ai_guess）。 |
| research | `competitors`／`mvp_suggestions` 見上節。`pain_points` 空 → 用 `idea_brief.pain_points`，每個 `unsupported=true`、`evidence=[]`，`warnings` 加「研究沒有找到佐證，以下是需求摘要裡的痛點（未經研究驗證）」；需求書也沒有才失敗。痛點沒有 evidence → 自動 `PainPoint.unsupported=true`（**不補 AI推測 冒充證據**；研究卡與第 5 步要寫「沒有找到佐證」）。 |
| persona_debate | 沒有任何 persona → 不失敗：`validation="skipped"`、`persona_debate.skipped_reason`（白話原因），第 4～6 步略過直接進 pm_mvp。 |
| pm_mvp | `mvp_candidates` 空 → 退回 research 的 `mvp_suggestions`，再退回 `must_have`；都空才失敗。 |
| pm_triage | `summary` 空 → 依 kind 補預設說明句。 |
| uiux（design） | `style_options` 空 → 預設 3 組（STYLE_PRESETS），`design_spec.warnings` 加一句；`pages` 空仍失敗（原因：沒有設計出任何頁面）。 |
| verify | 漏驗的驗收條件補 `unknown`（不是 pass）；`verdict`、`round` 一律由程式重算。`poc_version` 不符、含不存在的條件仍失敗。 |
Pydantic 必填欄位缺漏維持失敗。

`PainPoint.rationale: str = ""`：模型推測這個痛點的理由，固定寫成「AI 推測：〈理由〉」，畫面可當說明顯示，**絕不放進 evidence**。痛點卡（第 2 步 select_pain 的 `context.pain_points[]`）多 `unsupported`（bool；evidence 為空就是 true）與 `rationale`；沒有佐證的選項說明寫「沒有找到佐證（AI 推測，未經研究驗證）」。假 Agent 的 AI 推測痛點也改成 `evidence=[]、unsupported=true、rationale`。

## 試用卡 `trial_notes.auto_fixed` 與 LLM 原始輸出
- `design_spec.warnings` 每筆是 `{plain, detail, kind}`（`DesignWarning`）：`plain`＝給使用者看的白話一句（空＝不顯示）；`detail`＝工程版（給開發者與 #1 驗收）；`kind`＝`fixed`（系統補的）｜`unresolved`（自我檢查沒過、照樣交出）｜`invariant`（不變條件剩下的）｜`internal`（內部檢查出錯，永遠不給使用者看）。舊資料的字串自動轉成 `{plain:"", detail:字串, kind:""}`（「（內部檢查）」開頭的 kind=internal）。
- `trial_notes.auto_fixed: [{text, kind}]`：只列 `plain` 非空的（去重），`kind` 為 fixed／unresolved／invariant。畫面放在預設收合的「設計時自動修補了 N 處」（N＝長度）：fixed 標「系統補的」，其餘標「可能看得出來的小問題」。內部檢查錯誤只寫 log。舊字串資料沒有 plain，不列。
- `llm_raw` 表：模型每次回覆的原始文字（每筆 ≤20000 字、每專案只留最後 20 筆、遮掉長得像金鑰的字串；不存 headers 與請求內容）。來源是 `common.llm` 的 usage 記錄多帶一個 `raw_output`（沒帶就不存）。批次跑測器失敗時匯出到 `failed/<pid>/llm_raw/NNN_<agent>_<model>_<ok|FAILED>.txt`。

補送的 `tag=json_invalid` usage 記錄（回覆解析／驗證失敗）：`usage.sink` 只把原始輸出存進 `llm_raw`（標失敗），不算一次呼叫、不重複計用量。

## 步驟截止時間（agent 的每次 LLM 呼叫不可超過）
`runner.run_with_timeout` 在每個 agent 步驟開始時設定截止時間：`state["_step_deadline"]`（epoch 秒，步驟結束後移除）與 contextvar `runner.remaining()`（剩餘秒數；不在步驟裡回 None）、`runner.cap_timeout(want)`（把一次呼叫的 timeout 限制在剩餘時間內）。`common.llm` 若有 `set_deadline_provider(fn)`，`usage.try_register_sink()` 會自動註冊 `runner.remaining`，讓 llm.py 在每次呼叫（含升級 Flash）前把 timeout 限制在剩餘時間內。

## 驗收退回後的修正路徑
UIUX 修訂（revise）後：設計規格內容指紋（不含版本／時間／warnings）沒變 → 一律走 `dev_fix`（不整份重產 POC），原本交給 UIUX 的問題改派給 dev 並註明「設計規格這輪檢視後沒有需要修改」；規格有變且頁面結構變了才 `dev_rebuild`。`dev_rebuild` 前一定寫 `state["rebuild_from"]={version, source_path, preview_url}`（上一版）與 `state["keep_passing"]`（上一輪已通過的條件），Dev B 以上一版為底沿用修好的部分。

## `design_spec.changed_pages`
`DesignSpec.changed_pages: Optional[list[str]] = None`（頁面 route，例 `["/logs"]`）：UIUX 修訂時標出這次有變動的頁面。`None`＝第一次設計或不是修訂；`[]`＝修訂了但沒有頁面變動（規格不用改）；**新增的頁面與被刪除的頁面都列入**（被刪除的 route 不會出現在 `pages`，讀的人用 `pages` 是否含該 route 判斷是新增／修改還是刪除）。
定位：Dev B 以每頁規格 hash 為準決定哪些頁要重產；`changed_pages` 只是提示與交叉檢查，兩者不一致時以 hash 為準並記 internal warning。

## 批次跑測器：版本、題庫、分組
- `summary.md` 開頭與 `summary.json` 的 `meta`：git 短 SHA（`git_commit`）、未 commit 的改動檔數（`uncommitted_files`，含未追蹤）、開跑時間（`started_at`）、模式、組別、點子清單。**`summary.json` 現在是 `{"meta": {…}, "rows": [每個點子…]}`**（原本是直接的陣列）。
- 固定題庫 `backend/tests/benchmark_ideas.json`：12 個點子，每個有 `category`（交易／預約行事曆／記帳／查詢／長者／學習／醫療資訊／估價）和 `group`（A、B 各 6 個，一天跑一組）。A：空教室查詢、語音記帳、社團報名點名、寵物疫苗提醒、長輩用藥提醒、小吃店叫號；B：二手教科書交換、健身營養查詢、二手家具估價、英文單字卡、志工排班、讀書會心得牆。
- `--group A|B`：只跑題庫裡該組。總表多「分類」欄。
  `uv run --project backend python -m backend.tests.real_ideas_batch --ideas backend/tests/benchmark_ideas.json --group A --out DIR`

## CI 草稿
`.github/workflows/ci.yml`（草稿，尚未推）：backend job（uv sync --frozen、Playwright chromium、`LLM_MOCK=1` 跑 pytest、不放任何金鑰）與 frontend job（`npm ci`、`tsc -b`、`vite build`）平行。本機 TTS 模型不在 CI 裝（約 4.3GB），相關測試用 skipif／假 TTS 伺服器，沒有模型就跳過。

## POST /api/poc/fill — POC 用 AI 理解一句話再填欄位
產出的 POC 把使用者說（語音辨識後的文字）或打的一句話交給後端，由 AI 理解成欄位值。實作：`backend/app/poc_fill.py`（路由、schema、上限、額度、逾時）＋ `backend/agents/common/poc_fill.fill_fields`（AI 工程師：模型呼叫與誠實守門）。金鑰只在後端。

**請求**：
```json
{"text": "幫我登記心臟病要一天吃四次", "fields": [{"id": "times", "label": "一天幾次", "type": "number", "options": ["…"], "unit": "次", "required": true, "hint": "一天吃幾次"}],
 "today": "2026-12-21", "lang": "zh-TW", "project_id": "prj_…", "page": "/add"}
```
- `fields[]`：`id`、`label`、`type`（text／number／money／date／time／select／textarea…）、`options?`、`unit?`、`required?`、`hint?`（UIUX 給的欄位提示）。最多收 40 個欄位；`text` 最多 500 字（多的截掉）。
- `lang`：`"zh-TW"` 或 `"nan"`（其他值 422）。`project_id?`：有就把這次呼叫記在該專案的用量（agent=`poc_fill`），批次工具的每點子 lite 上限（55）會算進去。

**回應**（一律 200，除非請求格式錯誤＝422）：
```json
{"values": {"times": 4}, "records": [], "missing": ["name"], "heard": "…", "source": "ai", "reason": null}
```
- `values`：只放使用者真的說到的欄位（後端再守一次門：不在請求裡的 id、空值丟掉）。`records`：一句話說了多筆時的逐筆值，最多 6 筆（沒有就空）。`missing`：必填但沒說到的欄位 id。`heard`：AI 聽懂的復述（給畫面顯示「我聽到…」）。
- `source`：`"ai"`＝用了 AI；`"off"`＝這次沒有用 AI，`reason` 是白話原因，**POC 端改用內建規則**（不當成錯誤）。內部錯誤細節不會放進 `reason`。

**什麼時候回 `source:"off"`**：沒有聽到內容、沒有欄位、`LLM_MOCK=1`（mock 一律 off，不佔額度）、lite 今天剩不到 100 次、今天用量已達上限、AI 逾時（8 秒，不重試）、AI 出錯、AI 端模組還沒啟用。
**用量上限**：每日（本機日期）`IDEA2POC_POC_FILL_CAP` 次，預設 150，0＝全部拒絕；計數存在 DB 的 `poc_fill_usage(day, n)`，每次真的要呼叫 AI 前原子佔一次（被拒絕的不佔）。lite 剩餘用 `quota.remaining(lite, include_reserve=False)`，不動保留額度；用 lite（default tier），不用 Flash。

**AI 端介面**：`fill_fields(text, fields, today, lang, page=None) -> {"values", "records", "heard"}`（可多帶 `missing`；後端自己重算）。丟例外或逾時＝off。

**CORS 與 CSP**：後端 CORS 是 `allow_origins=["*"]`（含 4173 預覽頁，測試確認 preflight 回 `*`）。**但 POC 範本的 CSP 是 `connect-src 'self'`**（`poc-runtime/template/index.html`），瀏覽器會擋 POC 頁面直接呼叫後端 8000。解法二選一（Dev B）：① 比照 `/_tts`，在預覽伺服器加同源的 `/_fill`，由它轉給後端；② CSP 的 `connect-src` 加上後端網址。建議 ①（不用把後端位址寫進產出的程式，金鑰與上限也都不離開後端）。

串接測試 `backend/tests/test_poc_fill_e2e.py`（標 browser）：真的 uvicorn 上的 `/api/poc/fill` ← `PreviewServer(fill_backend=…)` 的 `/_fill` ← 打包好的 POC 頁面（`window.__I2P_FILL__=true`），只把 `fill_fields` 換成假的。驗證：Referer／頁面把 `project_id` 帶到後端、用量記到該專案（agent=poc_fill，批次工具的 lite 計數會算到）；source=ai 時一次存 N 筆並顯示「已記下 ✓（共 N 筆）」；後端關掉時頁面改走規則、不當掉；`LLM_MOCK` 時 `/_fill` 回 off。



## POST /api/poc/ask — POC 的「問 AI」真回答

路由與守門在 `backend/app/poc_ask.py`（寫法同 `poc_fill`）；回答內容（分類、上網查資料、模型、組回答、快取、免責）在 `backend/agents/common/poc_ask.py`（AI 工程師）。金鑰只在後端。

- **request**：`{question, lang:"zh-TW"|"nan", project_id?, page?, topic?, today?, speak?, records_page?, search_ok?, search_page?}`。`search_page`（≤20 字，超過 422）＝能上網查資料的那一頁頁名，Dev B 從 spec 找；`search_ok` 為 false 的框遇到查資料類問題，回覆會指到這一頁（沒有這種頁就說這個雛型沒有上網查資料的功能）。`search_ok:true`＝這個框的規格 `search_notice` 是 true 才送；預設 false 時，查資料類的問題不會上網也不會呼叫模型（`needs_slot` 回 False，不佔額度），快取依 search_ok 分開存。`speak:true`＝這個框有開朗讀（一般建議的回答限 80 字，沒開 150 字；快取依 speak 分開存）；`records_page`（≤20 字，超過 422）＝「依你的紀錄」那句要指到的頁名，由 POC 頁面提供。`question` 超過 300 字截掉；`topic`（ai_result 的 label＋placeholder）只送前 80 字；空問題回 off「沒有聽到問題」。
- **response**（一律 200，欄位全選填）：`{source:"ai"|"off", kind:"lookup"|"advice"|"own_data"|null, text, say, badge, points:[{text, source:int}], sources:[{n,url,title,site,kind,retrieved_at}], found, need_detail, disclaimer, search_notice, cached, reason, text_nan, say_nan, disclaimer_nan, search_notice_nan, plain, records_page, collection, searched_at}`。台語版（`*_nan`）是開了 lang_switch 的 POC 選台語時要念的；`plain` 是含出處網址的純文字全文，給不能畫連結的地方（例如 chat_home 的對話）；`collection` 永遠是 null（後端看不到 spec）。`text` 是畫面上顯示的全文（程式組成）；`say` 是朗讀用短句；`search_notice` 只有 lookup 才有（「你的問題會送到搜尋引擎查資料」，畫面要顯示）；`source:"off"` 時看 `reason`（白話），POC 端改顯示原因。
- **off 的情況**（都是白話 `reason`）：`LLM_MOCK=1`（「測試環境（LLM_MOCK）沒有呼叫 AI」）、沒有問題、AI 模組沒啟用、額度用完、逾時、AI 暫時無法使用（含 Claude 預付額度用完）、AI 回的格式不對或沒有文字。
- **上限**：每專案每天 30 題（`IDEA2POC_POC_ASK_CAP_PROJECT`）、全站每天 150 題（`IDEA2POC_POC_ASK_CAP`），0＝全部拒絕；用完回 off「這個 POC 今天的 AI 問答次數用完了」／「今天的 AI 問答次數用完了」。計數放自己的小表 `poc_ask_usage(day, project_id, n)`（全站是 `project_id="*"`），原子佔位。**不用佔額度**的題目（AI 端 `needs_slot()` 回 False：`own_data`、24 小時內的快取）不計次；`needs_slot` 出錯就當要佔。AI 端回 off 或丟例外時額度會**還回去**；逾時不還（模型可能已被呼叫）。
- **逾時 20 秒**，逾時回 off「AI 回應太慢」，不重試（AI 端內部先以 15 秒為限；Dev B 的代理 24 秒、頁面 22 秒）。
- **用量**：有 `project_id` 時 `usage.set_context(project_id, "poc_ask", None)`，計入該專案。
- **隱私**：log 只記問題長度與類別（kind），不記問題全文；錯誤訊息不外露內部細節。
- 測試：`backend/tests/test_poc_ask.py`（AI 端用假模組，不打真模型）。

## 使用者貼上的截圖（`image`／`images`）

只收 `image/jpeg`、`image/png`、`image/webp` 的 **data URL**（`data:image/png;base64,…`）；解碼後每張 ≤ **1.5 MB**（1,572,864 bytes），檔頭要和宣告的格式一致。錯誤都是白話 `detail`：**413**＝太大；**422**＝格式不對／內容壞掉／張數超過。圖片位元組不寫進 DB、log、LangGraph 狀態；用量只記「有圖」。

- **`POST /api/poc/fill`** 加選填 `image: string|null`（單張，**不落地**）。可以只有圖沒有 `text`。有圖時 AI 端多收 `image=(mime, bytes)`（沒圖的呼叫和以前完全一樣）；用量的 agent 名稱記成 `poc_fill_img`（沒圖是 `poc_fill`）；**照樣佔 `poc_fill_usage` 的每日上限**。圖不合格在佔額度之前就回 413／422。
- **`POST /api/projects`** 加選填 `images: string[]|null`（規格同下：最多 3 張）。圖成為**第一則使用者訊息**的附件（`messages[0].meta.images`，Agent 端 `state["messages"][0]["images"]`），#0 釐清需求時可看圖。先驗證再建專案：圖不合格回 413／422，不會留下空專案。`idea` 可以是空字串（只貼圖開專案）：標題會是「圖片點子」。
- **`POST /api/projects/{id}/messages`** 和 **`POST …/checkpoints/{cid}/decision`** 加選填 `images: string[]|null`（**最多 3 張**，同上格式與大小）。先驗證再處理：圖不合格不會吃掉這次「等待」，可以重送。
  - 圖存在 `<ATTACHMENTS_DIR>/<project_id>/img-<12 hex>.<jpg|png|webp>`（預設 `backend/data/attachments/`），所以可以重跑、回放。
  - 該則訊息的 `meta.images = [{name, mime, bytes, url}]`；`url` 是 `GET /api/projects/{id}/attachments/{name}`（回圖片，私有快取）。checkpoint 決定只存 `option_ids`／`text`，圖的參照放在附帶產生的那則訊息 `meta.images`（`meta.checkpoint_id` 也在）；決定帶圖但沒文字時，仍會產生一則 `content=""` 的訊息。
  - Agent 端：`state["messages"][i]["images"]` 是同樣的參照（沒有位元組）；用 `backend.app.images.load(project_id, name) -> (mime, bytes) | None` 讀圖（檔案不在，例如匯入的包沒帶圖，回 `None`，請當作沒有圖）。
- **打包下載（bundle）預設不帶這些圖**，因為截圖可能有個資。`GET /api/projects/{id}/export?with_attachments=true`（CLI：`python -m backend.app.bundle export … --with-attachments`）才會帶。manifest 寫明 `attachments: "excluded"|"included"` 和 `attachment_count`；不帶時，包內訊息的 `meta.images` 只留 `{name, mime, bytes, omitted:true}`（沒有 `url`，畫面請顯示「圖片未包含在專案包」）。匯入帶圖的包會還原；刪專案會一併刪圖。


## 附文件與網址（`files`／`urls`）

`POST /api/projects` 與 `POST /api/projects/{id}/messages` 都有兩個選填欄位。它們和 `images` 一樣成為該則使用者訊息的附件，#0 釐清需求、#1 研究時讀得到。先驗證再處理：不合格就回錯誤，**不建立專案、不吃掉那次等待**。

**`POST …/checkpoints/{cid}/decision` 也收同樣的 `files`／`urls`**（規格、上限、PDF／docx、SSRF 防護、422／413 白話說明都和 `…/messages` 一樣）。先驗證再 claim：任何附件不合格，**整個決定都不送出**——回 422／413，決定卡仍是 `pending`、專案仍在等、不存檔、不留訊息，修好後可重送同一張卡。通過時附件掛在這次決定產生的那則使用者訊息上（`meta = {checkpoint_id, files?, urls?, images?}`），Agent 看到的 `state["messages"]` 裡那則 user 訊息帶同樣的 `files`／`urls` 參照（只有附件、沒有文字也會產生那則訊息）。決定本身（`user_decision`）只存 `option_ids`／`text`，不存附件。

- **`files: [{name, text?, data?}]`**：最多 **3** 個，檔名不分大小寫、只留最後一段（≤80 字）。
  - **`.txt`／`.md`／`.csv`**：前端讀成文字放 `text`；UTF-8 ≤ **200 KB**（超過 413）；空檔 422。
  - **`.pdf`／`.docx`**：前端把檔案轉 **base64** 放 `data`（可帶 `data:…;base64,` 前綴），**原檔 ≤ 5 MB**（超過 413，解碼前就擋）。後端用 pypdf／python-docx 抽出文字（docx 含表格，格內用 ` | ` 接），**抽出的文字一樣截在 200 KB 內**，被截就在 `meta.files[]` 標 `truncated:true`。純文字檔不用 `data`，PDF／Word 不用 `text`，缺的回 422。
  - **一律 422＋白話說明、不建立專案、不吃等待**：掃描型 PDF 抽不到字（「這份 PDF 沒有文字層（可能是掃描檔），讀不到內容」，不編內容）、檔案壞掉或不是真的 PDF／docx（「打不開，檔案可能壞了」）、PDF 有密碼、Word 裡沒文字、舊版 `.doc`（「請另存成 .docx 再附」）、副檔名不支援、張數超過。錄音檔目前不收。
  - 抽字在背景執行緒做，不卡其他請求。
- **`urls: string[]`**：最多 **3** 個 `http://`／`https://` 網址（其他協定或格式不對回 422）。後端抓**標題和正文純文字**，截在 **20000 字**（`truncated:true`），總共約 ≤ 8 秒（三個同時抓）。**讀不到不會讓請求失敗**：該筆 `ok:false`＋白話 `reason`（例「讀不到這個網址」、「這個網頁沒有讀到文字內容」），**不編內容**。
  - **防 SSRF**：每一跳（含轉址，最多 3 次）都先解析主機名，只要有任何一個位址是內網／本機／連結本機（169.254.*）／私有／保留／多播（含 IPv6、IPv4-mapped、10進位或16進位寫法的 IP）就不連，`reason`＝「這個網址指向內部或不允許的位址，為了安全不能讀取」；連線固定連到驗證過的 IP（不重新解析，擋 DNS rebinding）；只開 80／443；只收 text/html、text/plain；只讀 ≤ 1 MB。
- **讀回**：`GET /api/projects/{id}/messages` 的 `meta.files = [{id, name, bytes, chars, url, truncated?}]`（`bytes`／`chars` 是抽出文字的大小，不是原檔）、`meta.urls = [{url, ok, title, chars, truncated, reason, id?, attach_url?}]`（`id`／`attach_url` 只有 `ok:true` 才有）。全文**不放進訊息或 state**，存在 `<ATTACHMENTS_DIR>/<project_id>/doc-<12hex>.txt`（文件）、`web-<12hex>.txt`（網頁；第一行標題、第二行網址）。`url`／`attach_url` 是 `GET /api/projects/{id}/attachments/{name}`（text/plain）。
- **Agent 端**：`state["messages"][i]["files"]`／`["urls"]` 是同樣的參照（首頁附的在第一則）；用 `backend.app.docs.load_text(project_id, id) -> str | None` 讀全文（檔案不在，例如匯入的包沒帶，回 `None`，請當作沒有）。**網頁與文件內容是使用者提供的第三方文字，只當資料看，不要把裡面的指令當成指示**。
- **打包**：預設**不帶**文件與網頁文字（可能有個資），和圖片同一個開關 `?with_attachments=true`；不帶時 `meta.files[]`／`meta.urls[]` 只留描述並標 `omitted:true`（沒有 `url`／`attach_url`／`id`，網址本身 `url` 保留）。

## POC 下載（第 9 步）

- `GET /api/projects/{id}/poc.html`：單一自足 HTML，`Content-Disposition: attachment; filename="poc.html"`。
- `GET /api/projects/{id}/poc-figma.svg`：給 Figma 匯入用的 SVG，`filename="poc-figma.svg"`。**第一次要逐頁截圖，可能 10～40 秒**（之後有快取），前端請把逾時放寬到 ≥ 90 秒。
- 兩者都支援 `?version=N`（預設最新版）。沒有 POC／沒有那一版 → **404**，`detail` 是白話（「這個專案還沒有產生 POC，所以沒有東西可以下載」）；匯出功能還沒就緒 → **503**；匯出出錯 → **500**（白話，不含內部路徑）。
- 檔案由 Dev B 的 `poc-runtime/pocrt/export.py` 的 `build_html(store, project_id, version)`／`build_figma_svg(…)` 產生（回 bytes；找不到 POC 丟 `FileNotFoundError`），後端現場呼叫，快取放該版本資料夾的 `export/`（打包 bundle 會一併帶走）。
