"""#2 AI 對話首頁 chat_home（使用者回饋 12/20 第 3 點；格式與 Dev B 12/20 對齊）。

點子有 AI 對話或語音輸入 → 首頁 "/" 放 chat_home 元件（navbar 後面；參考 Claude app 首頁：問候語、輸入框、範例句）：
  {"type":"chat_home","greeting","greeting_nan","placeholder","voice","samples":[…],
   "fields":[{"id","type","label","label_nan"(有華語用字才有),"required","synonyms","examples","values"(文字欄位),"options"(select),"unit"(number),
              "keywords"／"item_keywords"(select 選項同義詞),"takes_rest"(剩下的字都給它),"derive"(依別欄給預設值),
              "default"(沒講到時的值),"hint"(給 POC 的 AI 看的一句說明，見 field_hint.py)}],
   "collection","form_route"(表單不在首頁才有),"confirm":{"zh","nan"},"missing":{"zh","nan"}}
Dev B 用規則從輸入抓欄位填進表單（表單在別頁就帶參數過去）；沒抓到欄位、或 fields 是空的 → 那句話交給同頁 ai_result（mode:"chat"）。
greeting_nan 只顯示；confirm.nan、missing.nan 會唸（{欄位 id}、{label} 是 Dev B 的佔位）。

巡檢（架構師＋Dev B）會把 samples 一句一句輸進對話框，再看每個必填欄位有沒有被填：samples 加起來要涵蓋所有必填欄位（uncovered() 檢查）。
全部規則式，不用模型（mock 也一樣；免費額度不多花呼叫）。

PM 12/20 語音記帳回饋：範例句要像人講的話（「午餐花了120元」，不是「我要確認新增，項目與金額是…」）——select 選項同義詞
（field_rules.option_words）、只有一個文字欄位時 takes_rest、Emoji 這種唯讀推導欄位不收、依類別給預設值的欄位確認句照念。
"""
from __future__ import annotations

import re

from . import field_hint, field_rules

# 欄位語意 → 同義詞：先比中文 label（可命中多組）；label 都沒命中才看英文 id（以 _ 切開、整個字相同才算：days_left 不是 day）
_LEXICON = [
    (r"藥", {"drug", "medicine", "med", "pill"}, ["藥", "藥名", "藥品", "吃什麼藥", "藥仔"]),
    (r"時間|幾點|時刻", {"time", "hour"}, ["時間", "幾點", "點鐘", "早上", "中午", "下午", "晚上", "睡前", "飯後"]),
    (r"日期|哪天|哪一天", {"date", "day"}, ["日期", "哪天", "今天", "明天", "後天", "星期", "禮拜", "號"]),
    (r"姓名|名字|稱呼", {"username", "nickname"}, ["名字", "姓名", "我叫", "我是"]),
    (r"電話|手機", {"tel", "phone", "mobile"}, ["電話", "手機", "號碼", "聯絡"]),
    (r"價|金額|費用|元|錢", {"price", "amount", "cost", "fee"}, ["多少錢", "價格", "金額", "元", "塊"]),
    (r"數量|幾個|份數", {"qty", "count", "quantity"}, ["數量", "幾個", "幾份"]),
    (r"書名|書", {"book"}, ["書名", "書", "課本"]),
    (r"地點|地方|位置", {"place", "spot", "location"}, ["地點", "地方", "在哪", "哪裡"]),
    (r"備註|附註|說明", {"note", "memo"}, ["備註", "附註", "補充"]),
    (r"分類|類別|種類", {"category", "kind"}, ["分類", "類別", "種類"]),
]
_UNIT = [(r"[（(]([^）)]{1,3})[）)]", None), (r"價|金額|費用|price|amount|cost", "元/塊"), (r"藥.*(數|量)|顆", "顆"),
         (r"次數|幾次", "次"), (r"數量|qty|count|quantity", "個")]
_TYPE_EXAMPLES = {"date": ["明天", "12月25日"], "time": ["早上八點", "08:00"], "tel": ["0912345678"], "email": ["me@example.com"]}
_TIME_RE = re.compile(r"\d{1,2}[:：]\d{2}|(?:早上|上午|中午|下午|晚上|半夜|睡前)?\s*[一二三四五六七八九十兩\d]{1,3}\s*點")
_DATE_RE = re.compile(r"今天|明天|後天|大後天|[這下]?(?:週|星期|禮拜)[一二三四五六日天]|\d{1,2}\s*月\s*\d{1,2}\s*[日號]|\d{1,2}/\d{1,2}")
_SUBMIT_FILLER = re.compile(r"^(?:送出|提交)\s*(?=\S)|(?<=\S)\s*(?:送出|提交)$")     # 送出預約→預約；儲存藥品、刊登照舊


