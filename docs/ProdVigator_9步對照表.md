# ProdVigator「0→1 找方向」9 步 ↔ 現有 graph／API ↔ 缺口

架構師，2026-12-20。給 Dev A、Dev B、UIUX、AI 工程師共用。設計圖：`design/prodvigator_0to1/`（1～9、7b）；原始檔 `prodvigator-daybreak_v2.pen`。
**這份是合約草稿**：欄位名稱以 `shared/schemas/models.py` 和 `docs/API.md` 為準；每項實作完成後我會更新那兩份並通知 Dev A。標「✅」＝現在就有；「🔧」＝我要做；「🤖」＝AI 工程師要做；「🎨」＝前端。

## 0. 三條不能破的規則（使用者與 PM 的要求）

1. **AI 模擬的東西一律標「AI 模擬，不是真人」。** 資料裡用固定欄位 `source:"ai_simulated"` 或 `is_synthetic:true`，畫面看到這個欄位就必須顯示標籤；程式碼不得讓模型自己決定要不要標。
2. **沒有真人資料就顯示誠實的空狀態**（「還沒有真人資料」＋兩個動作），不得用預設值或示範值湊。
3. **不得出現任何假數字。** 畫面上每個數字都對應下面第 5 節「數字從哪來」的一個來源（資料筆數，或明寫「AI 估計」）。設計圖裡的「PTT 187 則／412 則／真人 10 位／7/10 位」這類數字，只有在對應的真人資料存在時才會出現。

## 1. 外殼與 stepper

| 畫面元素 | 現況 | 缺口／做法 |
|---|---|---|
| 頂部 stepper：需求／研究／設計／開發／測試 | ✅ `snapshot.stages[]` 固定 5 個（clarify／research／design／develop／verify），每個 status。對應：需求＝clarify、研究＝research（含第 3～7 步）、設計＝design（第 8 步）、開發＝develop（第 9 步建置）、測試＝verify | 第 9 步的「等你決定：拿這個原型去找長輩測試」就是 trial 把關點（stage=verify）；前端在 trial 等待時把「開發」畫成已完成、「測試」進行中即可，後端不改 |
| 右上「繼續『藥問就問』 等你選方案」膠囊 | ❌ | 🔧 **`pending_action`**（專案快照新增，派生欄位，不入庫）：`GET /projects` 的每個專案都帶；前端找第一個 `pending_action != null` 的專案畫膠囊。見第 3 節 |
| 側欄專案清單的小字「0→1・等你選方案」「0→1・已結案」「1→100・初測報告已出」 | ❌ | 🔧 快照新增 **`mode`**（目前固定 `"0to1"`）與 **`status_label`**（完整一句，例「0→1・等你選方案」）。「1→100 做測試」這條路本專案不做；入口那顆膠囊請前端畫成「尚未開放」不可點（PM 定案） |
| 側欄項目：專案總覽／產品需求／研究中心／設計方案／開發原型／測試驗證／決策紀錄／交付文件 | 部分 ✅ | 專案總覽＝快照；產品需求＝idea_brief；研究中心＝research_report＋第 4～6 步新交接物；設計方案＝design_spec；開發原型＝poc_build＋trial_notes；測試驗證＝acceptance_report；**決策紀錄＝全部 checkpoint（`GET /checkpoints`，含 user_decision、decided_at）✅ 已經有**；交付文件＝deliverable.zip ✅ |
| 右欄「等你回答／等你決定」卡片 | ✅ 兩種機制 | 見第 3 節 `pending_action` |
| 「已儲存／版本紀錄」 | ✅ artifacts 有版本；`GET /artifacts` 版本清單 | 前端畫版本下拉即可 |

## 2. 9 步總表

