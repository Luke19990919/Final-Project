"""Item + amount written together in an AC (「午餐 120 元」) versus a POC that shows them in two columns (「午餐」 and 「NT$ 120」).

PM 2026-12-20: #1 judges by meaning (the same card shows the item and the amount → met, whatever the money format), and #0 writes
the two apart (清單出現項目「午餐」、金額 120). Pure functions, standard library only.

    amount_parts("午餐 120 元") -> ["午餐", "120"]      None when there is no amount with a currency mark, or nothing besides it
    has_number("NT$ 1,200", "1200") -> True            the number as a whole number (120 is not in 1200 or 12.05)
    parts_in(text, parts) -> bool                      every word literally + the amount by has_number
"""
from __future__ import annotations

import re
from typing import Optional

_CUR = r"(?:NT\$|NTD|US\$|\$|＄|新台幣|台幣)"
_UNIT = r"(?:元|塊錢|塊|圓)"
_AMOUNT = re.compile(rf"(?P<pre>{_CUR})?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>{_UNIT})?")
_SPLIT = re.compile(r"[\s，、,：:／/｜|]+")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_SENTENCE = re.compile(r"[？?！!。，；;]|嗎|呢|請")


def amount_parts(text: str) -> Optional[list[str]]:
    """「午餐 120 元」 → ["午餐", "120"]; 「NT$1,200 房租」 → ["房租", "1200"]. Only an amount with a currency mark (元／塊／NT$／$)
    counts, so 「共 3 筆」 or 「第 2 頁」 stay literal. Only a short label (≤ 2 words, ≤ 10 characters, no sentence punctuation) is an
    item: 「請問 250 元可以面交嗎？」 is a message, kept literal. None otherwise."""
    s = str(text or "")
    m = next((m for m in _AMOUNT.finditer(s) if m.group("pre") or m.group("unit")), None)
    if not m:
        return None
    words = [w for w in _SPLIT.split(s[:m.start()] + " " + s[m.end():]) if w]
    if not words or len(words) > 2 or len("".join(words)) > 10 or _SENTENCE.search("".join(words)):
        return None
    return words + [_THOUSANDS.sub("", m.group("num"))]


def has_number(text: str, num: str) -> bool:
    """num appears in text as a whole number (thousands commas ignored): 120 is in 「NT$ 120」 and 「120元」, not in 「1200」."""
    t = _THOUSANDS.sub("", str(text or ""))
    return bool(re.search(rf"(?<![\d.]){re.escape(str(num))}(?!\d|\.\d)", t))


def parts_in(text: str, parts: list[str]) -> bool:
    """Every part of amount_parts() in text: the words literally, the amount (the last part) as a whole number."""
    if not parts:
        return False
    *words, num = parts
    t = str(text or "")
    return all(w in t for w in words) and has_number(t, num)