def _clean_label(label: str) -> str:
    return re.sub(r"[（(][^）)]*[)）]", "", label or "").strip()


def _placeholder_example(ph: str) -> str:
    ph = re.sub(r"^(?:選填[，,、]?\s*)?(?:例如|例)[:：]?\s*", "", str(ph or "").strip())
    return "" if not ph or ph.startswith("選填") else ph


def _unit(f: dict) -> str:
    """數字欄位的單位：先看中文名稱，名稱推不出來才看英文 id（id=amount、名稱「數量」是「個」不是「元」，PM 12/21）。"""
    for text in (str(f.get("label") or ""), str(f.get("name") or f.get("id") or "")):
        for pat, unit in _UNIT:
            m = re.search(pat, text, re.I)
            if m:
                return unit or m.group(1)
    return ""


def _is_time(f: dict) -> bool:
    return f.get("type") == "time" or bool(re.search(r"時間|幾點|時刻", str(f.get("label", "")))) and f.get("type") != "date"


def _is_drug(f: dict) -> bool:
    return f.get("type") in (None, "", "text", "select") and "藥" in str(f.get("label", ""))


_MED_COL = re.compile(r"med|drug|pill|藥", re.I)
_MED_KEY = re.compile(r"^(?:drug|drugs|medicine|med|med_name|pill)$|藥", re.I)


def _drug_values(fid: str, all_rows: dict[str, list[dict]]) -> list[str]:
    """服藥類：沒有「藥」字的藥名（維他命C）要靠 values 才填得到（Dev B 12/20）→ 也收其他集合假資料裡的藥名
    （同名欄位、藥名欄位、藥品集合的 name／title）。只用假資料的值，不自己編。"""
    out = []
    for col, rows in (all_rows or {}).items():
        for r in rows or []:
            if not isinstance(r, dict):
                continue
            for k, v in r.items():
                if isinstance(v, str) and v.strip() and (k == fid or _MED_KEY.search(k) or (_MED_COL.search(col) and k in ("name", "title"))):
                    out.append(v.strip())
    return out


def _field(f: dict, rows: list[dict], all_rows: dict[str, list[dict]] | None = None) -> dict:
    fid, ftype, label = str(f.get("name") or f.get("id")), str(f.get("type") or "text"), str(f.get("label") or "")
    out = {"id": fid, "type": ftype, "label": label, "required": bool(f.get("required"))}
    syn = [x for x in dict.fromkeys([label, _clean_label(label)]) if x]
    hits = [words for pat, _ids, words in _LEXICON if re.search(pat, label)]
    if not hits:
        tokens = set(re.split(r"[_\-\s]+", fid.lower()))
        hits = [words for _pat, ids, words in _LEXICON if tokens & ids]
    for words in hits:
        syn += [w for w in words if w not in syn]
    out["synonyms"] = syn
    seen = [str(r.get(fid)).strip() for r in rows if isinstance(r, dict) and r.get(fid) not in (None, "", [])
            and not isinstance(r.get(fid), (list, dict))]
    if _is_drug(f):
        seen += _drug_values(fid, all_rows or {})
    seen = [v for v in dict.fromkeys(seen) if re.search(r"[0-9A-Za-z\u4e00-\u9fff]", v)]      # 「—」這類佔位不算
    if ftype == "select" and f.get("options"):
        out["options"] = [str(o) for o in f["options"]]
        out["examples"] = out["options"][:2]
        kw, items = field_rules.option_words(f)
        if kw:
            out["keywords"] = kw                       # 說到就選、詞吃掉（花了→支出）
        if items:
            out["item_keywords"] = items               # 選選項、詞留給文字欄位（午餐→餐飲）
        if isinstance(f.get("derive"), dict) and f["derive"].get("editable"):
            out["derive"] = f["derive"]                # 沒說就依別欄給預設值（Dev B 先套 derive 再算缺哪些）
    elif ftype in _TYPE_EXAMPLES and not seen:
        out["examples"] = list(_TYPE_EXAMPLES[ftype])
    else:
        ph = _placeholder_example(str(f.get("placeholder") or ""))
        out["examples"] = (seen[:3] or ([ph] if ph else []))
    if ftype in ("text", "textarea") and (seen or out["examples"]):
        out["values"] = (seen or out["examples"])[:10]      # Dev B：文字欄位的值要在 values 裡（或用「label是值」）才填得到
    if ftype == "number":
        unit = _unit(f)
        if unit:
            out["unit"] = unit
        if not out["examples"]:
            out["examples"] = ["1"]
    if _is_time(f) and ftype == "text" and not out["examples"]:
        out["examples"] = list(_TYPE_EXAMPLES["time"])
    if f.get("default") not in (None, ""):
        out["default"] = f["default"]                  # 沒講到就用它（Dev B 12/21：日期 today、時間 now，其他字面值）
    out["hint"] = field_hint.hint(out, [out])          # 給 POC 的 AI 看（/api/poc/fill）；build／sync 會再依同一入口的其他欄位更新
    return out


