"""#2 語音入口：講一句話就記好（PM 12/21，使用者第 4 次實測：講完還要按「手動新增紀錄」，「跟一般記帳軟體沒有差別」）。

格式與 Dev B 12/21 對齊：
  chat_home、有 fields 的 voice_input：
    "collection"   要存的集合（一定要有 form 存到它）
    "auto_save"    true＝必填都抽到（套完預設值之後）就直接存、可復原；false＝只填表單（Dev B 預設 true，#2 一律明寫）
  fields[]：
    "default"      沒講到時的預設值：日期 "today"、時間 "now"，其他是字面值。套用順序：講到的 > derive > default
  只有 target、沒有 fields 的單欄 voice_input 不會自動存（Dev B：沒有表單可存）。

規則（只看欄位型別、名稱的通用說法，不寫任何特定點子的字）：
1. 語音入口要存的表單：「必填而且沒有預設值」的欄位（must_say）最多 MAX_SAY 個——語音一句話講得完。
   一定給：記錄當天的日期 → today；圖示類欄位 → 依分類帶入（derive），沒有分類就用假資料最常見的值；
          分類欄位 → select（文字欄位用假資料的值當選項）＋「其他」，預設「其他」；講到項目名詞時由 item_keywords 判斷。
   還是超過才給：時間 → now；其他 select → 假資料最常見的值（沒有假資料不猜）。
   再超過：多出來的必填改成選填（沒講就空著，表單還能補）；驗收條件提到「必填／未填」的欄位不改，留給不變條件 C8 回報。
   生日、到期、預約這類「不是當下」的日期時間不給預設值（Dev B：沒把握就不寫，讓系統回頭問）。
   這筆紀錄記的是什麼（第一個必填的一般文字欄位，見 subject()）不能有字面預設值：模型曾把藥名預設成假資料的「阿斯匹靈」，
   什麼都沒講到也會存一筆假的（PM 12/21）→ 拿掉，一定要講。
2. 文字：歡迎詞、提示寫「直接講就會記下來」，不寫「手動新增」；確認句不寫「請按…」（見 chat_home.texts）。
   歡迎詞後面示範一句完整的話（chat_home.demo）；入口每個欄位都帶 hint（field_hint.py，不變條件 C9）。
   同頁文案叫使用者「手動新增／點上方按鈕新增」的那一句換成「直接講就會記下來」（驗收條件引用的字不動）。
"""
from __future__ import annotations

import re
from collections import Counter
from types import SimpleNamespace as NS

from . import field_hint, field_rules

MAX_SAY = 3
SAY_HINT = "直接講就會記下來"
TYPE_HINT = "送出就會記下來"
_OTHER = ("其他", "其它")
_NOT_NOW = re.compile(r"生日|出生|到期|截止|期限|有效|預約|預定|回診|下次|提醒|鬧鐘|排程|開始|結束|出發|抵達|入住|退房")
_ICON = field_rules._ICON_FIELD
_CAT = field_rules._CAT_FIELD
_TIME_LABEL = re.compile(r"時間|幾點|時刻")
_MUST_AC = re.compile(r"必填|未填|沒填|沒有填|空白|請填|不能空")
_MANUAL = re.compile(r"手動(?:新增|輸入|填寫|記錄|紀錄|記帳|登記|建立)|手寫(?:新增|記錄|紀錄)"
                     r"|(?:點擊?|按下?|輕觸)[^，。！；,]{0,10}(?:按鈕|＋|\+)[^，。！；,]{0,8}(?:新增|記錄|紀錄|記帳|開始|填寫|建立)")
_CLAUSE = re.compile(r"[^，。！；,!;]+[，。！；,!;]?")


def name(f: dict) -> str:
    return str(f.get("name") or f.get("id") or "")


def has_default(f: dict) -> bool:
    return f.get("default") not in (None, "") or isinstance(f.get("derive"), dict)


def must_say(fields) -> list[dict]:
    """必填、沒有預設值、也不會從別欄帶出來的欄位：語音一句話一定要講到的。"""
    return [f for f in fields or [] if isinstance(f, dict) and name(f) and f.get("required") and not has_default(f)]


def _text(f: dict) -> str:
    return f"{f.get('label') or ''} {name(f)}"


def subject(fields) -> dict | None:
    """這筆紀錄記的是什麼：第一個必填的一般文字欄位（不是分類、圖示、時間，也不是依別欄推導的）。"""
    return next((f for f in fields or [] if isinstance(f, dict) and name(f) and f.get("required")
                 and (f.get("type") or "text") == "text" and not isinstance(f.get("derive"), dict)
                 and not _ICON.search(_text(f)) and not is_category(f) and not _TIME_LABEL.search(str(f.get("label") or ""))), None)


