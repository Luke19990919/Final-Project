"""#2 spec 不變條件（PM 12/20：使用者「我會用不同的想法產 POC…基礎模板要穩定」）。

每份 design_spec（dict，_build_spec 之後）都跑 run()：能本地修補的先補（fixed），補不了的回傳（left，每條帶類別碼）。
類別碼（清單 PM 已核准；說明見 README「spec 不變條件」）：
  A 結構  A1 頁標題／route  A2 元件型別與必要鍵  A3 連結對得到頁  A4 引用的欄位存在  A5 資料列 id／型別  A6 示範資料筆數與個資
  B 導覽  B1 數量配合樣式  B2 每頁從首頁到得了
  C 互動  C1 同頁最多一個麥克風  C2 一格一件事  C3 計算的狀態不寫死  C4 chat_home 欄位對得到表單  C5 抽屜表單不是驗收要打字的
          C6 可操作元件有文字標籤  C7 開了台語切換，念出來的字有兩版
          C8 語音入口（chat_home／有 fields 的 voice_input）存得到、一句話講得完：指到有表單的集合；自動存的表單「必填而且沒有預設值」≤ 3；
             歡迎詞、提示不寫「手動新增」，確認句不叫人按送出、也不說已存（還缺欄位時才出現），缺欄位句叫人直接講（PM 12/21）；
             這筆記的是什麼（名稱、項目）不給字面預設值；歡迎詞示範一句完整的話
          C9 語音入口的每個欄位都有 hint（一句白話：意思＋例子，給 POC 的 AI 填欄位用；見 field_hint.py）
  D 文案  D1 副標  D2 測試值不上畫面  D3 不誇大能力  D4 查資料的欄位不寫死  D5 kpi／chart 標「示範資料」  D6 風格名稱來自 style_options
          D7 AI 產生的數值（估價、推薦分數、預測…）標「AI 模擬」  D8 畫面上的數字要有名稱（卡片副標／標籤只有數字 → 放 meta 加名稱）
  E 風格  E1 chosen_style／tokens  E2 對比與字級  E3 三提案個性不同
  F 版面  F1 layout 值在模板支援範圍  F2 非 catalog 首頁剛好一個 lead
  G 查資料 G1 lookup_plan 與 ai_lookup 對得上
不寫任何特定點子的字；規則只看結構與通用說法。
"""
from __future__ import annotations

import copy
import re
from types import SimpleNamespace as NS

from . import layout as layouts
from . import skeleton as sk
from . import styles

# Dev B 模板實際支援的元件（backend/agents/dev/codegen.py render_component）
SUPPORTED = {"navbar", "hero", "search", "filter", "card_grid", "list", "detail", "form", "text", "section_title", "button", "cart",
             "custom", "voice_input", "photo_capture", "export_download", "copy_button", "ai_result", "tag_editor", "action_button",
             "chat_home", "threshold_alert", "kpi", "chart", "ai_lookup", "stat_cards"}
# Dev B layout.jsx 的 VARIANTS（比 #2 自己會用的多：map、calendar 也收）
DEV_VARIANTS = {"card_grid": {"grid", "list", "compact", "feed", "map", "calendar"}, "list": {"plain", "timeline", "compact", "calendar", "map"},
                "hero": {"banner", "split", "minimal"}, "form": {"card", "stepped"}}
NAV_RANGE = {"bottom_tabs": (2, 5), "sidebar": (3, 99), "top": (1, 7), "none": (0, 99)}
REQUIRED_TOKENS = ("primary", "primary_fg", "accent", "bg", "surface", "ink", "muted", "line", "danger", "success", "radius", "font")
_NEEDS_COLLECTION = {"card_grid", "list", "detail", "form", "tag_editor", "export_download", "threshold_alert"}
_COMPUTED = re.compile(r"已?超支|已達標|未達標|剩(?:下)?\s*\d+\s*(?:天|元|次|筆)|還剩\s*\d+|超過\s*\d+\s*元")
_JOINED = re.compile(r"^[\u4e00-\u9fffA-Za-z]{1,6}(?:與|和|及|跟|、|／|/)[\u4e00-\u9fffA-Za-z]{1,6}$")
_OVERCLAIM = re.compile(r"自動聯網|聯網爬取|即時爬取|自動爬取|已串接|真的\s*AI|真實\s*AI\s*分析|從[^，。]{0,12}資料庫(?:爬取|即時)")
_PHONE = re.compile(r"\b09\d{2}-?\d{3}-?\d{3}\b")
_IDNO = re.compile(r"\b[A-Z][12]\d{8}\b")
_EMAIL = re.compile(r"\b([\w.+-]+)@(gmail|yahoo|hotmail|outlook|icloud|msn|pchome|kimo|live|qq)\.[\w.]+\b", re.I)
_LETTER = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
_DEFAULT_LABEL = {"button": "前往", "action_button": "送出", "voice_input": "按住說話", "photo_capture": "拍照辨識", "copy_button": "複製",
                  "export_download": "匯出", "ai_lookup": "AI 查詢", "tag_editor": "新增標籤"}
DEMO_LABEL = "示範資料"
LOOKUP_DOMAINS = {"medical", "food", "price", "spec", "place", "general"}      # 架構師 12/20（寵物也算 medical）
AI_MARK = "AI 模擬"
# AI 產生的數值（估價、推薦分數、預測、評分、建議售價、匹配度…）：畫面上要標「AI 模擬」，不能看起來像真實數據（PM 12/20 D7）
_AI_VALUE = re.compile(r"估價|預估|估計|估算|推薦分數|推薦指數|AI\s*評分|評分|預測|建議售價|建議價格|匹配度|信心(?:分數|指數)|風險(?:分數|指數)")


# ---------------------------------------------------------------- 小工具
def _comps(spec):
    for pg in spec.get("pages") or []:
        for c in pg.get("components") or []:
            if isinstance(c, dict):
                yield pg, c


def _rows(spec, col):
    return [r for r in ((spec.get("data_model") or {}).get(col) or {}).get("rows") or [] if isinstance(r, dict)]


def _fname(f):
    return str(f.get("name") or f.get("id") or "")


def _known_fields(spec, col):
    keys = {k for r in _rows(spec, col) for k in r}
    for _, c in _comps(spec):
        if c.get("type") == "form" and c.get("collection") == col:
            keys |= {_fname(f) for f in c.get("fields") or [] if isinstance(f, dict)}
            keys |= set((c.get("derive") or {}).keys()) | {"status", "ref_id", "ref_title"}
    return keys


def _route_re(route):
    return re.compile("^" + re.sub(r":[A-Za-z_]+", r"[^/]+", re.escape(str(route or "")).replace(r"\:", ":")) + "$")


