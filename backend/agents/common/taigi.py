"""台語漢字 → 白話字 (POJ) for the Meta MMS-TTS nan voice, and the 道地 check for UIUX's text_nan (PM 12/20, P2; target 12/22).

Only the standard library and taibun: Dev B's TTS CLI loads this FILE by path inside the TTS venv (vits_cli --converter), and the
backend imports it as backend.agents.common.taigi. Every function is pure (same input → same output) apart from the ⁿ setting.

    AVAILABLE              False when taibun is not installed: check() returns None (skip the check), the others raise TaigiUnavailable
    check(text) -> (leftover, mandarin) | None                                                  — UIUX, design time
        leftover   what the voice cannot say: Han characters the converter has no reading for (吃、嗎…) and Latin words (Hello、AI)
        mandarin   Mandarin-only words to write the Taigi way (今天、下午、您…; suggest(word) gives the Taigi way)
        Both empty → fine. Arabic digits and times (「8點」「130」「08:00」「36.5度」) are fine: they are read in Taigi here.
    to_poj(text) -> {"poj": str, "leftover": list[str]}                                          — Dev B, build time
        poj        lowercase POJ the MMS vocabulary can say (tone marks, o͘, numbers read out, ⁿ per setting); "," / "." kept
                   between phrases. leftover = check()'s two lists together: non-empty → do not pre-record that sentence.
    to_mms(text) -> {"text", "segments": [{"text", "pause"}], "poj", "unconverted", "mandarin"}  — the details
    hints(text) -> [(word, better)]  optional style suggestions (按時→準時, 食藥→食藥仔); never block anything
    leftover(text) -> list[str]   the pre-record gate for ANY engine (= to_poj's leftover): empty → may pre-record
    cache_key(text_nan, engine, version) -> str   sha1 key of a pre-recorded file: text_nan (NFC, spaces collapsed) + engine +
                   version; e.g. cache_key(t, "guahang", "c436620d…:learned:seed1"). Any change of the three → a new key.

Engine (PM 12/20): Guā-hâng TTS reads text_nan itself (its own front end does Han → Tâi-lô, numbers, tone sandhi), so it gets
the ORIGINAL text_nan; the POJ path (to_poj / to_mms) is for the optional MMS nan engine. leftover() gates both.
        segments   split at punctuation with the silence (s) to put after each, for piecewise synthesis; poj = readable (keeps ⁿ)

ⁿ: MMS has no ⁿ. nasal="nn" writes it as nn, "drop" removes it; default TAIGI_NASAL or DEFAULT_NASAL (the PM picks after the user
compares tts/out/taigi_mms_10_drop.wav and taigi_mms_10_nn.wav).
Pipeline: numbers → Taigi readings (rules below) · the rest → taibun Tokeniser → per word OVERRIDES or taibun
Converter(system="POJ", sandhi="none"): MMS learned tone sandhi from its recordings, so it gets citation tones.
Accuracy (tts/conv_eval.py, 10 elder-care sentences): 3.9% of syllables wrong before OVERRIDES; all 4 were polyphones, now fixed.
Sources: taibun (MIT, github.com/andreihar/taibun); its dictionary data come from ChhoeTaigi (台華線頂對照典, iTaigi).
"""
from __future__ import annotations

import hashlib
import os
import re
import unicodedata
from typing import Callable, Iterable, Optional

try:                                                   # pure Python, 1.3 MB (backend/pyproject.toml); optional by design
    from taibun import Converter as _Converter, Tokeniser as _Tokeniser
    AVAILABLE = True
except Exception:                                      # noqa: BLE001  — the backend must start without it
    _Converter = _Tokeniser = None
    AVAILABLE = False
try:
    from taibun.taibun import word_dict as _WORDS      # taibun's word list (ChhoeTaigi data): is a name a real dictionary word?
except Exception:                                      # noqa: BLE001
    _WORDS = {}

DEFAULT_NASAL = "nn"


class TaigiUnavailable(RuntimeError):
    """taibun is not installed in this Python."""


