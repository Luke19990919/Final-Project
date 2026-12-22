"""One sentence → field values, for the POCs' voice / chat entries (PM 2026-12-21, prj_2445a4c8ad).

The user said 「幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃」 and the rule extractor (poc-runtime extract.js) answered
「我沒有從這句話抓到可以填的欄位」. The POC now sends the sentence to the backend (the architect's POST /api/poc/fill,
backend/app/poc_fill.py), which calls this module; rules stay as the fallback on the POC side.

    fill_fields(text, fields, today, lang, page=None, image=None) -> {"values": {id: value}, "records": [{id: value}, …], "heard": str}

  fields: [{id, label, type, options?, unit?, required?, hint?}]; type text|textarea|number|money|date|time|select|… .
  values: the one record (the first, when several were said); records: every record when the sentence holds 2–6, else [].
  Several records: several things said (「〈A〉80〈B〉120」), or one field that holds one value given several (four times, three
  days → one record each, the other values copied; split_record also splits a list the model returned).
  heard: one plain sentence of what was understood (「聽到：…」); never mentions a value that was thrown away.
  The architect's route does the rest: mock → off, the daily cap (IDEA2POC_POC_FILL_CAP), lite left < 100 → off, 8 s overall,
  unknown ids / empty values dropped, missing from required. Any exception here → source "off" and the POC uses its rules.

One lite call (tier default), complete(once=True): no waiting for the per-minute limit, 7 s in all. The only second try, on
the backup lite model with what is left of the 7 s: an overload (503) back within OVERLOAD_RETRY_S (3 s) (PM 12/22: 2 of 10
real calls were a 503 in 0.8 s), or the main model's day quota used up (the backup has its own; PM 478790f). A timeout, the
per-minute limit, a reply cut short or not JSON, a second failure: never tried again (the route answers off, the POC uses
its rules).
Claude (user 12/22: Haiku 5.5): the same call with effort "low" (see _effort); the backup after a quick 529 is Sonnet 5.6.
Usage: agent/tag "poc_fill" (the route sets the project context, so the batch's per-idea lite cap counts it).

A pasted screenshot or photo (PM 12/22; the architect's route passes image=(mime, bytes) only when there is one; text may be
empty): the same call on tier vision (lite, same quota, same 7 s and once rules), agent "poc_fill_img". The model also copies
out `seen`, the text it can really read on the image, word for word; every value must then be in the user's words or in `seen`
(the same checks as below, on text + seen), so a value that is on neither is dropped. Unreadable or unrelated image → nothing
filled, heard 「圖上看不清楚…」. Names, doses, amounts and dates are never guessed from a blurry image. The image bytes are
sent to the model only: never logged, never in the usage records or llm_raw (llm.py masks a data URL in error text).

Honesty (the model is told, and code checks every value; a value that fails is dropped, never repaired):
  text / textarea  the words the user said (normalised substring of the sentence), never the field's own label
  number / money   a number the sentence holds (三萬 → 30000, 一百二 → 120, 5萬8 → 58000), attached to the right kind of unit:
                   a money field does not take 「11月」's 11 or 「四次」's 4; a field with unit 「顆」 does not take 「一天」's 1
  date             a date the sentence names (今天／明天／下週三／12月5日／3/5), or a month it names (11月 → that month)
  time             HH:MM; a clock time the sentence says (八點半, 下午3點), or a time inside a period it names (早上, 三餐飯後,
                   睡前 …)
  select           one of the field's options, verbatim
Nothing is guessed: no default, no example, no 「usual」 value. A name field gets the thing's name only; a purpose or a reason is
not a name (「心臟病」 is not 藥名 → left out, the route lists it as missing, heard still says what was heard).
Pure standard library apart from the LLM wrapper; no idea-specific word in the prompt (test_poc_fill).
"""
from __future__ import annotations

import base64
import json
import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Callable, Optional

from .llm import LLMError, complete, extract_json, model_for

