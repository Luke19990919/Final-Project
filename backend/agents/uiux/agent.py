"""#2 UIUX Agent：Idea Brief＋MVP 範圍＋研究報告 → DesignSpec。

    run(state) -> state     # 架構師介面（backend/app/agent_interface.py）

依 state["task"]：
  design    讀 idea_brief, selected_mvp, research_report, user_feedback → 寫 design_spec（含 3 套 style_options，chosen_style=None）
  finalize  讀 chosen_style（完整 StyleOption dict 或 id）→ design_spec.chosen_style 換成預設庫的完整 tokens
  revise    讀 feedback_for.issues（owner=uiux 的 CriterionResult）→ 修改 design_spec，保留 chosen_style

輸出格式（輸出範本）見 README.md。LLM_MOCK=1 時用 examples/demo_llm_output.json。
"""
from __future__ import annotations

import copy
import json
import os
import re
import warnings
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, Field, ValidationError, model_validator

from . import prompts
from .styles import STYLE_IDS, STYLE_PRESETS, get_preset

warnings.filterwarnings("ignore", message=".*shadows an attribute.*")

AGENT = "uiux"
_HERE = Path(__file__).resolve().parent
_MOCK_PATH = _HERE / "examples" / "demo_llm_output.json"

COMPONENT_TYPES = {"navbar", "hero", "search", "filter", "card_grid", "list", "detail", "form", "text", "section_title", "button", "cart", "custom", "voice_input", "photo_capture",
                   "export_download", "copy_button", "ai_result", "tag_editor", "action_button"}
_ROW_ACTION_KINDS = {"set_field", "navigate", "delete", "adjust"}
_RUNTIME_COLLECTIONS = {"cart"}  # 執行時產生，不寫進 data_model
_MAX_CUSTOM = 2
_COLLECTION_TYPES = {"card_grid", "list", "detail", "form"}
_STATE_PREFIX = {"empty": "空白", "loading": "載入中", "error": "錯誤"}
_FIELD_TYPES = {"text", "number", "date", "time", "email", "tel", "select", "textarea"}


# ---------------------------------------------------------------- LLM 輸出模型（含自我檢查，失敗會把錯誤丟回給 LLM 重寫）
class _Page(BaseModel):
    name: str
    route: str
    purpose: str = ""
    maps_to_feature: str = ""
    components: list[dict]
    states: list[str] = []
    copy: dict[str, str] = {}


class _Collection(BaseModel):
    rows: list[dict]


class LLMDesign(BaseModel):
    app_name: str = "POC"
    summary: str = ""
    user_flow: str
    nav: list[dict] = []
    data_model: dict[str, _Collection] = {}
    pages: list[_Page] = Field(min_length=1, max_length=10)
    style_notes: dict[str, str] = {}
    recommended_style: str = "clean"
    changes: list[str] = []

    _features: ClassVar[list[str]] = []
    _ac_ids: ClassVar[list[str]] = []
    _ac_texts: ClassVar[list[str]] = []
    _needs_voice: ClassVar[bool] = False   # brief.constraints 有 #0 寫的「POC 以模擬方式呈現：語音輸入…」
    _ai_talk: ClassVar[dict] = {}          # needs_ai_talk()：要跟 AI 用說的聊（voice）／AI 用說的回（speak）
    _before: ClassVar[dict] = {}           # revise：修改前的 DesignSpec（檢查「等於沒改」）
    _feedback: ClassVar[str] = ""          # revise：使用者回饋原話＋驗收退回備註
    _keep: ClassVar[list[dict]] = []       # revise：上一輪通過的需求驗收（不能改壞）
    _targets: ClassVar[str] = ""           # revise：這次要修的條件原文＋備註＋回饋
    _needs_photo: ClassVar[bool] = False   # 同上「…拍照／掃描辨識…」

    @model_validator(mode="after")
    def _check(self) -> "LLMDesign":
        problems = design_problems(self, self._features, self._ac_ids, self._ac_texts, self._needs_voice, self._needs_photo,
                                   ai_talk=self._ai_talk, before=self._before, feedback=self._feedback,
                                   keep=self._keep, targets=self._targets)
        if problems:
            raise ValueError(format_problems(problems, [pg.route for pg in self.pages]))
        return self


_PRIORITY = ("route", "maps_to_feature", "功能「", "連結", "collection", "欄位", "data_model", "custom")
_MAX_LINES, _MAX_CHARS = 14, 1150  # complete_json 只回傳錯誤訊息前 1500 字給模型；pydantic 外框約佔 200 字


def format_problems(problems: list[str], routes: list[str]) -> str:
    """把問題排序、截短成模型一次看得完的修正清單（小模型重寫一次就能修好，避免升級）。"""
    def rank(x: str) -> int:
        return next((i for i, k in enumerate(_PRIORITY) if k in x), len(_PRIORITY))
    ordered = sorted(dict.fromkeys(problems), key=rank)
    head = f"DesignSpec 有 {len(ordered)} 個問題。只修下列問題、其餘保持原樣，重新輸出完整 JSON：\n"
    tail = f"\n（可用的 route：{', '.join(routes)}）" if any("不存在的 route" in x for x in ordered) else ""
    lines, size = [], len(head) + len(tail)
    for x in ordered:
        if len(lines) >= _MAX_LINES or size + len(x) + 3 > _MAX_CHARS:
            break
        lines.append("- " + x)
        size += len(x) + 3
    if len(lines) < len(ordered):
        lines.append(f"- …另有 {len(ordered) - len(lines)} 個同類問題，請一併檢查")
    return head + "\n".join(lines) + tail


def _bigrams(t: str) -> set[str]:
    t = re.sub(r"[\s、，,／/（）()「」頁面]", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _sim(a: str, b: str) -> float:
    """b（功能名）有多少比例的雙字組出現在 a 裡（「歷史紀錄列表」對「檢視歷史查詢紀錄列表」＝4/9）。"""
    bb = _bigrams(b)
    return len(_bigrams(a) & bb) / len(bb) if bb else 0.0


def _fix_feature_map(d: "LLMDesign", features: list[str]) -> None:
    """小模型常把 maps_to_feature 寫成頁名（「歷史紀錄列表」）而不是功能原文（「檢視歷史查詢紀錄列表」）：
    1) 寫的值不在功能清單、且明顯最像某個功能 → 改成那個功能；2) 某功能沒有頁面、而某頁很像它且原本的功能還有別頁 → 改過去。"""
    for pg in d.pages:
        if pg.maps_to_feature in features:
            continue
        scores = sorted(((_sim(f"{pg.maps_to_feature} {pg.name}", f), f) for f in features), reverse=True)
        if scores and scores[0][0] >= 0.4 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= 0.15):
            pg.maps_to_feature = scores[0][1]
    for f in features:
        if any(pg.maps_to_feature == f for pg in d.pages):
            continue
        counts = {x: sum(q.maps_to_feature == x for q in d.pages) for x in {q.maps_to_feature for q in d.pages}}
        cands = sorted(((_sim(f"{pg.name} {pg.route}", f), i) for i, pg in enumerate(d.pages)
                        if pg.route != "/" and counts.get(pg.maps_to_feature, 0) > 1), reverse=True)
        if cands and cands[0][0] >= 0.4:
            d.pages[cands[0][1]].maps_to_feature = f


def _route_re(route: str) -> re.Pattern:
    return re.compile("^" + re.sub(r":\w+", r"[^/]+", route) + "$")


def _route_exists(to: str, routes: list[str]) -> bool:
    to = to.split("?")[0]
    return any(r == to or _route_re(r).match(to) for r in routes)


def _page_links(c: dict) -> list[str]:
    out = [c.get("to"), (c.get("cta") or {}).get("to"), (c.get("secondary_cta") or {}).get("to"), c.get("success_to"),
           (c.get("checkout") or {}).get("success_to")]
    out += [a.get("to") for a in c.get("actions") or []]
    out += [ra.get("to") for ra in c.get("row_actions") or [] if ra.get("kind") == "navigate"]
    return [x for x in out if x]


def _unreachable(d: "LLMDesign") -> list[str]:
    """從首頁只靠頁面內連結（不含 nav）走不到的頁面名稱。"""
    pages = {pg.route: pg for pg in d.pages}
    seen, todo = {"/"}, ["/"]
    while todo:
        pg = pages.get(todo.pop())
        for c in (pg.components if pg else []):
            for to in _page_links(c):
                for r in pages:
                    if r not in seen and _route_exists(to, [r]):
                        seen.add(r)
                        todo.append(r)
    return [pg.name for r, pg in pages.items() if r not in seen] if "/" in pages else []


_EMPTY_AC = re.compile(r"尚無|尚未(新增|建立|有)|沒有任何|還沒有")


def _starts_empty(d: "LLMDesign", ac_texts: list[str], comps: list[dict]) -> tuple[set, list[str]]:
    """驗收條件要求某頁一開始沒有資料（尚無…）→ 該頁列表顯示、且由表單／新增寫入的集合可以 0 筆。"""
    acs = [x for x in ac_texts if _EMPTY_AC.search(x)]
    if not acs:
        return set(), []
    quotes = [q for x in acs for q in re.findall(r"「([^」]+)」", x)]
    writable = {c.get("collection") for c in comps if c.get("type") == "form"}
    writable |= {a.get("target") for c in comps for a in c.get("actions") or [] if a.get("kind") == "create"}
    writable |= {c.get("save_to") for c in comps if c.get("type") == "ai_result" and c.get("save_to")}
    writable |= {(c.get("create") or {}).get("collection") for c in comps if c.get("type") == "action_button"}
    exempt = set()
    for pg in d.pages:
        texts = list(pg.copy.values()) + list(pg.states)
        if not quotes or any(q in t for q in quotes for t in texts):
            exempt |= {c.get("collection") for c in pg.components if c.get("type") in ("card_grid", "list")}
    return exempt & writable, quotes


def _form_title(d: "LLMDesign", col: str) -> str | None:
    """寫入這個集合的表單裡第一個文字欄位（空集合列表用它當標題）。"""
    for pg in d.pages:
        for c in pg.components:
            if c.get("type") == "form" and c.get("collection") == col:
                for f in c.get("fields") or []:
                    if f.get("type", "text") in ("text", "textarea") and f.get("name"):
                        return f["name"]
    return None


def _written_fields(d: "LLMDesign", col: str) -> set[str]:
    """集合沒有假資料時，靠寫入它的表單推出會有哪些欄位。"""
    out = {"id"}
    for pg in d.pages:
        for c in pg.components:
            if c.get("type") == "form" and c.get("collection") == col:
                out |= {f.get("name") for f in c.get("fields") or [] if f.get("name")}
                out |= set((c.get("derive") or {}).keys())
                if c.get("default_status"):
                    out.add("status")
                if c.get("ref_collection"):
                    out |= {"ref_id", "ref_title"}
            if c.get("type") == "action_button" and (c.get("create") or {}).get("collection") == col:
                out |= set(((c.get("create") or {}).get("values") or {}).keys())
            if c.get("type") == "ai_result" and c.get("save_to") == col:
                out |= set((c.get("save_fields") or {"input": "input", "output": "result"}).values())
            for a in c.get("actions") or []:
                if a.get("kind") == "create" and a.get("target") == col and a.get("status"):
                    out.add("status")
    return out


_SAID = re.compile(r"說出「([^」]+)」")


# ---------------------------------------------------------------- AC 覆蓋（12/19 用藥實測 prj_de182278a6 回歸）
_Q = r"「([^「」]{1,40})」"
_SEQ = r"「[^「」]{1,40}」(?:\s*(?:與|和|、|及|以及|或)\s*「[^「」]{1,40}」)*"
_PLACEHOLDER_Q = re.compile(r"(?<![A-Za-z])[NnXx](?![A-Za-z])|\{[^}]*\}")
_BUTTON_Q = [re.compile(r"(?:點擊?|按下?|點選)\s*" + _Q + r"(?!\s*(?:卡片|項目|那筆|這筆|列|欄位|圖示))"),
             re.compile(_Q + r"\s*(?:按鈕|按鍵|鍵)"), re.compile(r"文字(?:為|是)\s*" + _Q + r"\s*的?\s*(?:按鈕|按鍵|鍵)")]
_TYPED_Q = re.compile(r"(?:輸入|填寫|填入|鍵入|打入|說出|唸出|講出)(?!框)[^「」，。；]{0,10}(" + _SEQ + ")")
_TAG_ADD_Q = re.compile(r"(?:新增|加上|加入|輸入|貼上|打上)[^「」，。；]{0,6}標籤[^「」，。；]{0,10}(" + _SEQ + ")")
_FILL_Q = re.compile(r"(?:輸入框|文字框|欄位|表單)[^「」，。；]{0,10}(?:填入|帶入|代入|帶出|顯示文字|變成)[^「」，。；]{0,4}(" + _SEQ + ")")
_RENDERED_COPY = ("empty", "loading", "error")        # Page 只顯示這三個 copy；其他 key 畫面上看不到
_DISPLAY_KEYS = {"label", "text", "title", "subtitle", "placeholder", "submit_label", "success_message", "message", "confirm",
                 "sample_text", "success_text", "retry_label", "retry_text", "status_text", "result_text", "hint", "caption",
                 "back_label", "capture_label", "retry_status", "shutter_label", "retake_label", "file_label",
                 "button_label", "save_label", "add_label", "default_reply", "fail_text"}


def _strings(x, keys=_DISPLAY_KEYS) -> list[str]:
    """元件裡會顯示在畫面上的字（遞迴：cta、fields、actions、meta、row_actions…；options 的字串也算）。"""
    out: list[str] = []
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, str) and k in keys:
                out.append(v)
            elif k == "options" and isinstance(v, list):
                out += [o if isinstance(o, str) else str((o or {}).get("label", "")) for o in v]
            elif isinstance(v, (dict, list)):
                out += _strings(v, keys)
    elif isinstance(x, list):
        for v in x:
            out += _strings(v, keys)
    return [t for t in out if t]


def _tags(v) -> list[str]:
    """跟 TagEditor 一樣：陣列，或用逗號／頓號／空白分隔的字串。"""
    return [str(x).strip() for x in (v if isinstance(v, list) else re.split(r"[,，、\s]+", str(v or ""))) if str(x).strip()]


def _ai_on(c: dict, key: str) -> bool:
    """ai_result 的 voice／speak／chat：true 或物件都算開（Dev B 12/19：voice:true|{label,sample_text,lang}；mode:"chat" 或 chat:true）。"""
    if c.get("type") != "ai_result":
        return False
    if key == "chat":
        return c.get("mode") == "chat" or c.get("chat") is True
    v = c.get(key)
    return v is True or isinstance(v, dict)


def _is_mic(c: dict) -> bool:
    """有麥克風、講的話會直接填進輸入框：voice_input，或開了 voice 的 ai_result。"""
    return c.get("type") == "voice_input" or _ai_on(c, "voice")


def _mic_sample(c: dict) -> str:
    if c.get("type") == "voice_input":
        return str(c.get("sample_text") or "")
    v = c.get("voice") if isinstance(c.get("voice"), dict) else {}
    return str(v.get("sample_text") or next(iter(c.get("samples") or []), "") or "")


def _ai_first_reply(c: dict) -> tuple[str, str]:
    """只按按鈕、不輸入時 ai_result 會用的文字和回覆（Dev B 12/19：空白→initial，否則第一段 samples，沒有就 default_reply）。"""
    text = str(c.get("initial") or next(iter(c.get("samples") or []), "") or "")
    hit = next((str(r.get("text") or "") for r in c.get("replies") or [] if isinstance(r, dict)
                and text and any(k in text for k in r.get("keywords") or [])), None)
    return text, hit if hit is not None else str(c.get("default_reply") or "（示範回覆）")