# ------------------------------------------------------------------ word-level fixes
# polyphones taibun reads the literary way in elder-care sentences; whole tokens only (提醒、加油 keep taibun's reading)
OVERRIDES: dict[str, str] = {
    "紮": "chah",          # 紮雨傘 (carry), not chat
    "加": "ke",            # 加穿一領衫 (more), not ka
    "提": "the̍h",          # 去病院提藥 (take), not thê
    "濟": "chē",           # 賰無濟 (many), not chè
    "莫": "mài",           # 莫煩惱、莫插 (do not; 教育部推薦用字), not bo̍k
    "穤": "bái",           # 袂穤 (not bad): taibun has no reading
    "阿": "a",             # 阿英、阿伯 (name prefix), not o
    "才": "chiah",         # 等雨停才來去 (only then), not châi
}
# words the tokeniser splits wrongly or does not know; matched in the text BEFORE tokenising (早起去 → 早起｜去, not 早｜起去)
PHRASES: dict[str, str] = {
    "早起": "chá-khí",
    "阿嬤": "a-má",
    "阿媽": "a-má",
}
# Names (medicines…) with a SOURCED Taigi reading only — never made up. A name not here, not in the engine's lexicon and not in
# taibun's word list is read as written (character by character) and listed in prepare()["as_is"] for a person to listen to.
PROPER: dict[str, tuple[str, str]] = {               # word → (POJ, source)
    "維他命": ("bî-tá-mín", "ChhoeTaigi 台華線頂對照典 #3177（同典 #3179 bî-tha-mín；iTaigi bi-tá-bín）"),
}
_PHRASE_POJ = {**PHRASES, **{w: r for w, (r, _src) in PROPER.items()}}
_PHRASE_RE = re.compile("|".join(sorted(map(re.escape, _PHRASE_POJ), key=len, reverse=True)))

# Mandarin-only words in a Taigi sentence. High precision: words that are also good Taigi (醫院、可以、其他、所在…) are excluded.
MANDARIN: list[tuple[str, str, str]] = [            # (regex, the word as reported, the Taigi way)
    (r"吃藥(?!仔)", "吃藥", "食藥仔"), (r"吃", "吃", "食"), (r"喝", "喝", "啉"), (r"很", "很", "真"), (r"您", "您", "你"),
    (r"今天", "今天", "今仔日"), (r"明天", "明天", "明仔載"), (r"昨天", "昨天", "昨昏"), (r"每天", "每天", "逐工"),
    (r"為什麼", "為什麼", "為啥物"), (r"什麼", "什麼", "啥物"), (r"怎麼", "怎麼", "按怎"), (r"這樣", "這樣", "按呢"),
    (r"早上", "早上", "早起"), (r"上午", "上午", "早起／頂晡"), (r"下午", "下午", "下晡"), (r"晚上", "晚上", "暗時"),
    (r"我們", "我們", "阮／咱"), (r"你們", "你們", "恁"), (r"他們", "他們", "𪜶"), (r"(?<!其)[他她]", "他", "伊"),
    (r"沒有", "沒有", "無"), (r"沒", "沒", "無"), (r"還沒", "還沒", "猶未"), (r"還有", "還有", "閣有"), (r"還要", "還要", "閣愛"),
    (r"不要", "不要", "莫／毋通"), (r"不是", "不是", "毋是"), (r"不會", "不會", "袂"), (r"不能", "不能", "袂使"), (r"不用", "不用", "免"),
    (r"都是", "都是", "攏是"), (r"知道", "知道", "知影"), (r"現在", "現在", "這馬"), (r"東西", "東西", "物件"),
    (r"衣服", "衣服", "衫"), (r"兒子", "兒子", "後生"), (r"女兒", "女兒", "查某囝"), (r"家裡", "家裡", "厝內"),
    (r"漂亮", "漂亮", "媠"), (r"喜歡", "喜歡", "佮意"), (r"一起", "一起", "做伙"), (r"睡覺", "睡覺", "睏"),
    (r"這裡", "這裡", "遮"), (r"那裡", "那裡", "遐"), (r"哪裡", "哪裡", "佗位"), (r"謝謝", "謝謝", "多謝"),
    (r"記得要", "記得要", "愛會記得"), (r"(?<!小)說(?!明)", "說", "講"), (r"跟", "跟", "佮"), (r"給", "給", "予"),
    (r"(?<![重需主緊])要(?!緊)", "要", "愛／欲"), (r"(?<![現自存實所])在", "在", "佇"),
    (r"嗎", "嗎", "無／未（句尾，例：好無？食藥矣未？）"), (r"了(?=[。！？!?，,、\s]|$|嗎)", "了", "矣（句尾）"),
]
_SUGGEST = {w: s for _p, w, s in MANDARIN}