def _resolves(to, routes):
    t = str(to or "").split("?")[0].split("#")[0]
    if not t.startswith("/"):
        return True                                  # 不是站內連結（外部網址不在這裡檢查）
    t = re.sub(r":[A-Za-z_]+", "1", t)
    return any(_route_re(r).match(t) for r in routes)


def _links(spec, pg_only=None):
    """(頁, 連到哪) 全部站內連結。"""
    out = []
    for pg, c in _comps(spec):
        if pg_only is not None and pg is not pg_only:
            continue
        t = c.get("type")
        for k in ("to", "success_to"):
            if c.get(k) and t != "navbar":
                out.append((pg, c[k]))
        for k in ("cta", "secondary_cta"):
            if isinstance(c.get(k), dict) and c[k].get("to"):
                out.append((pg, c[k]["to"]))
        for a in (c.get("actions") or []) + (c.get("row_actions") or []):
            if isinstance(a, dict) and a.get("to"):
                out.append((pg, a["to"]))
        if t == "cart" and isinstance(c.get("checkout"), dict) and c["checkout"].get("success_to"):
            out.append((pg, c["checkout"]["success_to"]))
        if t == "navbar" and isinstance(c.get("back"), dict) and c["back"].get("to"):
            out.append((pg, c["back"]["to"]))
    return out


def _is_mic(c):
    t = c.get("type")
    return (t == "voice_input" or (t == "chat_home" and c.get("voice") is not False)
            or (t == "ai_result" and bool(c.get("voice"))))


def _texts(c):
    for k in ("text", "title", "subtitle", "label", "success_text", "success_message", "default_status", "greeting"):
        v = c.get(k)
        if isinstance(v, str):
            yield k, v


# ---------------------------------------------------------------- 規則（每條：(spec, ctx, fix) → 補不了的說明）
def a1(spec, ctx, fix):
    out, seen = [], set()
    for pg in spec.get("pages") or []:
        if not str(pg.get("name") or "").strip():
            if fix:
                pg["name"] = "首頁" if pg.get("route") == "/" else (str(pg.get("maps_to_feature") or "").strip()[:12] or "頁面")
                ctx["fixed"].append(("A1", pg.get("route"), "補上頁標題"))
            else:
                out.append(f"頁面 {pg.get('route')} 沒有標題")
        r = pg.get("route")
        if r in seen:
            out.append(f"route {r} 重複")
        seen.add(r)
    if "/" not in seen:
        out.append("沒有首頁 \"/\"")
    return out


def a2(spec, ctx, fix):
    out = []
    data = spec.get("data_model") or {}
    plans = {p.get("id") for p in spec.get("lookup_plan") or [] if isinstance(p, dict)}
    for pg, c in _comps(spec):
        t, where = c.get("type"), f"頁面「{pg.get('name')}」的 {c.get('type')}"
        if t not in SUPPORTED:
            out.append(f"{where}：模板不支援這個元件型別")
            continue
        if t in _NEEDS_COLLECTION and c.get("collection") not in data and not (t == "cart"):
            out.append(f"{where}：collection「{c.get('collection')}」不在 data_model")
        if t == "form":
            fs = [f for f in c.get("fields") or [] if isinstance(f, dict)]
            if not fs:
                out.append(f"{where}：沒有欄位")
            for f in fs:
                if not _fname(f) or not str(f.get("label") or "").strip():
                    out.append(f"{where}：欄位缺 name 或 label（{f}）"[:120])
        if t == "kpi":
            items = [i for i in c.get("items") or [] if isinstance(i, dict)]
            if not items or any(not i.get("label") for i in items):
                out.append(f"{where}：items 每項都要有 label")
            if any(i.get("collection") and i["collection"] not in data for i in items):
                out.append(f"{where}：items 的 collection 不在 data_model")
        if t == "chart" and (not c.get("title") or (c.get("collection") and c["collection"] not in data)):
            out.append(f"{where}：要有 title，collection 要在 data_model")
        if t == "voice_input" and c.get("target"):
            names = {_fname(f) for x in pg.get("components") or [] if x.get("type") == "form" for f in x.get("fields") or []}
            if c["target"] not in names:
                out.append(f"{where}：target「{c['target']}」不是同頁表單的欄位")
        if t == "ai_lookup" and c.get("plan_id") not in plans:
            out.append(f"{where}：plan_id「{c.get('plan_id')}」不在 lookup_plan")
    return out


def a3(spec, ctx, fix):
    routes = [pg.get("route") for pg in spec.get("pages") or [] if pg.get("route")]
    out = [f"頁面「{pg.get('name')}」連到 {to}，沒有這一頁" for pg, to in _links(spec) if not _resolves(to, routes)]
    out += [f"導覽列「{n.get('label')}」連到 {n.get('to')}，沒有這一頁" for n in spec.get("nav") or [] if not _resolves(n.get("to"), routes)]
    return out


_OPT_REFS = ("subtitle_field", "badge_field", "image_field", "date_field", "place_field", "avatar_field", "body_field", "time_field")


def a4(spec, ctx, fix):
    out = []
    for pg, c in _comps(spec):
        t, col = c.get("type"), c.get("collection")
        if t not in ("card_grid", "list", "detail", "filter", "kpi", "chart", "threshold_alert", "tag_editor"):
            continue
        if t == "filter":
            col = col or next((k for k in spec.get("data_model") or {} if c.get("field") in _known_fields(spec, k)), None)
            if col is None:
                out.append(f"頁面「{pg.get('name')}」filter 的欄位「{c.get('field')}」不在任何集合")
            continue
        if t == "kpi":
            for i in c.get("items") or []:
                known = _known_fields(spec, i.get("collection") or col)
                bad = [x for x in [i.get("field"), i.get("by")] + list((i.get("where") or {}).keys()) if x and x not in known]
                if bad:
                    out.append(f"頁面「{pg.get('name')}」kpi「{i.get('label')}」用到不存在的欄位 {bad}")
            continue
        known = _known_fields(spec, col)
        if not known:
            continue
        if t == "chart":
            bad = [x for x in [c.get("group_by"), c.get("field"), c.get("by")] + list((c.get("where") or {}).keys()) if x and x not in known]
            if bad:
                out.append(f"頁面「{pg.get('name')}」chart「{c.get('title')}」用到不存在的欄位 {bad}")
            continue
        if t == "threshold_alert":
            bad = [x for x in [c.get("sum")] + list((c.get("where") or {}).keys()) if x and x not in known]
            if bad:
                out.append(f"頁面「{pg.get('name')}」threshold_alert 用到不存在的欄位 {bad}")
            continue
        tf = c.get("title_field")
        if tf and tf not in known:
            out.append(f"頁面「{pg.get('name')}」{t} 的 title_field「{tf}」不在集合 {col}")
        for k in _OPT_REFS:
            if c.get(k) and c[k] not in known:
                if fix:
                    ctx["fixed"].append(("A4", pg.get("route"), f"拿掉不存在的 {k}「{c.pop(k)}」"))
                else:
                    out.append(f"頁面「{pg.get('name')}」{t} 的 {k}「{c[k]}」不存在")
        for k in ("tone", "icon"):
            if isinstance(c.get(k), dict) and c[k].get("field") not in known:
                if fix:
                    c.pop(k)
                    ctx["fixed"].append(("A4", pg.get("route"), f"拿掉 {k}（欄位不存在）"))
                else:
                    out.append(f"頁面「{pg.get('name')}」{t} 的 {k}.field 不存在")
        metas = (c.get("meta") or c.get("fields") or []) if t == "detail" else (c.get("meta") or [])
        keep = [m for m in metas if not isinstance(m, dict) or m.get("field") in known]
        if len(keep) < len(metas):
            if fix:
                c["fields" if t == "detail" and c.get("fields") else "meta"] = keep
                ctx["fixed"].append(("A4", pg.get("route"), "拿掉不存在的欄位"))
            else:
                out.append(f"頁面「{pg.get('name')}」{t} 有不存在的欄位")
    return out


