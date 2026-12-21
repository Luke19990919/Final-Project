"""#2 表單欄位規則（PM 12/20 語音記帳回饋 4 點；欄位格式與 Dev B 對齊）——全部規則式，不用模型。

1. select 選項同義詞（放在 chat_home 的欄位上，Dev B 的 extract 讀）：
     keywords      {選項: [動詞…]}  說到就選這個選項，詞會被吃掉（「花了」→支出）
     item_keywords {選項: [名詞…]}  一樣選選項，但詞留給文字欄位（「午餐」→餐飲，項目也是「午餐」）
   內建詞表＋模型在 form 欄位寫的 "keywords"（先驗過：2–8 字、不是贅字、不跟別的選項撞詞，才收進 item_keywords）。
2. 一欄兩事拆開：「項目與金額」＋同表單另一個「金額」欄 → 「項目」；假資料／placeholder「午餐 120 元」→「午餐」
   （尾巴的數字要等於那一筆的金額才拿掉）。沒有金額欄就新增一個 number 欄，數字從原本的值拆出來。
3. 能從別欄推出來的欄位：
     Emoji ← 類別   derive {"from","map","default","editable":false}：表單不讓填，類別一選就帶入（required 改 false）
     收支類型 ← 類別 derive {"from","map","editable":true}：只是預設值，使用者可改；chat_home 確認句會念出來
4. 點子提到才加（PM：#2 在點子提到時要寫進 spec）：
     依值變色換 Emoji  card_grid／list 加 "tone":{"field","map":{值:"success"|"danger"}}、"icon":{"field"}
     門檻提醒         threshold_alert 元件：合計超過上限顯示 over_text；同時拿掉寫死的「已超支」狀態字
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 1. 選項同義詞
# (選項名稱 regex（整個選項比對）, 名詞 item_keywords, 動詞 keywords, emoji, 收入類？True／False／None＝不確定)
_OPTIONS = [
    (r"支出|花費|消費|開銷", [], ["花了", "花", "買了", "買", "付了", "付", "繳了", "繳", "刷卡"], "💸", False),
    (r"收入|進帳|入帳", ["薪水", "獎金", "紅包", "利息", "股息"], ["入帳", "進帳", "領了", "領到", "領", "賺了", "賺", "收到"], "💵", True),
    (r"餐飲|飲食|食物|餐費|伙食|吃飯|食", ["早餐", "午餐", "晚餐", "宵夜", "早午餐", "便當", "飲料", "咖啡", "奶茶", "手搖",
                                    "點心", "零食", "聚餐", "外送", "火鍋", "麵", "飯"], [], "🍔", False),
    (r"交通|車資|交通費|行", ["捷運", "公車", "高鐵", "台鐵", "火車", "計程車", "小黃", "客運", "加油", "油錢", "停車", "機票",
                         "悠遊卡", "Uber"], [], "🚆", False),
    (r"薪資|薪水|工資|薪酬", ["薪水", "薪資", "月薪", "獎金", "年終", "加班費", "打工", "兼職"], [], "💰", True),
    (r"購物|日用品?|生活用品|衣|服飾", ["衣服", "鞋子", "網購", "日用品", "衛生紙", "洗髮精", "包包"], [], "🛍️", False),
    (r"娛樂|休閒|樂", ["電影", "遊戲", "唱歌", "KTV", "演唱會", "旅遊", "門票"], [], "🎮", False),
    (r"醫療|醫藥|健康", ["看醫生", "掛號", "診所", "醫院", "藥局", "健保"], [], "💊", False),
    (r"居住|住房|房租|水電|帳單|生活費|住", ["房租", "水費", "電費", "瓦斯", "管理費", "網路費", "電話費"], [], "🏠", False),
    (r"教育|學習|進修|育", ["學費", "課本", "補習", "課程"], [], "📚", False),
    (r"投資|理財", ["股票", "基金", "定存"], [], "📈", None),
    (r"獎金|紅包|禮金", ["獎金", "紅包", "禮金"], [], "🎁", True),
    (r"其他|其它", [], [], "🧾", None),
]
DEFAULT_EMOJI = "🧾"
_STOP = {"我們", "你們", "一個", "這個", "那個", "今天", "明天", "昨天", "東西", "什麼", "多少", "可以", "需要", "記錄", "紀錄",
         "新增", "幫我", "我要", "想要", "一下", "金額", "價格", "類別", "分類", "項目"}
_WORD = re.compile(r"^[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9]{1,7}$")


def _entry(option: str):
    o = str(option or "").strip()
    return next((e for e in _OPTIONS if re.fullmatch(e[0], o)), None)


def is_income(option: str):
    """選項是收入類（True）、支出類（False），不確定 None。"""
    e = _entry(option)
    return e[4] if e else None


def emoji_for(option: str) -> str:
    e = _entry(option)
    return e[3] if e else ""


def option_words(f: dict) -> tuple[dict, dict]:
    """select 欄位 → (keywords, item_keywords)。內建詞表＋模型寫在欄位 "keywords" 的詞（驗過才收）；同一個詞對到兩個選項就都不收。"""
    opts = [str(o).strip() for o in f.get("options") or [] if str(o).strip()]
    label = str(f.get("label") or "")
    kw: dict[str, list[str]] = {}
    items: dict[str, list[str]] = {}
    for o in opts:
        e = _entry(o)
        if e:
            kw[o] = [w for w in e[2] if w != o]
            items[o] = [w for w in e[1] if w != o]
    given = f.get("keywords") if isinstance(f.get("keywords"), dict) else {}
    for o, words in given.items():
        o = str(o).strip()
        if o not in opts:
            continue
        for w in words if isinstance(words, list) else [words]:
            w = str(w).strip()
            if (not _WORD.match(w) or w in _STOP or w.isdigit() or w in opts or any(w in x or x in w for x in opts if x != o)
                    or (label and (w in label or label in w))):
                continue
            if w not in kw.get(o, []) + items.get(o, []):
                items.setdefault(o, []).append(w)
    owners: dict[str, set] = {}
    for d in (kw, items):
        for o, ws in d.items():
            for w in ws:
                owners.setdefault(w, set()).add(o)
    clash = {w for w, os in owners.items() if len(os) > 1}
    kw = {o: [w for w in ws if w not in clash] for o, ws in kw.items()}
    items = {o: [w for w in ws if w not in clash] for o, ws in items.items()}
    return {o: ws for o, ws in kw.items() if ws}, {o: ws for o, ws in items.items() if ws}


# ---------------------------------------------------------------- 2. 一欄兩事拆開
_JOIN = re.compile(r"^(.{1,8}?)\s*(?:與|和|及|跟|、|/|／|\+|＋|&)\s*(.{1,8})$")
_MONEY = re.compile(r"金額|價格|價錢|費用|花費|錢|價")
_CURRENCY = re.compile(r"\d\s*(?:元|塊|圓)|NT\$|\$\s*\d")
_TAIL_NUM = re.compile(r"\s*(?:NT\$|\$)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:元|塊錢|塊|圓)?\s*$")


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _tail(v) -> tuple[str, float] | None:
    """「午餐 120 元」→ ("午餐", 120.0)；前面沒有文字、或沒有數字 → None。"""
    if not isinstance(v, str):
        return None
    m = _TAIL_NUM.search(v)
    if not m or m.start() == 0:
        return None
    head = v[:m.start()].strip(" ，,:：-")
    n = _num(m.group(1))
    return (head, n) if head and n is not None else None


def _forms(pages) -> list[dict]:
    return [c for pg in pages for c in pg.components if c.get("type") == "form" and isinstance(c.get("fields"), list)]


def _fdict(form: dict) -> list[dict]:
    return [f for f in form["fields"] if isinstance(f, dict) and f.get("name")]


def _rows(data_model, col: str) -> list[dict]:
    m = data_model.get(col or "")
    return [r for r in (getattr(m, "rows", None) or []) if isinstance(r, dict)] if m is not None else []


def split_combined(pages, data_model) -> list[str]:
    """回傳改了什麼（給 why／測試看）。"""
    notes: list[str] = []
    pairs: set[tuple[str, str, str]] = set()                    # (collection, 文字欄位, 金額欄位)
    for form in _forms(pages):
        col = str(form.get("collection") or "")
        fields = _fdict(form)
        money = [f for f in fields if f.get("type") == "number" and _MONEY.search(f"{f.get('label', '')}{f.get('name', '')}")]
        for f in list(fields):
            if f.get("type") not in (None, "", "text"):
                continue
            label = str(f.get("label") or "")
            m = _JOIN.match(label)
            if m:
                a, b = m.group(1).strip(), m.group(2).strip()
                keep, other = (b, a) if _MONEY.search(a) and not _MONEY.search(b) else (a, b)
                if not _MONEY.search(other):
                    continue
                n = next((x for x in money if other in str(x.get("label") or "") or str(x.get("label") or "") in other), None) or \
                    (money[0] if money else None)
                if n is None:                                   # 沒有金額欄：新增一個
                    names = {x["name"] for x in fields}
                    name = next(x for x in ("amount", "price", "amount2", "amount_value") if x not in names)
                    t = _tail(str(f.get("placeholder") or ""))
                    n = {"name": name, "label": other, "type": "number", "required": bool(f.get("required"))}
                    if t:
                        n["placeholder"] = f"{t[1]:g}"
                    form["fields"].insert(form["fields"].index(f) + 1, n)
                    money.append(n)
                    notes.append(f"新增欄位「{other}」")
                f["label"] = keep
                notes.append(f"「{label}」拆成「{keep}」＋「{n['label']}」")
                pairs.add((col, f["name"], n["name"]))
            elif money:
                t = _tail(str(f.get("placeholder") or ""))
                vals = [_tail(r.get(f["name"])) for r in _rows(data_model, col)]
                if t or any(vals):
                    pairs.add((col, f["name"], money[0]["name"]))
    for col, tf, nf in pairs:                                     # 假資料：尾巴的數字等於那一筆的金額才拿掉
        for r in _rows(data_model, col):
            t = _tail(r.get(tf))
            if not t:
                continue
            have = _num(r.get(nf))
            if have is None:
                if not _CURRENCY.search(str(r.get(tf))):         # 新的金額欄只收有「元／塊／NT$」的數字（iPhone 15 不是 15 元）
                    continue
                r[nf] = int(t[1]) if t[1].is_integer() else t[1]
                r[tf] = t[0]
            elif have == t[1]:
                r[tf] = t[0]
        for form in _forms(pages):                                # 同一個集合的每張表單的 placeholder
            if str(form.get("collection") or "") != col:
                continue
            for f in _fdict(form):
                if f["name"] == tf and (t := _tail(str(f.get("placeholder") or ""))):
                    f["placeholder"] = t[0]
        for pg in pages:                                          # 拍照辨識帶入的示範值
            for c in pg.components:
                fills = c.get("fills") if c.get("type") == "photo_capture" else None
                if isinstance(fills, dict) and (t := _tail(fills.get(tf))) and _num(fills.get(nf)) == t[1]:
                    fills[tf] = t[0]
    return notes


# ---------------------------------------------------------------- 3. 從別欄推出來的欄位
_ICON_FIELD = re.compile(r"emoji|icon|圖示|圖標|表情|符號", re.I)
_CAT_FIELD = re.compile(r"類別|分類|種類|category|kind", re.I)


def _flow_options(options) -> tuple[str, str] | None:
    """收支類型這種 select：(收入選項, 支出選項)；不是就 None。"""
    inc = next((o for o in options if is_income(o) is True and _entry(o)[0].startswith("收入")), None)
    exp = next((o for o in options if is_income(o) is False and _entry(o)[0].startswith("支出")), None)
    return (inc, exp) if inc and exp else None


def derive_fields(pages, data_model) -> list[str]:
    notes: list[str] = []
    for form in _forms(pages):
        fields = _fdict(form)
        cat = next((f for f in fields if f.get("type") == "select" and f.get("options") and not _flow_options(f["options"])
                    and _CAT_FIELD.search(f"{f.get('label', '')} {f['name']}")), None)
        if cat is None:
            continue
        opts = [str(o) for o in cat["options"]]
        rows = _rows(data_model, str(form.get("collection") or ""))
        for f in fields:
            if f is cat or f.get("derive"):
                continue
            if f.get("type") in (None, "", "text") and _ICON_FIELD.search(f"{f.get('label', '')} {f['name']}"):
                mp: dict[str, str] = {}
                for r in rows:
                    c, e = r.get(cat["name"]), r.get(f["name"])
                    if c in opts and isinstance(e, str) and e.strip() and c not in mp:
                        mp[c] = e.strip()
                for o in opts:
                    mp.setdefault(o, emoji_for(o) or DEFAULT_EMOJI)
                f["derive"] = {"from": cat["name"], "map": mp, "default": DEFAULT_EMOJI, "editable": False}
                f["required"] = False
                f.pop("placeholder", None)
                for r in rows:
                    if r.get(cat["name"]) in mp and not str(r.get(f["name"]) or "").strip():
                        r[f["name"]] = mp[r[cat["name"]]]
                notes.append(f"「{f.get('label') or f['name']}」依「{cat.get('label') or cat['name']}」自動帶入")
            elif f.get("type") == "select" and (flow := _flow_options([str(o) for o in f.get("options") or []])):
                mp = {o: flow[0] if is_income(o) else flow[1] for o in opts if is_income(o) is not None}
                if mp:
                    f["derive"] = {"from": cat["name"], "map": mp, "editable": True}
                    notes.append(f"「{f.get('label') or f['name']}」依「{cat.get('label') or cat['name']}」給預設值")
    return notes


_EMOJI = re.compile("^(?:[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2190-\u21FF\u3297\u3299][\uFE0F\u200D\U0001F3FB-\U0001F3FF]*)+$")


def ac_emoji(pages, data_model, ac_texts: list[str] | None) -> list[str]:
    """PM 12/20（AI 工程師 lite 實測）：#0 的 AC 會把 Emoji 寫進「」（例「🍔」）。derive 對照表或示範資料沒有它 → 補進對照表：
    對到同一條 AC 提到的類別（「餐飲」、或項目「午餐」的同義詞），都沒提就對到內建 emoji 一樣的類別；那個類別原本用舊 emoji 的假資料一起換。"""
    notes: list[str] = []
    for t in ac_texts or []:
        for e in dict.fromkeys(q for q in re.findall(r"「([^「」]{1,8})」", t) if _EMOJI.match(q)):
            present = {str(v) for f in (x for form in _forms(pages) for x in _fdict(form)) if isinstance(f.get("derive"), dict)
                       for v in (f["derive"].get("map") or {}).values()}
            present |= {str(v) for m in data_model.values() for r in (getattr(m, "rows", None) or []) if isinstance(r, dict) for v in r.values()}
            if e in present:
                continue
            for form in _forms(pages):
                fields = _fdict(form)
                emo = next((f for f in fields if isinstance(f.get("derive"), dict) and f["derive"].get("editable") is False
                            and _ICON_FIELD.search(f"{f.get('label', '')} {f['name']}")), None)
                cat = next((f for f in fields if emo and f["name"] == emo["derive"].get("from")), None)
                if not emo or not cat:
                    continue
                opts = [str(o) for o in cat.get("options") or []]
                _, items = option_words(cat)
                opt = next((o for o in opts if o in t), None) or \
                    next((o for o in opts for w in items.get(o, []) if w in t), None) or \
                    next((o for o in opts if emoji_for(o) == e), None)
                if not opt:
                    continue
                mp = emo["derive"]["map"]
                old = mp.get(opt)
                mp[opt] = e
                for r in _rows(data_model, str(form.get("collection") or "")):
                    if r.get(cat["name"]) == opt and (r.get(emo["name"]) in (None, "", old)):
                        r[emo["name"]] = e
                notes.append(f"AC 的「{e}」補進 {emo.get('label') or emo['name']} 對照表（{opt}）")
                break
    return notes


def derived_hidden(f: dict) -> bool:
    """不讓使用者填的推導欄位（chat_home 不收、範例句不用講）。"""
    d = f.get("derive")
    return isinstance(d, dict) and d.get("editable") is False


# ---------------------------------------------------------------- 4. 依值變色換 Emoji、門檻提醒
_COLOR_ASK = re.compile(r"綠|紅|顏色|色彩|變色|上色|配色區分")
_ICON_ASK = re.compile(r"emoji|表情符號|圖示|小圖", re.I)
_LIMIT_ASK = re.compile(r"預算|超支|上限|門檻|額度|超出")
_POS = re.compile(r"^(收入|進帳|入帳|完成|已完成|通過|正常|成功|已付款|已付|有貨|達成|已還)$")
_NEG = re.compile(r"^(支出|花費|消費|開銷|逾期|未完成|失敗|缺貨|超支|異常|未付|未付款|過期)$")
_LIMIT_COL = re.compile(r"budget|limit|預算|上限|額度", re.I)
_OVER_Q = re.compile(r"「([^「」]{0,12}(?:超支|超過|超出)[^「」]{0,8})」")
_STATIC_OVER = re.compile(r"已超支|超支了|已超過預算|超出預算")


def _value_field(rows: list[dict]) -> tuple[str, list[str], list[str]] | None:
    """假資料裡值分成正／負兩類的欄位（收入／支出）→ (欄位, 正的值, 負的值)。"""
    keys = dict.fromkeys(k for r in rows for k in r)
    for k in keys:
        vals = {str(r.get(k)).strip() for r in rows if isinstance(r.get(k), str) and str(r.get(k)).strip()}
        if not vals:
            continue
        pos = sorted(v for v in vals if _POS.match(v))
        neg = sorted(v for v in vals if _NEG.match(v))
        if pos and neg and len(pos) + len(neg) == len(vals):
            return k, pos, neg
    return None


def _icon_key(rows: list[dict], forms: list[dict], col: str) -> str:
    for form in forms:
        if str(form.get("collection") or "") == col:
            for f in _fdict(form):
                if isinstance(f.get("derive"), dict) and _ICON_FIELD.search(f"{f.get('label', '')} {f['name']}"):
                    return f["name"]
    return next((k for k in dict.fromkeys(k for r in rows for k in r) if _ICON_FIELD.search(k)), "")


def _green(about: str, word: str) -> bool | None:
    """點子把這個值說成綠色（True）／紅色（False）；沒說 None。要有連接詞才算：「綠色當作收入」「收入用紅色」「收入金額以綠色顯示」
    （「綠色當作收入紅色的支出」的「收入紅色」沒有連接詞，不算收入是紅色）。"""
    sep = "[^，。,；;、]"
    def said(c):
        return re.search(rf"{c}色?(?:當作|當成|當|代表|表示|是|為|給|標示){sep}{{0,3}}{word}", about) or \
            re.search(rf"{word}{sep}{{0,4}}(?:用|是|為|以|顯示|呈現|標成|標示|改成){sep}{{0,2}}{c}", about)
    g, r = said("綠"), said("紅")
    if g and not r:
        return True
    if r and not g:
        return False
    return None


def tone_icon(pages, data_model, about: str) -> list[str]:
    color, icon = bool(_COLOR_ASK.search(about)), bool(_ICON_ASK.search(about))
    if not (color or icon):
        return []
    notes: list[str] = []
    forms = _forms(pages)
    for pg in pages:
        for c in pg.components:
            if c.get("type") not in ("card_grid", "list") or not c.get("collection"):
                continue
            rows = _rows(data_model, c["collection"])
            vf = _value_field(rows) if color else None
            if vf and "tone" not in c:
                k, pos, neg = vf
                mp = {}
                for v in pos + neg:
                    g = _green(about, v)
                    mp[v] = "success" if (g if g is not None else v in pos) else "danger"
                c["tone"] = {"field": k, "map": mp}
                notes.append(f"{c['collection']} 依「{k}」變色")
            key = _icon_key(rows, forms, c["collection"]) if icon else ""
            if key and "icon" not in c:
                c["icon"] = {"field": key}
                notes.append(f"{c['collection']} 顯示 {key}")
    return notes


_AC_LIMIT = re.compile(r"(?:預算|上限|額度)[^，。；]{0,12}?「?(\d[\d,]*)」?")
_AC_OVER = re.compile(r"超支|超過|超出")


def _ensure_over(data_model, comp: dict, ac_texts: list[str] | None) -> list[str]:
    """PM 12/20：驗收條件寫了預算數字又要看到超支 → 示範資料的合計要超過它，不夠就補一筆（照最大一筆支出改金額）。"""
    limit = next((_num(m) for t in ac_texts or [] if _AC_OVER.search(t) for m in _AC_LIMIT.findall(t)), None)
    rows = _rows(data_model, comp.get("collection", ""))
    key, where = comp.get("sum"), comp.get("where") or {}
    if not limit or not rows or not key:
        return []
    hit = [r for r in rows if all(str(r.get(k)) == str(v) for k, v in where.items()) and _num(r.get(key)) is not None]
    total = sum(_num(r[key]) for r in hit)
    if total > limit or not hit:
        return []
    base = max(hit, key=lambda r: _num(r[key]))
    need = limit - total
    amount = int(-(-(need + max(100, limit * 0.1)) // 100) * 100)        # 超過一點、湊整到百
    row = dict(base, **{key: amount})
    if "id" in base:
        row["id"] = max((int(r["id"]) for r in rows if str(r.get("id", "")).isdigit()), default=0) + 1
    data_model[comp["collection"]].rows.append(row)
    return [f"示範資料補一筆 {amount}：合計 {total:g}→{total + amount:g}，超過驗收寫的 {limit:g}"]


def threshold(pages, data_model, about: str, ac_texts: list[str] | None = None) -> list[str]:
    """點子提到預算／超支 → threshold_alert（首頁清單上方＋預算頁）；拿掉寫死的「已超支」狀態字。"""
    have = next((c for pg in pages for c in pg.components if c.get("type") == "threshold_alert"), None)
    if have is not None:
        return _ensure_over(data_model, have, ac_texts)
    if not _LIMIT_ASK.search(about):
        return []
    forms = _forms(pages)
    limit_form = next((f for f in forms if _LIMIT_COL.search(f"{f.get('collection', '')} {' '.join(str(x.get('label', '')) for x in _fdict(f))}")
                       and any(x.get("type") == "number" for x in _fdict(f))), None)
    if limit_form is None:
        return []
    lcol = str(limit_form.get("collection") or "")
    lfield = next(x["name"] for x in _fdict(limit_form) if x.get("type") == "number")
    main = None
    for form in forms:
        col = str(form.get("collection") or "")
        if col == lcol:
            continue
        num = next((x["name"] for x in _fdict(form) if x.get("type") == "number" and _MONEY.search(f"{x.get('label', '')}{x['name']}")), None)
        if num:
            main = (col, num)
            break
    if main is None:
        return []
    col, num = main
    rows = _rows(data_model, col)
    vf = _value_field(rows)
    quote = next((m for t in ac_texts or [] for m in _OVER_Q.findall(t)), "")
    comp = {"type": "threshold_alert", "label": "支出合計" if vf else "合計", "collection": col, "sum": num,
            "limit": {"collection": lcol, "field": lfield},
            "over_text": f"{quote or '已超支'}（超過 {{over}} 元）", "under_text": "還剩 {left} 元",
            "tone_over": "danger", "tone_under": "success"}
    if vf:
        comp["where"] = {vf[0]: vf[2][0]}
    placed = []
    for pg in pages:
        comps = pg.components
        if pg.route == "/":
            i = next((j for j, c in enumerate(comps) if c.get("type") in ("card_grid", "list") and c.get("collection") == col), None)
            if i is None:
                i = next((j for j, c in enumerate(comps) if c.get("type") not in ("navbar", "chat_home", "ai_result")), len(comps))
            comps.insert(i, dict(comp))
            placed.append(pg.route)
        elif any(c is limit_form for c in comps):
            comps.insert(comps.index(limit_form) + 1, dict(comp))
            placed.append(pg.route)
    # 寫死的狀態字（PM：門檻提醒做好就拿掉；之後不要再產生）
    for pg in pages:
        keep = []
        for c in pg.components:
            if c.get("type") == "text" and _STATIC_OVER.search(str(c.get("text") or "")):
                continue
            if c.get("type") == "form":
                c["fields"] = [f for f in c.get("fields") or [] if not (isinstance(f, dict) and f.get("type") in (None, "", "text")
                               and _STATIC_OVER.search(f"{f.get('placeholder', '')} {f.get('default', '')}"))]
                if _STATIC_OVER.search(str(c.get("default_status") or "")):
                    c["default_status"] = "使用中"               # 新資料的初始狀態不能是「已超支」（超不超支由 threshold_alert 算）
                msg = str(c.get("success_message") or "")
                if _STATIC_OVER.search(msg):
                    c["success_message"] = re.sub(r"[，,、；;]?[^，,、；;。]*(?:已超支|超支了|已超過預算|超出預算)[^，,、；;。]*", "", msg).strip("，,、；; ") or "已儲存"
            keep.append(c)
        pg.components = keep
    return ([f"門檻提醒放在 {'、'.join(placed)}"] + _ensure_over(data_model, comp, ac_texts)) if placed else []