# Style: good Taigi, but another way reads more naturally aloud (the user's listening test, 12/20: 「記得準時食藥仔喔」 over
# 「記得按時食藥」, whose final 藥 sounded cut off). NOT Mandarin: never counted by check()/leftover(), never blocks pre-recording.
_MED_COMPOUND = "仔房局水膏丸粉單袋包品廠店頭材"
STYLE: list[tuple[str, str]] = [                    # (regex, how to rewrite the match: "+仔" appends 仔, else the replacement)
    (r"按時", "準時"),                                                    # 按時 àn-sî is Taigi too; 準時 is what the user picked
    (rf"[食提買領抾拆]藥(?![{_MED_COMPOUND}])", "+仔"),                  # 食藥 → 食藥仔, 提藥 → 提藥仔
    (rf"(?<![\u3400-\u9fff])藥(?![{_MED_COMPOUND}])", "+仔"),           # 藥 on its own (藥賰無濟) → 藥仔; 血壓藥 stays
]
_SUGGEST.update({"按時": "準時", "食藥": "食藥仔", "提藥": "提藥仔", "藥": "藥仔（藥單獨當名詞時；血壓藥、感冒藥這類複合詞不用改）"})

# ------------------------------------------------------------------ the MMS nan vocabulary (tokens.txt, lowercase) and punctuation
_VOCAB = set("h-intkgacsloêeâóōpūíāáuīmbàèòìôúùîējûéǹń'ḿ ") | {"\u030d", "\u0358", "\u0304", "\u0302"}
_PAUSE_SHORT = "，、,；;：:"
_PAUSE_LONG = "。！？!?…"
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003134f]")
_LATIN = re.compile(r"[A-Za-z][A-Za-z'’.]*")
_FULLWIDTH = str.maketrans("０１２３４５６７８９：．％，", "0123456789:.%,")

# ------------------------------------------------------------------ numbers (POJ, citation tones)
_Q = {1: "chi̍t", 2: "nn̄g", 3: "saⁿ", 4: "sì", 5: "gō͘", 6: "la̍k", 7: "chhit", 8: "peh", 9: "káu"}   # counting: 一粒、2擺、2點
_C = {1: "it", 2: "jī", 3: "saⁿ", 4: "sì", 5: "gō͘", 6: "la̍k", 7: "chhit", 8: "peh", 9: "káu"}      # inside a number, dates: 十一、12月
_D = {0: "khòng", **_C}                                                                                # digit by digit
_NUM = re.compile(r"(?P<time>(?P<h>\d{1,2}):(?P<m>\d{2}))|(?P<year>\d{4})(?=年)|(?P<pct>\d+(?:\.\d+)?)%|(?P<dec>\d+\.\d+)|(?P<int>\d+)")
_ORDINAL_AFTER = "月號日樓"


def _under_10000(n: int, inner: bool) -> list[str]:
    th, r = divmod(n, 1000)
    h, r = divmod(r, 100)
    t, u = divmod(r, 10)
    out: list[str] = []
    if th:
        out.append(f"{_Q[th]}-chheng")
    if h:
        out.append(f"{_Q[h]}-pah")
    elif th and (t or u):
        out.append("khòng")
    if t:
        out.append("cha̍p" if t == 1 and (not out or out[-1] == "khòng") else f"{_C[t]}-cha̍p")
    elif u and h:
        out.append("khòng")
    if u:
        out.append(_C[u] if (out or inner) else _Q[u])
    return out