def a5(spec, ctx, fix):
    out = []
    for col, v in (spec.get("data_model") or {}).items():
        rows = [r for r in (v or {}).get("rows") or [] if isinstance(r, dict)]
        ids = [r.get("id") for r in rows]
        if len(set(map(str, ids))) < len(ids):
            if fix:
                for i, r in enumerate(rows, 1):
                    r["id"] = i
                ctx["fixed"].append(("A5", col, "資料列 id 重新編號"))
            else:
                out.append(f"集合 {col} 的 id 重複")
        for k in {k for r in rows for k in r}:
            vals = [r[k] for r in rows if r.get(k) not in (None, "")]
            nums = [x for x in vals if isinstance(x, (int, float)) and not isinstance(x, bool)]
            if nums and len(nums) < len(vals) and not all(isinstance(x, (int, float)) or re.fullmatch(r"-?\d+(\.\d+)?", str(x)) for x in vals):
                out.append(f"集合 {col} 的欄位 {k} 有數字也有文字")
    return out


def a6(spec, ctx, fix):
    out = []
    shown = {c.get("collection") for _, c in _comps(spec) if c.get("type") in ("card_grid", "list", "tag_editor", "chart")}
    shown |= {i.get("collection") for _, c in _comps(spec) if c.get("type") == "kpi" for i in c.get("items") or [] if isinstance(i, dict)}
    # 請模型重寫的（PM 12/21 健身：只有 1 筆示範資料，KPI「合計 850、平均 850、筆數 1」沒有意義）：列表只有 1 筆。
    # 門檻提醒的上限集合（預算設定）本來就只有 1 筆，不算；2 筆的列表只記 warnings（長輩 2 位、鬧鐘 2 個這類本來就少的，
    # 真實輸出很常見，不值得為此多花一次模型呼叫）。
    limits = {(c.get("limit") or {}).get("collection") for _, c in _comps(spec)
              if c.get("type") == "threshold_alert" and isinstance(c.get("limit"), dict)}
    for col in sorted(x for x in shown if isinstance(x, str)):
        n = len(_rows(spec, col))
        if ctx.get("rewrite") and (n != 1 or col in limits):
            continue
        if 0 < n < 3:
            out.append(f"集合 {col} 只有 {n} 筆示範資料：請在 data_model.{col}.rows 補到 3～5 筆貼近題目的資料"
                       "（列表、統計才看得出意義；要空白狀態就整個留空）")
    if ctx.get("rewrite"):
        return out                                  # 個資換成假的是本地補，不用請模型重寫
    for col, v in (spec.get("data_model") or {}).items():
        for r in (v or {}).get("rows") or []:
            if not isinstance(r, dict):
                continue
            for k, x in list(r.items()):
                if not isinstance(x, str):
                    continue
                y = _PHONE.sub("0900-000-000", x)
                y = _IDNO.sub("A000000000", y)
                y = _EMAIL.sub(lambda m: f"{m.group(1)}@example.com", y)
                if y != x:
                    if fix:
                        r[k] = y
                        ctx["fixed"].append(("A6", col, f"{k} 換成明顯假的個資"))
                    else:
                        out.append(f"集合 {col} 的 {k} 像真實個資")
    return out


def _nav_style(spec):
    return str((spec.get("layout") or {}).get("nav") or "top")


def b1(spec, ctx, fix):
    style, nav = _nav_style(spec), spec.get("nav") or []
    lo, hi = NAV_RANGE.get(style, (0, 99))
    if style == "none" or lo <= len(nav) <= hi:
        return []
    if fix and len(nav) > hi:
        home = [n for n in nav if n.get("to") == "/"]
        spec["nav"] = (home + [n for n in nav if n.get("to") != "/"])[:hi]
        ctx["fixed"].append(("B1", style, f"導覽 {len(nav)} 個 → {hi} 個（其他頁由首頁按鈕到）"))
        return []
    if fix and len(nav) < lo and spec.get("layout") is not None:
        spec["layout"]["nav"] = "top" if nav else "none"
        ctx["fixed"].append(("B1", style, f"導覽只有 {len(nav)} 個，{style} 改成 {spec['layout']['nav']}"))
        return []
    return [f"導覽樣式 {style} 要 {lo}～{hi} 個，現在 {len(nav)} 個"]


def b2(spec, ctx, fix):
    pages = spec.get("pages") or []
    routes = [pg.get("route") for pg in pages]
    nav = [] if _nav_style(spec) == "none" else [n.get("to") for n in spec.get("nav") or []]

    def reach():
        seen, todo = {"/"}, ["/"]
        for to in nav:
            seen |= {r for r in routes if _resolves(to, [r])}
        todo = list(seen)
        while todo:
            r = todo.pop()
            pg = next((p for p in pages if p.get("route") == r), None)
            if pg is None:
                continue
            for _, to in _links(spec, pg):
                for rr in routes:
                    if rr not in seen and _resolves(to, [rr]):
                        seen.add(rr)
                        todo.append(rr)
        return seen

    lost = [pg for pg in pages if pg.get("route") not in reach()]
    if lost and fix:
        home = next((p for p in pages if p.get("route") == "/"), None)
        for pg in lost:
            if home is not None and isinstance(pg.get("route"), str) and pg["route"].startswith("/") and ":" not in pg["route"]:
                home["components"].append({"type": "button", "label": str(pg.get("name") or "前往"), "to": pg["route"], "variant": "secondary"})
                ctx["fixed"].append(("B2", pg["route"], "首頁加按鈕連過去"))
        lost = [pg for pg in pages if pg.get("route") not in reach()]
    return [f"頁面「{pg.get('name')}」（{pg.get('route')}）從首頁到不了" for pg in lost]