def _visible_texts(d: "LLMDesign") -> list[str]:
    out = [n.get("label", "") for n in d.nav] + [str(getattr(d, "app_name", "") or "")]
    for pg in d.pages:
        out += [pg.name, str(getattr(pg, "purpose", "") or "")] + [str(pg.copy.get(k, "")) for k in _RENDERED_COPY]
        out += _strings(pg.components)
        out += [str(ra.get("value")) for c in pg.components for ra in c.get("row_actions") or [] if ra.get("kind") == "set_field"]
        out += [str(v) for c in pg.components if c.get("type") == "action_button"
                for v in ((c.get("create") or {}).get("values") or {}).values() if isinstance(v, (str, int, float))]
    for col in d.data_model.values():
        out += [str(v) for r in col.rows for v in r.values() if isinstance(v, (str, int, float))]
        out += [str(x) for r in col.rows for v in r.values() if isinstance(v, list) for x in v]     # tag_editor 的 tags 陣列
    return [t for t in out if t]


def _clickable_labels(d: "LLMDesign", pages: list | None = None) -> list[str]:
    out = [n.get("label", "") for n in d.nav]          # nav 連結在每一頁的導覽列都看得到
    for pg in (d.pages if pages is None else pages):
        for c in pg.components:
            t = c.get("type")
            if t == "button":
                out.append(c.get("label", ""))
            elif t == "hero":
                out += [(c.get(k) or {}).get("label", "") for k in ("cta", "secondary_cta")]
            elif t == "form":
                out.append(c.get("submit_label", ""))
            elif t in ("voice_input", "photo_capture", "navbar"):
                out += [v for k, v in c.items() if k.endswith("label") and isinstance(v, str)]
                if t == "navbar" and c.get("back"):
                    b = c["back"]
                    out.append(b if isinstance(b, str) else (b.get("label") if isinstance(b, dict) else "") or "返回")
            elif t == "export_download":
                out += [c.get("label") or "匯出", "複製內容"]
            elif t == "copy_button":
                out.append(c.get("label") or "複製")
            elif t == "action_button":
                out.append(c.get("label", ""))
            elif t == "ai_result":
                out.append(c.get("button_label") or "產生 AI 回覆")
                if _ai_on(c, "voice"):
                    out.append((c["voice"].get("label") if isinstance(c["voice"], dict) else None) or "按住說話")
                if _ai_on(c, "speak"):
                    sp = c["speak"] if isinstance(c["speak"], dict) else {}
                    out += [sp.get("replay_label") or "重新播放", sp.get("stop_label") or "停止"]
                if c.get("save_to"):
                    out.append(c.get("save_label") or "存起來")
            elif t == "tag_editor":
                out.append(c.get("add_label") or "新增標籤")
                if c.get("filter", True) is not False:
                    col = d.data_model.get(c.get("collection"))
                    out += ["全部"] + [x for r in (col.rows if col else []) for x in _tags(r.get(c.get("tags_field") or "tags"))]
            if t == "cart":
                out += [str((c.get("checkout") or {}).get("label", ""))]
            out += [a.get("label", "") for a in (c.get("actions") or []) + (c.get("row_actions") or []) if isinstance(a, dict)]
    return [t for t in out if t]


def _fill_values(d: "LLMDesign") -> list[str]:
    """真的會把字填進輸入框的來源（placeholder 只是灰色提示字，不算）。"""
    out: list[str] = []
    for pg in d.pages:
        for c in pg.components:
            if c.get("type") in ("voice_input", "photo_capture"):
                out += _strings(c, {"sample_text", "value", "text"})
                for v in (c.get("fills") or c.get("result") or {}).values() if isinstance(c.get("fills") or c.get("result"), dict) else []:
                    out.append(str(v))
            if c.get("type") == "ai_result":
                out += [str(x) for x in c.get("samples") or []] + [str(c.get("initial") or ""), _mic_sample(c)]
            if c.get("type") == "form" and (c.get("ref_collection") or c.get("derive")):
                col = d.data_model.get(c.get("ref_collection") or c.get("collection"))
                out += [str(v) for r in (col.rows if col else []) for v in r.values()]
    return [t for t in out if t]


def _derive_patterns(d: "LLMDesign") -> list[re.Pattern]:
    """form.derive 範本（例 "{time}：{drug}"）送出後會產生的字：範本的固定部分照抄、{欄位} 任意。"""
    out = []
    for pg in d.pages:
        for c in pg.components:
            for tpl in ((c.get("derive") or {}).values() if c.get("type") == "form" else []):
                parts = re.split(r"\{[^}]+\}", str(tpl))
                if len(parts) > 1:
                    out.append(re.compile(".+".join(re.escape(x) for x in parts)))
    return out


def _hidden_texts(d: "LLMDesign") -> list[tuple[str, str]]:
    """寫了但畫面不會顯示的地方：copy 的其他 key、states、placeholder（當成帶入值時）。"""
    out = []
    for pg in d.pages:
        out += [(str(v), f"頁面「{pg.name}」copy.{k}") for k, v in pg.copy.items() if k not in _RENDERED_COPY]
        out += [(st, f"頁面「{pg.name}」states") for st in pg.states]
        out += [(f.get("placeholder", ""), f"頁面「{pg.name}」欄位 {f.get('name')} 的 placeholder（灰色提示字，不是填入的值）")
                for c in pg.components if c.get("type") == "form" for f in c.get("fields") or []]
    return out


_AC_PAGE = re.compile(r"首頁|在([\u4e00-\u9fffA-Za-z]{2,10}?)頁")
_VOICE_CTX = re.compile(r"麥克風|重新講|重新說|重新唸|語音辨識")
_PHOTO_CTX = re.compile(r"拍照|拍攝|相機|掃描|OCR|照片辨識|辨識照片")


def _route_match(route: str, to: str) -> bool:
    return bool(re.fullmatch(re.sub(r":[A-Za-z_]+", r"[^/]+", route), to))


def _ac_pages(d: "LLMDesign", ac: str) -> list:
    """驗收條件第一個提到的頁面（「首頁…」「在語音輸入頁…」）對應到設計裡的哪些頁；對不到就回空（不限定頁面，避免誤判）。"""
    m = _AC_PAGE.search(ac)
    if not m:
        return []
    if m.group(0) == "首頁":
        return [pg for pg in d.pages if pg.route == "/"]
    key = m.group(1)
    return [pg for pg in d.pages if key in pg.name or (len(pg.name) >= 2 and pg.name in key)]


_PICK_BEFORE = re.compile(r"(?:篩選|下拉|分類|類別)[^「」，。；]{0,8}$")      # 不含單獨的「選單」（右鍵選單是按鈕）
_PICK_AFTER = re.compile(r"^\s*(?:標籤|選項|分類|類別)(?!\s*按鈕)")
_PICK_VERB = re.compile(r"(?:點擊|點選|點按|選擇|選取|點|選)\s*$")    # 「點選「職場英文」標籤」是點；「下方顯示「職場英文」標籤」不是


def _filter_picks(ac: str) -> set[str]:
    """AC 在篩選／下拉／標籤裡點的值（「在篩選下拉選單點擊「職場英文」標籤」）：是資料值，不是按鈕 label。"""
    return {m.group(1) for m in re.finditer(_Q, ac)
            if _PICK_BEFORE.search(ac[max(0, m.start() - 12):m.start()])
            or (_PICK_AFTER.search(ac[m.end():m.end() + 6]) and _PICK_VERB.search(ac[max(0, m.start() - 4):m.start()]))}


def _filter_values(d: "LLMDesign") -> set[str]:
    """篩選選項會出現的值：filter 的 options、filter 欄位與 tag_editor 標籤欄位的資料值（陣列逐項）。"""
    fields = {c.get("field") for pg in d.pages for c in pg.components if c.get("type") == "filter"}
    fields |= {c.get("tags_field") or "tags" for pg in d.pages for c in pg.components if c.get("type") == "tag_editor"}
    out = {str(o if isinstance(o, str) else (o or {}).get("label", "")) for pg in d.pages for c in pg.components
           if c.get("type") == "filter" for o in c.get("options") or []}
    for col in d.data_model.values():
        for r in col.rows:
            for f in fields:
                out |= set(_tags(r.get(f))) if isinstance(r.get(f), list) else ({str(r[f])} if f in r else set())
    return {x for x in out if x}


def _ac_coverage_problems(d: "LLMDesign", ac_ids: list[str], ac_texts: list[str]) -> list[str]:
    """每條 AC 用「」寫明的按鈕文字、畫面文字、帶入值，都要在設計裡找得到；找不到就要求重寫或用 custom 標成詞彙缺口。"""
    gap_ids = {a for pg in d.pages for c in pg.components if c.get("type") == "custom" for a in c.get("acceptance_ids") or []}
    visible, clickable, fills, hidden = _visible_texts(d), _clickable_labels(d), _fill_values(d), _hidden_texts(d)
    derived = _derive_patterns(d)
    out = []
    for i, ac in enumerate(ac_texts):
        aid = ac_ids[i] if i < len(ac_ids) else f"第 {i + 1} 條"
        if aid in gap_ids:
            continue
        typed = {q for m in _TYPED_Q.finditer(ac) for q in re.findall(_Q, m.group(1))}
        tagged = {q for m in _TAG_ADD_Q.finditer(ac) for q in re.findall(_Q, m.group(1))}
        filled = {q for m in _FILL_Q.finditer(ac) for q in re.findall(_Q, m.group(1))}
        picks = _filter_picks(ac)
        pv = _filter_values(d) if picks else set()
        has_filter = any(c.get("type") == "filter" or (c.get("type") == "tag_editor" and c.get("filter"))
                         for pg in d.pages for c in pg.components)
        has_tag_add = any(c.get("type") == "tag_editor" for pg in d.pages for c in pg.components)
        for q in sorted(picks - pv):
            if q in tagged and has_tag_add and has_filter:
                continue                         # 同一條 AC 先「新增標籤「X」」再篩選 X：FilterBar 選項執行期動態產生（Dev B 12/20）
            out.append(f"驗收條件 {aid} 要在篩選裡點「{q}」，" + (
                f"但假資料沒有任何一筆的篩選欄位（標籤）是「{q}」，選項由資料產生、不會出現：請讓幾筆（不是全部）資料帶「{q}」"
                if has_filter else "但沒有篩選元件：加 filter（field 指向那個欄位，選項由資料產生）或 tag_editor filter:true")
                + "；不要另做按鈕或 custom")
        buttons = {q for pat in _BUTTON_Q for q in pat.findall(ac)} - picks
        scoped = _ac_pages(d, ac)
        here = f"頁面「{scoped[0].name}」" if scoped else ""
        voice_ctx = bool(_VOICE_CTX.search(ac))
        voice_txt = [str(v) for pg in (scoped or d.pages) for c in pg.components if c.get("type") == "voice_input"
                     for k, v in c.items() if k in ("success_text", "retry_status", "retry_label", "label", "sample_text")]
        voice_txt += [t for pg in (scoped or d.pages) for c in pg.components if _ai_on(c, "voice")      # 講完直接得到 AI 回覆
                      for t in [_mic_sample(c), str(c.get("default_reply") or "")] + _strings(c.get("replies") or [])]
        missing = []
        for comp, ctx in (("voice_input", voice_ctx), ("photo_capture", bool(_PHOTO_CTX.search(ac)))):
            has = (lambda c: _is_mic(c)) if comp == "voice_input" else (lambda c: c.get("type") == comp)
            if ctx and scoped and not any(has(c) for pg in scoped for c in pg.components) \
                    and any(has(c) for pg in d.pages for c in pg.components):
                missing.append(f"{comp}（要放在{here}）")
        tag_ok = any(c.get("type") == "tag_editor" for pg in (scoped or d.pages) for c in pg.components)
        for q in dict.fromkeys(re.findall(_Q, ac)):
            if q in tagged and not tag_ok and not any(q in v for v in visible):
                missing.append(f"「{q}」（標籤：要讓使用者自己新增，用 tag_editor{'，放在' + here if here else ''}）")
                continue
            if _PLACEHOLDER_Q.search(q) or (q in typed and q not in filled) or (q in tagged and tag_ok):
                continue
            if q in picks:
                continue                                 # 上面已檢查（篩選值由資料產生，不是按鈕 label）
            if q in buttons:
                ok, kind = any(q in lb for lb in clickable), "按鈕"
                if ok and scoped and not any(q in lb for lb in _clickable_labels(d, scoped)):
                    ok, kind = False, f"按鈕，要放在{here}"
            elif q in filled:
                ok, kind = any(q in v for v in fills), "帶入值"
            else:
                tokens = [t for t in re.split(r"[\s／/]+", q) if t]
                ok = any(q in v for v in visible) or any(pt.fullmatch(q) for pt in derived) \
                    or (len(tokens) > 1 and all(any(t in v for v in visible) or t in typed for t in tokens))
                kind = "畫面文字"
                if ok and voice_ctx and voice_txt and not any(q in v for v in voice_txt) and q not in typed:
                    ok, kind = False, "畫面文字，按麥克風／重試後才出現的字要寫在 voice_input 的 success_text／retry_status"
            if not ok:
                where = next((w for txt, w in hidden if q in txt), "")
                missing.append(f"「{q}」（{kind}{'；目前只寫在' + where if where else ''}）")
        if missing:
            out.append(f"驗收條件 {aid} 的 {'、'.join(missing[:4])} 在設計裡找不到：按鈕 label 要一字不差；"
                       "文字放在會顯示的地方（copy 只有 empty／loading／error 會顯示，組合字用 derive）；"
                       f"帶入值用 voice_input 等元件填（placeholder 不算）；做不到就加 custom 標缺口（acceptance_ids 填 {aid}）")
    return out


# ---------------------------------------------------------------- AC 能不能用假資料成立（12/19 實測 prj_a7a41c5c15 回歸）
_SEARCH_Q = re.compile(r"搜尋(?:框|欄)?[^「」，。；]{0,6}" + _Q)
_FILTER_Q = re.compile(r"(?:篩選|選擇|選取|點選)[^「」，。；]{0,8}" + _Q)
_ONLY_Q = re.compile(r"(?:只|僅)(?:會)?(?:顯示|出現|剩下?|列出|看到|有)[^「」，。；]{0,6}(" + _SEQ + ")")
_COUNT_Q = re.compile(r"(?:共|只有|剩下?|顯示|出現)\s*(\d+)\s*(?:筆|則|本|張|個|項)(?!欄|入口|按鈕|頁|字|步|星|分)")
_ADDED_Q = re.compile(r"(?:新增|加入|加上|建立|輸入|填入|填寫|設定)[^「」，。；]{0,8}" + _Q + r"[^，。；]{0,12}?後")
_ADD_ACTION = re.compile(r"新增|刊登|送出|儲存|加入|建立|預約|下單")
_NEW_ROW_Q = re.compile(r"(?:新增|多出|多了|增加)了?\s*(?:一|1)\s*(?:筆|則|張|個|項)[^「」，。；]{0,4}" + _Q)


def _hit(row: dict, q: str) -> bool:
    """跟 POC 搜尋框一樣：不分大小寫，比對這筆每一個欄位的文字。"""
    return any(q.lower() in str(v).lower() for v in row.values())


def _ac_collections(d: "LLMDesign", ac: str, need: str | None) -> list[str]:
    """AC 指的列表：該頁（或任何頁）有 search／filter 的頁面上 card_grid／list 用的集合。"""
    def cols_on(pages):
        out = []
        for pg in pages:
            types = {c.get("type") for c in pg.components}
            if need and need not in types and not (need == "filter" and "tag_editor" in types):
                continue
            out += [c.get("collection") for c in pg.components if c.get("collection") in d.data_model
                    and c.get("type") in ("card_grid", "list", "tag_editor")]     # tag_editor 也吃同頁 search／filter（Dev B 12/19）
        return list(dict.fromkeys(out))
    return cols_on(_ac_pages(d, ac)) or cols_on(d.pages)     # AC 指的頁沒有搜尋框（搜尋在別頁）→ 看所有有搜尋框的頁