def read_int(n: int, ordinal: bool = False) -> str:
    """Taigi reading of 0…99,999,999: 2 → nn̄g (ordinal/date: jī), 12 → cha̍p jī, 130 → chi̍t-pah saⁿ-cha̍p, 1001 → chi̍t-chheng
    khòng it. Larger: digit by digit."""
    if n == 0:
        return "khòng"
    if n >= 100_000_000:
        return " ".join(_D[int(d)] for d in str(n))
    wan, rest = divmod(n, 10000)
    parts = (_under_10000(wan, ordinal) + ["bān"]) if wan else []
    if wan and rest and rest < 1000:
        parts.append("khòng")
    if rest:
        parts += _under_10000(rest, ordinal or bool(wan))
    return " ".join(parts)


def _decimal(s: str) -> str:
    whole, _, frac = s.partition(".")
    return read_int(int(whole)) + (" tiám " + " ".join(_D[int(d)] for d in frac) if frac else "")


def read_number(m: re.Match) -> str:
    if m.group("time"):
        h, mi = int(m.group("h")), int(m.group("m"))
        # H:MM with minutes is read with hun: 8:05 peh tiám khòng gō͘ hun, 8:15 … cha̍p-gō͘ hun; :30 poàⁿ, :00 nothing.
        # A native-speaking elder asked for the hun (PM 2026-12-20); Guā-hâng's own G3 drops it, so prepare() feeds it Han.
        tail = "" if mi == 0 else " poàⁿ" if mi == 30 else f" khòng {_D[mi]} hun" if mi < 10 else f" {read_int(mi)} hun"
        return f"{read_int(h)} tiám{tail}"
    if m.group("year"):
        return " ".join(_D[int(d)] for d in m.group("year"))
    if m.group("pct"):
        return "pah-hun-chi " + _decimal(m.group("pct"))
    if m.group("dec"):
        return _decimal(m.group("dec"))
    s = m.group("int")
    if len(s) > 1 and s.startswith("0"):                       # 0912…, 007: digit by digit
        return " ".join(_D[int(d)] for d in s)
    before, after = m.string[m.start() - 1:m.start()], m.string[m.end():m.end() + 1]
    return read_int(int(s), ordinal=before == "第" or (after != "" and after in _ORDINAL_AFTER))


def _money(text: str) -> str:
    """Money in Taigi is 箍 (kho͘): NT$150 / $150 / 150元 → 150箍 (Guā-hâng reads these as N khoo too)."""
    text = re.sub(r"(?:NT\$|\$)\s?(\d+(?:\.\d+)?)", r"\1箍", text)
    return re.sub(r"(?<=\d)元", "箍", text)


# ------------------------------------------------------------------ numbers as Taigi Han (to_han): the same rules as the POJ above
_HQ = {1: "一", 2: "兩", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九"}   # counting: 兩粒、兩點、兩百
_HC = {**_HQ, 2: "二"}                                                                    # inside a number / dates: 十二、二樓
_HD = {0: "空", **_HC}                                                                    # digit by digit: 空九一二


def _han_under_10000(n: int, inner: bool) -> list[str]:
    th, r = divmod(n, 1000)
    h, r = divmod(r, 100)
    t, u = divmod(r, 10)
    out: list[str] = []
    if th:
        out.append(_HQ[th] + "千")
    if h:
        out.append(_HQ[h] + "百")
    elif th and (t or u):
        out.append("空")
    if t:
        out.append("十" if t == 1 and (not out or out[-1] == "空") else _HC[t] + "十")
    elif u and h:
        out.append("空")
    if u:
        out.append(_HC[u] if (out or inner) else _HQ[u])
    return out


def han_int(n: int, ordinal: bool = False) -> str:
    """read_int() written in Han: 2 → 兩 (ordinal / date: 二), 12 → 十二, 130 → 一百三十, 1001 → 一千空一, 25000 → 兩萬五千."""
    if n == 0:
        return "空"
    if n >= 100_000_000:
        return "".join(_HD[int(d)] for d in str(n))
    wan, rest = divmod(n, 10000)
    parts = (_han_under_10000(wan, ordinal) + ["萬"]) if wan else []
    if wan and rest and rest < 1000:
        parts.append("空")
    if rest:
        parts += _han_under_10000(rest, ordinal or bool(wan))
    return "".join(parts)


def _han_decimal(s: str) -> str:
    whole, _, frac = s.partition(".")
    return han_int(int(whole)) + ("點" + "".join(_HD[int(d)] for d in frac) if frac else "")


def han_number(m: re.Match) -> str:
    """read_number() written in Han: 8:00 → 八點, 8:30 → 八點半, 8:05 → 八點空五分, 20:15 → 二十點十五分, 36.5 → 三十六點五,
    50% → 百分之五十, 2026(年) → 二空二六, 0912 → 空九一二, 第2 / 2樓 / 12月 → 二 / 二 / 十二."""
    if m.group("time"):
        h, mi = int(m.group("h")), int(m.group("m"))
        return _han_clock(h, mi)
    if m.group("year"):
        return "".join(_HD[int(d)] for d in m.group("year"))
    if m.group("pct"):
        return "百分之" + _han_decimal(m.group("pct"))
    if m.group("dec"):
        return _han_decimal(m.group("dec"))
    s = m.group("int")
    if len(s) > 1 and s.startswith("0"):
        return "".join(_HD[int(d)] for d in s)
    before, after = m.string[m.start() - 1:m.start()], m.string[m.end():m.end() + 1]
    return han_int(int(s), ordinal=before == "第" or (after != "" and after in _ORDINAL_AFTER))


def _han_clock(h: int, mi: int) -> str:
    """= the POJ rule in read_number(): 八點 / 八點半 / 八點空五分 / 八點十五分 (the elder's 分, PM 2026-12-20)."""
    return f"{han_int(h)}點" + ("" if mi == 0 else "半" if mi == 30 else f"空{_HD[mi]}分" if mi < 10 else f"{han_int(mi)}分")


_CLOCK = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?![\d:])")


