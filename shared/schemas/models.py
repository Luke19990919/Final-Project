"""交接物資料契約 v0.1（唯一真相）。

改動規則：改欄位前先通知所有人（PM 副本）。新增欄位請給預設值（向下相容）；
刪除／改名／改型別屬於 breaking change，需遞增 SCHEMA_VERSION。
執行 `python shared/schemas/export.py` 重新匯出 JSON Schema。
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal, Optional, Union

import warnings

from pydantic import BaseModel, ConfigDict, Field

warnings.filterwarnings("ignore", message=".*shadows an attribute.*")

SCHEMA_VERSION = "0.1.0"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- 共用
class Stage(str, Enum):
    """五個階段（時間軸順序）。"""
    clarify = "clarify"      # ① 釐清需求
    research = "research"    # ② 研究
    design = "design"        # ③ 設計
    develop = "develop"      # ④ 開發
    verify = "verify"        # ⑤ 驗收


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ArtifactBase(Base):
    """所有交接物共用欄位。Agent 可以不填，由調度器在存檔時蓋章
    （project_id／version／created_by／created_at）。"""
    project_id: str = ""
    version: int = 1
    created_by: str = ""          # pm | research | uiux | dev
    created_at: datetime = Field(default_factory=_now)


# ---------------------------------------------------------------- IdeaBrief  (#0 → 全部)
class AcceptanceCriterion(Base):
    id: str                                  # 例 "AC-1"
    description: str                         # 必須可被檢查（可操作、可觀察）
    type: Literal["functional", "visual"]    # functional→退回 dev；visual→退回 uiux
    maps_to_feature: Optional[str] = None
    source: Optional[Literal["feedback"]] = None   # 程式依使用者試用回饋補上的 AC（不是 PM 產生的）；一般 AC 為 null


class Assumption(Base):
    """需求草稿裡 IdeaBrief 原本沒有的幾列：現有替代方案／需求假設／商業假設／研究方法／判定條件。"""
    id: str
    kind: Literal["alternative", "demand", "business", "research_method", "decision_rule"]
    text: str
    source: Literal["user", "ai_guess"] = "ai_guess"       # 使用者說的，還是 AI 先假設的（略過的題目一律 ai_guess）


class IdeaBrief(ArtifactBase):
    title: str
    one_liner: str
    target_users: list[str] = []
    pain_points: list[str] = []
    must_have: list[str] = []
    nice_to_have: list[str] = []
    constraints: list[str] = []
    acceptance_criteria: list[AcceptanceCriterion] = []
    open_questions: list[str] = []
    field_sources: dict[str, Literal["user", "ai_guess"]] = {}   # 上面各欄位（target_users、pain_points、must_have、constraints…）的來源；沒有的欄位＝不知道（畫面不貼標籤）
    assumptions: list[Assumption] = []                           # 草稿表格多出來的幾列，各自標來源


# ---------------------------------------------------------------- ResearchReport  (#1 → #0、#2)
class Evidence(Base):
    url: Optional[str] = None                # source_type=AI推測 時可為 None
    quote: str
    source_type: Literal["爬蟲", "搜尋", "AI推測"]


class PainPoint(Base):
    summary: str
    frequency: int = 1                       # 出現次數／聲量
    evidence: list[Evidence] = []


class Competitor(Base):
    name: str
    url: Optional[str] = None
    features: list[str] = []
    pricing: str = ""
    strengths: list[str] = []
    weaknesses: list[str] = []
    user_complaints: list[str] = []
    sources: list[str] = []                  # 來源網址
    ai_inferred: bool = False                # 沒有來源、由 AI 推測的競品


class MvpSuggestion(Base):
    id: str                                  # 例 "mvp-1"
    title: str
    rationale: str = ""
    priority: Literal["must", "should", "could"] = "should"
    pain_refs: list[str] = []                # 這個功能解決哪些痛點："pain-1"、"pain-2"…＝research_report.pain_points 的順序（從 1 起）；舊報告為空


class ResearchReport(ArtifactBase):
    keywords: list[str] = []
    pain_points: list[PainPoint] = []
    competitors: list[Competitor] = []       # 至少 3 家（Agent 自行保證）
    opportunities: list[str] = []
    mvp_suggestions: list[MvpSuggestion] = []


# ---------------------------------------------------------------- DesignSpec  (#2 → #3、#1)
class StyleOption(Base):
    id: str
    name: str
    rationale: str = ""                      # 為什麼適合這個客群
    audience: str = ""                       # 適合的客群
    recommended: bool = False                # #2 推薦這一套（把關 3 顯示「建議」badge，理由用 rationale）
    tokens: dict = {}                        # design tokens（色彩、字體、圓角、間距…）


class Page(Base):
    name: str
    route: str = ""                          # 例 "/"、"/book/:id"
    purpose: str = ""
    maps_to_feature: str = ""                # 對應 IdeaBrief.must_have 的哪一項
    # 字串（僅名稱）或 dict（至少有 type：navbar|hero|search|filter|card_grid|list|detail|form|text|section_title，
    # 其餘參數照 Dev B codegen 規格）
    components: list[Union[str, dict]] = []
    states: list[str] = []                   # 例 ["empty","loading","error"]
    copy: dict[str, str] = {}                # 文案 key → 文字


class DesignSpec(ArtifactBase):
    app_name: str = ""
    nav: list[dict] = []                     # [{label, to}]
    data_model: dict = {}                    # {collection: {rows:[...]}} 給 #3 當假資料
    user_flow: str = ""                      # Mermaid 原始碼
    pages: list[Page] = []
    style_options: list[StyleOption] = []
    chosen_style: Optional[StyleOption] = None   # 使用者選定風格後才有


# ---------------------------------------------------------------- POCBuild  (#3 → #1、#0)
# 注意：POCBuild 的 `version` 即 POC 版本號（每次 build 存一個新 artifact 版本）。
class POCBuild(ArtifactBase):
    preview_url: str
    source_path: str = ""
    features_implemented: list[str] = []
    known_limitations: list[str] = []
    build_log: str = ""


# ---------------------------------------------------------------- AcceptanceReport  (#1 → #0、#2、#3)
class CriterionResult(Base):
    criterion_id: str
    status: Literal["pass", "fail", "unknown"]
    evidence_screenshot: Optional[str] = None
    owner: Optional[Literal["uiux", "dev"]] = None   # status=fail 時必填
    note: str = ""


class AcceptanceReport(ArtifactBase):
    poc_version: int
    results: list[CriterionResult] = []
    verdict: Literal["pass", "fail", "unknown"]
    round: int = 1                            # 第幾輪驗收（1 起算）


# ---------------------------------------------------------------- TrialNotes  (試用把關：試用前告訴使用者的三份清單)
# 放在 trial 把關點的 checkpoint.context["trial_notes"]（不是交接物；每個試用把關點一份，對應當時的 POC 版本）。
class TrialItem(Base):
    id: str                                  # 穩定 id：feat-1／gap-1／smoke-3／sim-1（畫面當 key 用）
    name: str                                # 給使用者看的功能名稱
    detail: str = ""                         # 一句白話說明（為什麼尚未實作／怎麼模擬）
    source: Literal["feature", "vocabulary_gap", "custom_gap", "no_effect", "error", "dead_link", "fake_page", "unmet_request", "constraint", "component", "mvp_flag", "mechanism"] = "feature"
    page: Optional[str] = None               # 所在頁面（可能沒有）


class SmokeSummary(Base):
    works: int = 0                           # 巡檢中「操作後正常」的項目數
    total: int = 0                           # 巡檢的全部項目數（可用功能 works/total）


class FeedbackStep(Base):
    agent: Literal["pm", "uiux", "dev"]
    what: str                                # 這個 Agent 做了什麼（白話一句）
    changed: Optional[bool] = None           # uiux：設計規格的頁面／元件是否真的有變；dev：修正是否真的套用到程式；pm 為 null


class LastFeedback(Base):
    n: int                                   # 這是使用者第幾次回饋
    quote: str                               # 使用者原話
    kind: Literal["fix", "new_feature", "unknown"] = "unknown"      # PM 分流結果
    targets: list[Literal["uiux", "dev"]] = []
    summary: str = ""                        # PM 分流的一句摘要
    steps: list[FeedbackStep] = []           # 之後各 Agent 做了什麼（依時間）
    deferred: list[str] = []                 # 同一則回饋裡「這一輪不處理」的新功能原話
    repeated: bool = False                   # 同樣的要求連續兩次回饋都出現


class UnmetCriterion(Base):
    """驗收結束時還沒通過的需求驗收條件（不含功能巡檢 SMOKE-*）；整體驗收不是 pass 時才有。"""
    id: str                                  # AC-2
    description: str = ""                    # 需求書的驗收條件描述
    status: Literal["fail", "unknown"]       # fail＝未通過；unknown＝無法判定（需要人工確認）
    owner: Optional[Literal["uiux", "dev"]] = None   # fail 時的歸屬：uiux＝介面、dev＝功能；unknown 為 null
    reason: str = ""                         # 白話原因（取自驗收備註 note）
    evidence_screenshot: Optional[str] = None


class FeatureStatus(Base):
    """第 9 步「概念書的 MVP 功能，原型都做了嗎」的一列（程式從現有資料組，不用模型）。"""
    feature: str                             # 功能名稱（已選的 MVP；沒有就用需求書的必做功能）
    pages: list[str] = []                    # 對應的畫面名稱（design_spec.pages[].maps_to_feature）
    routes: list[str] = []
    status: Literal["works", "screen_only", "demo_data", "no_screen"]   # 點得動｜只有畫面還不能點｜用示範資料代替｜沒有對應畫面
    note: str = ""
    checked: bool = False                    # 這一列有沒有巡檢資料（audit_controls）支持；False＝只是依可用功能清單判斷


class TrialNotes(Base):
    version: int = 4
    usable: list[TrialItem] = []             # ① 可以試用的功能
    not_implemented: list[TrialItem] = []    # ② 尚未實作（詞彙表缺口、custom 缺口、巡檢 no_effect／error／dead_link）
    simulated: list[TrialItem] = []          # ③ 以模擬方式呈現（brief.constraints 的模擬項、voice_input／photo_capture／ai_result 元件）
    smoke: Optional[SmokeSummary] = None     # 沒有巡檢資料（舊專案、mock）時為 null
    feedback: Optional[LastFeedback] = None  # 上一次使用者回饋的處理結果；第一次試用（沒有回饋過）為 null
    by_feature: list[FeatureStatus] = []     # v4：依功能整理（同一功能多種狀況取最差：沒有畫面 > 只有畫面 > 示範資料 > 點得動）
    unmet_criteria: list[UnmetCriterion] = []  # v3：驗收整體不是 pass 時，還沒通過的驗收條件（先未通過、後無法判定；依編號排序）


# ---------------------------------------------------------------- Checkpoint  (#0 ↔ 使用者)
class CheckpointKind(str, Enum):
    confirm_brief = "confirm_brief"    # 把關點 1：確認需求
    select_pain = "select_pain"        # 研究後：勾選要採納哪些痛點往下做（多選；預設關，options.pain_gate=true 可開）
    select_mvp = "select_mvp"          # 把關點 2：選定 MVP 範圍（多選）
    select_style = "select_style"      # 把關點 3：選定介面風格
    trial = "trial"                    # 把關點 4：試用 POC


class CheckpointOption(Base):
    id: str
    label: str
    description: str = ""
    recommended: bool = False                # #0 推薦此選項 → 前端顯示「建議」badge
    recommend_reason: Optional[str] = None
    preview: Optional[dict] = None           # select_style：StyleOption.tokens（前端畫色票）；其他把關點留空


class CheckpointDecision(Base):
    option_ids: list[str] = []         # 單選就只有一個
    text: str = ""                     # 自由文字回饋（可選）


class Checkpoint(Base):
    id: str = ""
    project_id: str = ""
    stage: Stage
    kind: CheckpointKind
    seq: int = 1                       # 同一 kind 第幾次（退回重做會累加）
    question: str
    options: list[CheckpointOption] = []
    multi_select: bool = False
    allow_text: bool = True
    status: Literal["pending", "decided"] = "pending"
    context: dict = {}                 # 給前端的補充（例：驗收是否已升級給使用者）
    superseded: bool = False           # 已被「撤回決策」作廢（它或它之前的決定被重新決定了）
    reopened_from: Optional[str] = None   # 這個把關點是由哪個舊把關點撤回後重開的
    user_decision: Optional[CheckpointDecision] = None
    created_at: datetime = Field(default_factory=_now)
    decided_at: Optional[datetime] = None


# ---------------------------------------------------------------- 對話
class ChatOption(Base):
    label: str
    desc: str = ""                           # 選項的第二行說明（例「65 歲以上，自己管藥」）


class ChatQuestion(Base):
    """#0 一問一答的單一問題（每輪 ≤3 題，要給選項）。"""
    id: str
    text: str
    options: list[Union[str, ChatOption]] = []   # 舊格式（字串）與新格式 {label, desc} 都收；前端一律當 {label, desc} 讀（字串＝label、desc 空）
    allow_free_text: bool = True
    field: Optional[str] = None              # 這題在補哪一欄（草稿表格用）：IdeaBrief 的欄位名，或 Assumption.kind（alternative／demand／…）


# ---------------------------------------------------------------- 註冊表
ARTIFACT_MODELS: dict[str, type[ArtifactBase]] = {
    "idea_brief": IdeaBrief,
    "research_report": ResearchReport,
    "design_spec": DesignSpec,
    "poc_build": POCBuild,
    "acceptance_report": AcceptanceReport,
}
ARTIFACT_TYPES = list(ARTIFACT_MODELS)