| # | 畫面 | graph stage／節點／gate | 交接物與 API | 現況 | 缺口（誰） |
|---|---|---|---|---|---|
| 1 | 說出想法（麥克風、丟檔案、兩條路） | clarify／`pm_clarify` | `POST /projects {idea, options}` | ✅ 文字想法；麥克風是前端 Web Speech 轉文字即可 | 丟「文件、錄音檔、圖片、網址」：目前只收文字。**縮小**：只收「網址」與「貼上的文字」放進 idea（前端串接）；檔案附件先不做，入口顯示「文字或網址」。🎨 |
| 2 | 反問補齊需求＋需求草稿表格 | clarify／`pm_clarify`→**confirm_brief** gate | 對話 `messages.meta.questions`、`POST /messages {answers}`；草稿＝idea_brief | ✅ 問答；❌ 草稿表格、「AI 推測」標記、一次一題、略過 | 🔧 `IdeaBrief.field_sources`、`assumptions`（選填）；🤖 PM 在**同一次呼叫**輸出 `draft`（見第 4.1）；🎨 把 `questions` 分頁成「第 n 題，共 m 題」，「略過」＝回 `{answers:{qid:"__skip__"}}`（後端存成 ai_guess） |
| 3 | 痛點收集 | research／`research`→**select_pain**（新 gate）| `research_report.pain_points[]`；gate context `pain_points[]`（第 4.2） | ✅ 痛點與引用原文；❌ 勾選關卡 | 🔧 新 gate；🤖 `pm_mvp` 吃 `selected_pain_points`；🎨 卡片。**數字：只顯示引用則數與來源類型，不顯示「PTT 187 則」** |
| 4 | Persona 辯論 | research／**persona_debate**（新）→**debate_decide** gate | 新交接物 `persona_debate`（第 4.3） | ❌ 全新 | 🔧 schema＋gate＋API；🤖 agent；🎨 兩層畫面。全部標 AI 模擬 |
| 5 | 競品缺口與專家問卷 | research／**gap_analysis**（新）→**expert_decide** gate | 新交接物 `gap_questionnaire`（第 4.4）；`GET /questionnaire.md` | 部分 ✅（competitors、opportunities）；❌ 缺口分析、問卷 | 🔧；🤖 問卷題目（1 次 lite）；缺口矩陣由程式從 research_report 組。**不寄出連結**（本機沒有對外服務）：複製／下載題目 |
| 6 | 真人證據與證言回查 | research／**evidence** gate（stage=research，等使用者上傳）→`evidence_extract`（新）| 新交接物 `evidence_report`＋上傳 API（第 4.5） | ❌ 全新 | 🔧；🤖 擷取證言；🎨。只收**逐字稿文字檔**（txt／md／csv），不收音訊影片 |
| 7 | 概念書與方向決策（兩層） | research／`pm_mvp`→**select_mvp** gate（沿用，加 concept）| `GET /projects/{id}/concept`（唯讀、即時組、0 次 LLM，第 4.6）；gate context 帶 `concept_url` | 部分 ✅（brief、research、mvp 都有） | 🔧 端點；🎨 7 段頁面。無資料的段落回 `status:"unverified"`，不得空白也不得編造；7b Persona 版＝加上 `persona_debate` 的 personas（標 AI 模擬） |
| 8 | 產出原型：選視覺提案 | design／`uiux_design`→**select_style** gate | select_style checkpoint；`StyleOption`、metrics | ✅ gate；UIUX 已有第 8～9 步評估（`design/prodvigator_0to1/UIUX_評估_第8-9步.md`） | UIUX 的 ①～⑥（schema 選填欄位我加：`StyleOption.metrics`、`DesignSpec.key_screens`、`main_task`） |
| 9 | 產出原型：可互動 HTML | develop／`dev_build`→`verify`→**trial** gate | `poc_build`、`trial_notes`、audit.controls | ✅ 預覽、三份清單、巡檢 | 🔧 `trial_notes.by_feature`（「概念書的 MVP 功能，原型都做了嗎」）；Dev B「單一 HTML 檔（412 KB）下載」；「這一頁可以點 3 個地方」用 audit.controls（資料 ✅，🎨） |

## 3. `pending_action`、`status_label`（第一個要交付，給外殼用）