def han_times(text: str) -> str:
    """Only the clock times written as Han (08:05 → 八點空五分, 8:30 → 八點半, 8:00 → 八點), everything else as written.
    For Guā-hâng: its G3 reads 08:05 as 八點空五 (no 分); written in Han it reads 八點空五分 (checked: khong3 goo7 hun1)."""
    t = unicodedata.normalize("NFC", str(text or ""))
    t = re.sub(r"[０-９]+[：:][０-９]+", lambda m: m.group(0).translate(_FW_DIGITS).replace("：", ":"), t)
    return _CLOCK.sub(lambda m: _han_clock(int(m.group(1)), int(m.group(2))), t)


_FW_DIGITS = str.maketrans("０１２３４５６７８９％", "0123456789%")


def _digits(text: str) -> str:
    """Full-width digits → ASCII and 1,000 → 1000, touching nothing else (the sentence's own punctuation stays as written)."""
    text = unicodedata.normalize("NFC", str(text or "")).translate(_FW_DIGITS)
    text = re.sub(r"(?<=\d)[：:](?=\d{2})", ":", re.sub(r"(?<=\d)．(?=\d)", ".", text))
    return _money(re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text))


def han_numbers(text: str) -> list[tuple[str, str]]:
    """[(number as written, its Taigi reading in Han)] in order, e.g. [("8:30", "八點半"), ("2", "兩")]. No taibun needed."""
    t = _digits(text)
    return [(m.group(0), han_number(m)) for m in _NUM.finditer(t)]


def to_han(text: str) -> str:
    """The text with every number / time / money written as its Taigi reading in Han (八點半、兩粒、一百五十箍); the rest unchanged.
    For engines without a number front end. Guā-hâng needs only the times (han_times(); it reads the other numbers itself)."""
    return _NUM.sub(han_number, _digits(text))


# ------------------------------------------------------------------ conversion
_conv = _tok = None


def _tools():
    global _conv, _tok
    if not AVAILABLE:
        raise TaigiUnavailable("taibun is not installed (pip install taibun)")
    if _conv is None:
        _conv = _Converter(system="POJ", sandhi="none", punctuation="none")
        _tok = _Tokeniser()
    return _conv, _tok