def _ac_data_problems(d: "LLMDesign", ac_ids: list[str], ac_texts: list[str]) -> list[str]:
    """AC 寫「搜尋／篩選 X 後只顯示 Y」「共 N 筆」「新增 X 後出現 X」：用假資料算算看成不成立（POC 搜尋比對每筆所有欄位，篩選比對欄位值相等）。"""
    out = []
    for i, ac in enumerate(ac_texts):
        aid = ac_ids[i] if i < len(ac_ids) else f"第 {i + 1} 條"
        term = (_SEARCH_Q.search(ac) or _FILTER_Q.search(ac))
        is_search = bool(_SEARCH_Q.search(ac))
        only = [q for m in _ONLY_Q.finditer(ac) for q in re.findall(_Q, m.group(1))]
        count = _COUNT_Q.search(ac)

        def matched(col: str) -> list[dict]:
            rows = d.data_model[col].rows
            if not term:
                return list(rows)
            x = term.group(1)
            if is_search:
                return [r for r in rows if _hit(r, x)]
            fields = {c.get("field") for pg in d.pages for c in pg.components if c.get("type") == "filter"}
            tagf = {c.get("tags_field") or "tags" for pg in d.pages for c in pg.components if c.get("type") == "tag_editor"}
            return [r for r in rows if any(r.get(f) == x for f in fields) or any(x in _tags(r.get(f)) for f in tagf)] \
                or [r for r in rows if _hit(r, x)]

        if term and only:
            cols = _ac_collections(d, ac, "search" if is_search else "filter")
            bad = {col: [r for r in matched(col) if not any(_hit(r, y) for y in only)] for col in cols}
            if cols and all(bad.values()):
                col, extra = next(iter(bad.items()))
                names = "、".join(f"「{_row_name(r)}」" for r in extra[:3])
                out.append(f"驗收條件 {aid} 要{'搜尋' if is_search else '篩選'}「{term.group(1)}」後只顯示「{'」「'.join(only)}」，"
                           f"但假資料 {col} 裡 {names} 也會被{'搜到（搜尋比對每筆所有欄位）' if is_search else '篩到'}：請調整這些筆的資料，"
                           f"讓它們不含「{term.group(1)}」")
        if count:
            n = int(count.group(1))
            cols = _ac_collections(d, ac, ("search" if is_search else "filter") if term else None)
            adds = 1 if _ADD_ACTION.search(ac[:count.start()]) else 0
            got = {col: len(matched(col)) for col in cols}
            if cols and not any(v == n or (adds and v + 1 == n) for v in got.values()):
                col, v = next(iter(got.items()))
                out.append(f"驗收條件 {aid} 要顯示 {n} 筆，但用假資料算 {col} {'搜尋／篩選後' if term else ''}是 {v} 筆"
                           f"{'（加上新增的 1 筆是 ' + str(v + 1) + ' 筆）' if adds else ''}：請調整假資料筆數")
        for m in _NEW_ROW_Q.finditer(ac):     # 「點…後，列表新增一筆「X」」：一開始就有「X」那筆，看不出是不是新增的
            x = m.group(1)
            if "後" not in ac[:m.start()] or _PLACEHOLDER_Q.search(x):
                continue
            pre = [(col, r) for col, c in d.data_model.items() for r in c.rows if any(str(v) == x for v in r.values())]
            if pre:
                out.append(f"驗收條件 {aid} 要新增一筆「{x}」，但假資料 {pre[0][0]} 一開始就有「{x}」那筆，看不出是不是新增的："
                           "把原有那筆改成別的值")
        for m in _ADDED_Q.finditer(ac):
            x, after = m.group(1), ac[m.end():]
            if f"「{x}」" not in after or _PLACEHOLDER_Q.search(x) or re.search(r"搜尋|篩選|查詢", ac[max(0, m.start() - 10):m.end()]):
                continue                     # 「搜尋框輸入「X」後只顯示含「X」的」是搜尋，不是新增
            pre = [(col, r) for col, c in d.data_model.items() for r in c.rows
                   if any(str(v) == x or (isinstance(v, list) and x in map(str, v)) for v in r.values())]
            if pre and _TAG_ADD_Q.search(ac):
                # 加標籤：別筆本來就有 X 沒關係（篩選 X 的驗收還需要它）；只有被點名的那筆、或每一筆都已經有 X 才看不出來
                named = {q for q in re.findall(_Q, ac) if q != x}
                pre = [(col, r) for col, r in pre if _row_name(r) in named] or \
                      ([] if any(len(pre) < len(c.rows) for c in d.data_model.values() if c.rows and any(r in c.rows for _, r in pre)) else pre)
            if pre:
                names = "、".join(f"「{_row_name(r)}」" for _, r in pre[:3])
                out.append(f"驗收條件 {aid} 要在操作後才出現「{x}」，但假資料裡 {names} 一開始就是「{x}」，看不出操作有沒有成功："
                           f"請把這些欄位改成別的值")
    return out


# ---------------------------------------------------------------- 禁止假頁面（12/19 POC 品質加強第 3 項）
# 頁名／按鈕承諾的動作 → 做得到的元件（custom＝明確標成缺口，畫面顯示「此功能尚未實作」）
_ACTIONS = [
    ("匯出／下載", re.compile(r"匯出|下載|備份|export", re.I), {"export_download"}),
    ("複製／分享", re.compile(r"複製|分享"), {"copy_button", "export_download"}),
    ("AI 分析／生成", re.compile(r"分析|生成|產生|摘要|翻譯|AI\s*解釋"), {"ai_result"}),
    ("拍照／辨識", re.compile(r"拍照|拍攝|掃描|辨識|上傳照片"), {"photo_capture"}),
    ("語音", re.compile(r"語音|錄音|口述"), {"voice_input"}),
    ("標籤", re.compile(r"標籤"), {"tag_editor", "filter", "form", "row_actions"}),
    ("新增／填寫", re.compile(r"新增|建立|刊登|填寫|登記|預約|輸入"), {"form", "voice_input", "photo_capture", "create", "action_button"}),
    ("編輯／設定", re.compile(r"編輯|修改|設定|更新"), {"form", "row_actions", "tag_editor"}),
    ("搜尋／查詢", re.compile(r"搜尋|查詢|篩選"), {"search", "filter", "form"}),
]
# 只看按鈕文字（頁名不看）：按了要存資料，卻只是換頁（Dev B 功能巡檢判 nav_only_action）
_BUTTON_ONLY_ACTIONS = [("儲存／送出", re.compile(r"儲存|送出|提交|收藏"), {"form", "create", "row_actions", "ai_result", "tag_editor", "cart"})]
_NAV_LABEL = re.compile(r"^(前往|查看|返回|回到|回|進入|去|看|瀏覽|開啟|打開)")
_LIST_NAME = re.compile(r"^我的|(紀錄|清單|列表|狀態|總覽)$")
_DETAIL_NAME = re.compile(r"(結果|詳情|詳細內容|詳細頁)$")      # 「拍照辨識結果」「分析結果」是顯示結果的頁，不承諾動作


def _abilities(pg) -> set[str]:
    out = set()
    for c in pg.components:
        out.add(c.get("type"))
        if c.get("row_actions"):
            out.add("row_actions")
        if any(isinstance(a, dict) and a.get("kind") in ("create", "add_to_cart") for a in c.get("actions") or []):
            out.add("create")
        if c.get("type") == "action_button":
            out.add("create")
        if _is_mic(c):
            out.add("voice_input")
        if _ai_on(c, "speak"):
            out.add("speak")
    return out


def _incoming(d: "LLMDesign") -> dict[str, set]:
    """每一頁「從哪些頁的按鈕／cta／success_to 連過來」的能力聯集：在上一頁做完動作、這一頁顯示結果，不算假頁面。"""
    out: dict[str, set] = {}
    for src in d.pages:
        ab = _abilities(src)
        for c in src.components:
            for to in _page_links(c) + [c.get("success_to")]:
                for q in d.pages:
                    if to and q is not src and _route_match(q.route, str(to).split("?")[0]):
                        out.setdefault(q.route, set()).update(ab)
    return out


def _missing_actions(name: str, ab: set) -> list[tuple[str, list[str]]]:
    out = []
    for what, pat, caps in _ACTIONS:
        if what == "新增／填寫" and _LIST_NAME.search(name):
            continue
        if pat.search(name) and not (ab & caps):
            out.append((what, sorted(x for x in caps if x in COMPONENT_TYPES) + (["row_actions"] if "row_actions" in caps else [])))
    return out


def _fake_msg(head: str, missing: list[tuple[str, list[str]]]) -> str:
    how = "；".join(f"{w}用 {'／'.join(use)}" if use else f"{w}詞彙表沒有元件" for w, use in missing)
    return f"{head}寫「{'、'.join(w for w, _ in missing)}」，但只有文字／換頁按鈕做不到（假頁面）：{how}；做不到就在該頁放 custom 標缺口"


def _fake_page_problems(d: "LLMDesign") -> list[str]:
    """頁名承諾動作（匯出、分析、生成、辨識、新增…）卻只有文字、列表和換頁按鈕；按鈕承諾動作卻只連到不相干的頁。
    做不到的要用 custom 標成缺口，不能做成假頁面。看頁名與功能名（purpose 常描述整個 App，會誤判）；
    首頁和結果／詳情頁不檢查，列表頁（我的…、…清單）不檢查新增類；從有該能力的頁連過來的結果頁也算做到。"""
    out = []
    by_route = {pg.route: pg for pg in d.pages}
    incoming = _incoming(d)
    page_ab = {pg.route: _abilities(pg) | incoming.get(pg.route, set()) for pg in d.pages}
    checked = [pg for pg in d.pages if pg.route != "/" and not _DETAIL_NAME.search(pg.name)]
    reported: set[tuple[str, str]] = set()
    for pg in checked:
        if "custom" in page_ab[pg.route]:
            continue
        missing = _missing_actions(pg.name, page_ab[pg.route])
        if missing:
            out.append(_fake_msg(f"頁面「{pg.name}」名稱", missing))
            reported |= {(pg.maps_to_feature, w) for w, _ in missing}
    for feat in dict.fromkeys(pg.maps_to_feature for pg in checked):     # 頁名改掉了動作字，功能名還在
        pages = [pg for pg in d.pages if pg.maps_to_feature == feat]
        ab = set().union(*(page_ab[pg.route] for pg in pages))
        if "custom" in ab or not [pg for pg in pages if pg in checked]:
            continue
        missing = [(w, use) for w, use in _missing_actions(feat, ab) if (feat, w) not in reported]
        if missing:
            out.append(_fake_msg(f"功能「{feat}」（頁面 {'、'.join(pg.name for pg in pages)}）", missing))
    for pg in d.pages:
        for c in pg.components:
            t = c.get("type")
            links = [(c.get("label", ""), c.get("to"))] if t == "button" else \
                [((c.get(k) or {}).get("label", ""), (c.get(k) or {}).get("to")) for k in ("cta", "secondary_cta")] if t == "hero" else []
            for label, to in links:
                if not label or not to or _NAV_LABEL.search(label):
                    continue
                for what, pat, caps in _ACTIONS + _BUTTON_ONLY_ACTIONS:
                    if not pat.search(label):
                        continue
                    tgt = by_route.get(str(to).split("?")[0]) or next((x for x in d.pages if _route_match(x.route, str(to).split("?")[0])), None)
                    if tgt is None or not (pat.search(tgt.name) or (_abilities(tgt) & caps)):
                        out.append(f"頁面「{pg.name}」按鈕「{label}」寫「{what}」卻只連到「{tgt.name if tgt else to}」（假按鈕）："
                                   "改用做得到的元件、改成「前往…」，或用 custom 標缺口")
                    break
    return out


# 驗收條件裡要使用者「做」的動作（常沒有引號）→ 那一頁要有做得到的元件
_AC_ACTIONS = [
    ("匯出／下載", re.compile(r"匯出|下載"), {"export_download"}),
    ("複製", re.compile(r"複製"), {"copy_button", "export_download"}),
    ("新增標籤", re.compile(r"(?:新增|加上|加入|打上|編輯|移除|刪除)[^，。；「」]{0,4}標籤"), {"tag_editor", "tag_set_field"}),
]


def _ac_action_problems(d: "LLMDesign", ac_ids: list[str], ac_texts: list[str]) -> list[str]:
    gap_ids = {a for pg in d.pages for c in pg.components if c.get("type") == "custom" for a in c.get("acceptance_ids") or []}
    out = []
    for i, ac in enumerate(ac_texts):
        aid = ac_ids[i] if i < len(ac_ids) else f"第 {i + 1} 條"
        if aid in gap_ids:
            continue
        scoped = _ac_pages(d, ac) or d.pages
        ab = set().union(*(_abilities(pg) for pg in scoped))
        ab |= {"tag_set_field" for pg in scoped for c in pg.components for ra in c.get("row_actions") or []
               if ra.get("kind") == "set_field" and re.search(r"tag|標籤", str(ra.get("field")) + str(ra.get("label")), re.I)}
        for what, pat, caps in _AC_ACTIONS:
            if pat.search(ac) and not (ab & caps):
                use = "／".join(sorted(x for x in caps if x in COMPONENT_TYPES) + (["row_actions set_field"] if "tag_set_field" in caps else []))
                here = f"頁面「{scoped[0].name}」" if len(scoped) < len(d.pages) else "任何一頁"
                out.append(f"驗收條件 {aid} 要「{what}」，但{here}沒有做得到的元件：用 {use}；做不到就加 custom（acceptance_ids 填 {aid}）")
    return out


# ---------------------------------------------------------------- AI 對話要在同一個元件完成（12/19 第 4 次實測 test5 prj_145f3f7bde）
_AI_CTX = re.compile(r"AI|人工智慧|機器人|智慧助理|智能助理")
_TALK = re.compile(r"聊天|對話|陪.{0,4}(?:說話|聊|講話)|(?:跟|和|與)\s*AI\s*(?:說|講|聊|對話)|用說的|語音(?:輸出|回覆|回應|播放)|朗讀|"
                   r"唸給.{0,4}聽|念給.{0,4}聽|AI\s*陪伴|陪伴\s*AI|AI.{0,6}(?:用說的|說出|唸出|念出)")
_TALK_VOICE = re.compile(r"語音|說話|講話|用說的|口說|麥克風|台語|國語|講的話")
_TALK_SPEAK = re.compile(r"語音(?:輸出|回覆|回應|播放)|朗讀|唸給|念給|說給.{0,4}聽|用說的回|AI.{0,6}(?:說|講|唸|念)出|"
                         r"陪.{0,4}(?:說話|聊|講話)|AI\s*陪伴|AI.{0,4}的語音|[念唸]出來|可說可聽")
_SIM_TALK = re.compile(r"以模擬方式呈現：\s*AI\s*對話")       # #0 寫進 constraints 的「AI 對話（可說可聽）」（AI 工程師 12/19）


def _feedback_text(state: dict) -> str:
    fb = state.get("feedback_for") or {}
    notes = [str(i.get("note") or "") for i in fb.get("issues") or [] if i.get("criterion_id") == "USER-FB"]
    return "\n".join(dict.fromkeys([str(fb.get("user_note") or "")] + notes)).strip()


def needs_ai_talk(state: dict | None) -> dict:
    """需求或回饋要「跟 AI 說話／聊天／陪伴、用說的、AI 用說的回」→ {"voice": 要麥克風直接講給 AI, "speak": AI 要唸出回覆, "why": 依據}。
    只看這次要做的範圍（想法、一句話、must_have、選定的 MVP、驗收、限制）＋使用者回饋；要有 AI 脈絡（站內真人聊天不算）。"""
    st = state or {}
    b = st.get("idea_brief") or {}
    parts = [str(st.get("idea") or ""), str(b.get("one_liner") or ""), str(b.get("must_have") or "")]
    parts += [f"{m.get('title', '')} {m.get('description', '')}" for m in st.get("selected_mvp") or [] if isinstance(m, dict)]
    parts += [str(c.get("description", "")) for c in b.get("acceptance_criteria") or [] if isinstance(c, dict)]
    parts += [str(x) for x in b.get("constraints") or []] + [_feedback_text(st)]
    text = "\n".join(parts)
    if _SIM_TALK.search(text):
        return {"voice": True, "speak": True, "why": "限制與假設：AI 對話以模擬方式呈現"}
    m = _TALK.search(text)
    if not m or not _AI_CTX.search(text):
        return {}
    return {"voice": bool(_TALK_VOICE.search(text)), "speak": bool(_TALK_SPEAK.search(text)), "why": m.group(0)}