def _say_needed(f: dict) -> bool:
    """一句話裡一定要講到的欄位：必填、沒有預設值（有 derive 的照舊要講，範例句靠它念出動詞）。"""
    return bool(f["required"]) and f.get("default") in (None, "")


def _verb(form: dict) -> str:
    v = _SUBMIT_FILLER.sub("", str(form.get("submit_label") or "").strip())
    v = re.sub(r"^確認(?=\S)", "", v)                     # 確認新增→新增（「我要確認新增」沒人這樣講）
    v = re.sub(r"^(?:手動|手寫|手填|人工)(?=\S)", "", v)     # 手動新增紀錄→新增紀錄（PM 12/21：講的就會記下來，不叫使用者手動）
    return v if 1 <= len(v) <= 8 else ""


def _unit1(f: dict) -> str:
    return str(f.get("unit") or "").split("/")[0]


def _say(f: dict, value: str) -> str:
    """欄位＋值 → 一句話裡的一段（範例句用）：書況是九成新、參考價350元。"""
    label = _clean_label(f["label"]) or f["id"]
    if f["type"] == "number":
        return f"{label}{value}{_unit1(f)}"
    if f["type"] in ("date", "time"):
        return value
    return f"{label}是{value}"                            # 文字、選項欄位一律「label是值」（Dev B 12/20：沒有「是」抓不到）


def _value_for(f: dict, row: dict | None, i: int) -> str:
    v = (row or {}).get(f["id"])
    if v not in (None, "", []) and not isinstance(v, (list, dict)):
        v = str(v).strip()
        if f["type"] != "select" or v in f.get("options", []):
            return v
    ex = f.get("examples") or [""]
    return ex[i % len(ex)]


def _picks(f: dict, opt: str, item: str) -> str:
    """這個選項要怎麼講出來：項目裡已有它的名詞（午餐→餐飲）就不用講；有動詞（花了→支出）回動詞；都沒有回選項本身。"""
    if any(w in item for w in (f.get("item_keywords") or {}).get(opt, [])):
        return ""
    verbs = (f.get("keywords") or {}).get(opt) or []
    return verbs[0] if verbs else opt


def _rows_spread(fields: list[dict], rows: list[dict], n: int) -> list[dict]:
    """挑 n 筆假資料，先挑 select 值還沒出現過的（一句支出、一句收入）。"""
    sels = [f for f in fields if f["type"] == "select"]
    seen: set = set()
    out = []
    for r in sorted(rows, key=lambda r: rows.index(r)):
        key = {(f["id"], str(r.get(f["id"]))) for f in sels}
        if not out or key - seen:
            out.append(r)
            seen |= key
        if len(out) >= n:
            break
    for r in rows:
        if len(out) >= n:
            break
        if r not in out:
            out.append(r)
    return out


