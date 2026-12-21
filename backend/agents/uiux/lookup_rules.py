"""#2 ai_lookup：點子／需求／回饋要 AI 去查的資料 → lookup_plan＋ai_lookup 元件（規則式，不呼叫模型；PM 12/21 改成通用寫法）。

契約（架構師，docs/API.md「build 前查資料」）：
  design_spec.lookup_plan = [{id, domain, subject_field, subjects ≤5, topics ≤6 [{key＝同頁表單的欄位名稱, label}]}]
  元件 {"type":"ai_lookup", "plan_id", "collection", "name_field"（＝subject_field）, "label"}
  domain：medical｜food｜price｜spec｜place｜general（寵物也算 medical）；POC 執行時不連網，build 前查好 subjects。

通用判斷（不寫任何領域的名稱表）：
1. 找「要 AI 查」的句子：「AI／上網／網路…查出、查詢、找出、帶出、帶入、填入」或「自動查」，抓後面的受詞
   「（主題名詞的）A 和 B」→ 名詞＝要查的東西（食物、藥品…），A、B＝主題（熱量、蛋白質…）。
2. 主題對到表單欄位（欄位 label／name 含主題字，括號裡的單位不算）；同一張表單裡填名稱的欄位＝subject_field。
   表單沒有這個主題的欄位，而且表單有填名稱的欄位 → 加一個文字欄位（提示「按「AI 查詢」自動填入」）。
3. subjects：驗收條件裡輸入的名稱（「食物名稱「雞胸肉」」）優先，再放示範資料的名稱，最多 5 個。
4. 醫療類（PM 12/20）：主題欄位在示範資料裡一律留空，不寫示範值。其他領域的數字欄（熱量 120）是示範資料，照留。
"""
from __future__ import annotations

import re

MAX_SUBJECTS, MAX_TOPICS = 5, 6
HINT = "按「AI 查詢」自動填入"

_ASK = re.compile(r"(?:(?:AI|ＡＩ|上網|網路上?|線上)[^，。；！？\n]{0,8}?(?:查出|查詢|查到|查找|查|找出|找到|帶出|帶入|填入|填好|抓出|抓取)"
                  r"|自動(?:查出|查詢|查到|查找|查))", re.I)
_TOPIC_SPLIT = re.compile(r"\s*(?:和|與|及|跟|或|以及|、|/|／|,|，|＆|&)\s*")
_TAIL = re.compile(r"(?:等等|等|資料|資訊|數據|內容|是多少|有多少|多少|幾|嗎)+$")
_UNIT = re.compile(r"[（(][^）)]*[）)]")
_SUBJECT = re.compile(r"名稱|品名|名字|項目|食物|餐點|商品|品項|書名|藥名|title|name|item|food|product", re.I)
_TEXTISH = {"text", "textarea", None, ""}

_DOMAINS = [  # 依主題／名稱字樣分類（類別字，非點子專屬字；app/lookup 的 MEDICAL_RE 同類）
    ("medical", r"藥|副作用|交互作用|禁忌|劑量|處方|醫|病|症|疫苗|寵物|獸|保健食品"),
    ("food", r"熱量|卡路里|營養|蛋白質|脂肪|碳水|醣|糖分|鈉|纖維|食物|食材|餐|菜|飲料|calorie|protein|nutrition"),
    ("price", r"價|行情|費用|多少錢|售價|price|cost"),
    ("spec", r"規格|尺寸|型號|容量|重量|材質|作者|出版|ISBN|版本|spec"),
    ("place", r"地址|位置|營業時間|電話|地點|交通|座標|address|location"),
]


def _fname(f: dict) -> str:
    v = f.get("name") or f.get("id") or ""
    return v if isinstance(v, str) else ""


def _ftype(f: dict):
    t = f.get("type")
    return t if isinstance(t, str) else None


def _label(f: dict) -> str:
    v = f.get("label")
    return v if isinstance(v, str) else ""


def _topic_label(f: dict) -> str:
    """查詢主題的名稱：數字欄保留表單上的單位（「熱量（大卡）」），查回來的數字單位才對得上；
    Dev B 12/21：查回的文字只有一個數字才自動填，有份量（每 100 克）這類第二個數字會變候選，所以單位、份量寫在主題名稱裡。"""
    return _label(f).strip() if _ftype(f) == "number" else _core(_label(f))