AGENT = TAG = "poc_fill"
AGENT_IMG = "poc_fill_img"       # the architect's usage name for a call with an image
CALL_TIMEOUT_S = 7.0             # the route gives up at 8 s
OVERLOAD_RETRY_S = 3.0           # a 503 back sooner than this gets one more try (backup lite), inside the same 7 s
MAX_RECORDS = 6
MAX_LIST = 6
MAX_TEXT = 200
NOTHING = "沒有聽到可以填的資料"
IMG_UNCLEAR = "圖上看不清楚，沒有填任何欄位"
IMG_NOTHING = "圖上沒有找到可以填的資料"
MAX_SEEN = 1500

SYSTEM = """你幫一個 App 的使用者，把他說（或打）的一句話填進畫面上的欄位。只輸出 JSON。

規則（最重要的是誠實）：
1. 只填這句話「明確說出」的資料。沒講到的欄位就不要放：不要猜、不要用常見值、不要用預設值、不要抄欄位說明或例子。
2. 文字欄位（text、textarea）：只能用使用者說的原字（可以只取其中一段），不改寫、不補字、不翻譯。
   名稱類欄位（〈東西〉名、名稱、品名…）只填東西本身的名字；使用者只說了用途、原因、症狀或類別（例如「〈用途〉要用的」），
   名稱就不要填，App 會再問他。
3. 數字欄位（number、money）：換成阿拉伯數字（三萬 → 30000、一百二 → 120、五萬八 → 58000），只填使用者說出的數字，不要自己加總或換算。
   月份、日期、時間、次數不是金額；欄位有 unit 時，只收那個單位的數字（unit 是「元」就不收「四次」的 4）。
4. 日期（date）：YYYY-MM-DD。今天是 {today}（星期{weekday}）。今天、明天、後天、下週三、12月5日 換成日期；只說月份就用那個月 1 號。
5. 時間（time）：HH:MM，24 小時制。口語換成常用時間：早上 08:00、中午 12:00、下午 3 點 15:00、晚上 8 點 20:00；
   三餐飯後 → 08:00、12:30、18:30；睡前 → 21:30。
6. 選項欄位（select）：值只能是 options 裡的其中一個，一字不差；對不上就不要填。
7. records 一筆資料一個物件，最多 6 筆；只有一筆就只放一個：
   - 講了好幾筆不同的資料（好幾樣東西，各有各的數字）→ 一樣一筆。
   - 一個欄位只能放一個值，卻講了好幾個（好幾個時間、好幾天）→ 每個值一筆，其他共用的欄位值複製到每一筆。
     例：「〈東西〉一天四次三餐飯後跟睡前」→ 4 筆，時間分別是 08:00、12:30、18:30、21:30，名稱每筆都是〈東西〉；
     「〈名字〉週一三五晚上」→ 3 筆，日期各一天。名稱沒講就每筆都不放名稱。
8. 欄位的 hint 是設計時寫的欄位說明（常附例子），用來判斷這個欄位要填什麼；例子只是說明，不是答案，不能抄。
9. heard：一句白話（≤40 字）告訴使用者你聽到什麼，只寫他說到的內容，沒填的欄位不要假裝有。
   例：「聽到：〈用途〉用的〈東西〉，一天 4 次（三餐飯後、睡前）」。{lang_rule}
10. 聽不懂、或這句話跟這些欄位無關：records 給 []，heard 寫「沒有聽到可以填的資料」。

輸出：{"records": [{"〈欄位 id〉": 值, ...}], "heard": "聽到：…"}"""

IMAGE_RULE = """

這次使用者還附了一張圖（截圖或照片）：
11. 先把圖上「看得清楚」的字照抄到 seen（原字、原數字，不翻譯、不整理、不補字；看不清楚的字就不要抄，不要猜）。
12. 欄位值只能來自使用者說的話或 seen 裡的字。名稱、數量、劑量、金額、日期、時間絕不能猜：糊掉、被切掉、看不清楚就不要填。
13. 圖看不清楚，或圖跟這些欄位無關：records 給 []，heard 寫「圖上看不清楚」或「圖上沒有可以填的資料」。
14. heard 用「看到：…」（有說話也有圖時用「聽到／看到：…」），只寫真的填進去的內容。

輸出：{"seen": "圖上看得清楚的字", "records": [{"〈欄位 id〉": 值, ...}], "heard": "看到：…"}"""