def fake_default(fields) -> dict | None:
    """subject 有字面預設值 → 那個欄位（什麼都沒講到也會存一筆假的）；沒有 → None。"""
    f = subject(fields)
    return f if f is not None and f.get("default") not in (None, "") else None


def _flow(f: dict) -> bool:
    return f.get("type") == "select" and field_rules._flow_options([str(o) for o in f.get("options") or []]) is not None


def is_category(f: dict) -> bool:
    return f.get("type") in (None, "", "text", "select") and bool(_CAT.search(_text(f))) and not _flow(f)


def _values(f: dict, rows: list[dict]) -> list[str]:
    return [str(r.get(name(f))).strip() for r in rows if isinstance(r, dict) and isinstance(r.get(name(f)), (str, int, float))
            and not isinstance(r.get(name(f)), bool) and str(r.get(name(f))).strip()]


def _mode(vals: list[str]) -> str:
    return Counter(vals).most_common(1)[0][0] if vals else ""


def _category(f: dict, rows: list[dict]) -> str:
    """分類欄位：文字欄位有 2～12 種短的假資料值 → 改成 select；選項補「其他」，預設「其他」。回傳做了什麼。"""
    label = f.get("label") or name(f)
    if f.get("type") in (None, "", "text"):
        vals = list(dict.fromkeys(v for v in _values(f, rows) if len(v) <= 8))
        if not 2 <= len(vals) <= 12:
            f["default"] = _OTHER[0]
            return f"「{label}」沒講到就記成「其他」"
        f["type"], f["options"] = "select", vals
        f.pop("placeholder", None)
    opts = [str(o) for o in f.get("options") or []]
    other = next((o for o in opts if o in _OTHER), None)
    if other is None:
        other = _OTHER[0]
        f["options"] = opts + [other]
    f["default"] = other
    return f"「{label}」改成選項（講到項目就自動判斷），判斷不出來記成「{other}」"


def _keep_order(f: dict, i: int) -> tuple:
    """超過 MAX_SAY 時留哪些必填：項目名稱這種文字 > 數字、日期、時間 > 其他，同類照表單順序。"""
    t = f.get("type") or "text"
    return (0 if t in ("text", "textarea") and not _ICON.search(_text(f)) else 1 if t in ("number", "date", "time") else 2, i)


def fit(form: dict, rows: list[dict] | None, ac_texts: list[str] | None = None, demote: bool = True) -> list[str]:
    """語音入口要存的表單：must_say ≤ MAX_SAY。直接改 form 的欄位，回傳做了什麼（工程版說明）。demote=False 不把必填改選填。"""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    fields = [f for f in form.get("fields") or [] if isinstance(f, dict) and name(f)]
    notes: list[str] = []
    f = fake_default(fields)                                        # 記的是什麼一定要講：不給字面預設值
    if f is not None:
        notes.append(f"「{f.get('label') or name(f)}」是這筆要記的內容，拿掉預設值「{f.pop('default')}」（沒講到就不存）")
    for f in must_say(fields):                                      # 一定給：記錄當天的日期、分類
        t = f.get("type") or "text"
        if t == "date" and not _NOT_NOW.search(_text(f)):
            f["default"] = "today"
            notes.append(f"「{f.get('label') or name(f)}」沒講到就記成今天")
        elif is_category(f):
            notes.append(_category(f, rows))
    col = str(form.get("collection") or "")
    field_rules.derive_fields([NS(components=[form])], {col: NS(rows=rows)})   # 圖示、收支類型依分類帶入（分類剛改成 select 時才會新加）
    for f in must_say(fields):                                      # 圖示類：沒有分類可依 → 假資料最常見的值
        if (f.get("type") or "text") == "text" and _ICON.search(_text(f)):
            f["default"] = _mode(_values(f, rows)) or field_rules.DEFAULT_EMOJI
            notes.append(f"「{f.get('label') or name(f)}」沒講到就用「{f['default']}」")
    if len(must_say(fields)) > MAX_SAY:                             # 還是太多才給：時間、其他選項
        for f in must_say(fields):
            t = f.get("type") or "text"
            if (t == "time" or (t == "text" and _TIME_LABEL.search(str(f.get("label") or "")))) and not _NOT_NOW.search(_text(f)):
                f["default"] = "now"
                notes.append(f"「{f.get('label') or name(f)}」沒講到就記成現在")
            elif t == "select":
                v = _mode([x for x in _values(f, rows) if x in [str(o) for o in f.get("options") or []]])
                if v:
                    f["default"] = v
                    notes.append(f"「{f.get('label') or name(f)}」沒講到就記成最常見的「{v}」")
            if len(must_say(fields)) <= MAX_SAY:
                break
    left = must_say(fields)
    if demote and len(left) > MAX_SAY:                                         # 再超過：多的改選填（驗收提到必填的不動）
        acs = " ".join(a for a in ac_texts or [] if _MUST_AC.search(a))
        order = sorted(left, key=lambda f: _keep_order(f, fields.index(f)))
        for f in order[MAX_SAY:]:
            label = str(f.get("label") or name(f))
            if acs and (label in acs or name(f) in acs):
                continue
            f["required"] = False
            notes.append(f"「{label}」改成選填（語音一句話講不完，沒講就空著，之後可以在表單補）")
    return notes