快照（`GET /projects`、`GET /projects/{id}`）新增三個欄位，向下相容：

```json
{"mode":"0to1",
 "status_label":"0→1・等你選方案",
 "pending_action": null | {
   "type":"answer"|"decide",          // 等你回答（pm_clarify 的問題）｜等你決定（checkpoint）
   "kind":"clarify"|"confirm_brief"|"select_pain"|"select_mvp"|"select_style"|"trial"|"debate_decide"|"expert_decide"|"evidence",
   "label":"等你回答"|"等你決定",
   "short":"等你選方案",                // 膠囊與清單小字用
   "question":"…",                      // 一句話（checkpoint.question 或最近一則提問的第 1 題）
   "checkpoint_id":"cp_…"|null,
   "index":2, "total":3                 // type=answer 時：第幾題／共幾題；decide 時為 null
 }}
```
`short`／`status_label` 對照（後端產生，前端不用自己對）：

| 狀況 | short | status_label |
|---|---|---|
| clarify 等回答 | 等你回覆 | 0→1・等你回覆 |
| confirm_brief | 等你確認需求 | 0→1・等你確認需求 |
| select_pain | 等你確認痛點 | 0→1・等你確認痛點 |
| debate_decide | 等你決定先服務誰 | 0→1・等你決定先服務誰 |
| expert_decide | 等你決定要不要問專家 | 0→1・等你決定要不要問專家 |
| evidence | 等你補真人資料 | 0→1・等你補真人資料 |
| select_mvp | 等你選方案 | 0→1・等你選方案 |
| select_style | 等你選視覺提案 | 0→1・等你選視覺提案 |
| trial | 原型做好了，等你確認 | 0→1・原型做好了，等你確認 |
| running／created | 進行中（附階段名，例「研究中」） | 0→1・研究中 |
| failed | 出了問題，等你按重試 | 0→1・出了問題 |
| delivered | 已結案 | 0→1・已結案 |

## 4. 新資料結構

通則：全部選填／新增，舊專案與預錄包不受影響；`extra="forbid"` 照舊；數字欄位只放「由程式從資料算出」的，模型輸出的數字一律進 `*_estimate` 且畫面要標「AI 估計」。

### 4.1 第 2 步：草稿與來源（`IdeaBrief` 加選填欄位）
```
IdeaBrief.field_sources: dict[str, "user"|"ai_guess"] = {}     # key＝欄位名（target_users、constraints…）
IdeaBrief.assumptions: list[Assumption{id, kind:"alternative"|"demand"|"business"|"research_method"|"decision_rule", text, source:"user"|"ai_guess"}] = []
messages.meta.draft（澄清階段的草稿，free dict，不改 schema）:
  {"rows":[{"field":"target_users","label":"目標客群","value":str|null,"source":"user"|"ai_guess"|null}], "missing":1}
```
`value=null` ＝「還沒說」；`missing`＝null 的列數；前端「就照這樣開始」在 missing=0 或使用者按下後才可用。🤖 PM 在**原本那次澄清呼叫**輸出 `draft`（不多呼叫）；草稿表格只放我們有的 6 欄：問題（one_liner）、目標客群、現有替代方案（空則「還沒說」）、需求假設、商業假設、判定條件（acceptance_criteria）。

### 4.2 第 3 步：select_pain gate
新增 `CheckpointKind.select_pain`（stage=research，**多選**，預設全選，`allow_text=true`；**graph 預設開**（12/20 PM 決定：新舊介面都能顯示）；`options.pain_gate=false`／`IDEA2POC_PAIN_GATE=0` 可關）。
- `options[]`：`pain-1…`；`label`＝痛點摘要；`description`＝一行來源說明（例「3 則引用：搜尋 2、AI 推測 1」）。
- `context.pain_points[]`：`{id, summary, evidence_count, by_source:{"爬蟲":n,"搜尋":n,"AI推測":n}, quotes:[{quote,url|null,source_type}], frequency_estimate:int, frequency_label:"AI 估計"}`。`evidence_count`＝`len(evidence)`（程式算）；`frequency_estimate` 是模型估的，畫面要標「AI 估計」，**不要拿它畫成「128 則貼文」**。
- 決定後：`state["selected_pain_points"]=[…summary]`；沒選任何一個＝全選；`text` 存為 `user_note`。`pm_mvp` 的 prompt 只針對被採納的痛點（🤖）。

