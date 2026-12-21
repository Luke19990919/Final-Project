"""Agent 介面約定（所有 Agent 照這個替換假資料）。

    def run(state: dict) -> dict

- `state` 是一份純 JSON 的 dict（可序列化）；Agent 讀需要的 key、寫自己負責的 key，回傳 state。
- 回傳的交接物會被調度器用 shared/schemas 驗證並存檔（自動蓋 project_id/version/created_by/created_at），
  驗證失敗＝這個節點失敗（專案 status=failed，可 POST /retry）。
- Agent 想對使用者說話：state["messages"].append({"role":"assistant","agent":"pm","content":"…"})
- LLM 用量：呼叫 backend.app.usage.record_usage(...)；或註冊 sink（見 usage.py）。
- 不要自己存 DB、不要呼叫 interrupt；等待使用者由調度器處理。

進入點（模組路徑 → 找不到時自動退回 backend/app/fakes 的假資料）：
  pm_clarify  backend.agents.pm.agent.run           讀 idea, pm.answers → 寫 pm.pending_questions / awaiting_user / idea_brief
  pm_mvp      backend.agents.pm.mvp.run             讀 research_report, user_feedback → 寫 mvp_candidates
  persona_debate backend.agents.research.debate.run 讀 idea_brief, research_report, selected_pain_* → 寫 persona_debate（程式再整理：免責聲明、引用查證、次數）
  gap_analysis   backend.agents.research.gap.run    讀 idea_brief, research_report, persona_debate, debate_choice → 寫 gap_questionnaire（opportunities/gaps/questions；matrix 由程式組）
  evidence_extract backend.agents.research.evidence.run 讀 state['evidence_extract_input']={file_id,name,text,respondent_label,hypotheses[{id,text}]} → 寫 state['evidence_extract_output']={testimonies:[{quote,respondent_label,hypothesis_ids}],findings:[{statement,stance,quotes[]}]}（quote 必須逐字出現在原檔，否則被程式丟掉）
  research    backend.agents.research.agent.run     讀 idea_brief → 寫 research_report
  uiux        backend.agents.uiux.agent.run         依 state["task"]: design | finalize | revise
  dev         backend.agents.dev.agent.run          依 state["task"]: build | fix
  verify      backend.agents.research.acceptance.run 讀 idea_brief, design_spec, poc_build → 寫 acceptance_report

State 欄位（TypedDict 僅供說明）：
"""
from __future__ import annotations

from typing import Any, Callable, TypedDict

AgentFn = Callable[[dict], dict]


class ProjectState(TypedDict, total=False):
    # 調度器維護（Agent 唯讀）
    project_id: str
    idea: str                      # 使用者原始想法
    stage: str                     # clarify|research|design|develop|verify
    round: int                     # 驗收／退回輪數（0 起算，每次 verify 完 +1）
    task: str                      # uiux: design|finalize|revise；dev: build|fix
    messages: list[dict]           # [{role: user|assistant, agent?, content}]
    options: dict                  # 專案選項（demo 用，例 {"fake_rejections": 1}）
    selected_mvp: list[dict]       # 使用者選定的 MVP [{id,title,description}]
    selected_pain_points: list[str]  # select_pain 關卡採納的痛點摘要（沒有這關或關掉時缺；pm_mvp 只針對這些痛點提 MVP）
    selected_pain_ids: list[str]   # 同上的 id：["pain-2", …]（順序＝research_report.pain_points，從 1 起），對 MvpSuggestion.pain_refs
    pain_note: str                 # 使用者勾痛點時的補充文字
    chosen_style: dict             # 使用者選定的 StyleOption 完整 dict（uiux task=finalize 才有）
    user_feedback: str             # 使用者在把關點留的文字（修改需求／試用回饋）
    acceptance_first_run: bool     # verify 專用：True＝還沒出現過試用把關；撤回重做後為 False（展示用的指定退回／stub 此時不得再生效）
    feedback_for: dict             # 驗收退回時給 uiux/dev 的問題清單：{"issues":[CriterionResult…], "keep_passing":[{id,description,evidence_screenshot}]（最近一輪已通過的需求驗收條件，修正時不可改壞）, "user_note"?}
    # #0 PM（clarify）
    pm: dict                       # {answers: {qid: text}, pending_questions: [ChatQuestion…], round: int}
    awaiting_user: bool            # True＝還要問使用者，調度器會暫停等回答
    mvp_candidates: list[dict]     # [{id,title,description}] → 把關點 2 的選項
    # 交接物（dict 形式，欄位見 shared/schemas）
    idea_brief: dict
    research_report: dict
    design_spec: dict
    poc_build: dict
    acceptance_report: dict
    llm_usage: list[dict]