def _handoff_pair(comps) -> bool:
    """chat_home（沒有欄位，整句交給同頁 AI 對話）＋ai_result chat：算一個麥克風。
    Dev B 12/20：chat_home 辨識完自動送出、填不到欄位就交給 ai_result（等同 auto_send）；模板層會讓同頁有 chat_home 麥克風時
    ai_result 不畫自己的麥克風（壓力矩陣跑完、模板解凍後做）。"""
    home = next((c for c in comps if c.get("type") == "chat_home" and c.get("voice") is not False), None)
    return home is not None and not home.get("fields") and any(c.get("type") == "ai_result" and c.get("voice") for c in comps)


def c1(spec, ctx, fix):
    out = []
    for pg in spec.get("pages") or []:
        comps = pg.get("components") or []
        n = sum(1 for c in comps if _is_mic(c))
        if n > 1 and not (n == 2 and _handoff_pair(comps)):
            out.append(f"頁面「{pg.get('name')}」有 {n} 個麥克風")
    return out


def c2(spec, ctx, fix):
    out = []
    for pg, c in _comps(spec):
        if c.get("type") != "form":
            continue
        for f in c.get("fields") or []:
            if not isinstance(f, dict):
                continue
            if f.get("type") != "select" and _JOINED.match(str(f.get("label") or "")):
                out.append(f"頁面「{pg.get('name')}」欄位「{f.get('label')}」一格放了兩件事")
            if f.get("type") == "select" and not f.get("options"):
                vals = list(dict.fromkeys(str(r.get(_fname(f))) for r in _rows(spec, c.get("collection")) if r.get(_fname(f)) not in (None, "")))
                if fix and vals:
                    f["options"] = vals
                    ctx["fixed"].append(("C2", pg.get("route"), f"select「{f.get('label')}」補上選項"))
                else:
                    out.append(f"頁面「{pg.get('name')}」select「{f.get('label')}」沒有選項")
    return out


def c3(spec, ctx, fix):
    out = []
    for pg, c in _comps(spec):
        if c.get("type") in ("threshold_alert", "kpi", "chart"):
            continue
        for k, v in _texts(c):
            if c.get("type") in ("text", "section_title", "form", "hero") and _COMPUTED.search(v):
                out.append(f"頁面「{pg.get('name')}」{c.get('type')}.{k} 寫死了計算出來的狀態「{_COMPUTED.search(v).group(0)}」")
    return out


def c4(spec, ctx, fix):
    names = {_fname(f) for _, c in _comps(spec) if c.get("type") == "form" for f in c.get("fields") or [] if isinstance(f, dict)}
    return [f"頁面「{pg.get('name')}」chat_home 的欄位「{_fname(f)}」沒有對應的表單欄位"
            for pg, c in _comps(spec) if c.get("type") == "chat_home"
            for f in c.get("fields") or [] if isinstance(f, dict) and _fname(f) and _fname(f) not in names]


def c5(spec, ctx, fix):
    acs = ctx["acs"]
    out = []
    for pg, c in _comps(spec):
        others = [o for o in (re.sub(r"(頁面|頁)$", "", str(p.get("name") or "")) for p in spec.get("pages") or [] if p is not pg) if len(o) >= 2]
        if c.get("type") == "form" and c.get("placement") == "drawer" and sk._needed_by_ac(c, acs, others):
            if fix:
                c.pop("placement", None)
                c.pop("drawer_label", None)
                ctx["fixed"].append(("C5", pg.get("route"), "驗收要打字的表單不收進抽屜"))
            else:
                out.append(f"頁面「{pg.get('name')}」驗收要直接操作的表單被收進抽屜")
    return out


def c6(spec, ctx, fix):
    out = []

    def bad(label):
        return label is not None and not _LETTER.search(str(label))

    for pg, c in _comps(spec):
        t = c.get("type")
        key = "button_label" if t == "ai_result" else "submit_label" if t == "form" else "label"
        if t in _DEFAULT_LABEL or t in ("ai_result", "form"):
            v = c.get(key)
            if v is not None and bad(v):
                if fix:
                    c[key] = f"{v} {_DEFAULT_LABEL.get(t, '送出')}".strip()
                    ctx["fixed"].append(("C6", pg.get("route"), f"{t} 只有圖示，加上文字"))
                else:
                    out.append(f"頁面「{pg.get('name')}」{t} 只有圖示沒有文字")
        for a in (c.get("actions") or []) + (c.get("row_actions") or []):
            if isinstance(a, dict) and bad(a.get("label")):
                out.append(f"頁面「{pg.get('name')}」動作只有圖示沒有文字")
    out += [f"導覽「{n.get('label')}」只有圖示沒有文字" for n in spec.get("nav") or [] if bad(n.get("label"))]
    return out


def c7(spec, ctx, fix):
    if not any(c.get("type") == "navbar" and c.get("lang_switch") for _, c in _comps(spec)):
        return []
    from .chat_home import to_nan
    out = []
    for pg, c in _comps(spec):
        t = c.get("type")
        if t == "ai_result":
            for r in c.get("replies") or []:
                if isinstance(r, dict) and r.get("text") and not r.get("text_nan"):
                    if fix:
                        r["text_nan"] = to_nan(r["text"])
                        ctx["fixed"].append(("C7", pg.get("route"), "回覆補台語版"))
                    else:
                        out.append(f"頁面「{pg.get('name')}」AI 回覆沒有台語版")
            if c.get("default_reply") and not c.get("default_reply_nan"):
                if fix:
                    c["default_reply_nan"] = to_nan(c["default_reply"])
                    ctx["fixed"].append(("C7", pg.get("route"), "預設回覆補台語版"))
                else:
                    out.append(f"頁面「{pg.get('name')}」預設回覆沒有台語版")
        if t == "chat_home":
            if c.get("greeting") and not c.get("greeting_nan"):
                if fix:
                    c["greeting_nan"] = to_nan(c["greeting"])
                    ctx["fixed"].append(("C7", pg.get("route"), "問候語補台語版"))
                else:
                    out.append(f"頁面「{pg.get('name')}」問候語沒有台語版")
            for k in ("confirm", "missing"):
                v = c.get(k)
                if isinstance(v, str) and fix:
                    c[k] = {"zh": v, "nan": to_nan(v)}
                    ctx["fixed"].append(("C7", pg.get("route"), f"{k} 補台語版"))
                elif isinstance(v, dict) and v.get("zh") and not v.get("nan"):
                    if fix:
                        v["nan"] = to_nan(v["zh"])
                        ctx["fixed"].append(("C7", pg.get("route"), f"{k} 補台語版"))
                    else:
                        out.append(f"頁面「{pg.get('name')}」chat_home {k} 沒有台語版")
    return out


_PRESS = re.compile(r"請[^。！]{0,8}按「")
_SAVED = re.compile(r"已記下|已經記起來|已記錄|已儲存|已存|記好了|已新增|已幫[你您]?設定|設好")     # confirm 只在還沒存時出現（Dev B 12/21）
_TO_FORM = re.compile(r"手動|按「|揤「|在表單|表單裡|表單填")