def _natural(fields: list[dict], rows: list[dict], n: int = 3) -> list[str]:
    """只有一個文字欄位（takes_rest）時的範例句：像人講的話。「午餐花了120元」「薪水入帳35000元」
    選項靠同義詞涵蓋（名詞在項目裡就不用講、動詞放中間），講不出來才補「，算餐飲」。"""
    item_f = next(f for f in fields if f.get("takes_rest"))
    req = [f for f in fields if _say_needed(f) or f.get("derive") or (f["type"] == "select" and f.get("default") not in (None, ""))]
    out = []
    for r in _rows_spread(fields, [r for r in rows if isinstance(r, dict) and str(r.get(item_f["id"]) or "").strip()], n):
        item = str(r[item_f["id"]]).strip()
        verb, tail, extra = "", [], []
        for f in req:
            if f is item_f:
                continue
            v = r.get(f["id"])
            if v in (None, "", []) or isinstance(v, (list, dict)):
                v = (f.get("examples") or [""])[0]
            v = str(v).strip()
            if not v:
                continue
            if f["type"] == "select":
                if v not in f.get("options", []) or v == f.get("default"):     # 沒講就是預設值（其他）：不用講
                    continue
                say = _picks(f, v, item)
                if say and say != v and not verb and say in (f.get("keywords") or {}).get(v, []):
                    verb = say
                elif say:
                    extra.append(f"算{say}" if say == v else say)
            elif f["type"] == "number":
                tail.append(f"{v}{_unit1(f)}" if _unit1(f) else _say(f, v))
            elif f["type"] == "date":
                extra.insert(0, "今天")
            elif f["type"] == "time" or _is_time(f):
                extra.append(v)
            else:
                extra.append(_say(f, v))
        head = [x for x in extra if x == "今天"]
        s = "".join(head) + item + verb + "".join(tail)
        rest = [x for x in extra if x != "今天"]
        s = "，".join([s] + rest)
        if s not in out:
            out.append(s)
    return out


def samples(fields: list[dict], form: dict, rows: list[dict], n: int = 2) -> list[str]:
    """每一句都涵蓋全部必填欄位（再加有值的選填欄位，最多 4 段），用假資料的不同筆，讓 Dev B 字面比對得到。"""
    req = [f for f in fields if _say_needed(f)] or [f for f in fields if f["required"]][:1] or fields[:1]
    if not req:
        return []
    if any(f.get("takes_rest") for f in fields) and not (any(_is_time(f) for f in req) and any(_is_drug(f) for f in req)):
        nat = _natural(fields, rows, n=3)
        if nat:
            return nat
    opt = [f for f in fields if not f["required"] and f["type"] != "textarea" and f.get("default") in (None, "")]
    verb = _verb(form)
    out = []
    for i in range(n):
        row = rows[i] if i < len(rows) else None
        use = req + [f for f in opt if row and row.get(f["id"]) not in (None, "", [])][:max(0, 4 - len(req))]
        vals = {f["id"]: _value_for(f, row, i) for f in use}
        use = [f for f in use if vals[f["id"]]]            # 沒有任何例子的欄位不寫半句（uncovered() 會回報，請模型補假資料）
        s = _compose(use, vals, verb)
        if s and s not in out:
            out.append(s)
    return out


def _compose(use: list[dict], vals: dict, verb: str = "") -> str:
    time_f = next((f for f in use if _is_time(f)), None)
    drug_f = next((f for f in use if _is_drug(f)), None)
    if time_f and drug_f:                                  # 服藥：「早上八點吃降血壓藥」
        head = f"{vals[time_f['id']]}吃{vals[drug_f['id']]}"
        rest = [_say(f, vals[f["id"]]) for f in use if f not in (time_f, drug_f)]
        return "，".join([head] + rest)
    return (f"我要{verb}，" if verb else "") + "，".join(_say(f, vals[f["id"]]) for f in use)


_DEMO_MAX = 4


def _scalar(v) -> bool:
    return isinstance(v, (str, int, float)) and not isinstance(v, bool)