def _pieces(text: str) -> list[tuple[str, str]]:
    """(source, POJ) in order. Numbers are read by the rules above, the rest by taibun word by word."""
    conv, tok = _tools()
    text = unicodedata.normalize("NFC", str(text or "")).translate(_FULLWIDTH)
    text = _money(re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text))  # 1,000 → 1000; 150元 / $150 → 150箍
    out: list[tuple[str, str]] = []

    def words(chunk: str) -> None:
        pos = 0
        for m in _PHRASE_RE.finditer(chunk):
            words_only(chunk[pos:m.start()])
            out.append((m.group(0), _PHRASE_POJ[m.group(0)]))
            pos = m.end()
        words_only(chunk[pos:])

    def words_only(chunk: str) -> None:
        for t in tok.tokenise(chunk) if chunk.strip() else []:
            if t.strip():
                out.append((t, OVERRIDES.get(t) or conv.get(t)))
    pos = 0
    for m in _NUM.finditer(text):
        words(text[pos:m.start()])
        out.append((m.group(0), read_number(m)))
        pos = m.end()
    words(text[pos:])
    return out


def _join(parts: list[str]) -> str:
    s = ""
    for p in parts:
        s += p if (p.startswith("--") or not s) else " " + p       # neutral tone: kàu--ah
    return s


def _say(poj: str, nasal: str) -> str:
    """POJ → only what the MMS vocabulary has: lowercase, NFC, ⁿ per setting, anything else → space."""
    t = unicodedata.normalize("NFC", poj.lower().replace("ⁿ", "nn" if nasal == "nn" else ""))
    return re.sub(r"\s+", " ", "".join(ch if ch in _VOCAB else " " for ch in t)).strip()


def _dedupe(xs: list[str]) -> list[str]:
    seen: set[str] = set()
    return [x for x in xs if not (x in seen or seen.add(x))]


def _mask(text: str, words: Iterable[str]) -> str:
    """Replace the given words with 〇 of the same length (positions kept): names are judged by as_is(), not as Mandarin."""
    for w in sorted({str(x) for x in words if str(x or "").strip()}, key=len, reverse=True):
        text = text.replace(w, "〇" * len(w))
    return text


def mandarin_words(text: str) -> list[str]:
    """Mandarin-only words, in order of appearance, each once; a longer match wins (沒有 over 沒, 不要 over 要). No taibun needed.
    Words with a sourced reading (PROPER: 維他命 is not 他) are skipped."""
    text = _mask(text or "", PROPER)
    hits = sorted(((m.start(), -(m.end() - m.start()), m.end(), w) for p, w, _s in MANDARIN for m in re.finditer(p, text or "")))
    out, end = [], -1
    for start, _neg, stop, w in hits:
        if start >= end:
            out.append(w)
            end = stop
    return _dedupe(out)


def suggest(word: str) -> Optional[str]:
    """The Taigi way to write a word mandarin_words() or hints() reported (for the repair prompt)."""
    return _SUGGEST.get(word)


def hints(text: str) -> list[tuple[str, str]]:
    """Optional style suggestions [(as written, better)], in order: e.g. 記得按時食藥 → [("按時", "準時"), ("食藥", "食藥仔")].
    Not errors: check()/leftover() ignore them, so they never block pre-recording. No taibun needed."""
    hits = sorted(((m.start(), -(m.end() - m.start()), m.end(), m.group(0), rep) for p, rep in STYLE for m in re.finditer(p, text or "")))
    out, end = [], -1
    for start, _neg, stop, w, rep in hits:
        if start >= end:
            out.append((w, w + "仔" if rep == "+仔" else rep))
            end = stop
    return list(dict.fromkeys(out))