def _entry_form(spec, pg, c):
    """語音入口要存的表單：form_route 那頁（沒有就同一頁）上 collection 一樣的 form。"""
    route = c.get("form_route") or pg.get("route")
    host = next((p for p in spec.get("pages") or [] if p.get("route") == route), pg)
    forms = [x for x in host.get("components") or [] if isinstance(x, dict) and x.get("type") == "form"]
    return forms, next((x for x in forms if x.get("collection") and x.get("collection") == c.get("collection")), None)


def c8(spec, ctx, fix):
    from . import chat_home as ch
    from . import voice_entry as ve
    out = []
    data = spec.get("data_model") or {}
    for pg, c in list(_comps(spec)):
        t = c.get("type")
        if t not in ("chat_home", "voice_input") or not c.get("fields"):
            continue
        where = f"頁面「{pg.get('name')}」{t}"
        forms, form = _entry_form(spec, pg, c)
        if form is None:                                        # 1. 指到存得到的表單
            ids = {_fname(f) for f in c["fields"] if isinstance(f, dict)}
            cand = [x for x in forms if x.get("collection") and ids <= {_fname(f) for f in x.get("fields") or [] if isinstance(f, dict)}]
            if fix and len(cand) == 1:
                form = cand[0]
                c["collection"] = form["collection"]
                ctx["fixed"].append(("C8", pg.get("route"), f"{t} 指到表單的集合「{form['collection']}」"))
            else:
                out.append(f"{where} 沒有對到要存的表單（collection「{c.get('collection') or ''}」）")
                continue
        if form.get("collection") not in data:
            out.append(f"{where} 要存的集合「{form.get('collection')}」不在 data_model")
            continue
        if c.get("auto_save") is False:                         # 不自動存：只填表單，不用一句話講完
            continue
        rows = _rows(spec, form["collection"])
        need = ve.must_say(form.get("fields"))
        fdefs = {_fname(x): x for x in form.get("fields") or [] if isinstance(x, dict)}
        stale = any(isinstance(f, dict) and _fname(f) in fdefs and (
                    (f.get("required") and not ve.has_default(f) and ve.has_default(fdefs[_fname(f)]))     # 表單有預設值、入口還要人講
                    or (f.get("default") not in (None, "") and fdefs[_fname(f)].get("default") in (None, "")))  # 表單拿掉的預設值入口還在
                    for f in c["fields"])
        fake = ve.fake_default(form.get("fields"))
        talk = any(x.get("type") == "ai_result" and (x.get("mode") == "chat" or x.get("chat")) for x in pg.get("components") or [])
        did = ve.fit(form, rows, ctx["acs"], demote=t == "chat_home") if fix and (len(need) > ve.MAX_SAY or stale or fake) else []
        if did or (fix and stale):                              # 2. 一句話講得完
            if t == "voice_input":
                ve.sync(c, form, rows)
                ids = {_fname(f) for f in c["fields"] if isinstance(f, dict)}
                c["auto_save"] = all(_fname(f) in ids for f in ve.must_say(form.get("fields"))) and len(ve.must_say(form.get("fields"))) <= ve.MAX_SAY
            else:
                new = ch.build(form, rows, form_route=c.get("form_route", ""), talk=talk, voice=c.get("voice") is not False,
                               all_rows={k: [r for r in (v or {}).get("rows") or [] if isinstance(r, dict)] for k, v in data.items()},
                               auto_save=True)
                for k in ("fields", "samples", "greeting", "placeholder", "confirm", "missing", "auto_save") + (("greeting_nan",) if "greeting_nan" in c else ()):
                    if k in new:
                        c[k] = new[k]
            ctx["fixed"].append(("C8", pg.get("route"), "語音一句話講得完：" + ("；".join(did) or "入口欄位跟表單的預設值同步")))
            need = ve.must_say(form.get("fields"))
        if c.get("auto_save") is not False and len(need) > ve.MAX_SAY:
            labels = "、".join(f"「{f.get('label') or _fname(f)}」" for f in need)
            out.append(f"{where} 自動存的表單有 {len(need)} 個必填沒有預設值（{labels}），語音一句話講不完：最多 {ve.MAX_SAY} 個，"
                       "其他給 default（日期 \"today\"、時間 \"now\"、分類「其他」）或改選填")
        fake = ve.fake_default(form.get("fields"))
        if c.get("auto_save") is not False and fake is not None:
            out.append(f"{where} 這筆要記的「{fake.get('label') or _fname(fake)}」有固定預設值「{fake.get('default')}」，"
                       "什麼都沒講到也會存一筆：拿掉 default，讓使用者一定要講")
        if t != "chat_home" or c.get("auto_save") is False:   # 3. 文案：不叫人手動、不叫人按送出
            continue
        conf = c.get("confirm") if isinstance(c.get("confirm"), dict) else {"zh": str(c.get("confirm") or "")}
        example = ch.demo(c["fields"], rows)
        bad = [k for k in ("greeting", "placeholder") if "手動" in str(c.get(k) or "") or ve._MANUAL.search(str(c.get(k) or ""))
               or (k == "greeting" and ("記下來" not in str(c.get(k) or "") or (example and "例如" not in str(c.get(k) or ""))))]
        cz = str(conf.get("zh") or "")
        bad += ["confirm"] if _PRESS.search(cz) or "手動" in cz or _SAVED.search(cz) else []
        miss = c.get("missing") if isinstance(c.get("missing"), dict) else {"zh": str(c.get("missing") or "")}
        bad += ["missing"] if _TO_FORM.search(str(miss.get("zh") or "")) else []
        if not bad:
            continue
        if fix:
            new = ch.texts(ch.clean_fields(c["fields"]), form, talk, c.get("voice") is not False, True, example)
            for k in bad:
                c[k] = new[k]
                if k == "greeting" and "greeting_nan" in c:
                    c["greeting_nan"] = new["greeting_nan"]
            ctx["fixed"].append(("C8", pg.get("route"), f"{'、'.join(bad)} 改成「直接講就會記下來」"))
        else:
            out.append(f"{where} 的 {'、'.join(bad)} 叫使用者手動新增、按送出、還沒存就說已記下，或歡迎詞沒示範怎麼講"
                       "（自動存的入口要寫「直接講就會記下來」並舉一句例子，缺欄位時叫人直接講）")
    return out