def clean_fields(fields) -> list[dict]:
    """模型或舊版寫的入口欄位形狀不一定對（id 是清單、沒有 type、keywords 不是 dict）→ 整理成這個模組認得的形狀（副本）。
    不變條件拿 spec 裡的欄位來算歡迎詞、確認句時先過這裡，形狀怪也不會當掉（壓測 fuzz 鎖住）。"""
    out = []
    for f in fields if isinstance(fields, list) else []:
        if not isinstance(f, dict):
            continue
        fid = f.get("id") if f.get("id") not in (None, "") else f.get("name")
        if not _scalar(fid) or str(fid).strip() == "":
            continue
        g = {"id": str(fid), "type": f["type"] if isinstance(f.get("type"), str) and f["type"] else "text",
             "label": f["label"] if isinstance(f.get("label"), str) else "", "required": f.get("required") is True}
        for k in ("examples", "values", "options", "synonyms"):
            if isinstance(f.get(k), list):
                g[k] = [str(x) for x in f[k] if _scalar(x)]
        for k in ("keywords", "item_keywords"):
            if isinstance(f.get(k), dict):
                g[k] = {str(o): [w for w in ws if isinstance(w, str)] for o, ws in f[k].items() if isinstance(ws, list)}
        if _scalar(f.get("default")):
            g["default"] = f["default"]
        if _scalar(f.get("unit")):
            g["unit"] = str(f["unit"])
        if isinstance(f.get("derive"), dict):
            g["derive"] = f["derive"]
        if f.get("takes_rest") is True:
            g["takes_rest"] = True
        out.append(g)
    return out


def demo(fields: list[dict], rows: list[dict]) -> str:
    """歡迎詞示範的一句話（PM 12/21：「直接講：…」）：一句講完好幾格。要講的必填＋同一筆假資料裡有值的其他欄位
    （有預設值的也算，讓人知道講了會照講的記；日期、依別欄推導的不放），最多 4 段；時間講成「早上八點」。
    只用規則抽得到的講法（AI 用不了時退回規則也存得到），不加「我要…」。沒有例子可示範 → 空字串。"""
    fields = clean_fields(fields)
    rows = [r for r in rows or [] if isinstance(r, dict)]
    if any(f.get("takes_rest") for f in fields):
        nat = _natural(fields, rows, 1)
        if nat:
            return nat[0]
    need = [f for f in fields if _say_needed(f)] or [f for f in fields if f["required"]][:1]
    if not need:
        return ""
    def has(r, f):
        v = r.get(f["id"])
        return v not in (None, "", []) and not isinstance(v, (list, dict))
    row = next((r for r in rows if all(has(r, f) for f in need)), rows[0] if rows else None)
    extra = [f for f in fields if f not in need and row is not None and has(row, f)
             and f["type"] not in ("textarea", "date") and not f.get("derive")]
    use = (need + extra)[:_DEMO_MAX]
    vals = {f["id"]: _value_for(f, row, 0) for f in use}
    use = [f for f in use if vals[f["id"]]]
    if not use:
        return ""
    for f in use:
        if _is_time(f):
            vals[f["id"]] = field_hint.spoken_time(vals[f["id"]])
    return _compose(use, vals)


def covers(f: dict, text: str) -> bool:
    """這句話抓得到這個欄位嗎（跟 Dev B 規則抓取同一套線索：選項、假資料值／例子、日期時間、數字＋單位或同義詞）。"""
    t = f["type"]
    if t == "select":
        words = [w for d in (f.get("keywords") or {}, f.get("item_keywords") or {}) for ws in d.values() for w in ws]
        return any(o and o in text for o in f.get("options", []) + words)
    if t == "time" or _is_time(f):
        return bool(_TIME_RE.search(text)) or any(e and e in text for e in f.get("examples", []))
    if t == "date":
        return bool(_DATE_RE.search(text))
    if t == "number":
        return bool(re.search(r"\d", text)) and any(w and w in text for w in f.get("synonyms", []) + str(f.get("unit", "")).split("/"))
    if t == "tel":
        return bool(re.search(r"\d{8,10}", text))
    if t == "email":
        return "@" in text
    return any(v and v in text for v in f.get("values", []) + f.get("examples", []))


def _covered(f: dict, text: str, fields: list[dict]) -> bool:
    if covers(f, text):
        return True
    d = f.get("derive") if isinstance(f.get("derive"), dict) else {}
    src = next((x for x in fields if x["id"] == d.get("from")), None)
    if src is not None and covers(src, text):                 # 沒講就依別欄帶出預設值（收支類型←類別）
        return True
    if f.get("takes_rest"):                                   # 剩下的字：選項的名詞留在句子裡（午餐→項目＋餐飲）
        return any(w in text for x in fields for ws in (x.get("item_keywords") or {}).values() for w in ws)
    return False


def uncovered(comp: dict) -> list[str]:
    """samples 加起來沒涵蓋到的必填欄位 id（巡檢會記成 no_effect）。"""
    ss = [str(s) for s in comp.get("samples") or []]
    fields = comp.get("fields") or []
    return [f["id"] for f in fields if f.get("required") and f.get("default") in (None, "")
            and not any(_covered(f, s, fields) for s in ss)]