def _ai_flag(c: dict, key: str) -> bool:
    v = c.get(key)
    return bool(v) and v is not False and (not isinstance(v, dict) or v.get("enabled", True) is not False)


def _ai_talk_problems(d: "LLMDesign", need: dict) -> list[str]:
    if not need:
        return []
    want = [k for k in ("voice", "speak") if need.get(k)]
    ais = [(pg, c) for pg in d.pages for c in pg.components if c.get("type") == "ai_result"]
    if any(all(_ai_flag(c, k) for k in want) for _, c in ais):
        return []
    ai_routes = [pg.route for pg, _ in ais]
    split = [pg.name for pg in d.pages if any(c.get("type") == "voice_input" for c in pg.components)
             and not any(c.get("type") == "ai_result" for c in pg.components)
             and (re.search(r"語音|對話|聊天|陪伴|說話", pg.name + str(pg.maps_to_feature))           # 講給 AI 的那頁（不含填姓名電話的麥克風）
                  or any(_route_match(r, str(to).split("?")[0]) for c in pg.components for to in _page_links(c) for r in ai_routes))]
    zh = {"voice": "voice（麥克風直接講給 AI）", "speak": "speak（AI 把回覆唸出來）"}
    return [f"需求或回饋要跟 AI 對話（「{need.get('why')}」）：要用一個 ai_result 同時開 {'、'.join(zh[k] for k in want) or '對話'}，在同一個元件講、回、唸；"
            + (f"現在語音輸入在頁面 {'、'.join(split)}、AI 在另一頁，講的話送不到 AI，不要拆頁" if split and ais else
               "不要用 voice_input＋form 另開一頁")]


# ---------------------------------------------------------------- 一鍵動作：AC 只說「點某按鈕後就…」不能卡在必填欄位（test5 AC-3、AC-4）
_ONE_CLICK_INPUT = re.compile(r"填|輸入|鍵入|選擇|選取|勾選|說出|唸出|講出|上傳|拍")


def _one_click_problems(d: "LLMDesign", ac_ids: list[str], ac_texts: list[str]) -> list[str]:
    out = []
    for i, ac in enumerate(ac_texts):
        aid = ac_ids[i] if i < len(ac_ids) else f"第 {i + 1} 條"
        if _ONE_CLICK_INPUT.search(ac):
            continue
        buttons = {q for pat in _BUTTON_Q for q in pat.findall(ac)}
        for pg in _ac_pages(d, ac) or d.pages:
            for c in pg.components:
                t = c.get("type")
                if t == "form" and c.get("submit_label") in buttons:
                    stuck = [f.get("label") or f.get("name") for f in c.get("fields") or [] if f.get("required")]
                    if stuck:
                        out.append(f"驗收條件 {aid} 只要點「{c['submit_label']}」就要成功，但頁面「{pg.name}」的表單有必填欄位 {stuck}，沒填會卡住："
                                   f"改用 {{\"type\":\"action_button\",\"label\":\"{c['submit_label']}\",\"create\":{{\"collection\":\"{c.get('collection')}\","
                                   "\"values\":{…}},\"success_text\":\"…\"}（點一下就新增一筆），不要用表單")
                if t == "ai_result" and (c.get("button_label") or "產生 AI 回覆") in buttons:
                    _, reply = _ai_first_reply(c)
                    want = [q for q in re.findall(_Q, ac) if q not in buttons and not _PLACEHOLDER_Q.search(q)
                            and any(q in x for x in _strings(c.get("replies") or []) + [str(c.get("default_reply") or "")])]
                    if want and not all(q in reply for q in want):
                        out.append(f"驗收條件 {aid} 只點「{c.get('button_label') or '產生 AI 回覆'}」就要看到「{want[0]}」，但頁面「{pg.name}」的 ai_result 不輸入時用"
                                   f"第一段 samples（或 initial），得到的回覆是「{reply[:20]}」：把會命中那則回覆關鍵字的範例放第一段，或設 initial")
    return out


_MIC_THEN_REPLY = re.compile(r"(?:回覆|回應|AI.{0,4}(?:結果|回答))")


def _auto_send_problems(d: "LLMDesign", ac_ids: list[str], ac_texts: list[str]) -> list[str]:
    """AC 寫「點麥克風後…就顯示 AI 回覆」（沒有再按送出）→ ai_result 的 voice 要 auto_send:true（Dev B 12/19；預設只填入、不送出）。"""
    out = []
    for i, ac in enumerate(ac_texts):
        aid = ac_ids[i] if i < len(ac_ids) else f"第 {i + 1} 條"
        if "麥克風" not in ac or not _MIC_THEN_REPLY.search(ac[ac.index("麥克風"):]) or "送出" in ac:
            continue
        buttons = {q for pat in _BUTTON_Q for q in pat.findall(ac)}
        for pg in _ac_pages(d, ac) or d.pages:
            for c in pg.components:
                if _ai_on(c, "voice") and (c.get("button_label") or "產生 AI 回覆") not in buttons \
                        and not (isinstance(c["voice"], dict) and c["voice"].get("auto_send") is True):
                    out.append(f"驗收條件 {aid} 點麥克風後就要顯示 AI 回覆，但頁面「{pg.name}」的 ai_result 講完只會填入、要再按送出："
                               "voice 加 \"auto_send\":true（例 \"voice\":{\"sample_text\":\"…\",\"auto_send\":true}）")
    return out


# ---------------------------------------------------------------- 朗讀：ai_result 的回覆不要有英文（PM 12/20：Breeze2-VITS 只念中文字）
# 英文字母會被整段跳過（「記得帶 MacBook」只念「記得帶」；Dev B 的 tts_text 遇到英文就整句退回瀏覽器語音）。數字、NT$ 由 Dev B 轉讀法。
# 本地先把常見的英文說法改成中文（不佔重寫次數）；改不了的只在「本來就要重寫」時順便請模型改，不會讓規格失敗。
_ZH_SAY = {"AI": "人工智慧", "App": "應用程式", "Apps": "應用程式", "OK": "好", "Okay": "好", "E-mail": "電子郵件", "Email": "電子郵件",
           "Wi-Fi": "無線網路", "WiFi": "無線網路", "QR Code": "行動條碼", "QRCode": "行動條碼", "GPS": "衛星定位",
           "Hi": "嗨", "Hello": "哈囉", "Bye": "掰掰", "Thank you": "謝謝", "Thanks": "謝謝", "Sorry": "抱歉",
           "iPhone": "蘋果手機", "MacBook": "筆電", "Android": "安卓", "Facebook": "臉書", "VIP": "貴賓", "DIY": "自己動手做",
           "FAQ": "常見問題", "Q&A": "問答", "BMI": "身體質量指數", "SOP": "標準流程", "DM": "私訊", "TV": "電視", "CEO": "執行長",
           "vs": "對上", "etc": "等等"}
_ZH_SAY_RE = [(re.compile(r"([ \t]*)(?<![A-Za-z0-9])" + re.escape(en).replace(r"\ ", r"\s*") + r"(?![A-Za-z0-9])\.?([ \t]*)"
                          if en in ("etc", "vs") else
                          r"([ \t]*)(?<![A-Za-z0-9])" + re.escape(en).replace(r"\ ", r"\s*") + r"(?![A-Za-z0-9&])([ \t]*)", re.I), zh)
              for en, zh in sorted(_ZH_SAY.items(), key=lambda x: -len(x[0]))]
_ZH_UNIT = [(re.compile(r"(\d)\s*(?:ml|mL|ML|c\.c\.|cc)(?![A-Za-z])"), "毫升"), (re.compile(r"(\d)\s*kg(?![A-Za-z])", re.I), "公斤"),
            (re.compile(r"(\d)\s*km(?![A-Za-z])", re.I), "公里"), (re.compile(r"(\d)\s*cm(?![A-Za-z])", re.I), "公分"),
            (re.compile(r"(\d)\s*mm(?![A-Za-z])"), "毫米"), (re.compile(r"(\d)\s*mg(?![A-Za-z])"), "毫克"),
            (re.compile(r"(\d)\s*kcal(?![A-Za-z])", re.I), "大卡"), (re.compile(r"(\d)\s*cal(?![A-Za-z])", re.I), "卡"),
            (re.compile(r"(\d)\s*g(?![A-Za-z])"), "公克"), (re.compile(r"(\d)\s*(?:mins?|minutes?)(?![A-Za-z])"), "分鐘"),
            (re.compile(r"(\d)\s*(?:hrs?|hours?|h)(?![A-Za-z])"), "小時"), (re.compile(r"(\d)\s*°\s*C(?![A-Za-z])"), "度")]
_AMPM = re.compile(r"(?<![\d:：])(\d{1,2}(?:[:：]\d{2})?)\s*([AaPp])\.?\s*[Mm]\.?(?![A-Za-z])")
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'’&.\-]*[A-Za-z0-9]|[A-Za-z]")
_MONEY = re.compile(r"(?:NT\$|NTD|TWD)\s*(?=\d)")           # Dev B 的 tts_text 會轉成「…元」
_FOREIGN_LANG = re.compile(r"英文|英語|單字|外語|外文|日文|日語|韓文|韓語|法文|德文|西班牙文|翻譯|多益|托福|雅思|發音|English|TOEIC|IELTS", re.I)
_CJKISH = re.compile(r"[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]")


def _say_zh(text: str, keep: list[str]) -> str:
    """把常見英文說法換成中文；keep（驗收條件引用的字、已通過測試會找的值）原樣保留。"""
    hold = [k for k in sorted(set(keep), key=len, reverse=True) if k and k in text and _LATIN_WORD.search(k)][:200]
    for i, k in enumerate(hold):
        text = text.replace(k, chr(0xE000 + i))

    def put(zh: str):
        def sub(m: re.Match) -> str:
            s, a, b = m.string, m.start(), m.end()
            left = (m.group(1) and a > 0 and not _CJKISH.match(s[a - 1])) and " " or ""
            right = (m.group(2) and b < len(s) and not _CJKISH.match(s[b])) and " " or ""
            return left + zh + right
        return sub
    for pat, zh in _ZH_SAY_RE:
        text = pat.sub(put(zh), text)
    for pat, zh in _ZH_UNIT:
        text = pat.sub(lambda m, zh=zh: m.group(1) + zh, text)
    text = _AMPM.sub(lambda m: ("" if re.search(r"(?:早上|上午|中午|下午|晚上|凌晨)\s*$", m.string[:m.start()]) else "上午" if m.group(2) in "Aa" else "下午")
                     + m.group(1) + ("" if re.search("[:：]", m.group(1)) else "點"), text)
    for i, k in enumerate(hold):
        text = text.replace(chr(0xE000 + i), k)
    return text


def _english_left(text: str, keep: list[str]) -> list[str]:
    for k in sorted(set(keep), key=len, reverse=True):
        if k:
            text = text.replace(k, " ")
    return list(dict.fromkeys(_LATIN_WORD.findall(_MONEY.sub("", text))))


def _spoken_english_fix(d: "LLMDesign", context: str, keep: list[str], before: dict | None) -> list[tuple[str, str]]:
    """ai_result 的 replies[].text、default_reply（會被念出來）：常見英文就地改中文，回傳改不了的 (頁面, 英文字)。
    跳過：語言學習／翻譯類（回覆本身就要教英文）、範例輸入是英文的元件、revise 時上一版就有的回覆（已測過，不動）。"""
    if _FOREIGN_LANG.search(context):
        return []
    old = set()
    for pg in (_expand(before).get("pages") or []) if before else []:
        for c in pg.get("components") or []:
            if isinstance(c, dict) and c.get("type") == "ai_result":
                old |= {str(r.get("text") or "") for r in c.get("replies") or [] if isinstance(r, dict)} | {str(c.get("default_reply") or "")}
    left: list[tuple[str, str]] = []
    for pg in d.pages:
        for c in pg.components:
            if c.get("type") != "ai_result":
                continue
            inputs = " ".join(str(x) for x in (c.get("samples") or []) + [c.get("initial") or "", _mic_sample(c)])
            if _FOREIGN_LANG.search(f"{c.get('label') or ''} {c.get('placeholder') or ''} {c.get('button_label') or ''}") \
                    or _english_left(_say_zh(inputs, keep), keep):
                continue                                           # 使用者輸入就是英文（查詞、翻譯）：回覆會講到那些字
            for r in c.get("replies") or []:
                if isinstance(r, dict) and isinstance(r.get("text"), str) and r["text"] not in old:
                    r["text"] = _say_zh(r["text"], keep)
                    left += [(pg.name, w) for w in _english_left(r["text"], keep)]
            if isinstance(c.get("default_reply"), str) and c["default_reply"] not in old:
                c["default_reply"] = _say_zh(c["default_reply"], keep)
                left += [(pg.name, w) for w in _english_left(c["default_reply"], keep)]
    return list(dict.fromkeys(left))


def _spoken_english_note(left: list[tuple[str, str]]) -> str:
    words = "、".join(dict.fromkeys(f"「{w}」" for _, w in left[:6]))
    pages = "、".join(dict.fromkeys(f"「{n}」" for n, _ in left))
    return (f"頁面 {pages} 的 ai_result 回覆（replies 的 text、default_reply）有英文 {words}：朗讀只會念中文字、英文會被跳過，"
            "請改成中文說法（例：MacBook→筆電、App→應用程式）；驗收條件引用的原文照抄不用改")


# ---------------------------------------------------------------- 卡片顯示的欄位（給「不能改壞」比對）
def _shown_fields(c: dict) -> list[str]:
    """card_grid／list 每張卡片顯示的欄位（標題、副標、徽章、meta；圖示不算欄位）。"""
    out = [c.get("title_field") or "title"] + [c[k] for k in ("subtitle_field", "badge_field") if c.get(k)]
    return out + [m.get("field") if isinstance(m, dict) else str(m) for m in c.get("meta") or [] if m]


# ---------------------------------------------------------------- revise 不能改壞上一輪已通過的驗收（PM 12/20，test6 v2→v3）
_USES_DATA = re.compile(r"搜尋|篩選|列表|清單|卡片|紀錄|記錄|項目|資料|一筆|\d+\s*筆")
_USES_CARD = re.compile(r"卡片|欄位|膠囊|徽章")
_CARD_TARGET = re.compile(r"卡片|欄位|徽章|膠囊|badge|meta|日期")
_NEEDS_TYPE = [(re.compile(r"搜尋"), ("search",), "搜尋框"), (re.compile(r"篩選|下拉"), ("filter", "tag_editor"), "篩選"),
               (re.compile(r"匯出|下載"), ("export_download",), "匯出"), (re.compile(r"複製"), ("copy_button",), "複製"),
               (re.compile(r"新增標籤|加標籤|加上標籤"), ("tag_editor",), "標籤編輯"),
               (re.compile(r"麥克風|語音輸入"), ("voice_input", "ai_result"), "麥克風"), (re.compile(r"拍照|相機"), ("photo_capture",), "拍照")]


def keep_passing(state: dict) -> list[dict]:
    """上一輪通過的需求驗收 [{id, description}]：graph 放在 feedback_for.keep_passing；拿不到就從 acceptance_report 算。"""
    kp = (state.get("feedback_for") or {}).get("keep_passing")
    if kp is None:
        desc = {c.get("id"): c.get("description", "") for c in (state.get("idea_brief") or {}).get("acceptance_criteria") or []}
        kp = [{"id": r.get("criterion_id"), "description": desc.get(r.get("criterion_id"), "")}
              for r in (state.get("acceptance_report") or {}).get("results") or []
              if r.get("status") == "pass" and not str(r.get("criterion_id", "")).startswith("SMOKE-")]
    plans = (state.get("acceptance") or {}).get("plans") or {}
    out = []
    for k in kp or []:
        if isinstance(k, dict) and k.get("id") and k.get("description"):
            out.append({**k, "values": _plan_values((plans.get(k["id"]) or {}).get("steps") or [])})
    return out