### 4.3 第 4 步：`persona_debate`（新交接物，created_by="research"）
```
PersonaDebate(ArtifactBase):
  source: "ai_simulated" (固定)
  disclaimer: "以下是 AI 模擬的辯論，不是真人說的，結論要靠真人確認。"   # 程式寫死，模型不能改
  personas: [Persona{id, name, role, age:int|None, background:str, is_synthetic:true,
                     grounded_in:[{pain_index:int, quote:str, url:str|None}]}]   # ≤6；grounded_in 只能引用 research_report 裡真的有的 evidence（程式檢查字串存在），沒有＝空陣列
  questions: [DebateQuestion{id, text, pro_label, con_label,
              turns:[{round:int, persona_id, stance:"pro"|"con"|"neutral", text}],           # 模型產
              stance_before/after: {persona_id: int(-100..100)} (模型產，標 AI 估計),
              pro_turns:int, con_turns:int,                                                  # 程式從 turns 算
              common_ground:[str]}]
  hypotheses: [Hypothesis{id, text, from_persona_id, question_id, needs:"interview"|"questionnaire"|"evidence", status:"unverified"}]
```
Gate **debate_decide**（stage=research，`multi_select=true`，`allow_text`）：`options[]`＝`focus-<persona/side>`（`preview:{group:"focus"}`，至多一個）＋`hyp-N`（`preview:{group:"hypothesis"}`，要排進驗證的假設）＋`skip`（略過第 4～6 步剩下的驗證，直接進概念書）。決定存 `state["debate_choice"]={focus, hypotheses[]}`。呼叫次數：**1 次 strong／lite**（整份一次產出，不逐句呼叫）。

### 4.4 第 5 步：`gap_questionnaire`（新交接物）
```
GapQuestionnaire(ArtifactBase):
  matrix: {features:[str], competitors:[str], cells:[[ "has"|"partial"|"none"|"unknown" ]], basis:"research_report"}   # 程式從 research_report.competitors[].features/weaknesses 組；模型沒提到＝"unknown"，不是 "none"
  opportunities: [{id, text, pain_index:int|None, to_verify:str, evidence_count:int}]                                  # 取自 research_report.opportunities
  gaps: [{id, question, kind:"info_gap"|"ai_only"|"evidence_sufficient", reason, hypothesis_id|None}]                  # 🤖
  questions: [{id, gap_id, text, helps_with, drafted_by:"ai"}]                                                          # 🤖 1 次 lite
  invites: []                          # 一定是空的：本機沒有對外服務，沒有真的寄出
  delivery: {mode:"copy", note:"本機 Demo 無法寄出連結；請複製或下載題目自行寄出，回收後在第 6 步貼回或上傳"}
```
Gate **expert_decide**（單選）：`export`（複製／下載題目，`GET /projects/{id}/questionnaire.md`）｜`interview`（用訪談補資料；下一步 evidence 卡有「進行訪談」開訪談頁，大綱仍可下載）｜`skip`。選 export／interview 後**不會**自動等回覆，流程停在 evidence gate 等使用者補資料。