# ---------------------------------------------------------------- 國語／台語文字
def to_nan(text: str) -> str:
    """華語用字換成台語寫法（AI 工程師的 taigi.suggest：吃藥→食藥仔…）；沒有模組就原樣。"""
    try:
        from backend.agents.common import taigi
    except Exception:
        return text
    for w in taigi.mandarin_words(text):
        s = taigi.suggest(w)
        if s:
            s = re.sub(r"[（(][^）)]*[)）]", "", s.split("／")[0]).strip()     # 「愛／欲」取第一個；「矣（句尾）」去掉說明
            if s:
                text = text.replace(w, s)
    return text


def _with_example(greet: tuple[str, str], example: str) -> tuple[str, str]:
    """歡迎詞後面示範一句完整的話（PM 12/21）。台語版用 to_nan 轉寫，轉完還有華語用字就不放例句（不念錯）。"""
    if not example:
        return greet
    zh = f"{greet[0]}例如：「{example}」"
    nan_ex = to_nan(example)
    try:
        from backend.agents.common import taigi
        res = taigi.check(nan_ex)
        ok = res is None or res == ([], [])
    except Exception:
        ok = False
    return zh, (f"{greet[1]}親像：「{nan_ex}」" if ok else greet[1])


def texts(fields: list[dict], form: dict | None, talk: bool, voice: bool, auto_save: bool = False, example: str = "") -> dict:
    """問候語、輸入框提示、確認句、缺欄位提示（國語＋台語）。台語句子都過 taigi.check（測試鎖住）。
    auto_save（PM 12/21）：講完就直接存 → 歡迎詞、提示寫「直接講就會記下來」，不叫使用者手動、不叫他按送出。
    存好時 Dev B 用固定的「已記下 ✓」；confirm＋missing 只在還缺欄位（還沒存）時出現：「已幫你填好：…。還差「{label}」，直接講就好。」
    example（demo() 產生）：歡迎詞後面接「例如：「早餐花了100元」」，示範一句話就能講完。"""
    how_zh, how_nan = ("用說的或打字告訴我", "講予我聽") if voice else ("打字告訴我", "拍字共我講")
    verb = _verb(form or {})
    hint_zh, hint_nan = ("直接講就會記下來", "直接講就會記起來喔") if voice else ("直接打字就會記下來", "直接拍字就會記起來喔")
    if fields and auto_save:
        greet = ((f"你好！要{verb}的話，{hint_zh}。", f"你好！欲{to_nan(verb)}的話，{hint_nan}。") if verb
                 else (f"你好！{hint_zh}。", f"你好！{hint_nan}。"))
    elif fields and verb:
        greet = (f"你好！要{verb}的話，直接{how_zh}就好。", f"你好！欲{to_nan(verb)}的話，直接{how_nan}就好喔。")
    elif fields or not talk:
        greet = (f"你好！想做什麼，直接{how_zh}就好。", f"你好！想欲做啥物，直接{how_nan}就好喔。")
    else:
        greet = (f"你好！想聊什麼都可以，直接{how_zh}。", f"你好！想欲開講啥物攏會使，直接{how_nan}就好喔。")
    if fields:
        greet = _with_example(greet, example)
    out = {"greeting": greet[0], "greeting_nan": greet[1],
           "placeholder": "輸入想說的話，或按麥克風說話" if voice else "輸入想說的話"}
    if fields and auto_save:
        out["placeholder"] = "按麥克風，直接講就會記下來" if voice else "打字送出就會記下來"
    if not fields:
        return out
    req = [f for f in fields if _say_needed(f)][:4] or [f for f in fields if f["required"]][:1] or fields[:1]
    req += [f for f in fields if (f.get("derive") or f.get("default") not in (None, "")) and f not in req]   # 依類別帶出的、沒講就用的預設值也念出來，讓使用者有機會改（PM 12/20）
    time_f = next((f for f in req if _is_time(f)), None)
    drug_f = next((f for f in req if _is_drug(f)), None)
    if time_f and drug_f and len(req) == 2 and auto_save:          # 自動存時 confirm 只在「還缺欄位、還沒存」那條路用（Dev B 12/21）：不能說已設定
        zh = f"已幫你填好：{{{time_f['id']}}}吃{{{drug_f['id']}}}"
        nan = f"已經共你填好矣：{{{time_f['id']}}}食{{{drug_f['id']}}}喔"
    elif time_f and drug_f and len(req) == 2:
        zh = f"已幫你設定{{{time_f['id']}}}吃{{{drug_f['id']}}}"
        nan = f"已經共你設好{{{time_f['id']}}}食{{{drug_f['id']}}}喔"
    else:
        parts_zh = "、".join(f"{_clean_label(f['label']) or f['id']}「{{{f['id']}}}」" for f in req)
        parts_nan = "、".join(f"{to_nan(_clean_label(f['label']) or f['id'])}「{{{f['id']}}}」" for f in req)
        submit = str((form or {}).get("submit_label") or "").strip()
        if auto_save:                                               # 存好時 Dev B 用固定的「已記下 ✓」；這句只在還缺欄位時出現，接 missing
            zh, nan = f"已幫你填好：{parts_zh}。", f"已經共你填好矣：{parts_nan}。"
        else:
            zh = f"已幫你填好：{parts_zh}，" + (f"請確認後按「{submit}」。" if submit else "請確認。")
            nan = f"已經共你填好矣：{parts_nan}，" + (f"請你確認了後揤「{submit}」喔。" if submit else "請你確認一下喔。")
    out["confirm"] = {"zh": zh, "nan": nan}
    out["missing"] = ({"zh": "還差「{label}」，直接講就好。", "nan": "猶欠「{label}」，直接講就好喔。"} if auto_save    # PM 12/21：缺什麼直接講，不叫人按按鈕
                      else {"zh": "還需要知道{label}，請再說一次。", "nan": "閣愛知影{label}，請你閣講一擺喔。"})
    return out