def _plan_values(steps: list) -> list[str]:
    """#1 驗收計畫（下一輪會沿用）實際輸入／比對的字：fill／select／assert 的 value，加上 selector 裡引號內的字。"""
    out = []
    for st in steps:
        if not isinstance(st, dict) or st.get("auto_confirm"):
            continue
        if st.get("action") in ("fill", "select", "assert_text", "assert_value") and isinstance(st.get("value"), (str, int, float)):
            out.append(str(st["value"]).strip())
        out += re.findall(r"[\"'「]([^\"'「」]{2,40})[\"'」]", str(st.get("selector") or ""))
    return [v for v in dict.fromkeys(out) if len(v) >= 2]


def revise_targets(state: dict) -> str:
    """這次要修的：失敗條件原文＋驗收備註＋使用者回饋（它們提到的東西才准改）。"""
    fb = state.get("feedback_for") or {}
    desc = {c.get("id"): c.get("description", "") for c in (state.get("idea_brief") or {}).get("acceptance_criteria") or []}
    parts = [f"{desc.get(i.get('criterion_id'), '')} {i.get('note') or ''}" for i in fb.get("issues") or [] if isinstance(i, dict)]
    return "\n".join(parts + [str(fb.get("user_note") or "")]).strip()


def _keep_passing_problems(d: "LLMDesign", before: dict, keep: list[dict], targets: str) -> list[str]:
    b = _expand(before)
    tq = {q.lower() for q in re.findall(_Q, targets) if len(q) >= 2}
    tl = targets.lower()
    out: list[str] = []
    # 1) 資料：已通過條件的引號值或驗收計畫（下一輪沿用）會碰到的那幾筆，不能刪掉、改名，或把被找的字改掉
    data_acs = [k for k in keep if _USES_DATA.search(k["description"])]
    if data_acs:
        names_after = {n: {_row_name(r): r for r in col.rows} for n, col in d.data_model.items()}
        lost: dict[str, list] = {}
        for cname, col in (b.get("data_model") or {}).items():
            for r in col.get("rows") or []:
                name = _row_name(r)
                vals = [str(v).lower() for v in r.values() if not isinstance(v, list)] + \
                       [str(x).lower() for v in r.values() if isinstance(v, list) for x in v]
                if name.lower() in tl or any(q in v for q in tq for v in vals):
                    continue                     # 這筆就是這次要修的對象
                used: dict[str, list[str]] = {}  # 被找的字 → 條件 id
                in_value: set[str] = set()       # 命中的是欄位值（不是「名字出現在引號裡」）→ 那個字要留在這筆
                for k in data_acs:
                    for q in [q for q in re.findall(_Q, k["description"]) if len(q) >= 2] + list(k.get("values") or []):
                        ql = q.lower()
                        if ql in tq or ql in tl:
                            continue
                        if any(ql in v for v in vals):
                            in_value.add(q)
                        if q in in_value or (len(name) >= 2 and name.lower() in ql):
                            used.setdefault(q, []).append(k["id"])
                if not used:
                    continue
                new = names_after.get(cname, {}).get(name)
                ids = list(dict.fromkeys(i for v in used.values() for i in v))
                if new is None:
                    lost.setdefault("gone", []).append((name, ids))
                else:
                    nv = " ".join(str(v).lower() for v in new.values()) + " " + " ".join(str(x).lower() for v in new.values() if isinstance(v, list) for x in v)
                    for q, qids in used.items():
                        if q in in_value and q.lower() not in nv:
                            lost.setdefault("changed", []).append((f"{name}」的「{q}", qids))
        for kind, items in lost.items():
            ids = "、".join(dict.fromkeys(i for _, ii in items for i in ii))
            uniq = list(dict.fromkeys(n for n, _ in items))
            names = "、".join(f"「{n}」" for n in uniq[:4]) + (f" 等 {len(uniq)} 筆" if len(uniq) > 4 else "")
            what = "被刪掉或換成別筆" if kind == "gone" else "被改掉"
            out.append(f"驗收條件 {ids} 上一輪已通過，它的測試（下一輪沿用）會找到資料 {names}，現在{what}：已通過的不能改壞，這些資料保持原樣；"
                       "新條件需要的資料用新增一筆，或在既有資料加值（例：標籤陣列多加一個）")
    # 2) 已通過條件看的卡片／列表：顯示的欄位不能變
    card_acs = [k for k in keep if _USES_CARD.search(k["description"])]
    if card_acs and not _CARD_TARGET.search(targets):
        routes = {pg.route for k in card_acs for pg in (_ac_pages(d, k["description"]) or d.pages)}
        after = {pg.route: pg for pg in d.pages}
        for pg in b.get("pages") or []:
            if pg.get("route") not in routes:
                continue
            old = [c for c in pg.get("components") or [] if isinstance(c, dict) and c.get("type") in ("card_grid", "list")]
            new = [c for c in (after[pg["route"]].components if pg["route"] in after else []) if c.get("type") in ("card_grid", "list")]
            for c in old:
                same = [n for n in new if n.get("type") == c.get("type") and n.get("collection") == c.get("collection")]
                if same and all(_shown_fields(n) != _shown_fields(c) for n in same) or not same:
                    now = "被拿掉" if not same else f"變成 {'、'.join(map(str, _shown_fields(same[0])))}"
                    ids = "、".join(k["id"] for k in card_acs)
                    out.append(f"驗收條件 {ids} 上一輪已通過：頁面「{pg.get('name')}」的 {c.get('type')} 原本顯示 "
                               f"{'、'.join(map(str, _shown_fields(c)))}，現在{now}：請改回原本（這次的問題沒有要改卡片）")
    # 3) 已通過條件要用的元件種類不能整個消失
    have = {c.get("type") for pg in d.pages for c in pg.components}
    had = {c.get("type") for pg in b.get("pages") or [] for c in pg.get("components") or [] if isinstance(c, dict)}
    for pat, types, what in _NEEDS_TYPE:
        ids = [k["id"] for k in keep if pat.search(k["description"])]
        if ids and had & set(types) and not have & set(types):
            out.append(f"驗收條件 {'、'.join(ids)} 上一輪已通過，要用的{what}（{'／'.join(types)}）被拿掉了：請放回去")
    return out


# ---------------------------------------------------------------- 修改必須有效（revise 交回等於沒改的規格）
_FB_TYPES = [
    (re.compile(r"麥克風|語音|說話|講話|講的話|用說的|辨識|朗讀|唸|念給"), {"voice_input", "ai_result"}),
    (re.compile(r"AI|分析|摘要|生成|聊天|對話|陪伴|演算|回覆"), {"ai_result"}),
    (re.compile(r"匯出|下載"), {"export_download"}),
    (re.compile(r"複製"), {"copy_button"}),
    (re.compile(r"拍照|相機|照片|掃描"), {"photo_capture"}),
    (re.compile(r"標籤"), {"tag_editor"}),
    (re.compile(r"搜尋|篩選"), {"search", "filter"}),
    (re.compile(r"表單"), {"form"}),
]


_STYLE_ONLY = re.compile(r"字太小|字太大|字級|字體|字型|字的大小|顏色|色調|配色|對比|背景色|間距|排版|樣式|風格|好看|醜|看不清|太擠|太亮|太暗")


def _capability_ask(feedback: str) -> str:
    """去掉只講外觀的句子（字太小、顏色分不出來…）：那些靠風格調整，不是要新能力，頁面沒變是正常的。"""
    return "，".join(x for x in re.split(r"[，,。.；;！!？?\n]+", feedback) if x.strip() and not _STYLE_ONLY.search(x))


def _canon(comps: list) -> list[str]:
    return sorted(json.dumps(c, ensure_ascii=False, sort_keys=True) for c in comps if isinstance(c, dict))


def _unchanged_problems(d: "LLMDesign", before: dict, feedback: str) -> list[str]:
    """回饋提到的頁面／元件修改前後完全一樣（只調順序也算一樣）→ 問題：做得到就真的改，做不到就加 custom 缺口。"""
    feedback = _capability_ask(feedback)
    if not feedback.strip():
        return []
    old = {p.get("route"): p for p in before.get("pages") or [] if isinstance(p, dict)}
    types = set().union(*(ts for pat, ts in _FB_TYPES if pat.search(feedback))) if any(pat.search(feedback) for pat, _ in _FB_TYPES) else set()
    named = [r for r, p in old.items() if (n := re.sub(r"(頁面|頁)$", "", str(p.get("name") or ""))) and len(n) >= 2 and n in feedback]
    typed = [r for r, p in old.items() if types & {c.get("type") for c in p.get("components") or [] if isinstance(c, dict)}]
    routes = list(dict.fromkeys(named + typed)) or list(old)
    new = {pg.route: pg for pg in d.pages}
    if set(new) - set(old):
        return []                                                  # 加了新頁＝有改
    if any(r not in new or _canon(new[r].components) != _canon(old[r].get("components") or []) for r in routes):
        return []
    cols = {c.get("collection") for r in routes for c in old[r].get("components") or [] if isinstance(c, dict)}
    old_dm = before.get("data_model") or {}
    if any(json.dumps((old_dm.get(k) or {}).get("rows"), sort_keys=True, ensure_ascii=False)
           != json.dumps(d.data_model[k].rows, sort_keys=True, ensure_ascii=False) for k in cols if k in d.data_model):
        return []
    names = "、".join(f"「{old[r].get('name')}」" for r in routes[:4])
    return [f"使用者回饋「{feedback[:50]}」提到的頁面 {names} 修改前後完全一樣（只調元件順序不算修改）："
            "回饋要的能力詞彙表做得到就真的改（換元件或改設定），做不到就在那一頁加 custom 標缺口（畫面會顯示「此功能尚未實作」），不能交回等於沒改的規格"]


_TYPED_STRICT = re.compile(r"(?:輸入|填寫|填入|鍵入|打入)[^「」，。；按點並後]{0,8}(" + _SEQ + ")")


def _baked_input_problems(d: "LLMDesign", ac_ids: list[str], ac_texts: list[str]) -> list[str]:
    """AC 要使用者自己輸入的值（填入「王大明」）寫進固定文案（text、標題）→ 驗收分不出是輸入的還是本來就印在畫面上（test5 AC-6）。"""
    out = []
    for i, ac in enumerate(ac_texts):
        aid = ac_ids[i] if i < len(ac_ids) else f"第 {i + 1} 條"
        buttons = {q for pat in _BUTTON_Q for q in pat.findall(ac)}
        typed = {q for m in _TYPED_STRICT.finditer(ac) for q in re.findall(_Q, m.group(1))
                 if len(q) >= 2 and not _PLACEHOLDER_Q.search(q) and q not in buttons}     # 「填入書名並按「刊登」」的刊登是按鈕
        for pg in d.pages:
            fixed = [str(c.get("text") or "") for c in pg.components if c.get("type") in ("text", "section_title")]
            fixed += [str(c.get(k) or "") for c in pg.components if c.get("type") == "hero" for k in ("title", "subtitle")]
            baked = sorted(q for q in typed if any(q in t for t in fixed))
            if baked:
                out.append(f"驗收條件 {aid} 要使用者自己輸入的「{'」「'.join(baked)}」被寫進頁面「{pg.name}」的固定文字：驗收分不出是輸入的還是本來就印著，"
                           "說明文字不要放驗收的測試值（例：改成「請在下方輸入」）")
    return out


def _tool_problems(d: "LLMDesign", pg, c: dict, where: str) -> list[str]:
    """export_download／copy_button／ai_result／tag_editor 的寫法（對照 poc-runtime/README.md）。"""
    t, out = c.get("type"), []
    col = c.get("collection")

    def fields_of(name: str) -> set:
        rows = d.data_model[name].rows
        return set().union(*(r.keys() for r in rows)) if rows else _written_fields(d, name)

    if t in ("export_download", "tag_editor"):
        if col not in d.data_model:
            return [f"{where} {t} 的 collection={col!r} 不在 data_model（{'要匯出' if t == 'export_download' else '要加標籤'}的集合）"]
        have = fields_of(col)
        if t == "export_download":
            if c.get("format", "md") not in ("md", "csv", "txt"):
                out.append(f"{where} export_download 的 format 只能是 md、csv、txt")
            bad = [f for f in c.get("fields") or [] if not (isinstance(f, dict) and f.get("field") in have and f.get("label"))]
            if bad:
                out.append(f"{where} export_download 的 fields 要寫成 [{{\"field\":\"<{col} 的欄位>\",\"label\":\"中文欄名\"}}]，"
                           f"{json.dumps(bad[:2], ensure_ascii=False)} 不對（{col} 有 {sorted(have)}）")
        else:
            tf = c.get("tags_field") or "tags"
            miss = [x for x in (tf, c.get("title_field") or "title") if x not in have]
            if miss:
                out.append(f"{where} tag_editor 引用了不存在的欄位 {miss}（{col} 有 {sorted(have)}）；"
                           "tags_field 的值用陣列（例 [\"健康\",\"飲食\"]）或逗號字串")
    elif t == "copy_button":
        names = {f.get("name") for x in pg.components if x.get("type") == "form" for f in x.get("fields") or []}
        ok = str(c.get("text") or "").strip() or (col in d.data_model and c.get("field") in fields_of(col)) or c.get("target") in names
        if not ok:
            out.append(f"{where} copy_button 要指定複製什麼：text（固定文字）、collection＋field（整欄，每筆一行）或 target（同一頁 form 欄位 name）")
    elif t == "action_button":
        cr = c.get("create") if isinstance(c.get("create"), dict) else {}
        col = cr.get("collection")
        if not c.get("label") or not str(c.get("success_text") or "").strip():
            out.append(f"{where} action_button 要有 label（按鈕文字）和 success_text（點了之後的成功提示）")
        if col not in d.data_model:
            out.append(f"{where} action_button 的 create.collection={col!r} 不在 data_model（點一下要新增到哪個集合，再用 list 顯示）")
        elif not isinstance(cr.get("values"), dict) or not cr["values"]:
            out.append(f"{where} action_button 要有 create.values：{{\"<欄位>\":\"值\"}}（可用 {{now}}、{{today}}），新增的那筆才看得出來")
        elif d.data_model[col].rows and (bad := sorted(set(cr["values"]) - set().union(*(r.keys() for r in d.data_model[col].rows)))):
            out.append(f"{where} action_button 的 create.values 欄位 {bad} 不是 {col} 的欄位（{col} 有 {sorted(set().union(*(r.keys() for r in d.data_model[col].rows)))}）")
    elif t == "ai_result":
        replies = c.get("replies")
        good = isinstance(replies, list) and replies and all(
            isinstance(r, dict) and str(r.get("text") or "").strip() and isinstance(r.get("keywords"), list) and r["keywords"] for r in replies)
        if not good:
            out.append(f"{where} ai_result 要有 replies：[{{\"keywords\":[\"關鍵字\"],\"text\":\"示範回覆\"}}]"
                       "（依輸入文字含哪個關鍵字挑回覆；畫面會標示「模擬 AI」）")
        samples = [str(x) for x in c.get("samples") or []]
        if not samples:
            out.append(f"{where} ai_result 要有 samples（1～3 段範例文字，按一下就能試）")
        elif good and not any(k in s_ for s_ in samples for r in replies for k in r["keywords"]):
            out.append(f"{where} ai_result 的 samples 沒有一段含 replies 的關鍵字，按範例只會看到 default_reply：讓至少一段範例含關鍵字")
        if c.get("save_to") and c["save_to"] not in d.data_model:
            out.append(f"{where} ai_result 的 save_to={c['save_to']!r} 不在 data_model（存檔的集合，要有一頁 list 顯示）")
    return out


def _row_name(r: dict) -> str:
    for k in ("title", "name", "label"):
        if r.get(k):
            return str(r[k])
    return next((str(v) for k, v in r.items() if k != "id" and isinstance(v, str)), str(r.get("id")))


