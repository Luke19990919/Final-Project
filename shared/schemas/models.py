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

from pydantic import BaseModel, ConfigDict, Field, field_validator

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
    source: Optional[Literal["feedback", "differentiator"]] = None   # feedback＝程式依使用者試用回饋補上的 AC；differentiator＝使用者在 select_mvp 勾了 AI 差異化選項，程式補的 AC（maps_to_feature＝差異化功能名稱前 40 字）；一般 AC 為 null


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
    quality_warnings: list[str] = []         # #0 自查後仍存在的品質問題（白話一句一條；舊資料為空）
    ai_items: dict[str, list[str]] = {}      # {欄位名: [AI 自己補、使用者沒說過的那幾項]}；一欄裡只要有一項是 AI 補的，field_sources 整欄就是 ai_guess，這裡再逐項標示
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
    evidence: list[Evidence] = []            # 可以是空的（沒有佐證）；不要拿 AI 推測冒充證據
    rationale: str = ""                      # 模型推測這個痛點的理由，固定寫成「AI 推測：〈理由〉」；畫面可顯示成說明，絕對不放進 evidence
    unsupported: bool = False                # True＝沒有找到佐證（研究卡與第 5 步照實寫「沒有找到佐證」）；契約對 evidence 為空的痛點自動設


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
    source: Optional[Literal["research", "brief_features", "differentiator"]] = None   # brief_features＝研究沒有產出建議，由需求書的必要功能降級組成（契約補的，並帶 warnings）；differentiator＝由差異化重點轉成（differentiator_ref 指回哪一條）；None＝研究產出
    differentiator_ref: Optional[str] = None  # 這個建議來自哪一條差異化重點："diff-1"…＝research_report.differentiators[].id；指到不存在的 id 時契約清成 None 並把 source 改回 research


class DifferentiatorDemo(Base):
    """差異化功能的示範操作（研究 Agent 寫、程式檢查；驗收條件用它寫出「輸入什麼、預期出現什麼」，不編造）。"""
    how: Literal["say", "type", "click"]     # 用說的／在某欄打字／點某個按鈕
    input: str = ""                          # 說或打的那句話（say／type）
    where: str = ""                          # 要打字的欄位或要點的按鈕名稱（type／click）
    button: str = ""                         # type 之後要按的送出鈕（可空）
    expect: list[str] = []                   # 做完畫面上會出現的字，1～3 個；至少一個不是使用者自己說或打的字（看得出 AI 做了事）


class Differentiator(Base):
    """差異化重點：我們能做、競品做不到（或做不好）的一件事。研究步驟的競品分析卡讀這些欄位。"""
    id: str = ""                             # "diff-1"…；沒給由契約依順序補
    feature: str                             # 這個差異化功能／做法
    what_competitors_lack: str = ""          # 競品缺的是什麼（白話一句）
    which_competitors: list[str] = []        # 哪幾家競品缺（對應 competitors[].name；可為空）
    ai_automation: str = ""                  # AI 在這裡自動做什麼（讓使用者不用手動）；沒有就留空，不要硬編
    evidence: list[Evidence] = []            # 佐證（網址＋引用）；可以是空的，不要拿 AI 推測冒充證據
    unsupported: bool = False                # True＝沒有找到佐證（契約對 evidence 為空的自動設）
    demo: Optional[DifferentiatorDemo] = None   # 示範操作（驗收條件用）；沒有或程式檢查不合格＝None


class ResearchReport(ArtifactBase):
    keywords: list[str] = []
    pain_points: list[PainPoint] = []
    competitors: list[Competitor] = []       # 目標 3 家以上；不足時照實交出（0 家也可以），研究 Agent／契約在 warnings 寫「這次只找到 N 家」，研究卡照實顯示
    opportunities: list[str] = []
    mvp_suggestions: list[MvpSuggestion] = []
    differentiators: list[Differentiator] = []   # 差異化重點（競品分析卡用）；沒有就是空陣列並在 warnings 說明，不失敗
    warnings: list[str] = []                 # 降級交出的原因（白話一句一條；研究 Agent 或契約 degrade 補，研究卡照實顯示）；沒有＝完整


