"""Text front-end for the Chinese TTS: numbers, dates, times, percentages and money -> how a person reads them.
The VITS lexicon only knows Chinese characters, so anything else would be silently dropped; Latin letters can't be read at all
(has_latin tells the caller to leave that reply to the browser voice instead of producing a broken sentence)."""
from __future__ import annotations

import re

D = "零一二三四五六七八九"
UNITS = ["", "十", "百", "千"]
BIG = ["", "萬", "億", "兆"]
MEASURE = "個位人次天週周杯件張隻條本份台部顆塊"


def digits(s: str) -> str:
    return "".join(D[int(c)] for c in s if c.isdigit())


def _four(n: int, lead_zero_ok: bool = False) -> str:   # 0 < n < 10000 -> 一千零五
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


def has_latin(text: str) -> bool:
    """True if any Latin letter remains after normalising (the model cannot pronounce it)."""
    return re.search(r"[A-Za-z]", normalize(text)) is not None


def prepare(text: str) -> tuple[str, bool]:
    """(spoken text, readable). readable=False when Latin letters remain: speak the whole reply with the browser voice instead."""
    n = re.sub(r"\s+", " ", normalize(text)).strip()
    n = re.sub(r"(?<=[\u3000-\u9fff，。！？、：；])\s+|\s+(?=[\u3000-\u9fff，。！？、：；])", "", n)      # no stray spaces between Chinese characters
    return n, re.search(r"[A-Za-z]", n) is None