def _record_link_problems(d: "LLMDesign") -> list[str]:
    """/x/:id 頁面不能寫死 record_id；卡片 to 不能寫死某一筆（/medicines/1）。"""
    out = []
    param_routes = [pg.route for pg in d.pages if ":" in pg.route]
    for pg in d.pages:
        for c in pg.components:
            if c.get("type") == "detail" and ":" in pg.route and c.get("record_id") is not None:
                out.append(f"頁面「{pg.name}」route 有 :id，detail 不能再寫 record_id（會讓每一筆都顯示同一筆）；請拿掉 record_id")
            to = str(c.get("to") or "").split("?")[0]
            if c.get("type") in ("card_grid", "list") and to and ":" not in to:
                for r in param_routes:
                    if re.fullmatch(re.sub(r":[A-Za-z_]+", r"[^/]+", r), to):
                        out.append(f"頁面「{pg.name}」{c.get('type')} 的 to={to} 寫死了某一筆，每張卡片都會連到同一筆；請寫成 {r}")
    return out


def _card_image_problems(d: "LLMDesign", ac_texts: list[str]) -> list[str]:
    """AC 要卡片顯示封面／圖示／圖片 → 要有 card_grid／list 設 image_field。"""
    need = [x for x in ac_texts if "卡片" in x and re.search(r"封面|圖示|圖片|照片|縮圖", x)]
    has = any(c.get("type") in ("card_grid", "list") and c.get("image_field") for pg in d.pages for c in pg.components)
    if need and not has:
        return [f"驗收條件要卡片顯示圖示／封面（「{need[0][:24]}…」），但沒有任何 card_grid／list 設 image_field："
                "資料加一個欄位（值用 emoji:💊 或 color:#hex），卡片的 image_field 指到它"]
    return []


def needs_photo(brief: dict | None) -> bool:
    """#0 偵測到拍照需求時，constraints 會有「POC 以模擬方式呈現：拍照／掃描辨識：…」。"""
    return any("以模擬方式呈現" in c and "拍照" in c for c in (brief or {}).get("constraints") or [] if isinstance(c, str))


def _photo_problems(d: "LLMDesign", ac_texts: list[str], features: list[str], photo_constraint: bool = False) -> list[str]:
    photos = [c for pg in d.pages for c in pg.components if c.get("type") == "photo_capture"]
    need = [x for x in list(ac_texts) + list(features) if _PHOTO_CTX.search(x)] + (["限制與假設：拍照辨識以模擬方式呈現"] if photo_constraint else [])
    if need and not photos:
        return [f"需求提到拍照／掃描（例：「{need[0][:30]}」），但沒有 photo_capture：在拍照頁加 "
                '{"type":"photo_capture","label":"拍照辨識","fills":{"<form 欄位 name>":"<驗收條件的值>"},"success_to":"<結果頁>"}，'
                "不要用 button 假裝拍照"]
    if photos and any(_PHOTO_CTX.search(x) and re.search(r"(切換|跳轉|導向|導到|進入|前往)[^，。；]{0,8}頁", x) for x in ac_texts) \
            and not any(c.get("success_to") for c in photos):
        return ["驗收條件要拍照後切換到結果頁：photo_capture 要設 success_to（結果頁 route），結果頁的 form 欄位 name 要和 fills 的 key 一樣"]
    return []


def _navbar_problems(d: "LLMDesign", ac_texts: list[str]) -> list[str]:
    """AC 提到導覽列的返回鍵／頁面標題（常沒有引號）→ 那一頁的 navbar 要有 back／title。"""
    out = []
    for ac in ac_texts:
        if "導覽列" not in ac:
            continue
        pages = _ac_pages(d, ac) or d.pages
        navs = [c for pg in pages for c in pg.components if c.get("type") == "navbar"]
        where = f"頁面「{pages[0].name}」" if len(pages) == 1 else "該頁"
        if re.search(r"返回(鍵|按鈕|鈕)?", ac) and not any(c.get("back") for c in navs):
            out.append(f"驗收條件要導覽列有返回鍵：{where}的 navbar 加 \"back\":true（或 {{\"label\":\"返回\",\"to\":\"/\"}}）")
        if re.search(r"(頁面)?標題", ac) and not any(c.get("title") for c in navs):
            out.append(f"驗收條件要導覽列有頁面標題：{where}的 navbar 加 \"title\":\"<頁面標題>\"")
    return out


def needs_voice(brief: dict | None) -> bool:
    """#0（agents/pm/simulated.py）偵測到語音需求時，會在 constraints 寫「POC 以模擬方式呈現：語音輸入：…」。"""
    return any("以模擬方式呈現" in c and "語音輸入" in c for c in (brief or {}).get("constraints") or [] if isinstance(c, str))


def _voice_problems(d: "LLMDesign", ac_texts: list[str], features: list[str], voice_constraint: bool = False) -> list[str]:
    voices = [c for pg in d.pages for c in pg.components if _is_mic(c)]
    navs = {n.get("to", "").split("?")[0] for n in d.nav} | {"/"}
    off_nav = [pg.name for pg in d.pages if pg.route not in navs and any(_is_mic(c) for c in pg.components)]
    need = [x for x in list(ac_texts) + list(features) if "語音" in x] + (["限制與假設：語音輸入以模擬方式呈現"] if voice_constraint else [])
    if need and not voices:
        return [f"需求提到語音輸入（例：「{need[0][:30]}」），但沒有 voice_input：在輸入頁的 form 上方加 "
                '{"type":"voice_input","target":"<同頁 form 欄位 name>","sample_text":"<真實例句>","label":"按住說話"}，'
                "或 ai_result 開 \"voice\":true（講給 AI 聽的用這個），不要用 button 假裝麥克風"]
    out = [f"語音輸入頁 {off_nav} 是主要入口，請放進 nav（導覽列）" for _ in off_nav[:1]]
    samples = {_mic_sample(c) for c in voices}
    for ac in ac_texts:
        for said in _SAID.findall(ac):
            if voices and said not in samples:
                out.append(f"驗收條件要說出「{said}」，請把 voice_input 的 sample_text 設成「{said}」（ai_result 改 voice.sample_text；沒有麥克風時才驗得過）")
    return out


def _self_link_problems(d: "LLMDesign") -> list[str]:
    """button／hero 的 to 指回自己這一頁＝點了沒反應（常見於想假裝做語音、送出等動作）。"""
    out = []
    for pg in d.pages:
        for c in pg.components:
            t = c.get("type")
            links = [(c.get("label"), c.get("to"))] if t == "button" else []
            if t == "hero":
                links = [((c.get(k) or {}).get("label"), (c.get(k) or {}).get("to")) for k in ("cta", "secondary_cta")]
            for label, to in links:
                if to and to.split("?")[0] == pg.route:
                    out.append(f"頁面「{pg.name}」按鈕「{label}」的 to 是這一頁自己（{to}），點了沒反應：按鈕只能連到其他頁、"
                               "不會錄音／填入文字／送出／通知。請拿掉這顆按鈕，或改連到下一步的頁面")
    return out


# 文案承諾的行為 → 需要哪些元件才做得到（沒有就要誠實標示示範）
_PROMISES = [
    (re.compile(r"語音辨識|麥克風|收音|錄音|說出"), ("voice_input",), "語音輸入"),
    (re.compile(r"拍照|掃描|OCR|照片|相片|上傳圖片"), ("photo_capture",), "拍照／掃描辨識"),
    (re.compile(r"推播|即時通知|自動通知|簡訊通知|LINE 通知|Email 通知|自動提醒"), (), "推播／即時通知"),
    (re.compile(r"自動帶入|自動填入|自動填寫|自動帶出"), ("voice_input",), "自動帶入"),
    (re.compile(r"朗讀|語音輸出|語音回覆|語音播放|念給.{0,3}聽|唸給.{0,3}聽"), ("speak",), "語音朗讀"),
]
_HONEST = re.compile(r"模擬|示範|Demo|DEMO|demo|正式版|尚未支援|暫不支援")


def _page_texts(pg) -> list[str]:
    """使用者會看到的文案（不含頁名、maps_to_feature、section_title：它們常是功能名稱本身）。"""
    out = list(pg.copy.values()) + list(pg.states)
    for c in pg.components:
        t = c.get("type")
        if t == "text":
            out.append(c.get("text", ""))
        elif t == "hero":
            out += [c.get("title", ""), c.get("subtitle", ""), (c.get("cta") or {}).get("label", ""),
                    (c.get("secondary_cta") or {}).get("label", "")]
        elif t == "button":
            out.append(c.get("label", ""))
        elif t == "form":
            out += [c.get("submit_label", ""), c.get("success_message", "")]
            out += [f.get("placeholder", "") for f in c.get("fields") or []]
        for a in c.get("actions") or []:
            out += [a.get("label", ""), a.get("message", "")]
    return [x for x in out if isinstance(x, str) and x]


def _overpromise_problems(d: "LLMDesign") -> list[str]:
    """文案說 POC 會「語音辨識／拍照辨識／自動帶入／推播」，但頁面沒有做得到的元件，也沒標示是示範。"""
    out = []
    for pg in d.pages:
        types = _abilities(pg)
        has_ref = any(c.get("type") == "form" and (c.get("ref_collection") or c.get("derive")) for c in pg.components)
        found: dict[str, list[str]] = {}
        for txt in _page_texts(pg):
            if _HONEST.search(txt):
                continue
            for pat, needs, what in _PROMISES:
                if pat.search(txt) and not any(n in types for n in needs) and not (what == "自動帶入" and has_ref):
                    found.setdefault(what, []).append(txt[:24])
                    break
        for what, txts in found.items():  # 每頁每類合併成一條，讓模型一次看完
            out.append(f"頁面「{pg.name}」有 {len(txts)} 處文案承諾了 POC 做不到的{what}（沒有對應元件）："
                       f"{'、'.join('「' + t + '」' for t in txts[:3])}{'…' if len(txts) > 3 else ''}；"
                       "請改成只描述做得到的操作（例：請在下方輸入藥名），或誠實標示「（示範版，正式版支援）」，copy／states 也要一起改")
    return out


# AC 裡的篩選條件 → 資料欄位名可能含的英文、filter label 可能含的中文
_FILTER_DIMS = {"日期": ("date", "日期"), "時間": ("time", "時間"), "種類": ("type", "種類"), "類別": ("category", "類"),
                "分類": ("category", "分類"), "社區": ("community", "社區"), "地區": ("area", "地區"), "價格": ("price", "價")}
_FILTER_AC = re.compile(r"篩選|過濾|只顯示|選擇.{0,12}後")


def _filter_ac_problems(d: "LLMDesign", ac_texts: list[str]) -> list[str]:
    """AC 說「選擇日期與寵物種類後，列表只顯示…」→ 每個條件都要有 filter（search 只算文字輸入，不算選擇）。"""
    filters = [c for pg in d.pages for c in pg.components if c.get("type") == "filter"]
    out = []
    for ac in ac_texts:
        if not _FILTER_AC.search(ac) or "輸入" in ac:
            continue
        scan = _ONLY_Q.sub("", ac)          # 「只顯示「時間管理」」裡的字是結果，不是篩選條件
        for word, (en, zh) in _FILTER_DIMS.items():
            def covers(f: dict) -> bool:
                label = str(f.get("label", ""))
                return en in str(f.get("field", "")).lower() or zh in label or bool(label and label + word in ac)  # 「寵物」＋種類
            if word in scan and not any(covers(f) for f in filters):
                out.append(f"驗收條件「{ac[:40]}」要能依「{word}」篩選，但沒有對應的 filter："
                           f"在列表頁加 {{\"type\":\"filter\",\"field\":\"<{word}欄位>\",\"label\":\"{word}\"}}，資料每筆都要有該欄位")
    return out


# AC 用詞 → 表單欄位 label 或 name 可能含的字（label 中文、name 英文）
_INPUT_WORDS = {"時間": ("時間", "time"), "地點": ("地點", "location", "place"), "日期": ("日期", "date"),
                "書名": ("書名", "title"), "價格": ("價", "price"), "書況": ("書況", "condition"), "名字": ("名", "name"),
                "注意事項": ("注意", "備註", "note"), "備註": ("備註", "note"), "電話": ("電話", "phone", "tel"),
                "數量": ("數量", "qty", "quantity")}
_INPUT_AC = re.compile(r"選擇|填寫|輸入")


def _input_ac_problems(d: "LLMDesign", ac_texts: list[str]) -> list[str]:
    """AC 說「可點『預約面交』並選擇時間地點」→ 要有 form 讓使用者填這些欄位（一鍵 create 不算）。"""
    labels = [(str(f.get("label", "")) + " " + str(f.get("name", ""))).lower() for pg in d.pages for c in pg.components
              if c.get("type") == "form" for f in c.get("fields") or []]
    out = []
    for ac in ac_texts:
        if not _INPUT_AC.search(ac) or _FILTER_AC.search(ac):
            continue
        missing = [w for w, keys in _INPUT_WORDS.items() if w in ac and not any(k in lb for k in keys for lb in labels)]
        if missing:
            out.append(f"驗收條件「{ac[:40]}」要讓使用者填／選 {'、'.join(missing)}，但沒有任何 form 有這些欄位："
                       f"用 form（可加 ref_collection 帶入是哪一筆）放這些欄位，詳情頁的按鈕改成 {{\"label\":\"…\",\"to\":\"/表單頁?ref=:id\"}}，不要用一鍵 create")
    return out


def _create_then_form_problems(d: "LLMDesign") -> list[str]:
    """詳情頁動作 kind=create 又導到同一集合的表單 → 會多新增一筆（表單送出又一筆）。"""
    forms = {pg.route: c.get("collection") for pg in d.pages for c in pg.components if c.get("type") == "form"}
    out = []
    for pg in d.pages:
        for c in pg.components:
            for a in c.get("actions") or []:
                to = str(a.get("to") or "").split("?")[0]
                if a.get("kind") == "create" and forms.get(to) and forms[to] == a.get("target"):
                    out.append(f"頁面「{pg.name}」動作「{a.get('label')}」是 kind=create 又導到表單 {to}，會重複新增：拿掉 kind／target／status，只留 label 和 to")
    return out