LANG_RULE = {"nan": "使用者講台語：heard 用台語口語的漢字寫（例「聽著：…」）。", "zh-TW": ""}
_WEEKDAY = "一二三四五六日"

# what the mock wrapper answers (LLM_MOCK=1; the route itself never calls in mock): tests replace it with a fake model
MOCK: Callable[[str, list[dict]], str] = lambda text, fields: json.dumps({"records": [], "heard": NOTHING}, ensure_ascii=False)


# ------------------------------------------------------------------ text helpers
_PUNCT = re.compile(r"[\s，。、,.：:；;！!？?「」『』\"'（）()［］\[\]【】…~～\-－—_/／|｜]+")


def _n(t: Any) -> str:
    return _PUNCT.sub("", unicodedata.normalize("NFKC", str(t if t is not None else ""))).lower()


def said(value: Any, text: str) -> bool:
    v = _n(value)
    return bool(v) and v in _n(text)


# ------------------------------------------------------------------ numbers
_CN_DIGIT = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNIT = {"十": 10, "百": 100, "千": 1000}
_NUM_TOKEN = re.compile(r"(?:\d[\d,]*(?:\.\d+)?|[零〇一二兩两三四五六七八九十百千萬万])(?:[\d零〇一二兩两三四五六七八九十百千萬万]|\.\d|,\d{3})*")
_PIECE = re.compile(r"\d+(?:\.\d+)?|[零〇一二兩两三四五六七八九十百千]")


def _small(s: str) -> Optional[float]:
    """Below 10 000: 「一百二」 120, 「兩千五」 2500, 「十二」 12, 「3千」 3000, 「八百零五」 805, 「58000」. None if not a number."""
    s = s.replace(",", "")
    if not s:
        return 0.0
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return float(s)
    pieces = _PIECE.findall(s)
    if "".join(pieces) != s:
        return None
    total, cur, last, zero = 0.0, None, None, False
    for p in pieces:
        if p in _CN_UNIT:
            total += (cur if cur is not None else 1) * _CN_UNIT[p]
            cur, last, zero = None, _CN_UNIT[p], False
        elif p in _CN_DIGIT:
            d = _CN_DIGIT[p]
            if d == 0:
                zero = True
            cur = d if cur is None or last is not None else cur * 10 + d
        else:
            cur = float(p)
    if cur is not None:                               # 「一百二」 = 120 (the digit after a unit is the next place), 「一百零二」 = 102
        total += cur * last / 10 if last and last >= 100 and cur < 10 and not zero else cur
    return total


def parse_number(s: str) -> Optional[float]:
    """「三萬」 30000, 「5萬8」 58000, 「五萬八千」 58000, 「1.5萬」 15000, 「一百二」 120, 「58,000」 58000. None if not a number."""
    s = str(s or "").strip().replace("万", "萬")
    if not s:
        return None
    if "萬" in s:
        left, right = s.split("萬", 1)
        lv = _small(left) if left else 1.0
        if lv is None:
            return None
        right = right.lstrip("零〇")
        if re.fullmatch(r"[\d一二兩两三四五六七八九]", right):   # 「五萬八」 = 58 000
            rv = (_CN_DIGIT.get(right) if right in _CN_DIGIT else float(right)) * 1000
        else:
            rv = _small(right) if right else 0.0
        return None if rv is None else lv * 10000 + rv
    return _small(s)


TIMEISH = ("月", "日", "號", "号", "點", "点", "時", "时", "分", "秒", "年", "歲", "岁", "週", "周", "星期", "禮拜", "礼拜", "天",
           "餐", "樓", "楼", "代", "輪", "期")
FREQ = ("次", "回", "遍", "趟")
MONEY = ("元", "塊", "块", "圓", "円", "$")
MEASURE = ("個", "个", "顆", "粒", "片", "包", "瓶", "杯", "碗", "份", "本", "張", "件", "人", "位", "隻", "台", "支", "盒", "條", "頁",
           "公斤", "斤", "克", "公克", "毫升", "cc", "公里", "小時", "分鐘", "罐", "袋", "箱", "雙", "把", "排", "錠", "劑", "匙", "滴")