# ---------------------------------------------------------------- DesignSpec  (#2 → #3、#1)
class StyleOption(Base):
    id: str
    name: str
    rationale: str = ""                      # 為什麼適合這個客群
    audience: str = ""                       # 適合的客群
    recommended: bool = False                # #2 推薦這一套（把關 3 顯示「建議」badge，理由用 rationale）
    tokens: dict = {}                        # design tokens（色彩、字體、圓角、間距…）
    # 主題個性（全為選填；沒給＝維持預設外觀，不認得的值 Dev B 略過並寫警告）：
    #   card_style: outline|flat|raised|bold；density: cozy|comfortable|compact|roomy；
    #   header: bar|solid|glass|minimal；button_shape: rounded|pill|square；
    #   font_heading（CSS font-family）、shadow（CSS box-shadow）、font_size（14～32px）
    metrics: dict = {}                       # 程式從 tokens 算出的 {contrast, button_contrast, body_px}（小數 1 位）；算不出來的鍵不放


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


class DesignWarning(Base):
    """#2 設計時自動修補／沒修好的一件事。plain 給使用者（試用卡「設計時自動修補了 N 處」），detail 給開發者與 #1 驗收。"""
    plain: str = ""                          # 給使用者看的白話一句；空字串＝不顯示（內部檢查錯誤一律空）
    detail: str = ""                         # 工程版說明（開頭可帶（類別）），例「（本地補救）AC-1：「查詢」→ 首頁 filter.apply_label」
    kind: Literal["", "fixed", "unresolved", "invariant", "internal"] = ""   # fixed 系統補的｜unresolved 自我檢查沒過照樣交出｜invariant 不變條件剩下的｜internal 內部檢查出錯


class DesignSpec(ArtifactBase):
    app_name: str = ""
    nav: list[dict] = []                     # [{label, to}]
    data_model: dict = {}                    # {collection: {rows:[...]}} 給 #3 當假資料
    user_flow: str = ""                      # Mermaid 原始碼
    pages: list[Page] = []
    style_options: list[StyleOption] = []
    chosen_style: Optional[StyleOption] = None   # 使用者選定風格後才有
    key_screens: list[dict] = []             # [{route, name, why}]：風格預覽要截的關鍵畫面（#2 挑；沒有就由 Dev B 依頁面自動挑）
    layout: dict = {}                        # {archetype, nav, variants, why}：版面型態（UIUX 寫、Dev B 讀）；值清單以 Dev B 模板實際支援的為準，這裡先用字串；空＝用預設版面
    # build 前查資料的計畫（UIUX 寫）：[{id, domain?("medical"|其他), subject_field?(表單裡填名稱的欄位名), subjects:[名稱，最多 5 個], topics:[{key,label}]}]；
    # topics[].key 必須等於表單要填的欄位名稱（例「副作用」）；元件 {type:"ai_lookup", plan_id}。空＝不查。
    lookup_plan: list[dict] = []
    changed_pages: Optional[list[str]] = None   # 修訂時標出這次有變動的頁面 route（提示與交叉檢查；Dev B 以每頁規格 hash 為準，不一致時以 hash 為準並記 internal warning）。None＝第一次設計或不是修訂；[]＝修訂但沒有頁面變動；新增、刪除的頁面也列入（刪除的 route 不在 pages 裡）
    warnings: list[DesignWarning] = []       # #2 設計時自動修補／沒修好的事；plain 非空的才會列在試用卡。舊資料（字串）自動轉成 {plain:"", detail:字串, kind:""}（「（內部檢查）」開頭的 kind=internal）

    @field_validator("warnings", mode="before")
    @classmethod
    def _legacy_warnings(cls, v):
        out = []
        for x in v or []:
            if isinstance(x, str):
                x = {"plain": "", "detail": x, "kind": "internal" if x.lstrip().startswith(("（內部檢查）", "(內部檢查)")) else ""}
            out.append(x)
        return out
    known_limitations: list[str] = []        # 已知限制（使用者看得懂的一句話；UIUX 依通用類別條件寫，例「外語單字不會念出來」；Dev B 原文複製到試用卡）
    main_task: Optional[dict] = None         # {name, steps, path:[route]}：使用者完成主要任務的路徑；首頁走不到時為 None


# ---------------------------------------------------------------- LookupData  (#1 → #3、#0；build 前查好，POC 執行時不連網)
LOOKUP_DISCLAIMER_MEDICAL = "僅供參考，請以醫師、藥師、獸醫師等專業人員說明為準"
LOOKUP_DISCLAIMER_GENERAL = "資料是建置時從網路查得，可能已過時，請以官方來源為準"


class LookupSource(Base):
    url: str
    title: str = ""
    retrieved_at: str = ""                   # 查到的日期（YYYY-MM-DD）
    site: str = ""                           # 來源名稱（例「食藥署」「品牌官網」），畫面顯示用
    kind: str = ""                           # official｜professional｜brand｜market｜other