def design_problems(d: LLMDesign, features: list[str] | None = None, ac_ids: list[str] | None = None,
                    ac_texts: list[str] | None = None, needs_voice: bool = False, needs_photo: bool = False,
                    ai_talk: dict | None = None, before: dict | None = None, feedback: str = "",
                    keep: list[dict] | None = None, targets: str = "") -> list[str]:
    """只檢查會讓 #3 做錯或 #1 驗不了的硬問題。features＝功能清單（給了才檢查 maps_to_feature）。"""
    p: list[str] = []
    keep_txt = [q for t in (ac_texts or []) + [feedback or "", targets or ""] for q in re.findall(_Q, t)]
    keep_txt += [str(v) for k in keep or [] for v in k.get("values") or []]
    spoken = _spoken_english_fix(d, " ".join((features or []) + (ac_texts or []) + [str(getattr(d, "app_name", "") or ""), d.summary]),
                                 keep_txt, before)
    if features:
        _fix_feature_map(d, features)
        for pg in d.pages:
            if pg.maps_to_feature not in features:
                p.append(f"頁面「{pg.name}」maps_to_feature={pg.maps_to_feature!r} 必須原文照抄功能清單其中一項：{features}")
        covered = {pg.maps_to_feature for pg in d.pages}
        for f in features:
            if f not in covered:
                spare = [pg for pg in d.pages if pg.route != "/" and sum(q.maps_to_feature == pg.maps_to_feature for q in d.pages) > 1]
                best = max(spare, key=lambda pg: _sim(f"{pg.name}{pg.purpose or ''}", f), default=None)
                how = (f"把頁面「{best.name}」（它的功能還有別頁）的 maps_to_feature 改成「{f}」，或新增一頁" if best
                       else "新增一頁做這個功能")
                p.append(f"功能「{f}」沒有任何頁面對應：{how}，maps_to_feature 一字不差照抄「{f}」")
    routes = [pg.route for pg in d.pages]
    if not routes or routes[0] != "/":
        p.append('第一頁 route 必須是 "/"')
    if len(set(routes)) != len(routes):
        p.append("route 有重複")
    if "flowchart" not in d.user_flow and "graph" not in d.user_flow:
        p.append("user_flow 必須是 Mermaid flowchart")
    if d.recommended_style not in STYLE_IDS:
        p.append(f"recommended_style 必須是 {STYLE_IDS} 之一")
    for sid in STYLE_IDS:
        if not d.style_notes.get(sid):
            p.append(f"style_notes 缺少 {sid}")
    comps = [c for pg in d.pages for c in pg.components]
    single = {c.get("collection") for c in comps if c.get("type") == "detail" and c.get("record_id") is not None}
    single |= {ra.get("target") for c in comps for ra in c.get("row_actions") or [] if ra.get("kind") == "adjust"}
    browsed = {c.get("collection") for c in comps if c.get("type") in ("card_grid", "list")}
    # 驗收條件要求「一開始沒有資料」（例：尚無用藥紀錄時顯示…），而且這個集合由表單／新增動作寫入 → 允許 0 筆
    exempt, empty_quotes = _starts_empty(d, ac_texts or [], comps)
    short: list[str] = []
    for name, col in d.data_model.items():
        need = 1 if name in single and name not in browsed else 2
        if name in exempt:
            need = 0
        if len(col.rows) < need and empty_quotes:
            short.append(name)
        elif len(col.rows) < need:
            p.append(f"data_model.{name} 至少要 {need} 筆假資料（主要瀏覽的集合請給 4～6 筆）；"
                     "空白狀態請寫在該頁 copy.empty（POC 用 ?state=empty 展示），不要把資料清空")
        if any("id" not in r for r in col.rows):
            p.append(f"data_model.{name} 每筆都要有 id")
        if re.search(r"https?://", json.dumps(col.rows, ensure_ascii=False)):
            p.append(f"data_model.{name} 含外部網址（POC 不能連外；圖片請用 emoji:☕ 或 color:#hex）")
    if short:
        p.append(f"data_model 的 {'、'.join(short)} 各要至少 2 筆假資料（貼近題目情境）。只有驗收條件說一開始沒有資料的那個集合可以留空："
                 f"顯示它的頁面 copy.empty 要照抄「{empty_quotes[0] if empty_quotes else '驗收條件的空白文案'}」")
    n_custom = 0
    for pg in d.pages:
        where = f"頁面「{pg.name}」"
        if not pg.route.startswith("/"):
            p.append(f"{where} route 要以 / 開頭")
        if not pg.maps_to_feature:
            p.append(f"{where} 缺 maps_to_feature")
        miss_s = [zh for zh in _STATE_PREFIX.values() if not any(s.startswith(zh) for s in pg.states)]
        miss_c = [k for k in _STATE_PREFIX if not pg.copy.get(k)]
        if miss_s:
            p.append(f"{where} states 缺 {'／'.join(miss_s)}：補成 \"states\":[" + ",".join(f'"{z}：…"' for z in _STATE_PREFIX.values()) + "]")
        if miss_c:
            p.append(f"{where} copy 缺 {'、'.join(miss_c)}：在 copy 加 " + ",".join(f'"{k}":"…"' for k in miss_c))
        for i, c in enumerate(pg.components):
            t = c.get("type")
            if t not in COMPONENT_TYPES:
                p.append(f"{where} 第 {i} 個元件 type={t!r} 不在可用清單")
                continue
            if t == "custom":
                n_custom += 1
                if not (c.get("name") and c.get("description")):
                    p.append(f"{where} custom 元件要有 name 和 description")
                ids = c.get("acceptance_ids") or []
                if "acceptance_ids" not in c:     # 頁面功能缺口沒有對應驗收條件時可以明確寫 []
                    p.append(f"{where} custom 元件「{c.get('name')}」要填 acceptance_ids（它支援哪幾條驗收條件；沒有對應的就寫 []）")
                elif ac_ids and (bad := [x for x in ids if x not in ac_ids]):
                    p.append(f"{where} custom 元件 acceptance_ids {bad} 不存在（只有 {ac_ids}）")
                for col in c.get("collections") or []:
                    if col not in d.data_model and col not in _RUNTIME_COLLECTIONS:
                        p.append(f"{where} custom 元件的 collection {col!r} 不在 data_model")
                continue
            if t == "photo_capture":
                fills = c.get("fills")
                dest = next((x for x in d.pages if c.get("success_to") and _route_match(x.route, str(c["success_to"]).split("?")[0])), pg)
                names = {f.get("name") for x in dest.components if x.get("type") == "form" for f in x.get("fields") or []}
                if not isinstance(fills, dict) or not fills:
                    p.append(f"{where} photo_capture 要有 fills：{{\"<form 欄位 name>\":\"辨識出的值\"}}（照驗收條件寫的值）")
                elif set(fills) - names:
                    p.append(f"{where} photo_capture 的 fills 欄位 {sorted(set(fills) - names)} 不在頁面「{dest.name}」的 form 裡"
                             f"（{'success_to 那一頁' if dest is not pg else '同一頁'}的 form 欄位 name 要和 fills 的 key 一樣；現有 {sorted(n for n in names if n)}）")
            if t == "navbar":
                b = c.get("back")
                if b is not None and not isinstance(b, (bool, str, dict)):
                    p.append(f"{where} navbar 的 back 只能是 true、\"標籤\" 或 {{\"label\":\"返回\",\"to\":\"/\"}}")
            if t in ("export_download", "copy_button", "ai_result", "tag_editor", "action_button"):
                p += _tool_problems(d, pg, c, where)
            if t == "voice_input":
                names = {f.get("name") for x in pg.components if x.get("type") == "form" for f in x.get("fields") or []}
                if c.get("target") not in names:
                    p.append(f"{where} voice_input 的 target={c.get('target')!r} 必須是同一頁 form 的欄位 name（這頁有 {sorted(n for n in names if n)}）；"
                             "沒有 form 就在同一頁加一個 form，把辨識結果要填的欄位放進去")
                if not str(c.get("sample_text") or "").strip():
                    p.append(f"{where} voice_input 要有 sample_text（沒有麥克風時模擬說出的真實例句，例：降血壓藥和維他命C）")
            if t == "cart":
                if (c.get("collection") or "cart") in d.data_model:
                    p.append(f"{where} cart 集合是執行時產生的，不要寫進 data_model")
                co = c.get("checkout") or {}
                if co.get("collection") not in d.data_model:
                    p.append(f"{where} cart.checkout.collection={co.get('collection')!r} 不在 data_model（要放 2～3 筆歷史訂單）")
                if not co.get("default_status"):
                    p.append(f"{where} cart.checkout 要指定 default_status（例：製作中）")
                if not (c.get("pickup") or {}).get("options"):
                    p.append(f"{where} cart.pickup 要有 options（取餐／取貨時間選項）")
            if t == "form" and c.get("ref_collection") and c["ref_collection"] not in d.data_model:
                p.append(f"{where} form 的 ref_collection={c['ref_collection']!r} 不在 data_model")
            for ra in c.get("row_actions") or []:
                k = ra.get("kind")
                if k not in _ROW_ACTION_KINDS:
                    p.append(f"{where} row_actions「{ra.get('label')}」kind={k!r} 只能是 {sorted(_ROW_ACTION_KINDS)}")
                elif k == "set_field" and not (ra.get("field") and "value" in ra):
                    p.append(f"{where} row_actions「{ra.get('label')}」(set_field) 要有 field 和 value")
                elif k == "adjust":
                    tgt = ra.get("target")
                    if tgt not in d.data_model:
                        p.append(f"{where} row_actions「{ra.get('label')}」(adjust) target={tgt!r} 不在 data_model")
                    elif not any(r.get("id") == ra.get("target_id") and ra.get("field") in r for r in d.data_model[tgt].rows):
                        p.append(f"{where} row_actions「{ra.get('label')}」(adjust) 找不到 {tgt} id={ra.get('target_id')!r} 的欄位 {ra.get('field')!r}")
                    if not ra.get("error"):
                        p.append(f"{where} row_actions「{ra.get('label')}」(adjust) 要寫 error（不足時的提示）")
            for a in c.get("actions") or []:
                if a.get("kind") == "add_to_cart" and not any(x.get("type") == "cart" for q in d.pages for x in q.components):
                    p.append(f"{where} 有「加入購物車」但沒有任何頁面放 cart 元件")
            if t in _COLLECTION_TYPES:
                col = c.get("collection")
                if col not in d.data_model:
                    p.append(f"{where} 元件 {t} 的 collection={col!r} 不在 data_model")
                else:
                    fields = set().union(*(r.keys() for r in d.data_model[col].rows)) if d.data_model[col].rows else _written_fields(d, col)
                    # subtitle／badge／meta 是選填顯示欄位：缺了只是那格空白，由 _drop_missing_optional 自動拿掉，不讓整份設計失敗
                    used = [c.get("image_field")]
                    if d.data_model[col].rows or not _form_title(d, col):  # 空集合的 title_field 會自動改成表單欄位
                        used.append(c.get("title_field"))
                    used += [f.get("field") for f in c.get("fields") or [] if t == "detail"]
                    missing = sorted({u for u in used if u and u not in fields})
                    if missing:
                        p.append(f"{where} 元件 {t} 引用了不存在的欄位 {missing}（{col} 只有 {sorted(fields)}）")
                    if c.get("image_field") and c["image_field"] in fields:
                        bad = [r.get(c["image_field"]) for r in d.data_model[col].rows
                               if not str(r.get(c["image_field"]) or "").startswith(("emoji:", "color:", "data:image/"))]
                        if bad:
                            p.append(f"{where} image_field 的值只能是 emoji:… 或 color:#hex|文字，有 {bad[:2]}")
                    for o in c.get("options") or []:
                        w = o.get("when") or {}
                        if w and w.get("field") not in fields:
                            p.append(f"{where} options「{o.get('label')}」的 when.field={w.get('field')!r} 不是 {col} 的欄位")
                        elif w and not ({w.get("equals")} if isinstance(w.get("equals"), str) else set(w.get("equals") or [])) & {str(r.get(w["field"])) for r in d.data_model[col].rows}:
                            p.append(f"{where} options「{o.get('label')}」的 when.equals={w.get('equals')!r} 沒有任何一筆符合，選項永遠不會出現")
                    if t == "detail" and c.get("record_id") is not None and not any(r.get("id") == c["record_id"] for r in d.data_model[col].rows):
                        p.append(f"{where} detail record_id={c['record_id']!r} 在 {col} 找不到")
            if t == "form" and not c.get("default_status"):
                p.append(f"{where} form 要指定 default_status（新資料的初始狀態，用這題的語意，例如：製作中、待保母確認）")
            for a in c.get("actions") or []:
                if a.get("kind") == "create" and not a.get("status"):
                    p.append(f"{where} 動作「{a.get('label')}」(kind=create) 要指定 status（新資料的初始狀態）")
            if t == "button" and not (c.get("label") and c.get("to")):
                p.append(f"{where} button 要有 label 和 to")
            if re.search(r"https?://", json.dumps(c, ensure_ascii=False)):
                p.append(f"{where} 元件 {t} 含外部網址（POC 不能連外）")
            links = [c.get("to"), (c.get("cta") or {}).get("to"), (c.get("secondary_cta") or {}).get("to"), c.get("success_to")]
            links += [a.get("to") for a in c.get("actions") or []]
            links += [ra.get("to") for ra in c.get("row_actions") or [] if ra.get("kind") == "navigate"]
            links += [(c.get("checkout") or {}).get("success_to")]
            for to in links:
                if to and not _route_exists(to, routes):
                    p.append(f"{where} 連結 {to!r} 指到不存在的 route")
    p += _voice_problems(d, ac_texts or [], features or [], needs_voice)
    p += _photo_problems(d, ac_texts or [], features or [], needs_photo)
    p += _navbar_problems(d, ac_texts or [])
    p += _ac_coverage_problems(d, ac_ids or [], ac_texts or [])
    p += _ac_data_problems(d, ac_ids or [], ac_texts or [])
    p += _fake_page_problems(d)
    p += _ac_action_problems(d, ac_ids or [], ac_texts or [])
    p += _one_click_problems(d, ac_ids or [], ac_texts or [])
    p += _baked_input_problems(d, ac_ids or [], ac_texts or [])
    p += _auto_send_problems(d, ac_ids or [], ac_texts or [])
    p += _ai_talk_problems(d, ai_talk or {})
    if before:
        p += _unchanged_problems(d, before, feedback)
        if keep:
            p += _keep_passing_problems(d, before, keep, targets)
    p += _record_link_problems(d)
    p += _card_image_problems(d, ac_texts or [])
    p += _self_link_problems(d)
    p += _overpromise_problems(d)
    p += _filter_ac_problems(d, ac_texts or [])
    p += _input_ac_problems(d, ac_texts or [])
    p += _create_then_form_problems(d)
    unreachable = _unreachable(d)
    if unreachable:
        p.append(f"這些頁面從首頁只能靠導覽列到達：{unreachable}；請在主流程的頁面加按鈕（button）或卡片 to 連過去")
    for name, col in d.data_model.items():
        bad = sorted({k for r in col.rows for k in r if k != k.strip() or not k})
        if bad:
            p.append(f"data_model.{name} 欄位名稱有空白：{bad}，請去掉空白")
    if n_custom > _MAX_CUSTOM:
        p.append(f"custom 元件最多 {_MAX_CUSTOM} 個（現在 {n_custom} 個）；請改用詞彙表元件")
    for n in d.nav:
        if n.get("to") and not _route_exists(n["to"], routes):
            p.append(f"nav 連結 {n['to']!r} 指到不存在的 route")
    if p and spoken:                                               # 只在本來就要重寫時順便請模型改，不會因此失敗
        p.append(_spoken_english_note(spoken))
    return p


# ---------------------------------------------------------------- 組裝 DesignSpec
_NODE = re.compile(r'(\b[A-Za-z_][\w]*)\[([^\]"]*)\]')


def fix_flow(flow: str, pages: list[dict]) -> str:
    """模型常把節點寫成 A[/books]：Mermaid 會當成梯形語法而解析失敗。換成頁面名稱；對不到就加引號。"""
    def label(m: re.Match) -> str:
        node, text = m.group(1), m.group(2).strip()
        if not text.startswith(("/", "\\")) and not re.search(r"[(){}<>|]", text):
            return m.group(0)
        if text.startswith("/"):
            path = text.split("?")[0]
            pg = next((p for p in pages if p["route"] == path or _route_re(p["route"]).match(path)), None)
            if pg:
                return f'{node}["{pg["name"]}"]'
        return f'{node}["{text.replace(chr(34), "")}"]'
    return _NODE.sub(label, flow or "")



def _schema_has_recommended() -> bool:
    try:
        from shared.schemas.models import StyleOption
        return "recommended" in StyleOption.model_fields
    except Exception:
        return False


def _style_options(notes: dict[str, str], recommended: str) -> list[dict]:
    """recommended：schema 有 StyleOption.recommended 就用欄位，否則退回在 rationale 前加「⭐ 建議｜」。"""
    structured = _schema_has_recommended()
    out = []
    for s in STYLE_PRESETS:
        why = notes.get(s["id"], "")
        rec = s["id"] == recommended
        if rec and not structured:
            why = "⭐ 建議｜" + why
        opt = {"id": s["id"], "name": s["name"], "rationale": why,
               "audience": s["audience"], "tokens": copy.deepcopy(s["tokens"])}
        if structured:
            opt["recommended"] = rec
        out.append(opt)
    return out


def is_recommended(opt: dict) -> bool:
    return bool(opt.get("recommended")) or opt.get("rationale", "").startswith("⭐")


def _normalize_page(pg: dict) -> dict:
    comps = list(pg.get("components") or [])
    if not comps or comps[0].get("type") != "navbar":   # 保留模型寫的 back／title（Dev B 12/19）
        nav = next((c for c in comps if c.get("type") == "navbar"), {"type": "navbar"})
        comps = [nav] + [c for c in comps if c.get("type") != "navbar"]
    for c in comps:  # 詞彙表外但意思明確的寫法 → 正規化（不重試、不花額度）
        for f in c.get("fields") or [] if c.get("type") == "form" else []:
            if f.get("type") in ("datetime-local", "datetime"):
                f["type"] = "text"
                f.setdefault("placeholder", "例：2027-06-15 14:00")
            elif f.get("type") and f["type"] not in _FIELD_TYPES:
                f["type"] = "text"
        for a in c.get("actions") or []:
            if a.get("kind") in ("navigate", "link"):
                a.pop("kind")
    for c in comps:
        if c.get("type") not in ("card_grid", "list"):
            continue
        # 點卡片回首頁或回自己這一頁＝沒意義（Dev B V3）→ 拿掉 to；連到其他頁（例：精選 → 菜單）保留
        if c.get("to") and c["to"].split("?")[0] in ("/", pg.get("route")):
            c.pop("to")
        # badge 和副標題是同一欄位 → 畫面重複，拿掉副標題
        if c.get("badge_field") and c.get("subtitle_field") == c.get("badge_field"):
            c.pop("subtitle_field")
    pg["components"] = comps
    return pg


