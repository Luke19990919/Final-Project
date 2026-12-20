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
from typing import Optional

try:                                                   # pure Python, 1.3 MB (backend/pyproject.toml); optional by design
    from taibun import Converter as _Converter, Tokeniser as _Tokeniser
    AVAILABLE = True
except Exception:                                      # noqa: BLE001  — the backend must start without it
    _Converter = _Tokeniser = None
    AVAILABLE = False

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
_PHRASE_RE = re.compile("|".join(sorted(map(re.escape, PHRASES), key=len, reverse=True)))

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
        tail = "" if mi == 0 else " poàⁿ" if mi == 30 else f" {read_int(mi)} hun"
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
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)          # 1,000 → 1000
    out: list[tuple[str, str]] = []

    def words(chunk: str) -> None:
        pos = 0
        for m in _PHRASE_RE.finditer(chunk):
            words_only(chunk[pos:m.start()])
            out.append((m.group(0), PHRASES[m.group(0)]))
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


def mandarin_words(text: str) -> list[str]:
    """Mandarin-only words, in order of appearance, each once; a longer match wins (沒有 over 沒, 不要 over 要). No taibun needed."""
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