class LookupTopic(Base):
    found: bool = False                      # 沒有出處（url＋日期）就一定是 false
    text: str = ""                           # found=false 時為空，不編內容
    sources: list[LookupSource] = []


class LookupItem(Base):
    plan_id: str
    subject: str
    aliases: list[str] = []                  # 別名（例 Amlodipine、脈優）；元件比對名稱＋別名
    topics: dict[str, LookupTopic] = {}      # key＝lookup_plan.topics[].key＝表單欄位名稱


class LookupData(ArtifactBase):
    status: Literal["ok", "partial", "off", "offline", "failed"] = "failed"   # ok 全查到｜partial 部分查到｜off 被關掉｜offline 沒網路｜failed 搜尋失敗／全沒查到
    searched_at: Optional[str] = None
    items: list[LookupItem] = []
    not_found: list[str] = []                # 一個主題都沒查到的名稱（程式算）
    disclaimer: str = LOOKUP_DISCLAIMER_GENERAL   # 程式固定；醫療類為 LOOKUP_DISCLAIMER_MEDICAL，元件照抄
    note: str = ""                           # 一句白話：沒查到的原因
    searches: int = 0                        # 實際搜尋次數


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
    cause: Optional[Literal["poc", "tool", "ai_unavailable", "template_limit"]] = None
    # 沒通過（fail／unknown）的原因類別（AI 工程師的驗收產生）：poc＝POC 本身有問題｜tool＝驗收工具自己的錯（例：計畫網址不對、404）｜
    # ai_unavailable＝AI 暫時不能用（限速／額度）｜template_limit＝基礎模板做不到。通過項為 null；舊資料沒有這欄＝null，一律當 poc 看


class AcceptanceReport(ArtifactBase):
    poc_version: int
    results: list[CriterionResult] = []
    verdict: Literal["pass", "fail", "unknown"]
    round: int = 1                            # 第幾輪驗收（1 起算）
    cause_counts: dict[str, int] = {}         # 程式算：沒通過項各原因類別的數量，四個鍵一定都有 {poc,tool,ai_unavailable,template_limit}；cause 為 null 的沒通過項算 poc；舊資料沒有這欄＝{}


# ---------------------------------------------------------------- TrialNotes  (試用把關：試用前告訴使用者的三份清單)
# 放在 trial 把關點的 checkpoint.context["trial_notes"]（不是交接物；每個試用把關點一份，對應當時的 POC 版本）。
class TrialItem(Base):
    id: str                                  # 穩定 id：feat-1／gap-1／smoke-3／sim-1（畫面當 key 用）
    name: str                                # 給使用者看的功能名稱
    detail: str = ""                         # 一句白話說明（為什麼尚未實作／怎麼模擬）
    source: Literal["feature", "vocabulary_gap", "custom_gap", "no_effect", "error", "dead_link", "fake_page", "unmet_request", "constraint", "component", "mvp_flag", "mechanism", "lookup", "lookup_empty"] = "feature"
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
    kind: Literal["fix", "new_feature", "new_capability", "unknown"] = "unknown"      # PM 分流結果（new_capability＝要 AI 上網查資料等 POC 本來做不到的能力）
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


class TrialFix(Base):
    text: str                                # 白話一句
    kind: Literal["fixed", "unresolved", "invariant"] = "fixed"   # fixed→標「系統補的」；unresolved／invariant→標「可能看得出來的小問題」


class TrialNotes(Base):
    version: int = 4
    usable: list[TrialItem] = []             # ① 可以試用的功能
    not_implemented: list[TrialItem] = []    # ② 尚未實作（詞彙表缺口、custom 缺口、巡檢 no_effect／error／dead_link）
    simulated: list[TrialItem] = []          # ③ 以模擬方式呈現（brief.constraints 的模擬項、voice_input／photo_capture／ai_result 元件）
    looked_up: list[TrialItem] = []          # ④ 真實資料（build 時從網路查的，有出處與日期；不是模擬）
    lookup_not_found: list[str] = []         # build 時查不到的名稱（元件會照實說「示範版沒有查到資料」）
    lookup_disclaimer: Optional[str] = None  # 有查資料時的固定聲明（醫療類「僅供參考，請以醫師、藥師說明為準」）
    smoke: Optional[SmokeSummary] = None     # 沒有巡檢資料（舊專案、mock）時為 null
    feedback: Optional[LastFeedback] = None  # 上一次使用者回饋的處理結果；第一次試用（沒有回饋過）為 null
    by_feature: list[FeatureStatus] = []     # v4：依功能整理（同一功能多種狀況取最差：沒有畫面 > 只有畫面 > 示範資料 > 點得動）
    auto_fixed: list[TrialFix] = []          # 設計時自動修補了哪些處（來自 design_spec.warnings 的 plain，非空才列；試用卡預設收合顯示「設計時自動修補了 N 處」，N＝長度）；內部檢查錯誤不放這裡
    unmet_criteria: list[UnmetCriterion] = []  # v3：驗收整體不是 pass 時，還沒通過的驗收條件（先未通過、後無法判定；依編號排序）