def build(form: dict | None, rows: list[dict], *, form_route: str = "", talk: bool = False, voice: bool = False,
          all_rows: dict[str, list[dict]] | None = None, auto_save: bool | None = None) -> dict:
    """chat_home 元件。form＝要自動填的表單（沒有就只交給 ai_result 對話）；all_rows＝整份假資料（服藥類收藥名用）。
    auto_save（Dev B 12/21）：有表單、有集合就是 true（必填都抽到就直接存，可復原）；None＝照這個規則。"""
    save = bool(form and form.get("collection")) if auto_save is None else bool(auto_save and form and form.get("collection"))
    fields = [_field(f, rows, all_rows) for f in (form or {}).get("fields") or [] if isinstance(f, dict) and (f.get("name") or f.get("id"))
              and not field_rules.derived_hidden(f)]           # Emoji←類別這種唯讀推導欄位不用講（同頁表單會自己帶入）
    texts_ = [f for f in fields if f["type"] == "text" and f.get("default") in (None, "")]    # 有預設值的文字欄位（沒講就「其他」）不搶剩下的字
    if len(texts_) == 1 and texts_[0]["required"] and not _is_drug(texts_[0]):
        texts_[0]["takes_rest"] = True                   # 唯一的文字欄位：去掉認得的字後剩下的都給它（Dev B 12/20）
        if any(f.get("item_keywords") for f in fields):
            texts_[0].pop("values", None)                # 選項名詞（午餐）不要被當成「已知的值」先吃掉
    for f in fields:
        nan = to_nan(f["label"])
        if nan != f["label"]:
            f["label_nan"] = nan                       # missing.nan 的 {label} 用這個念
    field_hint.apply(fields)                           # 每格都有 hint，POC 的 AI 才知道一句話要怎麼拆（PM 12/21）
    comp = {"type": "chat_home", **texts(fields, form, talk, voice, save and bool(fields), demo(fields, rows) if fields else ""),
            "voice": bool(voice),
            "samples": samples(fields, form or {}, rows) if fields else [], "fields": fields}
    if comp["samples"] and any(f.get("takes_rest") for f in fields):
        tail = ("，直接講就會記下來" if voice else "，送出就會記下來") if save else ("，或按麥克風說話" if voice else "")
        comp["placeholder"] = f"例如：{comp['samples'][0]}{tail}"                      # 直接示範怎麼講
    if form:
        comp["collection"] = form.get("collection", "")
        if fields:
            comp["auto_save"] = save
        if form_route and form_route != "/":
            comp["form_route"] = form_route
    return comp