_MONEY_LABEL = re.compile(r"金額|價|錢|費|薪|收入|支出|花了|花費|預算|成本|款|帳|money|price|amount", re.I)
_FREQ_LABEL = re.compile(r"次數|頻率|幾次")


def numbers_in(text: str) -> list[tuple[float, str]]:
    """(value, what follows it) for every number in the sentence; what follows is the next three characters (spaces skipped)."""
    out = []
    t = unicodedata.normalize("NFKC", str(text or ""))
    for m in _NUM_TOKEN.finditer(t):
        v = parse_number(m.group(0))
        if v is not None:
            out.append((v, t[m.end():].lstrip()[:3]))
    return out


def _units(f: dict) -> list[str]:
    return [u for u in re.split(r"[/、,，\s]+", str(f.get("unit") or "")) if u]


def _kind(f: dict) -> str:
    units = _units(f)
    if f.get("type") == "money" or any(u.startswith(MONEY) for u in units) or (not units and _MONEY_LABEL.search(str(f.get("label") or ""))):
        return "money"
    if any(u.startswith(FREQ) for u in units) or (not units and _FREQ_LABEL.search(str(f.get("label") or ""))):
        return "freq"
    return "plain"


def _unit_ok(after: str, f: dict) -> bool:
    """Is a number followed by `after` the right kind of number for field f?"""
    units, kind = _units(f), _kind(f)
    if units and any(after.startswith(u) for u in units):
        return True
    known = TIMEISH + FREQ + MONEY + MEASURE
    if not any(after.startswith(u) for u in known):
        return True                                   # bare (「薪水58000」, 「$120」): any kind takes it
    if kind == "money":
        return after.startswith(MONEY)
    if kind == "freq":
        return after.startswith(FREQ)
    return not units and after.startswith(MEASURE)    # a plain field without a unit: 「3個」 yes, 「11月」 「四次」 no


def _as_number(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"^(?:NT\$|NTD|US\$|\$|新台幣|台幣)|(?:元|塊錢|塊|圓)$", "", str(v or "").strip()).strip()
    return parse_number(s)


def clean_number(v: Any, f: dict, text: str) -> Optional[float | int]:
    x = _as_number(v)
    if x is None:
        return None
    if not any(abs(val - x) < 1e-9 and _unit_ok(after, f) for val, after in numbers_in(text)):
        return None
    return int(x) if float(x).is_integer() else x


# ------------------------------------------------------------------ dates
_CNN = r"(\d{1,4}|[零〇一二兩两三四五六七八九十]{1,3})"


def _int(s: str) -> Optional[int]:
    v = parse_number(s)
    return int(v) if v is not None and float(v).is_integer() else None


def _day(y: int, m: Optional[int], d: Optional[int]) -> Optional[date]:
    try:
        return date(y, m or 0, d or 0)
    except (TypeError, ValueError):
        return None