def c9(spec, ctx, fix):
    """語音入口（chat_home、有 fields 的 voice_input）的每個欄位都有 hint，而且跟欄位現況一致（PM 12/21：POC 的 AI 靠它把一句話填進對的欄位）。"""
    from . import field_hint as fh
    out = []
    for pg, c in list(_comps(spec)):
        t = c.get("type")
        if t not in ("chat_home", "voice_input") or not isinstance(c.get("fields"), list) or not c["fields"]:
            continue
        bad = fh.stale(c["fields"])
        if not bad:
            continue
        labels = "、".join(f"「{f.get('label') or _fname(f)}」" for f in bad)
        if fix:
            fh.apply(c["fields"])
            ctx["fixed"].append(("C9", pg.get("route"), f"{t} 的欄位補上給 AI 看的說明：{labels}"))
            bad = fh.stale(c["fields"])
        if bad:
            out.append(f"頁面「{pg.get('name')}」{t} 的欄位 {labels} 沒有 hint（或跟欄位對不上），POC 的 AI 不知道一句話要怎麼填進去")
    return out


def d1(spec, ctx, fix):
    out = []
    for pg in spec.get("pages") or []:
        cp = pg.get("copy") or {}
        sub = cp.get("subtitle")
        if sub is not None and (not sk.subtitle_ok(sub, ctx["acs"]) or sub == pg.get("purpose")):
            if fix:
                cp.pop("subtitle")
                ctx["fixed"].append(("D1", pg.get("route"), "副標不像給使用者看的話，拿掉"))
            else:
                out.append(f"頁面「{pg.get('name')}」副標「{sub}」不適合")
    return out


def d2(spec, ctx, fix):
    from . import agent
    vals = agent._typed_values(ctx["acs"])
    if not vals:
        return []
    if fix:
        agent._unbake(NS(pages=[NS(components=pg.get("components") or [], name=pg.get("name")) for pg in spec.get("pages") or []]), ctx["acs"])
    out = []
    for pg, c in _comps(spec):
        fixed = [v for k, v in _texts(c) if c.get("type") in ("text", "section_title", "hero", "button")]
        hit = sorted(q for q in vals if any(q in t and (c.get("type") != "button" or q != t) for t in fixed))
        if hit:
            out.append(f"頁面「{pg.get('name')}」{c.get('type')} 寫進了驗收的測試值 {hit}")
    return out


def d3(spec, ctx, fix):
    return [f"頁面「{pg.get('name')}」{c.get('type')} 說了做不到的能力「{_OVERCLAIM.search(v).group(0)}」"
            for pg, c in _comps(spec) for _, v in _texts(c) if _OVERCLAIM.search(v)]


def d4(spec, ctx, fix):
    """要查的資料不能寫死成示範值（看起來像已經查過）：醫療類一律不寫；其他領域的文字說明欄不寫，數字欄（熱量 120）是示範資料、照留（PM 12/21）。"""
    out = []
    for plan in spec.get("lookup_plan") or []:
        medical = plan.get("domain") == "medical"
        for pg, c in _comps(spec):
            if c.get("type") == "ai_lookup" and c.get("plan_id") == plan.get("id"):
                col = c.get("collection") or next((x.get("collection") for x in pg.get("components") or [] if x.get("type") == "form"), None)
                types = {_fname(f): f.get("type") for x in pg.get("components") or [] if x.get("type") == "form"
                         for f in x.get("fields") or [] if isinstance(f, dict)}
                keys = {str(t.get("key")) for t in plan.get("topics") or [] if isinstance(t, dict)
                        if medical or types.get(str(t.get("key"))) in (None, "", "text", "textarea")}
                for r in _rows(spec, col):
                    for k in keys:
                        if r.get(k) not in (None, ""):
                            if fix:
                                r[k] = ""
                                ctx["fixed"].append(("D4", col, f"查資料的欄位 {k} 不寫死示範值"))
                            else:
                                out.append(f"集合 {col} 的 {k} 寫死了要查的資料")
    return out


def d5(spec, ctx, fix):
    out = []
    for pg, c in _comps(spec):
        if c.get("type") in ("kpi", "chart") and not c.get("demo_label"):
            if fix:
                c["demo_label"] = DEMO_LABEL
                ctx["fixed"].append(("D5", pg.get("route"), f"{c['type']} 標上「{DEMO_LABEL}」"))
            else:
                out.append(f"頁面「{pg.get('name')}」{c.get('type')} 沒標示示範資料")
    return out


def d6(spec, ctx, fix):
    from . import agent
    names = {o.get("name") for o in spec.get("style_options") or []}
    out = []
    for o in (spec.get("style_options") or []) + ([spec["chosen_style"]] if spec.get("chosen_style") else []):
        bad = [n for n in agent.style_names_in(o.get("rationale") or "") if n not in names]
        if bad:
            if fix:
                o["rationale"] = agent._drop_unknown_style_names(o["rationale"], names)
                ctx["fixed"].append(("D6", o.get("id"), f"理由提到不存在的風格 {bad}，拿掉那句"))
            else:
                out.append(f"風格 {o.get('id')} 的理由提到不存在的風格 {bad}")
    for pg, c in _comps(spec):
        for _, v in _texts(c):
            bad = [n for n in agent.style_names_in(v) if n not in names]
            if bad:
                out.append(f"頁面「{pg.get('name')}」文字提到不存在的風格 {bad}")
    for m in ctx["messages"]:
        bad = [n for n in agent.style_names_in(m) if n not in names]
        if bad:
            out.append(f"對話訊息提到不存在的風格 {bad}")
    return out


def d7(spec, ctx, fix):
    out = []

    def mark(label: str) -> str:
        return label if AI_MARK in label or "模擬" in label else f"{label}（{AI_MARK}）"

    ai_fields = set()
    for pg, c in _comps(spec):
        t = c.get("type")
        if t == "form":
            for f in c.get("fields") or []:
                if isinstance(f, dict) and _AI_VALUE.search(str(f.get("label") or "")) and f.get("type") in ("number", "text", None, ""):
                    ai_fields.add((c.get("collection"), _fname(f)))
                    if mark(str(f["label"])) != f["label"]:
                        if fix:
                            f["label"] = mark(str(f["label"]))
                            ctx["fixed"].append(("D7", pg.get("route"), f"欄位「{f['label']}」標上 AI 模擬"))
                        else:
                            out.append(f"頁面「{pg.get('name')}」欄位「{f.get('label')}」是 AI 產生的數值，沒標「{AI_MARK}」")
        if t == "photo_capture":
            for k in (c.get("fills") or {}):
                ai_fields.add((None, k))
    for pg, c in _comps(spec):
        t = c.get("type")
        for m in (c.get("meta") or []) + (c.get("fields") or [] if t == "detail" else []):
            if not isinstance(m, dict):
                continue
            hit = _AI_VALUE.search(str(m.get("label") or "")) or any(f == m.get("field") and col in (None, c.get("collection")) for col, f in ai_fields)
            if hit and _AI_VALUE.search(str(m.get("label") or m.get("field") or "")) and mark(str(m.get("label") or "")) != m.get("label"):
                if fix:
                    m["label"] = mark(str(m.get("label") or m.get("field")))
                    ctx["fixed"].append(("D7", pg.get("route"), f"顯示欄位「{m['label']}」標上 AI 模擬"))
                else:
                    out.append(f"頁面「{pg.get('name')}」顯示的「{m.get('label')}」是 AI 產生的數值，沒標「{AI_MARK}」")
        if t in ("text", "section_title"):
            v = str(c.get("text") or "")
            if _AI_VALUE.search(v) and re.search(r"\d", v) and AI_MARK not in v and "模擬" not in v:
                if fix:
                    c["text"] = f"{v}（{AI_MARK}）"
                    ctx["fixed"].append(("D7", pg.get("route"), "AI 數值文字標上 AI 模擬"))
                else:
                    out.append(f"頁面「{pg.get('name')}」文字「{v[:30]}」有 AI 產生的數值，沒標「{AI_MARK}」")
    return out


_NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")


def _is_num(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)) or (isinstance(v, str) and bool(_NUMERIC.match(v.strip())))


_NUMBER_ZH = {"amount": "金額", "price": "價格", "total": "總額", "subtotal": "小計", "cost": "費用", "fee": "費用", "budget": "預算",
              "qty": "數量", "quantity": "數量", "count": "數量", "score": "分數", "rating": "評分", "age": "年齡", "weight": "重量",
              "height": "身高", "calories": "熱量", "kcal": "熱量", "protein": "蛋白質", "distance": "距離", "duration": "時間長度",
              "minutes": "分鐘數", "steps": "步數", "stock": "庫存", "capacity": "名額", "seats": "座位數", "temperature": "溫度"}


def number_label(spec, col, field) -> str:
    """數字欄位在畫面上的名稱：表單上的 label（含單位）→ 別處顯示同一欄位用的名稱 → 常見欄位名 → 中文欄位名 → 「數值」。"""
    for _, c in _comps(spec):
        if c.get("type") == "form" and c.get("collection") == col:
            for f in c.get("fields") or []:
                if isinstance(f, dict) and _fname(f) == field and isinstance(f.get("label"), str) and f["label"].strip():
                    return f["label"]
    for _, c in _comps(spec):
        if c.get("collection") == col:
            for m in (c.get("meta") or []) + (c.get("fields") or [] if c.get("type") in ("detail", "export_download") else []):
                if isinstance(m, dict) and m.get("field") == field and isinstance(m.get("label"), str) and m["label"].strip():
                    return m["label"]
    return (_NUMBER_ZH.get(field.lower()) or sk._FIELD_ZH.get(field)
            or (field if re.search(r"[\u4e00-\u9fff]", field) else "數值"))


def d8(spec, ctx, fix):
    """畫面上的數字要說得出是什麼（PM 12/21 健身：卡片上只有「850」）：卡片／列表的副標、標籤是數字 → 改放 meta 加名稱。"""
    out = []
    for pg, c in _comps(spec):
        if c.get("type") not in ("card_grid", "list") or not isinstance(c.get("collection"), str):
            continue
        rows = _rows(spec, c["collection"])
        for key in ("subtitle_field", "badge_field"):
            f = c.get(key)
            vals = [r.get(f) for r in rows if isinstance(f, str) and f in r and r.get(f) not in (None, "")]
            if not vals or not all(_is_num(v) for v in vals):
                continue
            label = number_label(spec, c["collection"], f)
            if fix:
                c.pop(key)
                meta = c.get("meta") if isinstance(c.get("meta"), list) else []
                if not any(isinstance(m, dict) and m.get("field") == f for m in meta):
                    meta.append({"field": f, "label": label})
                c["meta"] = meta
                ctx["fixed"].append(("D8", pg.get("route"), f"{key} 的數字改放 meta，名稱「{label}」"))
            else:
                out.append(f"頁面「{pg.get('name')}」{c['type']} 的 {key}={f} 只顯示數字，看不出是什麼")
        for m in c.get("meta") or []:
            if isinstance(m, dict) and isinstance(m.get("field"), str) and not m.get("label") \
                    and any(_is_num(r.get(m["field"])) for r in rows):
                if fix:
                    m["label"] = number_label(spec, c["collection"], m["field"])
                    ctx["fixed"].append(("D8", pg.get("route"), f"meta {m['field']} 加名稱「{m['label']}」"))
                else:
                    out.append(f"頁面「{pg.get('name')}」{c['type']} 的 meta {m['field']} 沒有名稱")
    return out


def e1(spec, ctx, fix):
    out = []
    opts = spec.get("style_options") or []
    ch = spec.get("chosen_style")
    if ch and ch.get("id") not in {o.get("id") for o in opts}:
        out.append(f"chosen_style「{ch.get('id')}」不在 style_options")
    for o in opts + ([ch] if ch else []):
        t = o.get("tokens") or {}
        miss = [k for k in REQUIRED_TOKENS if not t.get(k)]
        if miss:
            out.append(f"風格 {o.get('id')} 缺 token {miss}")
        for k, v in t.items():
            v = str(v)
            if k == "font_size" and not re.fullmatch(r"(1[4-9]|2\d|3[0-2])(\.\d+)?px", v):
                out.append(f"風格 {o.get('id')} font_size {v} 超出 14～32px")
            elif re.search(r"[;{}<>\\]|url\(|@import|expression\(", v):
                out.append(f"風格 {o.get('id')} token {k} 會被 codegen 擋掉")
    return out


def e2(spec, ctx, fix):
    out = []
    for o in spec.get("style_options") or []:
        t = o.get("tokens") or {}
        low = {k: round(v, 2) for k, v in styles.text_pairs(t).items() if v < 4.5}
        if low:
            out.append(f"風格 {o.get('id')} 文字對比不足 {low}")
        px = styles.body_px(t)
        lo, hi = (18, 24) if o.get("id") in styles.ELDER_IDS else (15, 16)
        if not lo <= px <= hi:
            out.append(f"風格 {o.get('id')} 內文 {px}px 不在 {lo}～{hi}px")
    return out


def e3(spec, ctx, fix):
    opts = [o.get("tokens") or {} for o in spec.get("style_options") or []]
    need = 3 if any(o.get("id") in styles.ELDER_IDS for o in spec.get("style_options") or []) else 4
    out = []
    for i in range(len(opts)):
        for j in range(i + 1, len(opts)):
            n = sum(opts[i].get(k) != opts[j].get(k) for k in styles.PERSONALITY_KEYS)
            if n < need:
                out.append(f"風格提案 {i + 1}、{j + 1} 個性只差 {n} 項（至少 {need}）")
    return out