def to_mms(text: str, nasal: Optional[str] = None) -> dict:
    """See the module docstring. Raises TaigiUnavailable without taibun."""
    nasal = (nasal or os.getenv("TAIGI_NASAL") or DEFAULT_NASAL).strip().lower()
    if nasal not in ("nn", "drop"):
        raise ValueError("nasal is 'nn' or 'drop'")
    segments: list[dict] = []
    cur: list[str] = []
    readable: list[str] = []
    unconverted: list[str] = []

    def flush(pause: float) -> None:
        said = _say(_join(cur), nasal)
        if said:
            segments.append({"text": said, "pause": pause})
        cur.clear()
    for src, poj in _pieces(text):
        if len(src) == 1 and unicodedata.category(src)[0] in "PS":      # punctuation, symbols
            if src in _PAUSE_SHORT or src in _PAUSE_LONG:
                flush(0.5 if src in _PAUSE_LONG else 0.25)
                readable.append(src)
            continue
        if not _HAN.search(src) and _LATIN.fullmatch(src):              # English / letters: the voice cannot say them
            unconverted.append(src)
            continue
        left = _HAN.findall(poj)                                        # taibun had no reading: MMS would skip it
        if left:
            unconverted += left
            poj = _HAN.sub(" ", poj).strip()
        if poj:
            cur.append(poj)
            readable.append(poj)
    flush(0.5)
    return {"text": " ".join(s["text"] for s in segments), "segments": segments,
            "poj": re.sub(r" ([，、,；;：:。！？!?…])", r"\1", _join(readable)).strip(),
            "unconverted": _dedupe(unconverted), "mandarin": mandarin_words(text)}


def leftover(text: str) -> list[str]:
    """What blocks pre-recording, whatever the engine: characters/letters no reading exists for + Mandarin-only words.
    Empty → fine. Raises TaigiUnavailable without taibun (Dev B's TTS venv has it)."""
    r = to_mms(text)
    return _dedupe(r["unconverted"] + r["mandarin"])


def cache_key(text_nan: str, engine: str, version: str) -> str:
    """Key of a pre-recorded Taiwanese file: sha1 over the text as written (NFC, whitespace collapsed), the engine name and
    its version (for Guā-hâng: the pinned Hugging Face commit + sandhi setting + seed). Needs no taibun."""
    if not engine or not version:
        raise ValueError("cache_key needs an engine and its version")
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(text_nan or ""))).strip()
    return hashlib.sha1("\x1f".join((engine, version, text)).encode("utf-8")).hexdigest()


def to_poj(text: str) -> dict:
    """Dev B's interface (vits_cli --convert-only): {"poj": what MMS reads, "leftover": unconverted + Mandarin words}."""
    r = to_mms(text)
    poj = "".join(s["text"] + ("." if s["pause"] >= 0.5 else ",") + " " for s in r["segments"]).strip()
    return {"poj": poj, "leftover": _dedupe(r["unconverted"] + r["mandarin"])}     # same list as leftover(text)


def check(text: str) -> Optional[tuple[list[str], list[str]]]:
    """(leftover, mandarin) — both empty = fine to read aloud; None = taibun is not installed here, skip the check."""
    if not AVAILABLE:
        return None
    r = to_mms(text)
    return r["unconverted"], r["mandarin"]


# ------------------------------------------------------------------ dynamic sentences: runtime (Dev B's POST /_tts) and templates
_NAME_TAIL = re.compile(r"(?:藥仔|藥水|藥膏|藥丸|膠囊|藥|錠|丸|粉|片)$")
_SLOT = re.compile(r"\{(\w+)\}")
ENGINES = ("guahang", "mms", "han")


def _in_dict(word: str) -> bool:
    return word in _WORDS


def _words_ok(word: str) -> bool:
    """A dictionary word, or only multi-character dictionary words (血壓): read right. A run with a single character the
    tokeniser fell back to (降｜血壓, 普｜拿｜疼) may be read wrong."""
    if _in_dict(word) or len(word) == 1:
        return True
    if not AVAILABLE:
        return False
    _conv, tok = _tools()
    parts = [p for p in tok.tokenise(word) if p.strip()]
    return all(len(p) > 1 and _in_dict(p) for p in parts)


def as_is(text: str, names: Iterable[str] = (), known: Optional[Callable[[str], bool]] = None) -> list[str]:
    """The given names (medicines…) found in the text that have no sourced reading: the engine reads them as written, so a person
    should listen. Fine when: in PROPER, known(name) is True (Dev B can pass the engine's own lexicon lookup), or the name — or
    the name without a generic tail like 藥／錠／膠囊 (血壓藥 → 血壓) — reads as dictionary words. Letters (Panadol) → listed.
    Never invents a reading; never blocks anything."""
    out = []
    for n in names or ():
        n = str(n or "").strip()
        if not n or n not in str(text or "") or n in PROPER:
            continue
        if _LATIN.search(n):
            out.append(n)
            continue
        if known is not None and known(n):
            continue
        head = _NAME_TAIL.sub("", n) or n
        if not (_words_ok(n) or head in PROPER or (known is not None and known(head)) or _words_ok(head)):
            out.append(n)
    return _dedupe(out)


