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

COMPONENT_TYPES = {"navbar", "hero", "search", "filter", "card_grid", "list", "detail", "form", "text", "section_title", "button", "cart", "custom"}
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

    @model_validator(mode="after")
    def _check(self) -> "LLMDesign":
        problems = design_problems(self, self._features, self._ac_ids, self._ac_texts)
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
        for word, (en, zh) in _FILTER_DIMS.items():
            def covers(f: dict) -> bool:
                label = str(f.get("label", ""))
                return en in str(f.get("field", "")).lower() or zh in label or bool(label and label + word in ac)  # 「寵物」＋種類
            if word in ac and not any(covers(f) for f in filters):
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
                    ac_texts: list[str] | None = None) -> list[str]:
    """只檢查會讓 #3 做錯或 #1 驗不了的硬問題。features＝功能清單（給了才檢查 maps_to_feature）。"""
    p: list[str] = []
    if features:
        for pg in d.pages:
            if pg.maps_to_feature not in features:
                p.append(f"頁面「{pg.name}」maps_to_feature={pg.maps_to_feature!r} 必須原文照抄功能清單其中一項：{features}")
        covered = {pg.maps_to_feature for pg in d.pages}
        for f in features:
            if f not in covered:
                p.append(f"功能「{f}」沒有任何頁面對應")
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
    for name, col in d.data_model.items():
        need = 1 if name in single and name not in browsed else 2
        if len(col.rows) < need:
            p.append(f"data_model.{name} 至少要 {need} 筆假資料（主要瀏覽的集合請給 5～8 筆）")
        if any("id" not in r for r in col.rows):
            p.append(f"data_model.{name} 每筆都要有 id")
        if re.search(r"https?://", json.dumps(col.rows, ensure_ascii=False)):
            p.append(f"data_model.{name} 含外部網址（POC 不能連外；圖片請用 emoji:☕ 或 color:#hex）")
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
                if not ids:
                    p.append(f"{where} custom 元件「{c.get('name')}」要填 acceptance_ids（它支援哪幾條驗收條件）")
                elif ac_ids and (bad := [x for x in ids if x not in ac_ids]):
                    p.append(f"{where} custom 元件 acceptance_ids {bad} 不存在（只有 {ac_ids}）")
                for col in c.get("collections") or []:
                    if col not in d.data_model and col not in _RUNTIME_COLLECTIONS:
                        p.append(f"{where} custom 元件的 collection {col!r} 不在 data_model")
                continue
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
                    fields = set().union(*(r.keys() for r in d.data_model[col].rows)) if d.data_model[col].rows else set()
                    used = [c.get("title_field"), c.get("subtitle_field"), c.get("badge_field"), c.get("image_field")]
                    used += [m.get("field") for m in c.get("meta") or []] + [f.get("field") for f in c.get("fields") or [] if t == "detail"]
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
    if not comps or comps[0].get("type") != "navbar":
        comps = [{"type": "navbar"}] + [c for c in comps if c.get("type") != "navbar"]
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


def _call(messages: list[dict], state: dict) -> LLMDesign:
    from backend.agents.common import llm
    model = type("LLMDesignChecked", (LLMDesign,), {"_features": prompts.features(state), "_ac_ids": [c.get("id") for c in (state.get("idea_brief") or {}).get("acceptance_criteria") or [] if isinstance(c, dict) and c.get("id")],
                                                   "_ac_texts": [c.get("description", "") for c in (state.get("idea_brief") or {}).get("acceptance_criteria") or [] if isinstance(c, dict)]})
    # 評估時可壓低呼叫次數：UIUX_LLM_RETRIES=1 → 最多 2 次，而且不升級（共用規則升級時至少重寫 2 次，會超過上限）
    capped = os.getenv("UIUX_LLM_RETRIES")
    retries = int(capped or 2)
    escalate = not capped or os.getenv("UIUX_ESCALATE") == "1"
    return llm.complete_json(messages, model, retries=retries, escalate=escalate, tier="default", agent=AGENT, state=state,
                             max_tokens=8000, mock_response=_mock(state))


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
    d = _call(prompts.revise_messages(state, _expand(spec), issues), state)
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