def f1(spec, ctx, fix):
    out = []
    lay = spec.get("layout") or {}
    if lay:
        if lay.get("archetype") not in layouts.ARCHETYPES:
            out.append(f"layout.archetype「{lay.get('archetype')}」模板不支援")
        if lay.get("nav") not in layouts.NAVS:
            out.append(f"layout.nav「{lay.get('nav')}」模板不支援")
        for t, v in list((lay.get("variants") or {}).items()):
            if v not in DEV_VARIANTS.get(t, set()):
                if fix:
                    lay["variants"].pop(t)
                    ctx["fixed"].append(("F1", t, f"拿掉不支援的 variant {v}"))
                else:
                    out.append(f"layout.variants.{t}「{v}」模板不支援")
    for pg, c in _comps(spec):
        v, t = c.get("variant"), c.get("type")
        if v and t in DEV_VARIANTS and v not in DEV_VARIANTS[t]:
            if fix:
                c.pop("variant")
                ctx["fixed"].append(("F1", pg.get("route"), f"{t} 拿掉不支援的 variant {v}"))
            else:
                out.append(f"頁面「{pg.get('name')}」{t} 的 variant「{v}」模板不支援")
    return out


def f2(spec, ctx, fix):
    arch = (spec.get("layout") or {}).get("archetype") or "catalog"
    home = next((p for p in spec.get("pages") or [] if p.get("route") == "/"), None)
    if home is None:
        return []
    leads = [c for c in home.get("components") or [] if c.get("lead")]
    if len(leads) > 1 and fix:
        for c in leads[1:]:
            c.pop("lead")
        ctx["fixed"].append(("F2", "/", f"首頁 {len(leads)} 個 lead，只留第一個"))
        return []
    if arch != "catalog" and not leads:
        return [f"版面 {arch} 的首頁沒有主角（lead）"]
    return [] if len(leads) <= 1 else [f"首頁有 {len(leads)} 個 lead"]


def g1(spec, ctx, fix):
    out = []
    plans = [p for p in spec.get("lookup_plan") or [] if isinstance(p, dict)]
    for p in plans:
        subs = [s for s in p.get("subjects") or [] if str(s).strip()]
        if len(subs) > 5 or len(subs) < len(p.get("subjects") or []):
            if fix and subs:
                p["subjects"] = subs[:5]
                ctx["fixed"].append(("G1", p.get("id"), "subjects 去掉空白、最多 5 個"))
            else:
                out.append(f"lookup_plan {p.get('id')} 的 subjects 要 1～5 個、不能空白")
        if not subs:
            out.append(f"lookup_plan {p.get('id')} 沒有 subjects")
        if p.get("domain") and p["domain"] not in LOOKUP_DOMAINS:
            out.append(f"lookup_plan {p.get('id')} 的 domain「{p['domain']}」不在 {sorted(LOOKUP_DOMAINS)}")
        users = [(pg, c) for pg, c in _comps(spec) if c.get("type") == "ai_lookup" and c.get("plan_id") == p.get("id")]
        if not users:
            out.append(f"lookup_plan {p.get('id')} 沒有 ai_lookup 元件用它")
        for pg, _ in users:
            names = {_fname(f) for x in pg.get("components") or [] if x.get("type") == "form" for f in x.get("fields") or []}
            if p.get("subject_field") and p["subject_field"] not in names:
                out.append(f"lookup_plan {p.get('id')} 的 subject_field「{p['subject_field']}」不是頁面「{pg.get('name')}」表單的欄位")
            bad = [t.get("key") for t in p.get("topics") or [] if t.get("key") not in names]
            if bad:
                out.append(f"lookup_plan {p.get('id')} 的 topics {bad} 不是頁面「{pg.get('name')}」表單的欄位")
    return out


# 補不了、要請模型重寫的類別（design_problems 非最後一次時丟回去；最後一次就留在 warnings）
REWRITE = ("A6", "C1", "C2", "C3", "D3")          # A6 只在列表只有 1 筆時請模型重寫（PM 12/21），2 筆只記 warnings

RULES = [("A1", a1), ("A2", a2), ("A3", a3), ("A4", a4), ("A5", a5), ("A6", a6), ("B1", b1), ("B2", b2),
         ("C1", c1), ("C2", c2), ("C3", c3), ("C4", c4), ("C5", c5), ("C6", c6), ("C8", c8), ("C9", c9), ("C7", c7),
         ("D1", d1), ("D2", d2), ("D3", d3), ("D4", d4), ("D5", d5), ("D6", d6), ("D7", d7), ("D8", d8),
         ("E1", e1), ("E2", e2), ("E3", e3), ("F1", f1), ("F2", f2), ("G1", g1)]
CODES = ["A0"] + [c for c, _ in RULES]     # A0＝結構型別（run 一開始整形，見 shape.py）


def view(d) -> dict:
    """LLMDesign（模型輸出）→ 給規則看的 spec dict（元件是同一份 dict，不複製）。"""
    return {"app_name": getattr(d, "app_name", ""), "nav": list(d.nav or []),
            "data_model": {k: {"rows": v.rows} for k, v in (d.data_model or {}).items()},
            "pages": [{"name": pg.name, "route": pg.route, "purpose": getattr(pg, "purpose", ""), "copy": pg.copy,
                       "components": pg.components} for pg in d.pages],
            "lookup_plan": list(getattr(d, "lookup_plan", None) or [])}


def run(spec: dict, ac_texts: list[str] | None = None, messages: list[str] | None = None, fix: bool = True,
        only: tuple | None = None, strict: bool = False) -> dict:
    """→ {"fixed": [(類別, 位置, 做了什麼)], "left": [{"code", "msg"}]}。fix=False 只檢查不改；only＝只跑這些類別。
    PM 12/21：某一條規則本身出錯 → 記進 guard（spec.warnings），其他規則照跑，不會丟例外。strict=True 給測試用：出錯就丟出來。"""
    from . import guard, shape
    if not isinstance(spec, dict):
        return {"fixed": [], "left": [{"code": "A0", "msg": "spec 不是物件"}]}
    if not fix:
        spec = copy.deepcopy(spec)                   # 只檢查：整形在副本上做，不動原本的 spec
    shaped = shape.spec(spec)                        # A0 結構型別：先整形，規則就不會因為型別錯而當掉（PM 12/21）
    ctx = {"fixed": [("A0", "", f"整理結構型別：{'、'.join(shaped[:5])}")] if shaped and fix else [], "acs": [str(a) for a in ac_texts or [] if a is not None], "messages": [str(m) for m in messages or [] if m is not None],
           "rewrite": bool(only) and set(only) == set(REWRITE)}   # 只跑「請模型重寫」那幾類（agent 的 design_problems）
    left = [{"code": "A0", "msg": f"結構型別不對：{'、'.join(shaped[:5])}"}] if shaped and not fix and (not only or "A0" in only) else []
    for code, rule in RULES:
        if only and code not in only:
            continue
        try:
            left += [{"code": code, "msg": str(m)} for m in rule(spec, ctx, fix) or []]
        except Exception as e:                  # noqa: BLE001
            if strict:
                raise
            guard.note(f"invariants.{code}", e)
    return {"fixed": ctx["fixed"], "left": left}