# ---------------------------------------------------------------- Checkpoint  (#0 ↔ 使用者)
class CheckpointKind(str, Enum):
    confirm_brief = "confirm_brief"    # 把關點 1：確認需求
    select_pain = "select_pain"        # 研究後：勾選要採納哪些痛點往下做（多選；預設關，options.pain_gate=true 可開）
    debate_decide = "debate_decide"    # 第 4 步：Persona 辯論後決定先服務誰、要驗證哪些假設（多選；options.validation=on 才有）
    expert_decide = "expert_decide"    # 第 5 步：缺口分析後決定怎麼補資料（匯出題目／訪談大綱／略過）
    evidence = "evidence"              # 第 6 步：真人資料上傳與審核後，採納目前結論或略過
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
    images: list[dict] = []            # 使用者貼上的截圖（API 已存檔後的參照 [{name, mime, bytes, url}]；不含圖片位元組）
    files: list[dict] = []             # 附的文件參照 [{id, name, bytes, chars, url, truncated?}]；全文用 backend.app.docs.load_text 讀
    urls: list[dict] = []              # 附的網址參照 [{url, ok, title, chars, truncated, reason, id?, attach_url?}]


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



# ---------------------------------------------------------------- 第 4～6 步（驗證；options.validation=on 才會跑）
DEBATE_DISCLAIMER = "以下是 AI 模擬的辯論，不是真人說的，結論要靠真人確認。"


class GroundedQuote(Base):
    pain_index: int                          # research_report.pain_points 的順序（從 1 起）
    quote: str                               # 必須是該痛點 evidence 裡真的有的字串（程式檢查，查無就丟棄）
    url: Optional[str] = None


class Persona(Base):
    id: str
    name: str
    role: str = ""
    age: Optional[int] = None
    background: str = ""
    is_synthetic: bool = True                # 固定 True：AI 模擬的人，不是真人
    grounded_in: list[GroundedQuote] = []    # 沒有真實引用＝空陣列


class DebateTurn(Base):
    round: int = 1
    persona_id: str
    stance: Literal["pro", "con", "neutral"] = "neutral"
    text: str


class DebateQuestion(Base):
    id: str
    text: str
    pro_label: str = "支持"
    con_label: str = "反對"
    turns: list[DebateTurn] = []
    stance_before: dict[str, int] = {}       # {persona_id: -100..100}，模型估，畫面標「AI 估計」
    stance_after: dict[str, int] = {}
    pro_turns: int = 0                       # 程式從 turns 算
    con_turns: int = 0
    common_ground: list[str] = []
    one_sided: bool = False                  # 辯論一面倒：最後一輪沒有任何 con 或 neutral 的發言；程式判斷
    one_sided_note: Optional[str] = None


class Hypothesis(Base):
    id: str
    text: str
    from_persona_id: Optional[str] = None
    question_id: Optional[str] = None
    needs: Literal["interview", "questionnaire", "evidence"] = "interview"
    status: Literal["unverified"] = "unverified"


class PersonaDebate(ArtifactBase):
    source: Literal["ai_simulated"] = "ai_simulated"
    disclaimer: str = DEBATE_DISCLAIMER      # 程式寫死，模型不能改
    personas: list[Persona] = []
    questions: list[DebateQuestion] = []
    hypotheses: list[Hypothesis] = []
    skipped_reason: Optional[str] = None     # 沒有產出 persona 時，第 4～6 步改為略過，這裡寫原因（白話）；平常為 None
    dropped: list[dict] = []                 # 被程式擋掉的發言／假設／引述 [{kind,text,reason}]（透明檢查用）


class GapMatrix(Base):
    features: list[str] = []
    competitors: list[str] = []
    cells: list[list[Literal["has", "partial", "none", "unknown"]]] = []   # [競品][功能]；模型沒提到＝unknown，不是 none
    basis: str = "research_report"
    cell_basis: list = []                    # 每格依據的研究原文（tooltip 用；與 cells 同形狀）