def _core(text: str) -> str:
    return _UNIT.sub("", text or "").strip()


def asks(about) -> list[dict]:
    """→ [{"subject": 名詞（可能空）, "topics": [主題…]}]；about＝點子、需求書、回饋合在一起的文字。"""
    return [{"subject": a["subject"], "topics": a["topics"]} for a in _merged(about)]


def _merged(about) -> list[dict]:
    """同一句話常在點子和需求裡各出現一次：主題一樣的合成一筆（有名詞的優先）。"""
    out = []
    for a in _asks(about):
        same = next((o for o in out if o["topics"] == a["topics"]), None)
        if same is None:
            out.append(a)
        elif not same["subject"] and a["subject"]:
            same["subject"] = a["subject"]
        if same is not None and a["near"] not in same["near"]:
            same["near"] += " " + a["near"]
    return out


def _asks(about) -> list[dict]:
    about = about if isinstance(about, str) else ""
    out = []
    for m in _ASK.finditer(about):
        rest = re.split(r"[，。；！？\n]", about[m.end():], maxsplit=1)[0][:40]
        rest = re.sub(r"^(?:出|到|一下|看看|看|每(?:個|項|樣|種)?)", "", rest).strip()
        subject, _, tail = rest.rpartition("的") if "的" in rest else ("", "", rest)
        topics = [_TAIL.sub("", t).strip() for t in _TOPIC_SPLIT.split(tail)]
        topics = [t for t in topics if 1 < len(t) <= 10]
        if topics:                                   # near：AI 那句話前面幾個字（「輸入書名 AI 自動帶出…」的「書名」）
            near = re.split(r"[，。；！？\n]", about[max(0, m.start() - 12):m.start()])[-1]
            out.append({"subject": subject.strip()[-8:], "topics": topics[:MAX_TOPICS], "near": near})
    return out


def domain_of(text: str) -> str:
    return next((d for d, pat in _DOMAINS if re.search(pat, text or "", re.I)), "general")


def _match(field: dict, topic: str) -> bool:
    lab = _core(_label(field))
    name = _fname(field)
    return bool(topic) and (topic in lab or (len(lab) >= 2 and lab in topic) or topic.lower() == name.lower())


def _named(f: dict, subject: str, near: str = "") -> bool:
    """這個欄位就是要查的東西（「食物」↔「食物名稱」；「輸入書名 AI 帶出…」↔「書名」）。"""
    lab = re.sub(r"名稱$", "", _core(_label(f)))
    return bool(lab) and ((bool(subject) and (subject in _label(f) or lab in subject)) or (len(lab) >= 2 and lab in (near or "")))


def _subject_field(fields: list[dict], subject: str, topic_keys: set, near: str = "") -> dict | None:
    texts = [f for f in fields if _ftype(f) in _TEXTISH and _fname(f) and _fname(f) not in topic_keys]
    named = [f for f in texts if _named(f, subject, near)]
    return (named or [f for f in texts if _SUBJECT.search(f"{_label(f)} {_fname(f)}")] or texts or [None])[0]


def _ac_subjects(label: str, ac_texts: list[str]) -> list[str]:
    keys = {k for k in (label, re.sub(r"名稱$", "", label)) if len(k) >= 2}
    out = []
    for ac in ac_texts:
        for k in keys:
            for m in re.finditer(re.escape(k) + r"[^「」，。；]{0,6}「([^「」]+)」", ac):
                q = m.group(1).strip()
                if re.search(r"[\u4e00-\u9fffA-Za-z]", q):
                    out.append(q)
    return out