### 4.5 第 6 步：`evidence_report`（新交接物）＋上傳 API
```
EvidenceFile{id, name, kind:"transcript"|"survey_csv"|"note", size, sha256, uploaded_at, consent:{scope:str, reviewer:str|None}}   # 使用者填同意範圍
Testimony{id, quote, file_id, locator:{line_start,line_end}, respondent_label:str, extracted_by:"ai"|"user",
          review_status:"pending"|"verified"|"rejected", hypothesis_ids:[str]}
Finding{id, statement, stance:"support"|"refute"|"mixed", testimony_ids:[str],
        respondent_count:int,        # 程式算：verified 證言的不同 respondent_label 數
        status:"verified"|"pending_review"|"unverified"}                     # 全部證言都 verified 才是 verified
EvidenceReport(ArtifactBase): files[], testimonies[], findings[],
        counts:{files, respondents, verified, pending}  # 全由程式算
        empty:bool                                       # 沒有任何 file → true，前端顯示空狀態
```
**證言回查是真的**：擷取 agent 回傳的 `quote` 必須是原檔裡的子字串（程式比對，找不到的直接丟棄並記在 `dropped`），`locator` 由程式填行號；使用者一定要逐則審核（verified／rejected），沒審核的永遠是 `pending`，結論最多到 `pending_review`。
API：
| 方法 路徑 | 說明 |
|---|---|
| `POST /projects/{id}/evidence/files`（multipart：file、`consent_scope`、`reviewer?`、`respondent_label?`）| txt／md／csv，≤1 MB；音訊／影片／圖片回 **415**「請先轉成逐字稿文字檔」；回 EvidenceFile |
| `GET /projects/{id}/evidence` | 目前的 EvidenceReport（沒有資料時 `empty:true`，不是 404） |
| `DELETE /projects/{id}/evidence/files/{fid}` | 刪檔（連同它的證言） |
| `POST /projects/{id}/evidence/extract` | 對已上傳檔案跑擷取（`evidence_extract` agent，1 次 lite／檔），回 202 |
| `POST /projects/{id}/evidence/testimonies/{tid}/review` | `{review_status:"verified"|"rejected"}` |
| `GET /projects/{id}/evidence/files/{fid}/raw?line=N` | 取原文（回查用：前端點「看證言」跳到那行） |
Gate **evidence**（stage=research）：`adopt`（採納目前的結論往下走；沒有任何真人資料時這個選項不存在，只有 `skip`）｜`interview`（進行訪談：**開訪談頁，不是決定**，不要送 decision；頁面資料 `context.interview_page_url`＝`GET /projects/{id}/interview`，送出用 `POST …/interview/sessions`，見 API.md）｜`skip`。`context.empty` 是 true 時前端顯示空狀態：「還沒有真人資料。你可以上傳訪談逐字稿，或略過這一步（概念書會標明『尚未用真人驗證』）。」

### 4.6 第 7 步：`GET /projects/{id}/concept`（唯讀，0 次 LLM）
```
Concept{ version, built_from:{brief_v, research_v, mvp_selected:[…], persona_debate_v|null, evidence_v|null},
  sections:[{id:"one_liner"|"audience"|"value"|"feasibility"|"roadmap"|"mvp"|"risks", title,
             status:"ready"|"partial"|"unverified"|"not_generated",
             items:[{label, text, source:"user"|"research"|"ai_guess"|"ai_simulated"|"human_verified", evidence_count?}]}],
  unverified:[{text, reason:"ai_guess"|"no_human_evidence"|"open_question"|"simulated"}]      # 「還沒驗證的地方」，程式從 field_sources、Evidence.source_type、open_questions、模擬項目算
  five_w1h:[{key:"who"|"when"|"where"|"what"|"why"|"how", text|null, source}] }
```
- `feasibility`／`risks`（第 4、7 段）本專案**不產生**（要多一次模型呼叫），回 `status:"not_generated"`，前端畫「這一段這次沒有產生」。
- `audience` 在沒有 persona_debate 時只有 target_users 文字；有的話附 personas（`source:"ai_simulated"`）。
- 任何 `source` 不是 `user`／`human_verified` 的內容，畫面都要讓人看得出來是 AI 推測／模擬。

### 4.7 第 9 步：`trial_notes.by_feature`（`TrialNotes.version=4`）
`[{feature, pages:[名稱], status:"works"|"screen_only"|"demo_data"|"no_screen", note}]`；規則見 `design/prodvigator_0to1/UIUX_評估_第8-9步.md` §3，同一功能多種狀況取最差；程式從現有資料組，0 次 LLM。