class GapOpportunity(Base):
    id: str
    text: str
    pain_index: Optional[int] = None
    to_verify: str = ""
    evidence_count: int = 0                  # 程式數的


class Gap(Base):
    id: str
    question: str
    kind: Literal["info_gap", "ai_only", "evidence_sufficient"]
    reason: str = ""
    hypothesis_id: Optional[str] = None


class ExpertQuestion(Base):
    id: str
    gap_id: Optional[str] = None
    text: str
    helps_with: str = ""
    drafted_by: Literal["ai"] = "ai"


class GapQuestionnaire(ArtifactBase):
    matrix: GapMatrix = GapMatrix()
    opportunities: list[GapOpportunity] = []
    gaps: list[Gap] = []
    questions: list[ExpertQuestion] = []
    invites: list[dict] = []                 # 一定是空的：本機沒有對外服務，沒有真的寄出
    delivery: dict = {"mode": "copy", "note": "本機 Demo 無法寄出連結；請複製或下載題目自行寄出，回收後在第 6 步貼回或上傳"}
    competitor_meta: list[dict] = []         # [{name, url, ai_inferred}]


class EvidenceFile(Base):
    id: str
    name: str
    kind: Literal["transcript", "survey_csv", "note"] = "transcript"
    size: int = 0
    sha256: str = ""
    uploaded_at: str = ""
    consent: dict = {}                       # {scope, reviewer}
    respondent_label: str = ""
    lines: int = 0                           # 原文行數（splitlines；原文檢視器的行號同一套）；舊資料為 0＝不知道
    source: Optional[Literal["upload", "interview_form"]] = None   # interview_form＝訪談頁填出來的逐字稿；None／upload＝使用者上傳的檔


class Testimony(Base):
    id: str
    quote: str                               # 原檔裡真的有的子字串（程式比對）
    file_id: str
    locator: dict = {}                       # {line_start, line_end}，程式填
    respondent_label: str = ""
    extracted_by: Literal["ai", "user"] = "ai"
    review_status: Literal["pending", "verified", "rejected"] = "pending"
    stance: Optional[Literal["support", "refute", "reserved"]] = None   # 模型標的這句話屬於哪一邊（審核時顯示，由人確認）
    hypothesis_ids: list[str] = []


class Finding(Base):
    id: str
    statement: str
    stance: Literal["support", "refute", "mixed"] = "mixed"
    testimony_ids: list[str] = []
    respondent_count: int = 0                # 程式算：verified 證言的不同 respondent_label 數
    status: Literal["verified", "pending_review", "unverified"] = "unverified"


class EvidenceReport(ArtifactBase):
    files: list[EvidenceFile] = []
    testimonies: list[Testimony] = []
    findings: list[Finding] = []
    counts: dict = {"files": 0, "respondents": 0, "verified": 0, "pending": 0}
    empty: bool = True
    dropped: list[dict] = []                 # 擷取結果裡「原檔查無此句」被丟掉的 [{kind,file_id,text,reason}]
    one_sided: bool = False                  # 所有結論都是「支持」：程式判斷，畫面提醒「還沒有人反對，小心只聽到好話」
    one_sided_note: Optional[str] = None
    recall_note: Optional[str] = None        # 「這次擷取 N 段，AI 可能漏掉，原文共 M 行：請回頭對照原文」；程式算，沒有檔案為 None
    extract_status: Literal["idle", "running", "error"] = "idle"   # 擷取是背景執行的
    extract_error: str = ""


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
    multi: bool = False                      # True＝這題可以複選（回答時 answers[qid] 給 [選項文字…]）
    field: Optional[str] = None              # 這題在補哪一欄（草稿表格用）：IdeaBrief 的欄位名，或 Assumption.kind（alternative／demand／…）


# ---------------------------------------------------------------- 註冊表
ARTIFACT_MODELS: dict[str, type[ArtifactBase]] = {
    "idea_brief": IdeaBrief,
    "research_report": ResearchReport,
    "design_spec": DesignSpec,
    "poc_build": POCBuild,
    "acceptance_report": AcceptanceReport,
    "persona_debate": PersonaDebate,
    "gap_questionnaire": GapQuestionnaire,
    "evidence_report": EvidenceReport,
    "lookup_data": LookupData,
}
ARTIFACT_TYPES = list(ARTIFACT_MODELS)