def apply(pages, data, about, ac_texts=None) -> list[dict]:
    """pages：頁的清單（有 .components 或 ["components"]）；data：{collection: 有 .rows 或 ["rows"]}。
    就地加 ai_lookup 元件、補主題欄位，回傳 lookup_plan。重跑結果一樣；型別不對的輸入一律略過、不丟例外。"""
    need = _merged(about)
    if not need or not isinstance(pages, list):
        return []
    data = data if isinstance(data, dict) else {}
    acs = [a for a in ac_texts or [] if isinstance(a, str)] if isinstance(ac_texts, list) else []

    def comps_of(pg):
        c = pg.get("components") if isinstance(pg, dict) else getattr(pg, "components", None)
        return c if isinstance(c, list) else []

    def rows_of(col):
        v = data.get(col) if isinstance(col, str) else None
        r = v.get("rows") if isinstance(v, dict) else getattr(v, "rows", None)
        return [x for x in r if isinstance(x, dict)] if isinstance(r, list) else []

    plan: list[dict] = []
    used: set[str] = set()
    for ask in need:
        best = None
        for pg in pages:
            for form in comps_of(pg):
                if not isinstance(form, dict) or form.get("type") != "form" or not isinstance(form.get("collection"), str):
                    continue
                if not isinstance(form.get("fields"), list) or form["collection"] in used:
                    continue
                fields = [f for f in form["fields"] if isinstance(f, dict)]
                hits = {t: next((f for f in fields if _match(f, t)), None) for t in ask["topics"]}
                subj = _subject_field(fields, ask["subject"], {_fname(f) for f in hits.values() if f}, ask.get("near", ""))
                if subj is None:
                    continue
                score = sum(1 for f in hits.values() if f is not None)
                if not score and not _named(subj, ask["subject"], ask.get("near", "")):
                    continue                                         # 跟要查的東西無關的表單（查食物熱量 ≠ 換書表單），不硬加
                if best is None or score > best[0]:
                    best = (score, pg, form, hits, subj)
        if best is None:
            continue
        _, pg, form, hits, subj = best
        comps, col = comps_of(pg), form["collection"]
        topic_fields = []
        for t, f in hits.items():
            if f is None:                                            # 表單還沒有這個主題的欄位 → 加一個
                f = {"name": t, "label": t, "type": "textarea"}
                form["fields"].append(f)
                for r in rows_of(col):
                    r.setdefault(t, "")
            if f is subj or f in topic_fields:
                continue
            f["required"] = False
            if not f.get("placeholder"):
                f["placeholder"] = HINT
            topic_fields.append(f)
        if not topic_fields:
            continue
        keys = [_fname(f) for f in topic_fields]
        dom = domain_of(" ".join([ask["subject"], _label(subj)] + ask["topics"]))
        if dom == "medical":                                         # 醫療內容不寫示範值（PM 12/20）
            for r in rows_of(col):
                for k in keys:
                    if k in r:
                        r[k] = ""
            _clear_chat_home(pages, comps_of, keys)
        names = _ac_subjects(_label(subj), acs) + [str(r.get(_fname(subj)) or "").strip() for r in rows_of(col)]
        subjects = [n for n in dict.fromkeys(names) if n][:MAX_SUBJECTS]
        if not subjects:
            continue
        used.add(col)
        pid = f"lk{len(plan) + 1}"
        plan.append({"id": pid, "domain": dom, "subject_field": _fname(subj), "subjects": subjects,
                     "topics": [{"key": k, "label": _topic_label(f) or k} for k, f in zip(keys, topic_fields)]})
        comp = {"type": "ai_lookup", "plan_id": pid, "collection": col, "name_field": _fname(subj),
                "label": "AI 查詢" + "、".join(_core(_label(f)) or k for k, f in zip(keys[:3], topic_fields))}
        old = next((c for c in comps if isinstance(c, dict) and c.get("type") == "ai_lookup" and c.get("collection") == col), None)
        if old is not None:
            old.update(comp)
        elif form in comps:
            comps.insert(comps.index(form) + 1, comp)
    return plan


def _clear_chat_home(pages, comps_of, keys: list[str]) -> None:
    for pg in pages:
        for c in comps_of(pg):
            if not isinstance(c, dict) or c.get("type") != "chat_home" or not isinstance(c.get("fields"), list):
                continue
            for f in c["fields"]:
                if isinstance(f, dict) and (f.get("id") in keys or _fname(f) in keys):
                    f["required"] = False
                    for k in ("examples", "values", "default"):
                        f.pop(k, None)