## 5. 畫面上每個數字從哪來

| 畫面數字 | 來源 | 備註 |
|---|---|---|
| 痛點「N 則引用」 | `len(pain_point.evidence)` | 不用 `frequency` |
| 痛點「N 則貼文」 | **不顯示** | `frequency` 是 AI 估計，只能標「AI 估計」 |
| 辯論「正方 7 則／反方 5 則」 | 程式數 `turns[].stance` | 模擬發言數，旁邊標 AI 模擬 |
| 辯論立場光譜（+60／−40） | 模型輸出 | 標「AI 估計」 |
| 競品矩陣「有／部分／沒有」 | 程式從 research_report 組；沒提到＝「未知」 | 不得把「沒提到」當「沒有」 |
| 問卷「4 題・約 4 分鐘」 | 題數＝`len(questions)`；分鐘＝題數×1（寫死規則，畫面寫「約」） | |
| 真人「10 位」「7/10 位」 | `EvidenceReport.counts`（verified 證言的不同 respondent_label 數） | 沒有真人資料＝空狀態，不顯示 0 位的圖表 |
| 概念書「5/6 項有真人或社群證據」 | 程式從 sections items 的 `source` 算 | |
| 原型「9 個畫面・22 個可以點的地方」 | `len(design_spec.pages)`、audit.controls 筆數 | 程式算 |
| 「6 項 4 項點得動」 | `trial_notes.by_feature` | 程式算 |

## 6. graph 變更（新順序）

```
research → gate_pain(select_pain) → persona_debate → gate_debate(debate_decide)
  → gap_analysis → gate_expert(expert_decide) → gate_evidence(evidence)
  → pm_mvp → gate_mvp(select_mvp；context.concept_url) → uiux_design → …（之後不變）
```
- 第 4～6 步每個 gate 都有 `skip`；`skip` 在 debate_decide 選到＝**略過剩下的第 4～6 步**（`state["validation"]="skipped"`），直接進 pm_mvp。建立專案時 `options.validation:"off"` 可整段關掉（Demo 預設值由 PM 決定；預錄包的流程不變）。
- 被略過／沒做的步驟，概念書的「還沒驗證的地方」會寫明（`no_human_evidence`）。
- 既有 4 個 gate、撤回（reopen）、驗收退回迴圈不變；新 gate 也可撤回（沿用 SqliteSaver 分叉）。
- 預錄包（`.i2p.zip`）是快照，舊包照樣能匯入與回放；要在 Demo 看到新關卡需要重錄（真模型，需 PM 核准）。

## 7. 順序與工作分配

| 順序 | 項目 | 架構師 | 其他 | 交付後通知 Dev A |
|---|---|---|---|---|
| 1 | `pending_action`／`status_label`／`mode` | 0.5 | 🎨 外殼 | API.md「快照新欄位」 |
| 2 | select_pain gate（第 3 步） | 0.75 | 🤖 0.25、🎨 | context.pain_points 形狀 |
| 3 | field_sources／assumptions＋草稿（第 2 步） | 0.5 | 🤖 0.5、🎨 | `meta.draft`、`__skip__` |
| 4 | concept 端點（第 7 步） | 1 | 🎨 | `/concept` JSON |
| 5 | by_feature（第 9 步） | 0.5 | 🎨 | trial_notes v4 |
| 6 | 第 4～6 步 schema＋gate＋上傳 API＋graph | 約 3.5 | 🤖 agent 約 4.5、🎨 | 第 4.3～4.5 節 |

## 8. 已定案的細節（UIUX SPEC 第 11 節的 6 點；12/20）

後端實作排在「測完」之後；欄位以這裡為準，實作時同步更新 API.md。

