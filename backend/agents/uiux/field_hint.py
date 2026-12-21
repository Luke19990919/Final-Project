"""#2 語音入口欄位的 hint（PM 12/21，使用者實測：「幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃」什麼都沒填到；
使用者原話：「應該要像你一樣可以聰明到可以自動去填入欄位的資料」）。

POC 把一句話連同欄位清單 {id,label,type,options,unit,required,hint} 送到後端 /api/poc/fill，由 AI 理解後填欄位
（Dev B aifill.js describeFields；鍵名 12/21 對齊：chat_home.fields[]、voice_input.fields[] 的 "hint"，字串）。
AI 回的值要合格式才收（選項要一字不差、日期 YYYY-MM-DD、時間 HH:MM、數字只有數字），所以 hint 一句白話講清楚：
  這格是什麼 ＋ 要填成什麼樣子 ＋ 例子 ＋ 沒講時怎麼辦（留空，系統會用預設值）。
  例：「這筆紀錄的藥名，例如「降血壓藥」「維他命C」」
      「花了或收到多少錢，只填數字，例如 58000」
      「時間是幾點，填成 08:00 這種格式，例如講「早上八點」就填 08:00；沒講就留空，會記成現在」
規則只看欄位的型別、中文名稱、選項、同義詞、例子（來自假資料）、單位和預設值，不寫任何特定點子的字；
同一組欄位永遠產生同一句（不變條件 C9 拿來比對有沒有過期）。
Dev B 12/21：一個欄位只存一個值（一句話講多筆由 AI 回 records），所以 hint 不寫「可以講多個」。
"""
from __future__ import annotations

import re