def _drop_missing_optional(d: "LLMDesign", pages: list[dict], data: dict) -> None:
    """card_grid／list 的 subtitle_field、badge_field、meta 指到集合沒有的欄位 → 拿掉（避免空白格）。"""
    for pg in pages:
        for c in pg["components"]:
            col = c.get("collection")
            if c.get("type") not in ("card_grid", "list") or col not in data:
                continue
            rows = data[col].get("rows") or []
            fields = set().union(*(r.keys() for r in rows)) if rows else _written_fields(d, col)
            if not rows and c.get("title_field") not in fields and _form_title(d, col):
                c["title_field"] = _form_title(d, col)
            for k in ("subtitle_field", "badge_field"):
                if c.get(k) and c[k] not in fields:
                    c.pop(k)
            if c.get("meta"):
                c["meta"] = [m for m in c["meta"] if m.get("field") in fields]


def drop_numeric_badges(pages: list[dict], data: dict) -> None:
    """badge 是標籤（狀態／分類）；欄位值全是數字時會顯示成沒有單位的孤立數字，拿掉（數字請放 meta 加 label）。"""
    for pg in pages:
        for c in pg["components"]:
            f, rows = c.get("badge_field"), (data.get(c.get("collection")) or {}).get("rows") or []
            if f and rows and all(isinstance(r.get(f), (int, float)) for r in rows if f in r):
                c.pop("badge_field")


def _build_spec(d: LLMDesign, keep: dict | None = None) -> dict:
    keep = keep or {}
    pages = [_normalize_page(pg.model_dump()) for pg in d.pages]
    data = {k: v.model_dump() for k, v in d.data_model.items()}
    _drop_missing_optional(d, pages, data)
    drop_numeric_badges(pages, data)
    nav = d.nav or [{"label": pg["name"], "to": pg["route"]} for pg in pages if ":" not in pg["route"]]
    return {
        "app_name": d.app_name,
        "user_flow": fix_flow(d.user_flow, pages),
        "nav": nav,
        "data_model": data,
        "pages": pages,
        "style_options": keep.get("style_options") or _style_options(d.style_notes, d.recommended_style),
        "chosen_style": keep.get("chosen_style"),
    }


def conform(spec: dict) -> dict:
    """依 shared/schemas 目前的 DesignSpec 欄位降級輸出：schema 還沒有的欄位就收掉，避免調度器驗證失敗。
    架構師加上 app_name/nav/data_model/route/結構化 components/audience 之後，這裡會自動完整輸出。"""
    try:
        from shared.schemas.models import DesignSpec, Page, StyleOption
    except Exception:
        return spec
    out = {k: v for k, v in spec.items() if k in DesignSpec.model_fields}
    page_fields = Page.model_fields
    comp_ann = str(page_fields["components"].annotation)
    allow_dict = "dict" in comp_ann or "Any" in comp_ann
    pages = []
    for pg in spec.get("pages", []):
        q = {k: v for k, v in pg.items() if k in page_fields}
        if not allow_dict:
            q["components"] = [c if isinstance(c, str) else json.dumps(c, ensure_ascii=False) for c in pg.get("components", [])]
            if "route" not in page_fields and pg.get("route"):
                q.setdefault("copy", {})["_route"] = pg["route"]
        pages.append(q)
    out["pages"] = pages
    sfields = StyleOption.model_fields
    out["style_options"] = [{k: v for k, v in s.items() if k in sfields} for s in spec.get("style_options", [])]
    if spec.get("chosen_style"):
        out["chosen_style"] = {k: v for k, v in spec["chosen_style"].items() if k in sfields}
    try:
        DesignSpec.model_validate(out)
    except ValidationError:
        pass  # 交給調度器回報，讓錯誤訊息完整
    return out


# ---------------------------------------------------------------- LLM
def _mock(state: dict | None = None) -> str:
    """LLM_MOCK=1 時的回應；UIUX_MOCK_FILE 可指定別的檔（評估腳本用）。
    範例頁面的 maps_to_feature 會重新對應到這個專案的功能清單，讓任何 mock brief 都能通過自我檢查。"""
    import os
    data = json.loads(Path(os.getenv("UIUX_MOCK_FILE") or _MOCK_PATH).read_text(encoding="utf-8"))
    feats = prompts.features(state or {})
    if feats:
        _remap_features(data.get("pages", []), feats)
    return json.dumps(data, ensure_ascii=False)


def _remap_features(pages: list[dict], feats: list[str]) -> None:
    """依「第一次出現的順序」把範例功能對應到 feats；再補上沒被任何頁面對應到的功能（改用重複對應的頁面）。"""
    if all(p.get("maps_to_feature") in feats for p in pages) and set(feats) <= {p.get("maps_to_feature") for p in pages}:
        return
    order: list[str] = []
    for p in pages:
        f = p.get("maps_to_feature", "")
        if f not in order:
            order.append(f)
    mapping = {f: f for f in order if f in feats}            # 名稱本來就對得上的保留
    unused = [f for f in feats if f not in mapping.values()]
    for i, f in enumerate([f for f in order if f not in mapping]):
        mapping[f] = unused[i] if i < len(unused) else feats[i % len(feats)]
    for p in pages:
        p["maps_to_feature"] = mapping.get(p.get("maps_to_feature", ""), feats[0])
    missing = [f for f in feats if f not in {p["maps_to_feature"] for p in pages}]
    for f in missing:
        counts: dict[str, int] = {}
        for p in pages:
            counts[p["maps_to_feature"]] = counts.get(p["maps_to_feature"], 0) + 1
        dup = next((p for p in reversed(pages) if counts[p["maps_to_feature"]] > 1), None)
        if dup is None:  # 功能比頁面多：複製最後一頁（mock 用，不追求語意）
            extra = copy.deepcopy(pages[-1])
            n = len(pages)
            extra.update(name=f"{f}", route=f"/feature-{n}", purpose=f"（mock）{f}", maps_to_feature=f)
            pages.append(extra)
            continue
        dup["maps_to_feature"] = f


def _call(messages: list[dict], state: dict, before: dict | None = None) -> LLMDesign:
    """預設（PM 12/18 決定）：只用 lite（default tier），最多 2 次語意重寫＝共 3 次呼叫，不升級 strong；
    JSON 語法小錯先在本地修補，不佔重寫次數；截斷照共用規則多給 1 次（不算重寫）。
    UIUX_LLM_RETRIES 覆寫重寫次數；UIUX_ALLOW_ESCALATE=1（舊名 UIUX_ESCALATE=1）才改走共用 complete_json 的升級規則。
    全部失敗 → 丟 LLMError（附 problems），由流程標成失敗、使用者按重試，不會卡住。"""
    from backend.agents.common import llm
    acs = [c for c in (state.get("idea_brief") or {}).get("acceptance_criteria") or [] if isinstance(c, dict)]
    model = type("LLMDesignChecked", (LLMDesign,), {"_features": prompts.features(state), "_ac_ids": [c["id"] for c in acs if c.get("id")],
                                                   "_ac_texts": [c.get("description", "") for c in acs],
                                                   "_needs_voice": needs_voice(state.get("idea_brief")),
                                                   "_needs_photo": needs_photo(state.get("idea_brief")),
                                                   "_ai_talk": needs_ai_talk(state),
                                                   # 罐頭 mock 回覆不會依回饋改，不檢查「等於沒改」
                                                   "_before": {} if llm.is_mock() else before or {},
                                                   "_feedback": "" if llm.is_mock() or not before else _feedback_text(state),
                                                   "_keep": [] if llm.is_mock() or not before else keep_passing(state),
                                                   "_targets": revise_targets(state) if before else ""})
    capped = os.getenv("UIUX_LLM_RETRIES")
    retries = int(capped) if capped else 2
    if "1" in (os.getenv("UIUX_ALLOW_ESCALATE"), os.getenv("UIUX_ESCALATE")):
        return llm.complete_json(messages, model, retries=retries, escalate=True, tier="default", agent=AGENT, state=state,
                                 max_tokens=8000, mock_response=_mock(state))
    return _complete_lite(llm, messages, model, retries, state)


_REWRITE = "Your output could not be parsed or failed validation: {err}\nReturn only a corrected JSON object, with no other text."


def _complete_lite(llm, messages: list[dict], model: type, retries: int, state: dict) -> LLMDesign:
    mock = _mock(state)
    if mock is not None and not isinstance(mock, str):
        mock = json.dumps(mock, ensure_ascii=False)
    err_chars = int(os.getenv("LLM_JSON_ERROR_CHARS") or 1500)
    msgs, max_tokens, truncation_used, attempt, last = list(messages), 8000, False, 0, None
    while attempt <= retries:
        meta: dict = {}
        text = llm.complete(msgs, mock_response=mock, json_mode=True, meta=meta, tier="default", agent=AGENT, state=state,
                            max_tokens=max_tokens)
        cut = meta.get("finish_reason") in ("length", "max_tokens")
        try:
            if cut:
                raise ValueError("output hit the length limit")
            return model.model_validate(parse_json(text, llm.extract_json))
        except (ValueError, ValidationError) as e:
            last = e
            if not truncation_used and (cut or _unbalanced(text)):
                truncation_used, max_tokens = True, min(int(max_tokens * 1.5), 32000)
                msgs = list(messages) + [{"role": "user", "content": llm.TRUNCATED_MSG}]
                continue
            attempt += 1
            msgs = msgs + [{"role": "assistant", "content": text},
                           {"role": "user", "content": _REWRITE.format(err=str(e)[:err_chars])}]
    problems = [ln[2:] for ln in str(last).splitlines() if ln.startswith("- ")] or [str(last)[:300]]
    err = llm.LLMError(f"介面設計（#2）連續 {attempt} 次沒通過自我檢查，請按重試。最後的問題："
                       + "；".join(x.split(" [type=")[0] for x in problems[:3]) + ("…" if len(problems) > 3 else ""))
    err.problems = problems
    raise err


def _unbalanced(text: str) -> bool:
    body = text.strip()
    return (body.startswith("```") and body.count("```") == 1) or body.count("{") > body.count("}") or body.count("[") > body.count("]")


def parse_json(text: str, extract=None) -> Any:
    """先用共用 extract_json；失敗再做本地修補（不佔重寫次數）：
    - 陣列裡出現 "載入中": "…"（lite 常把 states 寫成這樣）→ 合併成 "載入中：…"
    - 兩個值之間漏逗號 → 補逗號
    - 字串裡沒跳脫的雙引號（"請說出"降血壓藥"後"）→ 補跳脫
    修不好就丟回原本的錯誤，交給語意重寫。"""
    if extract is None:
        from backend.agents.common.llm import extract_json as extract
    try:
        return extract(text)
    except ValueError as first:
        m = re.search(r"```[a-zA-Z]*\s*(.*?)```", text, re.S)
        body = m.group(1) if m else text
        a, b = body.find("{"), body.rfind("}")
        if a < 0 or b <= a:
            raise first
        fixed = _repair(body[a:b + 1])
        if fixed is None:
            raise first
        return fixed


def _repair(s: str, limit: int = 40) -> Any:
    s = re.sub(r",\s*([}\]])", r"\1", s)
    for _ in range(limit):
        try:
            return json.loads(s)
        except json.JSONDecodeError as e:
            i = e.pos
            if not e.msg.startswith("Expecting ',' delimiter") or i >= len(s):
                return None
            k = i - 1
            while k >= 0 and s[k] in " \t\r\n":
                k -= 1
            ch = s[i]
            if ch == ":" and k >= 0 and s[k] == '"':            # 陣列裡的 "鍵": "值" → "鍵：值"
                j = i + 1
                while j < len(s) and s[j] in " \t\r\n":
                    j += 1
                if j >= len(s) or s[j] != '"':
                    return None
                s = s[:k] + "：" + s[j + 1:]
            elif ch in '"{[' or ch.isdigit() or s.startswith(("true", "false", "null"), i):
                s = s[:i] + "," + s[i:]                          # 漏逗號
            elif k >= 0 and s[k] == '"':
                s = s[:k] + '\\"' + s[k + 1:]                  # 字串中沒跳脫的引號
            else:
                return None
    return None


def _say(state: dict, text: str) -> None:
    state.setdefault("messages", []).append({"role": "assistant", "agent": AGENT, "content": text})


# ---------------------------------------------------------------- tasks
def _design(state: dict) -> dict:
    d = _call(prompts.design_messages(state), state)
    state["design_spec"] = conform(_build_spec(d))
    rec = next(s["name"] for s in STYLE_PRESETS if s["id"] == d.recommended_style)
    _say(state, (d.summary or f"我設計了 {len(d.pages)} 個頁面。") + f"\n請從 3 套風格中選一套（我建議「{rec}」）。")
    return state


def _finalize(state: dict) -> dict:
    spec = dict(state.get("design_spec") or {})
    choice: Any = state.get("chosen_style")
    sid = choice.get("id") if isinstance(choice, dict) else choice
    preset = get_preset(sid or "")
    if preset is None:  # 不認得的 id：沿用 style_options 裡的那一筆
        preset = next((s for s in spec.get("style_options", []) if s.get("id") == sid), None)
        if preset is None:
            raise ValueError(f"找不到使用者選的風格 {sid!r}")
    opt = next((s for s in spec.get("style_options", []) if s.get("id") == preset["id"]), None)
    chosen = dict(choice) if isinstance(choice, dict) else dict(opt or {"id": preset["id"], "name": preset["name"]})
    chosen["tokens"] = preset["tokens"]          # 色碼一律以預設庫為準
    chosen.setdefault("audience", preset.get("audience", ""))
    spec["chosen_style"] = chosen
    state["design_spec"] = conform(_strip_meta(spec))
    _say(state, f"已套用「{preset['name']}」風格，設計規格交給 #3 開發 Agent 製作 POC。")
    return state


def _revise(state: dict) -> dict:
    spec = dict(state.get("design_spec") or {})
    issues = [i for i in (state.get("feedback_for") or {}).get("issues", []) if i.get("owner") in (None, "uiux")]
    d = _call(prompts.revise_messages(state, _expand(spec), issues), state, before=spec)
    state["design_spec"] = conform(_build_spec(d, keep={"style_options": spec.get("style_options"),
                                                        "chosen_style": spec.get("chosen_style")}))
    changes = "\n".join(f"- {c}" for c in d.changes) or "- 依驗收問題調整了頁面規格"
    _say(state, "我依驗收結果修改了介面規格：\n" + changes)
    return state


_META = ("project_id", "version", "created_by", "created_at")


def _strip_meta(spec: dict) -> dict:
    return {k: v for k, v in spec.items() if k not in _META}


def _expand(spec: dict) -> dict:
    """conform() 降級過的規格還原成結構化元件，給 revise 用。"""
    spec = copy.deepcopy(_strip_meta(spec))
    for pg in spec.get("pages", []):
        comps = []
        for c in pg.get("components", []):
            if isinstance(c, str):
                try:
                    c = json.loads(c)
                except json.JSONDecodeError:
                    c = {"type": "text", "text": c}
            comps.append(c)
        pg["components"] = comps
        if "_route" in (pg.get("copy") or {}):
            pg["route"] = pg["copy"].pop("_route")
    return spec


def run(state: dict) -> dict:
    task = state.get("task") or "design"
    if task == "design":
        return _design(state)
    if task == "finalize":
        return _finalize(state)
    if task == "revise":
        return _revise(state)
    raise ValueError(f"uiux: 不支援的 task {task!r}")