def dates_said(text: str, today: date) -> tuple[set[date], set[int]]:
    """(dates the sentence names, months it names without a day)."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    days: set[date] = set()
    months: set[int] = set()
    rel = {"大前天": -3, "前天": -2, "昨天": -1, "昨日": -1, "今天": 0, "今日": 0, "明天": 1, "明日": 1, "後天": 2, "大後天": 3}
    for w, k in rel.items():
        if w in t:
            days.add(today + timedelta(days=k))
    wd = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6, "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6}
    for m in re.finditer(r"(下下|下|上|這|本)?(?:個)?(?:週|周|星期|禮拜|拜)((?:[、,和跟及與]?[一二三四五六日天1-7](?![點点時时:：\d]))+)", t):
        monday = today - timedelta(days=today.weekday())
        shift = {"下下": 14, "下": 7, "上": -7}.get(m.group(1) or "", 0)
        for ch in re.sub(r"[、,和跟及與]", "", m.group(2)):        # 「週一三五」: three days
            base = monday + timedelta(days=wd[ch])
            days.add(base + timedelta(days=shift))
            if not m.group(1):                                  # 「週三」 alone: this week's or the next one
                days.add(base + timedelta(days=7))
    for m in re.finditer(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})", t):
        d = _day(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            days.add(d)
    for m in re.finditer(_CNN + r"\s*月\s*" + _CNN + r"\s*[日號号]?", t):
        mo, dd = _int(m.group(1)), _int(m.group(2))
        for y in (today.year - 1, today.year, today.year + 1):
            d = _day(y, mo, dd)
            if d:
                days.add(d)
    for m in re.finditer(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])", t):
        for y in (today.year - 1, today.year, today.year + 1):
            d = _day(y, int(m.group(1)), int(m.group(2)))
            if d:
                days.add(d)
    for m in re.finditer(r"(?<![月\d零〇一二兩两三四五六七八九十])" + _CNN + r"\s*[號号](?!碼)", t):
        dd = _int(m.group(1))
        for mo_shift in (0, 1):
            y, mo = today.year + (today.month + mo_shift - 1) // 12, (today.month + mo_shift - 1) % 12 + 1
            d = _day(y, mo, dd)
            if d:
                days.add(d)
    for m in re.finditer(_CNN + r"\s*月(?!\s*[\d零〇一二兩两三四五六七八九十])", t):
        mo = _int(m.group(1))
        if mo and 1 <= mo <= 12:
            months.add(mo)
    if re.search(r"下(?:個)?月", t):
        months.add(today.month % 12 + 1)
    if re.search(r"(?:這|本)(?:個)?月", t):
        months.add(today.month)
    return days, months


def clean_date(v: Any, text: str, today: date) -> Optional[str]:
    m = re.fullmatch(r"\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\s*", str(v or ""))
    d = _day(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    if not d:
        return None
    days, months = dates_said(text, today)
    if d in days or (d.month in months and abs(d.year - today.year) <= 1):
        return d.isoformat()
    return None


# ------------------------------------------------------------------ times
_CLOCK = re.compile(r"(凌晨|清晨|早上|早晨|上午|中午|下午|傍晚|晚上|夜晚|夜裡|半夜)?\s*(\d{1,2}|[零〇一二兩两三四五六七八九十]{1,3})\s*"
                    r"(?:[點点時时]|[:：])\s*(半|整|\d{1,2}|[零〇一二兩两三四五六七八九十]{1,3})?")
_WINDOWS = [  # (words in the sentence, the times they can mean, minutes from midnight)
    (r"凌晨|半夜|深夜", [(0, 6 * 60)]),
    (r"清晨|早上|早晨|上午|起床|早飯|早點|一早", [(5 * 60, 12 * 60)]),
    (r"中午|午飯|午間|中餐", [(11 * 60, 14 * 60)]),
    (r"下午|午後", [(12 * 60, 18 * 60)]),
    (r"傍晚|黃昏", [(16 * 60, 19 * 60 + 30)]),
    (r"晚上|晚間|晚飯|晚餐|夜晚|夜裡|晚點", [(17 * 60, 24 * 60)]),
    (r"睡前|睡覺|就寢|臨睡", [(20 * 60, 24 * 60), (0, 60)]),
    (r"三餐|每餐|飯前|飯後|餐前|餐後|吃飯", [(6 * 60, 10 * 60), (11 * 60, 14 * 60), (17 * 60, 21 * 60)]),
]


def _hm(v: Any) -> Optional[tuple[int, int]]:
    s = unicodedata.normalize("NFKC", str(v or "")).strip()
    m = re.fullmatch(r"(\d{1,2})\s*[:：]\s*(\d{2})(?::\d{2})?", s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        return (h % 24, mi) if h <= 24 and mi < 60 else None
    return None


def clocks_said(text: str) -> set[tuple[int, int]]:
    """Every clock time the sentence says, both readings of an hour without 上午／下午 (八點 → 08:00 and 20:00)."""
    out: set[tuple[int, int]] = set()
    t = unicodedata.normalize("NFKC", str(text or ""))
    for m in _CLOCK.finditer(t):
        h = _int(m.group(2))
        tail = m.group(3) or ""
        mi = 30 if tail == "半" else 0 if tail in ("", "整") else _int(tail)
        if h is None or mi is None or h > 24 or mi >= 60:
            continue
        out |= {(h % 24, mi), ((h + 12) % 24, mi)}
    return out


def clean_time(v: Any, text: str) -> Optional[str]:
    hm = _hm(v)
    if hm is None:
        return None
    t = unicodedata.normalize("NFKC", str(text or ""))
    ok = hm in clocks_said(t)
    if not ok:                                        # a period word with its own clock time (「下午三點」) means that time only
        rest, mins = _CLOCK.sub(" ", t), hm[0] * 60 + hm[1]
        ok = any(re.search(words, rest) and any(a <= mins <= b for a, b in spans) for words, spans in _WINDOWS)
    return f"{hm[0]:02d}:{hm[1]:02d}" if ok else None


# ------------------------------------------------------------------ one value, one record
def _option(v: Any, options: list) -> Optional[str]:
    opts = [str(o) for o in options or [] if str(o).strip()]
    return next((o for o in opts if _n(o) == _n(v)), None) if _n(v) else None


def _listed(v: Any) -> list:
    return [x for x in v if x not in (None, "")] if isinstance(v, list) else [v]


def clean_value(v: Any, f: dict, text: str, today: date) -> Any:
    """The value if the sentence backs it, else None (dropped, never repaired)."""
    if v is None or v == "" or v == []:
        return None
    typ = str(f.get("type") or "text").lower()
    if typ == "time":
        got = list(dict.fromkeys(x for x in (clean_time(x, text) for x in _listed(v)[:MAX_LIST]) if x))
        return (got[0] if len(got) == 1 else got) if got else None
    if typ in ("date", "datetime"):
        got = list(dict.fromkeys(x for x in (clean_date(str(x)[:10], text, today) for x in _listed(v)[:MAX_LIST]) if x))
        return (got[0] if len(got) == 1 else got) if got else None
    if typ in ("number", "money", "integer", "float", "range", "rating"):
        return clean_number(v, f, text) if not isinstance(v, list) else None
    if f.get("options"):
        got = list(dict.fromkeys(x for x in (_option(x, f["options"]) for x in _listed(v)) if x))
        multi = typ in ("multiselect", "tags", "checkboxes", "chips", "array")
        return (got if multi else got[0] if len(got) == 1 else None) if got else None
    if typ in ("checkbox", "boolean", "bool", "switch", "toggle"):
        return v if isinstance(v, bool) and said(f.get("label"), text) else None
    if typ in ("tel", "phone"):
        digits = re.sub(r"\D", "", str(v))
        return str(v).strip() if len(digits) >= 3 and digits in re.sub(r"\D", "", unicodedata.normalize("NFKC", text)) else None
    if typ in ("tags", "multiselect", "array", "chips"):
        got = [str(x).strip() for x in _listed(v) if isinstance(x, (str, int, float)) and said(x, text)]
        return got[:MAX_LIST] or None
    if isinstance(v, (list, dict, bool)):
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()[:MAX_TEXT]
    if not said(s, text) or _n(s) == _n(f.get("label")):          # the user's own words, and not just the field's name
        return None
    return s


def clean_record(raw: Any, fields: list[dict], text: str, today: date) -> tuple[dict, list[Any]]:
    """(kept values, dropped values) of one record the model gave; keys may be the field id or its label."""
    if not isinstance(raw, dict):
        return {}, []
    by_key = {}
    for f in fields:
        by_key.setdefault(str(f.get("id")), f)
    for f in fields:
        if f.get("label"):
            by_key.setdefault(str(f["label"]), f)
    kept: dict[str, Any] = {}
    dropped: list[Any] = []
    for k, v in raw.items():
        f = by_key.get(str(k))
        if f is None or f["id"] in kept:
            continue
        c = clean_value(v, f, text, today)
        if c is None:
            if v not in (None, "", []):
                dropped.append(v)
            continue
        kept[f["id"]] = c
    return kept, dropped


# ------------------------------------------------------------------ heard
def _show(v: Any) -> str:
    return "、".join(str(x) for x in v) if isinstance(v, list) else str(v)


def _rebuilt(records: list[dict], fields: list[dict]) -> str:
    if not records:
        return NOTHING
    label = {f["id"]: str(f.get("label") or f["id"]) for f in fields}
    parts = ["、".join(f"{label[k]} {_show(v)}" for k, v in r.items()) for r in records]
    return "聽到：" + "；".join(parts)


_UNITS = TIMEISH + FREQ + MONEY + MEASURE


def _same_unit(a: str, b: str) -> bool:
    ua = next((u for u in _UNITS if a.startswith(u)), "")
    ub = next((u for u in _UNITS if b.startswith(u)), "")
    return ua == ub


def clean_heard(heard: Any, records: list[dict], dropped: list[Any], fields: list[dict], text: str) -> str:
    """The model's sentence when it only repeats what was heard; otherwise one built from the kept values. A value code threw
    away, a number the sentence does not hold, or a quoted word nobody said → rebuilt."""
    h = re.sub(r"\s+", " ", str(heard or "")).strip()
    if not records:
        return NOTHING
    if not h or len(h) > 60:
        return _rebuilt(records, fields)
    kept = [x for r in records for v in r.values() for x in (v if isinstance(v, list) else [v])]
    nh = _n(h)
    words = [d for d in dropped if _as_number(d) is None]
    if any(_n(_show(d)) and _n(_show(d)) in nh and not any(_n(_show(d)) in _n(_show(k)) for k in kept) and not said(_show(d), text)
           for d in words):
        return _rebuilt(records, fields)
    kept_nums = set()
    for k in kept:
        x = _as_number(k)
        if x is not None:
            kept_nums.add(x)
        hm = _hm(k)
        if hm:
            kept_nums |= {float(hm[0]), float(hm[1]), float(hm[0] % 12)}
    sentence = numbers_in(text)
    for val, after in numbers_in(h):                  # 「一天 4 次」 ← 「四次」 yes; 「11 元」 ← 「11月」 no
        if val not in kept_nums and not any(val == sv and _same_unit(after, sa) for sv, sa in sentence):
            return _rebuilt(records, fields)
    for q in re.findall(r"「([^「」]+)」", h):
        if not said(q, text) and not any(_n(q) == _n(_show(k)) for k in kept):
            return _rebuilt(records, fields)
    return h


# ------------------------------------------------------------------ the call
_MULTI = ("multiselect", "tags", "checkboxes", "chips", "array")


def split_record(rec: dict, by_id: dict) -> list[dict]:
    """A field that holds one value but got several (four times, three days) → one record per value, the other values copied
    into each (PM 12/21, any idea: 「〈東西〉一天四次三餐飯後跟睡前」 → 4 records). Several such fields of the same length go
    together (zip), otherwise one after the other; at most MAX_RECORDS."""
    lists = [k for k, v in rec.items() if isinstance(v, list) and str((by_id.get(k) or {}).get("type") or "").lower() not in _MULTI]
    if not lists:
        return [rec]
    if len(lists) > 1 and len({len(rec[k]) for k in lists}) == 1:
        return [{**rec, **{k: rec[k][i] for k in lists}} for i in range(len(rec[lists[0]]))][:MAX_RECORDS]
    out = [dict(rec)]
    for k in lists:
        out = [{**r, k: x} for r in out for x in rec[k]][:MAX_RECORDS]
    return out


def _grounded(kept: dict, by_id: dict, text: str) -> bool:
    """A record holds at least one value taken from the sentence: words, a number, a date, a time — or an option it says."""
    for k, v in kept.items():
        f = by_id.get(k) or {}
        if f.get("options") or isinstance(v, bool):
            if any(said(x, text) for x in (v if isinstance(v, list) else [v]) if not isinstance(x, bool)):
                return True
            continue
        return True
    return False


def _today(s: str) -> date:
    try:
        return date.fromisoformat(str(s or "")[:10])
    except ValueError:
        return date.today()


def _field_list(fields: list[dict]) -> list[dict]:
    out = []
    for f in fields or []:
        if isinstance(f, dict) and str(f.get("id") or "").strip():
            out.append({k: f[k] for k in ("id", "label", "type", "options", "unit", "required", "hint") if f.get(k) not in (None, "", [])})
    return out


def prompt(text: str, fields: list[dict], today: date, lang: str, page: Optional[str], image_url: Optional[str] = None) -> list[dict]:
    system = (SYSTEM.replace("{today}", today.isoformat()).replace("{weekday}", _WEEKDAY[today.weekday()])
              .replace("{lang_rule}", LANG_RULE.get(lang, "")))
    user = {"text": text, "fields": fields}
    if page:
        user["page"] = page
    body = json.dumps(user, ensure_ascii=False)
    if not image_url:
        return [{"role": "system", "content": system}, {"role": "user", "content": body}]
    return [{"role": "system", "content": system + IMAGE_RULE},
            {"role": "user", "content": [{"type": "text", "text": body}, {"type": "image_url", "image_url": {"url": image_url}}]}]


def _data_url(image: Any) -> Optional[str]:
    """(mime, bytes) from the architect's route, or a data URL already → a data URL; anything else → None (no image)."""
    if isinstance(image, str) and image.startswith("data:image/"):
        return image
    if isinstance(image, (tuple, list)) and len(image) == 2 and isinstance(image[1], (bytes, bytearray)) and image[1]:
        mime = str(image[0] or "image/png")
        return f"data:{mime};base64," + base64.b64encode(bytes(image[1])).decode()
    return None


