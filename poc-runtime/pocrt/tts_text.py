"""Text front-end for the Chinese TTS: numbers, dates, times, percentages and money -> how a person reads them.
The VITS lexicon only knows Chinese characters, so anything else would be silently dropped: clean() turns English words, letters, symbols
and 「標籤｜」 prefixes into Chinese (or removes them) before synthesis; prepare() reports readable=False only when nothing readable is left."""
from __future__ import annotations

import re

D = "零一二三四五六七八九"
UNITS = ["", "十", "百", "千"]
BIG = ["", "萬", "億", "兆"]
MEASURE = "個位人次天週周杯件張隻條本份台部顆塊"


def digits(s: str) -> str:
    return "".join(D[int(c)] for c in s if c.isdigit())


def _four(n: int) -> str:   # 0 < n < 10000 -> 一千零五
    out, zero = "", False
    for i in range(3, -1, -1):
        d = (n // 10 ** i) % 10
        if d == 0:
            zero = bool(out)
            continue
        if zero:
            out += "零"; zero = False
        out += D[d] + UNITS[i]
    return out


def cn_int(n: int) -> str:
    if n == 0:
        return "零"
    if n < 0:
        return "負" + cn_int(-n)
    parts, i = [], 0
    while n:
        parts.append(n % 10000); n //= 10000
    out = ""
    for i in range(len(parts) - 1, -1, -1):
        g = parts[i]
        if g == 0:
            continue
        seg = _four(g) + BIG[i]
        if out and (g < 1000 or (i + 1 < len(parts) and parts[i + 1] % 10 == 0 and False)):
            out += "零"
        out += seg
    if out.startswith("一十"):
        out = out[1:]
    return out


def _liang(s: str, after: str) -> str:
    """二 -> 兩 before 百千萬億 or a measure word (兩百、兩個)."""
    if s.startswith("二") and (after[:1] in MEASURE or (len(s) > 1 and s[1] in "百千萬億")):
        return "兩" + s[1:]
    return s


def _plain(s: str) -> str:
    """'3.5' -> 三點五; '12' -> 十二 (no measure-word handling)."""
    a, _, b = s.replace(",", "").partition(".")
    return cn_int(int(a)) + ("點" + digits(b) if b else "")


def _num(m: re.Match, text: str) -> str:
    s = m.group(0).replace(",", "")
    after = text[m.end():].lstrip()[:1]
    if "." in s:
        return _plain(s)
    if (s.startswith("0") and len(s) > 1) or len(s) > 12:
        return digits(s)                                   # phone numbers, codes, very long ids: digit by digit
    if len(s) == 4 and after == "年":
        return digits(s)
    return _liang(cn_int(int(s)), after)


def _clock(h: str, mi: str | None) -> str:
    hh = int(h)
    out = ("兩" if hh == 2 else cn_int(hh)) + "點"
    if mi is None:
        return out
    n = int(mi)
    return out + ("整" if n == 0 else ("零" + cn_int(n) if n < 10 else cn_int(n)) + "分")


def normalize(text: str) -> str:
    t = re.sub(r"(\d{4})[/\-.年](\d{1,2})[/\-.月](\d{1,2})[日號]?", lambda m: f"{digits(m[1])}年{cn_int(int(m[2]))}月{cn_int(int(m[3]))}日", text)
    t = re.sub(r"(\d{1,2})月(\d{1,2})[日號]", lambda m: f"{cn_int(int(m[1]))}月{cn_int(int(m[2]))}日", t)
    t = re.sub(r"(\d{4})年", lambda m: f"{digits(m[1])}年", t)
    t = re.sub(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", lambda m: _clock(m[1], m[2]), t)
    t = re.sub(r"(\d{1,2})點(\d{1,2})分?", lambda m: _clock(m[1], m[2]), t)
    t = re.sub(r"(\d{1,2})點", lambda m: _clock(m[1], None), t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*[%％]", lambda m: "百分之" + _plain(m[1]), t)
    t = re.sub(r"(?:NT\$|NTD|TWD|\$|＄)\s*(\d[\d,]*(?:\.\d+)?)", lambda m: m[1] + "元", t)
    return re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: _num(m, t), t)


# ── Latin letters and symbols: the model only knows Chinese characters, so they are turned into Chinese BEFORE synthesis ─────────────────
# Common words get their usual Chinese reading; any other run of letters is spelled out letter by letter (at most SPELL_MAX letters, longer
# ones are dropped: a long foreign word spelled out is noise). Symbols and 「標籤｜」 prefixes are not read. The screen text is untouched.
WORDS = {"ai": "人工智慧", "ok": "好", "okay": "好", "app": "應用程式", "apps": "應用程式", "line": "賴", "wifi": "無線網路", "wi-fi": "無線網路",
         "sms": "簡訊", "gps": "定位", "atm": "提款機", "id": "編號", "qr": "二維條碼", "bmi": "身體質量指數", "icu": "加護病房",
         "mg": "毫克", "ml": "毫升", "kg": "公斤", "g": "公克", "cm": "公分", "mm": "毫米", "km": "公里", "kcal": "大卡", "cc": "毫升",
         "email": "電子郵件", "e-mail": "電子郵件", "pdf": "文件檔", "usb": "隨身碟", "vs": "對", "etc": "等等", "faq": "常見問題"}
LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", ["欸", "比", "西", "迪", "伊", "艾福", "吉", "艾去", "愛", "傑", "開", "艾爾", "艾姆", "恩", "歐", "屁",
                                                  "丘", "阿", "艾斯", "提", "優", "威", "達布留", "艾克斯", "歪", "賊"]))
SPELL_MAX = 8
_SYMBOLS = "•·▪■□◆◇▶►◀◄→←↑↓✓✔✗✘✕★☆※〜~＊*#＃^_=＝+＋<>＜＞{}[]「」『』《》〈〉【】"


def _word(m: re.Match) -> str:
    w = m.group(0)
    k = w.lower()
    if k in WORDS:
        return WORDS[k]
    if len(w) > SPELL_MAX:
        return ""
    return "".join(LETTERS.get(c.upper(), "") for c in w if c.isalpha())


def clean(text: str) -> str:
    """Turn everything the model cannot read into something it can: label prefix, symbols, emoji, English words and letters."""
    t = re.sub(r"^\s*[^。！？!?，,、\n｜|]{1,12}[｜|]\s*", "", text)                 # 「AI 模擬｜」「提醒：」-style label before the first bar: not read
    t = re.sub(r"[｜|]", "，", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]", "", t)        # emoji and dingbats
    t = re.sub("[" + re.escape(_SYMBOLS) + "]", " ", t)
    t = re.sub(r"[A-Za-z]+(?:-[A-Za-z]+)*", _word, t)
    return re.sub(r"[，、]\s*(?=[，、。！？])", "", t)                             # a bar next to a comma must not make 「，，」


def prepare(text: str) -> tuple[str, bool]:
    """(spoken text, readable). Latin letters, symbols and label prefixes are converted first (clean()), so the Chinese voice (聯發科) can always
    read the sentence; readable=False only when nothing readable is left (the caller then says why and uses the browser voice as a last resort)."""
    n = re.sub(r"\s+", " ", normalize(clean(text))).strip()
    n = re.sub(r"(?<=[\u3000-\u9fff，。！？、：；])\s+|\s+(?=[\u3000-\u9fff，。！？、：；])", "", n)      # no stray spaces between Chinese characters
    n = re.sub(r"^[，、：；\s]+", "", n)
    return n, re.search(r"[\u4e00-\u9fff]", n) is not None and re.search(r"[A-Za-z]", n) is None