EX = "例如"
_COUNT = re.compile(r"數量|個數|件數|次數|份數|人數|張數|天數|頁數|幾個|幾次|幾份|qty|count|quantity", re.I)
_MONEY = re.compile(r"金額|價|費|錢|薪|收入|支出|花費|開銷|預算|price|amount|cost|fee|salary", re.I)
_CJK = re.compile(r"[\u4e00-\u9fff]")
_HHMM = re.compile(r"^(\d{1,2})[:：](\d{2})$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REAL = re.compile(r"[0-9A-Za-z\u4e00-\u9fff]")
_CN = "零一二三四五六七八九"
_SHOW_OPTS = 8


def _list(v) -> list:
    return [x for x in v if isinstance(x, (str, int, float)) and not isinstance(x, bool)] if isinstance(v, list) else []


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _name(f: dict) -> str:
    return str(f.get("id") or f.get("name") or "")


def _label(f: dict) -> str:
    label = f.get("label") if isinstance(f.get("label"), str) else ""
    return re.sub(r"[（(][^）)]*[)）]", "", label).strip() or _name(f)


def _examples(f: dict, n: int = 2) -> list[str]:
    out: list[str] = []
    for k in ("examples", "values"):
        for v in _list(f.get(k)):
            v = str(v).strip()
            if v and v not in out and _REAL.search(v):
                out.append(v)
    return out[:n]


def _cn(n: int) -> str:
    if n < 10:
        return _CN[n]
    t, o = divmod(n, 10)
    return ("" if t == 1 else _CN[t]) + "十" + ("" if o == 0 else _CN[o])


def spoken_time(v) -> str:
    """08:00 →「早上八點」、13:30 →「下午一點半」（範例句、hint 用；不是 HH:MM 就原樣）。"""
    m = _HHMM.match(str(v or "").strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return str(v or "")
    h, mi = int(m[1]), int(m[2])
    part = "半夜" if h < 5 else "早上" if h < 12 else "中午" if h < 13 else "下午" if h < 18 else "晚上"
    tail = "" if mi == 0 else "半" if mi == 30 else f"{_cn(mi)}分"
    return f"{part}{_cn(h % 12 or 12)}點{tail}"


def is_money(f: dict) -> bool:
    """數字欄位是不是錢：看中文名稱（id=amount、名稱「數量」是數量不是錢）；名稱沒有中文才看 id；單位是「元」也算。"""
    label = str(f.get("label") or "")
    text = label if _CJK.search(label) else f"{label} {_name(f)}"
    if _COUNT.search(text):
        return False
    return bool(_MONEY.search(text)) or str(f.get("unit") or "").startswith("元")


def _flow_sibling(fields) -> bool:
    from . import field_rules
    return any(isinstance(x, dict) and x.get("type") == "select"
               and field_rules._flow_options([str(o) for o in _list(x.get("options"))]) is not None for x in fields or [])


def _quoted(vals: list[str]) -> str:
    return "".join(f"「{v}」" for v in vals)


def _when_unsaid(f: dict, fields) -> str:
    d = f.get("default")
    if d == "today":
        return "沒講就留空，會記成今天"
    if d == "now":
        return "沒講就留空，會記成現在"
    if d not in (None, ""):
        return f"沒講就留空，會用「{d}」"
    der = f.get("derive") if isinstance(f.get("derive"), dict) else None
    if der and der.get("from"):
        src = next((x for x in fields or [] if isinstance(x, dict) and _name(x) == str(der["from"])), None)
        return f"沒講就留空，會依「{_label(src) if src else der['from']}」判斷"
    if not f.get("required"):
        return "沒講就留空"
    return ""


def hint(f: dict, fields=()) -> str:
    """一個欄位的 hint（fields＝同一個入口的全部欄位：錢的欄位旁邊有收支選項就說「花了或收到」、derive 的來源欄位名稱）。"""
    t = f["type"] if isinstance(f.get("type"), str) and f["type"] else "text"
    label = _label(f)
    ex = _examples(f)
    opts = [str(o).strip() for o in _list(f.get("options")) if str(o).strip()]
    head, how, eg = "", "", ""
    if opts:
        shown = _quoted(opts[:_SHOW_OPTS]) + ("…" if len(opts) > _SHOW_OPTS else "")
        head, how = label, f"從{shown}選一個，要一字不差"
        kw, items = _dict(f.get("keywords")), _dict(f.get("item_keywords"))
        clues = []
        for o in opts:
            w = next((x for x in _list(kw.get(o)) + _list(items.get(o)) if isinstance(x, str) and x and x != o), None)
            if w:
                clues.append(f"講到「{w}」就選「{o}」")
            if len(clues) == 2:
                break
        eg = f"{EX}{'、'.join(clues)}" if clues else f"{EX}「{opts[0]}」"
    elif t == "number":
        unit = str(f.get("unit") or "").split("/")[0].strip()
        if is_money(f):
            head = "花了或收到多少錢" if _flow_sibling(fields) else f"{label}是多少錢"
        else:
            head = f"{label}是多少{unit}"
        how = "只填數字"
        num = next((e for e in ex if re.fullmatch(r"-?\d+(?:\.\d+)?", e.replace(",", ""))), "")
        eg = f"{EX} {num.replace(',', '')}" if num else f"{EX} 1"
    elif t == "date":
        iso = next((e for e in ex if _ISO.match(e)), "")
        head, how = f"{label}是哪一天", f"填成 {iso or '2026-12-25'} 這種格式"
        eg = f"{EX}講「明天」就填明天的日期"
    elif t == "time":
        hhmm = next((e for e in ex if _HHMM.match(e)), "08:00")
        hhmm = f"{int(_HHMM.match(hhmm)[1]):02d}:{_HHMM.match(hhmm)[2]}"
        head, how = f"{label}是幾點", f"填成 {hhmm} 這種格式"
        eg = f"{EX}講「{spoken_time(hhmm)}」就填 {hhmm}"
    elif t == "tel":
        head, how, eg = label, "只填數字", f"{EX} 0912345678"
    elif t == "email":
        head, eg = label, f"{EX} me@example.com"
    elif t in ("url", "link"):
        head, eg = label, f"{EX} https://example.com"
    elif t in ("checkbox", "boolean", "bool", "switch"):
        head, how, eg = label, "填「是」或「否」", f"{EX}「是」"
    else:
        head = label if label.startswith("這") else f"這筆紀錄的{label}"
        how = "可以是一段話" if t == "textarea" else ""
        eg = f"{EX}{_quoted(ex)}" if ex else ""
    main = "，".join(x for x in (head, how, eg) if x)
    tail = _when_unsaid(f, fields)
    return f"{main}；{tail}" if tail else main


def _unit_for(f: dict) -> str | None:
    """數字欄位該有的單位（中文名稱優先）；跟現在的單位第一段一樣、或推不出來 → None（不動）。"""
    if f.get("type") != "number":
        return None
    from . import chat_home
    u = chat_home._unit(f)
    have = str(f.get("unit") or "")
    if not u or u.split("/")[0] == have.split("/")[0]:
        return None
    return u


def apply(fields) -> list:
    """每個入口欄位補上（或更新）hint；數字欄位的單位跟中文名稱對不上就照名稱改（「數量」不是「元」）。回傳 fields。"""
    fl = [f for f in fields or [] if isinstance(f, dict)]
    for f in fl:
        u = _unit_for(f)
        if u:
            f["unit"] = u
    for f in fl:
        f["hint"] = hint(f, fl)
    return fields


def stale(fields) -> list[dict]:
    """沒有 hint、hint 是空的、或跟欄位現況對不上（選項、預設值、名稱改過）、單位跟名稱矛盾的欄位。"""
    fl = [f for f in fields or [] if isinstance(f, dict)]
    return [f for f in fl if not isinstance(f.get("hint"), str) or not f["hint"].strip() or _unit_for(f)
            or f["hint"] != hint(f, fl)]