def _effort(tier: str) -> Optional[str]:
    """Claude: low effort (Haiku 5.5 thinks by default; 12/22 real calls took 1.4–5.3 s, mostly hidden thinking). Gemini: as before."""
    try:
        return "low" if model_for(tier).startswith("anthropic/") else None
    except LLMError:
        return None


def fill_fields(text: str, fields: list[dict], today: str, lang: str, page: Optional[str] = None, image: Any = None) -> dict:
    """See the module docstring. Raises LLMError (or any error of the call) when the model cannot be used: the route answers
    source "off" and the POC falls back to its rules. A sentence with nothing usable is not an error: empty values, NOTHING.
    image: (mime, bytes) or a data URL; None = no image (the call is exactly as before)."""
    fl = _field_list(fields)
    text = str(text or "").strip()
    url = _data_url(image)
    if not (text or url) or not fl:
        return {"values": {}, "records": [], "heard": NOTHING}
    day = _today(today)
    tier = "vision" if url else "default"
    reply = complete(prompt(text, fl, day, lang, page, url), tier=tier, agent=AGENT_IMG if url else AGENT,
                     tag=TAG, max_tokens=1800 if url else 1200, timeout=CALL_TIMEOUT_S, json_mode=True, once=True,
                     overload_retry_s=OVERLOAD_RETRY_S, mock_response=MOCK(text, fl), effort=_effort(tier))
    raw = extract_json(reply)
    if isinstance(raw, list):
        raw = {"records": raw}
    if not isinstance(raw, dict):
        raise LLMError("poc_fill: the reply is not a JSON object")
    seen = re.sub(r"\s+", " ", str(raw.get("seen") or "")).strip()[:MAX_SEEN] if url else ""
    said_text = text
    text = f"{text}\n{seen}".strip() if seen else text      # what the values may come from: the words, and what the image shows
    recs = raw.get("records")
    if not isinstance(recs, list):
        recs = [raw["values"]] if isinstance(raw.get("values"), dict) else []
    records: list[dict] = []
    dropped: list[Any] = []
    by_id = {f["id"]: f for f in fl}
    for r in recs[:MAX_RECORDS * 2]:
        kept, gone = clean_record(r, fl, text, day)
        dropped += gone
        if kept and not _grounded(kept, by_id, text):     # only options the sentence never says: an invented record
            dropped += list(kept.values())
            continue
        for one in split_record(kept, by_id) if kept else []:
            if one not in records:
                records.append(one)
    records = records[:MAX_RECORDS]
    heard = clean_heard(raw.get("heard"), records, dropped, fl, text)
    if url and not records:
        heard = IMG_NOTHING if seen else IMG_UNCLEAR      # nothing legible → say so; legible but nothing for these fields
    elif url and heard.startswith("聽到：") and not said_text:
        heard = "看到：" + heard[len("聽到："):]
    return {"values": dict(records[0]) if records else {}, "records": records if len(records) > 1 else [], "heard": heard}