1. **第 5 步矩陣「本案概念」欄**：加 `matrix.ours:[ "yes"|"to_verify"|"later"|null ]`（與 `features` 同順序）＋ `matrix.ours_basis:"mvp_suggestions"`。由程式把每個功能列對到 `research_report.mvp_suggestions`（標題比對）：priority must→`yes`（✓）、should→`to_verify`（待驗證）、could→`later`（後續）；對不到＝`null`（畫「—」）。此時還沒選 MVP，所以欄位下方要寫「依研究報告的 MVP 建議，還沒選」。
2. **競品中繼資料**：加 `matrix.competitor_meta:[{name, url|null, ai_inferred:bool}]`（與 `competitors` 同順序）；`ai_inferred` ＝ 該競品沒有 url（只有模型推測）。前端不用再去對研究報告。
3. **訪談大綱下載**：`GET /projects/{id}/interview-outline.md`（`expert_decide` 選 `interview` 時給；內容由 `gap_questionnaire.questions` 轉成開放式訪談題，程式組，0 次 LLM）。`questionnaire.md` 不變。
4. **概念書 items 分組**：`item` 加選填 `kind` 與 `group`：
   - `value` 段：`kind:"statement"|"highlight"`（價值主張一句話／核心體驗亮點）；
   - `mvp` 段：`kind:"do"|"dont"`（做什麼／明確不做）；
   - `roadmap` 段：`group:"must"|"should"|"could"`（取 `mvp_suggestions.priority`，一欄一組）。
   沒有 `kind`／`group` 的 item 前端退回一般清單。「設計取捨與衝突清單」本專案不產生，維持隱藏。
5. **第 8 步風格預覽**：`checkpoint.context.style_previews[option_id] = {preview_url, screens:[{route, name, image_url}], metrics, error|null}`（`select_style` 卡片；Dev B 的 `build_style_previews` 結果由 graph 在建立 gate 前呼叫；建置失敗的提案 `error` 有文字、其餘欄位為空，前端退回色票卡）。
6. **第 9 步巡檢控制項**：`GET /projects/{id}/poc/controls?version=N`（預設最新版）→ `{available:bool, version, controls:[{route,label,to_route,outcome,kind,testid,detail}], summary:{usable,total,skipped,truncated,fake_feature_pages:[route]}}`；來源是該版本目錄 `poc_meta.json` 的 `audit_controls`／`audit_summary`（Dev B 的 `save_audit`）；沒有資料時 `available:false`（200，不是 404），前端顯示「這一版沒有巡檢資料」。誰在驗收／smoke 後呼叫 `save_audit` 要接線：由我在 graph 的 verify 之後接（讀 AI 工程師 smoke 已經跑的 audit 結果，不另外多跑一次巡檢）；若 smoke 沒有回傳完整 result 再請 AI 工程師回傳。


## 9. 第 4～6 步實作紀錄（12/20，已接上，預設關）
- 開關：`options.validation:"on"`（或 `IDEA2POC_VALIDATION=1`）；graph：`research → [gate_pain] → persona_debate → gate_debate → gap_analysis → gate_expert → gate_evidence → pm_mvp`；`skip`（debate 或 expert 選）→ `state.validation="skipped"` 直接進 pm_mvp。詳見 docs/API.md「第 4～6 步」。
- 與 §4.5 不同的地方：① 路徑是 `/real-evidence/...`（`/evidence/` 已被驗收截圖用掉）；② 上傳用 JSON `{name,text,consent_scope,…}`，沒有 multipart（沒有 python-multipart 依賴）；③ evidence gate 的 `adopt` 選項一直存在，沒有審核通過的證言時決定回 409，畫面請依 `counts.verified` 停用；④ 新增選填欄位 `dropped`、`cell_basis`、`one_sided`。
- Agent：`backend/agents/research/zero_to_one.py`（AI 工程師）：`persona_debate`、`gap_questionnaire`（調度器的 key：`persona_debate`、`gap_analysis`）、`extract_evidence`（由上傳 API 呼叫，不在圖裡）。沒有真 Agent 或 `IDEA2POC_AGENTS=fake` 時用 `backend/app/validation.py` 的假資料。