def sync(comp: dict, form: dict, rows: list[dict] | None = None) -> None:
    """入口的 fields 跟著表單（fit 改過表單之後）：預設值、必填；型別或選項變了（分類改成 select）就照表單欄位重建那一格。"""
    from . import chat_home
    by = {name(f): f for f in form.get("fields") or [] if isinstance(f, dict) and name(f)}
    out = []
    for f in comp.get("fields") or []:
        src = by.get(name(f)) if isinstance(f, dict) else None
        if src is not None and (src.get("type") or "text") != (f.get("type") or "text") or \
                (src is not None and src.get("options") and [str(o) for o in src["options"]] != f.get("options")):
            f = chat_home._field(src, rows or [])
        elif src is not None:
            f["required"] = bool(src.get("required"))
            if src.get("default") not in (None, ""):
                f["default"] = src["default"]
            else:
                f.pop("default", None)
        out.append(f)
    comp["fields"] = field_hint.apply(out)


def attach(comp: dict, form: dict, rows: list[dict] | None) -> list[str]:
    """有 fields 的 voice_input：collection＝同頁表單的集合；表單要講的必填都在它的 fields 裡才自動存
    （不然存進去的資料缺欄位，Dev B 照舊只填表單）。只給安全的預設值，不把必填改選填。"""
    if rows is None or not form.get("collection"):
        comp["auto_save"] = False
        field_hint.apply(comp.get("fields"))
        return []
    notes = fit(form, rows, demote=False)
    sync(comp, form, rows)
    comp["collection"] = form["collection"]
    ids = {name(f) for f in comp.get("fields") or [] if isinstance(f, dict)}
    need = must_say(form.get("fields"))
    comp["auto_save"] = len(need) <= MAX_SAY and all(name(f) in ids for f in need)
    return notes


# ---------------------------------------------------------------- 文案：「直接講就會記下來」
def unmanual(text: str, keep: list[str] | None = None, voice: bool = True) -> str:
    """叫使用者「手動新增／點上方按鈕新增」的那一句換成「直接講就會記下來」；整句都是這種話就整句換。驗收引用的字不動。"""
    s = str(text or "")
    if not _MANUAL.search(s) or any(q and q in s for q in keep or []):
        return s
    hint = SAY_HINT if voice else TYPE_HINT
    parts = [p for p in _CLAUSE.findall(s) if p.strip()]
    kept = [p for p in parts if not _MANUAL.search(p)]
    if not kept:
        return hint + "。"
    head = "".join(kept).rstrip("，。！；,!; ")
    return f"{head}，{hint}。"


def page_hints(page, comp: dict, quotes: list[str] | None = None) -> list[str]:
    """有自動存的語音入口那一頁：copy 和 text 元件裡「手動新增」的提示改掉。page 可以是 Page 物件或 dict。回傳改了哪些。"""
    if not comp.get("auto_save"):
        return []
    voice = bool(comp.get("voice", comp.get("type") == "voice_input"))
    copy_ = page.get("copy") if isinstance(page, dict) else getattr(page, "copy", None)
    comps = page.get("components") if isinstance(page, dict) else getattr(page, "components", None)
    out = []
    for k, v in list((copy_ or {}).items()):
        new = unmanual(v, quotes, voice) if isinstance(v, str) else v
        if new != v:
            copy_[k] = new
            out.append(f"copy.{k}")
    for c in comps or []:
        if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str):
            new = unmanual(c["text"], quotes, voice)
            if new != c["text"]:
                c["text"] = new
                out.append("text")
    return out