def prepare(text: str, engine: str = "guahang", names: Iterable[str] = (), known: Optional[Callable[[str], bool]] = None) -> dict:
    """Runtime, Dev B's POST /_tts with lang="nan": one filled-in Taiwanese-Han sentence → {"text", "leftover", "mandarin",
    "as_is", "numbers"}. Never blocks: a dynamic sentence is read even when leftover is not empty (log it); pre-recording
    still gates on leftover().
        text      what to feed the engine. guahang: han_times(text) — the clock times in Han (08:05 → 八點空五分: the elder
                  asked for the 分, which Guā-hâng's G3 leaves out), every other number as written for its own G3 front end
                  (130, 36.5度, 2粒, money, percentages, acronyms; rules sourced in MOE / Suí-siann). The screen keeps the
                  original text. mms: POJ (= to_poj). han: to_han() (all numbers in Taigi Han) for an engine with none.
        leftover  = to_poj's leftover (no reading + Mandarin-only words); None when taibun is not installed.
        mandarin  Mandarin-only words (needs no taibun).
        as_is     names read as written (see as_is()); pass names = the slot values that are names (e.g. the medicine).
        numbers   han_numbers(text): [(as written, Taigi Han)] for the log / the screen."""
    if engine not in ENGINES:
        raise ValueError(f"engine is one of {ENGINES}")
    text = unicodedata.normalize("NFC", str(text or ""))
    names = [str(n) for n in names or () if str(n or "").strip()]
    judged = _mask(text, names)                        # the names are judged by as_is (read as written), not as leftover / Mandarin
    left = [w for w in leftover(judged) if w != "〇"] if AVAILABLE else None
    feed = han_times(text) if engine == "guahang" else to_han(text) if engine == "han" else to_poj(text)["poj"]
    return {"text": feed, "leftover": left, "mandarin": mandarin_words(judged), "as_is": as_is(text, names, known),
            "numbers": han_numbers(text)}


def fill(template: str, values: dict) -> str:
    """「阿嬤，{time} 愛食{med}喔」 + {"time": "8:30", "med": "血壓藥"} → the sentence. A slot with no value stays as {slot}."""
    return _SLOT.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), str(template or ""))


def fill_check(template: str, samples: dict, names: Optional[Iterable[str]] = None, known: Optional[Callable[[str], bool]] = None,
               limit: int = 50) -> dict:
    """Design time: a Taiwanese template with {slot}s and example values per slot → every combination (at most `limit`)
    checked like prepare(). Returns {"ok", "slots", "missing", "template_leftover", "cases": [{"values", "text", "leftover",
    "mandarin", "as_is", "numbers"}]}.
        ok        True when the template itself and every case have an empty leftover and no slot is missing; None without
                  taibun (cannot check). as_is never makes ok False: it asks a person to listen.
        names     the slots whose values are names (medicine…); default: every slot whose example values have no digit."""
    from itertools import islice, product
    slots = _dedupe(_SLOT.findall(str(template or "")))
    missing = [s for s in slots if not samples.get(s)]
    if names is None:
        names = [s for s in slots if samples.get(s) and not any(re.search(r"\d", str(v)) for v in samples[s])]
    names = [s for s in names if s in slots]
    bare = _SLOT.sub("", str(template or ""))
    t_left = leftover(bare) if AVAILABLE else None
    cases = []
    lists = [[str(v) for v in samples.get(s) or [""]] for s in slots]
    for combo in islice(product(*lists), limit):
        vals = dict(zip(slots, combo))
        text = fill(template, vals)
        r = prepare(text, "guahang", [vals[s] for s in names], known)
        cases.append({"values": vals, "text": text, **{k: r[k] for k in ("leftover", "mandarin", "as_is", "numbers")}})
    ok = None if not AVAILABLE else (not missing and not t_left and all(not c["leftover"] for c in cases))
    return {"ok": ok, "slots": slots, "missing": missing, "template_leftover": t_left, "cases": cases}
