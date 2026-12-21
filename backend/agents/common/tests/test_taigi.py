"""common/taigi.py: 台語漢字 → POJ for the MMS nan voice, numbers read in Taigi, the 道地 check. No network, no model."""
import importlib.util
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from backend.agents.common import taigi as T

needs_taibun = pytest.mark.skipif(not T.AVAILABLE, reason="taibun is not installed")
FILE = Path(T.__file__)

# the 10 elder-care sentences of the P2 evaluation (tts/conv_eval.py); expected = the reference reading in POJ, base tones
TEN = [
    ("阿公，食藥仔的時間到矣。", "a-kong, chia̍h-io̍h-á ê sî-kan kàu--ah."),
    ("早起的血壓藥愛食一粒。", "chá-khí ê hoeh-ap io̍h ài chia̍h chi̍t lia̍p."),
    ("你今仔日身體有好無？", "lí kin-á-ji̍t sin-thé ū hó-bô."),
    ("外口落雨矣，出門愛紮雨傘。", "gōa-kháu lo̍h-hō͘--ah, chhut-mn̂g ài chah hō͘-soànn."),
    ("今仔日天氣真寒，愛加穿一領衫。", "kin-á-ji̍t thinn-khì chin koânn, ài ke chhēng chi̍t-niá sann."),
    ("食飽了後，愛會記得啉水。", "chia̍h-pá liáu-āu, ài ē-kì-tit lim chúi."),
    ("你的囝下晡會來看你。", "lí ê kiánn ē-po͘ ē-lâi khoànn lí."),
    ("藥仔賰無濟矣，愛閣去病院提。", "io̍h-á chhun bô chē--ah, ài koh-khì pēnn-īnn the̍h."),
    ("暗時欲睏進前，愛量血壓。", "àm-sî beh khùn chìn-chêng, ài niû-hoeh-ap."),
    ("多謝你，祝你食百二。", "to-siā lí, chiok lí chia̍h pah jī."),
]


@needs_taibun
@pytest.mark.parametrize("han,poj", TEN)
def test_the_ten_elder_care_sentences_read_as_the_reference(han, poj):
    assert T.to_poj(han) == {"poj": poj, "leftover": []}


@needs_taibun
def test_output_has_only_what_the_mms_voice_can_say():
    vocab = set("h-intkgacsloêeâóōpūíāáuīmbàèòìôúùîējûéǹń'ḿ ,.") | {"\u030d", "\u0358", "\u0304", "\u0302"}
    for han, _ in TEN + [("一工食2擺，08:00 佮 20:30。", ""), ("「莫煩惱」，好無？Hello～", "")]:
        poj = T.to_poj(han)["poj"]
        assert poj == unicodedata.normalize("NFC", poj) and set(poj) <= vocab, poj
        assert T.to_poj(han) == T.to_poj(han)                    # pure: Dev B keys the cache on it


@pytest.mark.parametrize("n,reading", [
    (0, "khòng"), (2, "nn̄g"), (10, "cha̍p"), (12, "cha̍p jī"), (20, "jī-cha̍p"), (21, "jī-cha̍p it"), (102, "chi̍t-pah khòng jī"),
    (130, "chi̍t-pah saⁿ-cha̍p"), (200, "nn̄g-pah"), (1001, "chi̍t-chheng khòng it"), (1010, "chi̍t-chheng khòng cha̍p"),
    (2026, "nn̄g-chheng khòng jī-cha̍p la̍k"), (10002, "chi̍t bān khòng jī"), (120000, "cha̍p jī bān")])
def test_integers_are_read_in_taigi(n, reading):
    assert T.read_int(n) == reading


@needs_taibun
@pytest.mark.parametrize("text,poj", [
    ("早起8點愛食藥仔。", "chá-khí peh tiám ài chia̍h-io̍h-á."),
    ("一工食2擺，08:00 佮 20:30。", "chi̍t-kang chia̍h nn̄g pái, peh tiám kah jī-cha̍p tiám poànn."),
    ("血壓130，有較懸。", "hoeh-ap chi̍t-pah sann-cha̍p, ū khah koân."),
    ("12點15分", "cha̍p jī tiám cha̍p gō͘ hun."),
    ("第2擺", "tē jī pái."), ("12月3日", "cha̍p jī goe̍h sann ji̍t."), ("2樓", "jī lâu."),
    ("今仔日氣溫36.5度", "kin-á-ji̍t khì-un sann-cha̍p la̍k tiám gō͘ tō͘."),
    ("1,000箍", "chi̍t-chheng kho͘."), ("50%", "pah-hun-chi gō͘-cha̍p."),
    ("2026年", "jī khòng jī la̍k nî."), ("0912", "khòng káu it jī."),
])
def test_digits_times_and_dates_are_read_out_not_dropped(text, poj):
    assert T.to_poj(text) == {"poj": poj, "leftover": []}


@needs_taibun
def test_check_reports_unreadable_characters_and_mandarin_words():
    assert T.check("你今天吃藥了嗎") == (["吃", "嗎"], ["今天", "吃藥", "了", "嗎"])          # 吃藥 wins over 吃: suggests 食藥仔
    assert T.check("阿公，您今仔日身體較好無？") == (["您"], ["您"])            # Dev B's stub case
    assert T.check("我沒有去，不要緊。")[1] == ["沒有", "不要"]                 # the longer match wins
    assert T.check("AI 助理共你講")[0] == ["AI"]                                # the voice cannot say letters
    assert T.suggest("今天") == "今仔日" and T.suggest("吃") == "食"


@needs_taibun
@pytest.mark.parametrize("text", [h for h, _ in TEN] + [
    "你今仔日食藥矣未？", "重要的代誌愛會記得。", "其他的所在", "藥仔袂使停，毋通家己減。", "莫煩惱，有我佇遮。", "𪜶攏真好。",
    "早起去公園散步。", "你的血糖有較懸，愛去病院掛號予醫生看。", "明仔載會出日頭，天氣袂穤。", "阿嬤，你今仔日有歡喜無？",
    "早起8點愛食藥仔，血壓130。", "12月3日下晡2點"])
def test_good_taigi_passes_the_check(text):
    assert T.check(text) == ([], [])


@needs_taibun
def test_polyphones_and_phrases_use_the_colloquial_reading():
    assert "chá-khí khì" in T.to_poj("早起去公園散步。")["poj"]
    assert T.to_poj("阿嬤")["poj"] == "a-má."
    assert T.to_poj("莫煩惱")["poj"] == "mài hoân-ló."
    assert T.to_poj("阿英真好命")["poj"].startswith("a eng")                  # 阿 as a name prefix, not o
    assert "chiah lâi-khì" in T.to_poj("等雨停才來去。")["poj"]
    assert "thê-chhénn" in T.to_poj("記得提醒阿公")["poj"]                    # 提 alone is the̍h, 提醒 keeps thê


@needs_taibun
def test_nasal_setting(monkeypatch):
    assert T.to_mms("衫", nasal="nn")["text"] == "sann"
    assert T.to_mms("衫", nasal="drop")["text"] == "sa"
    monkeypatch.setenv("TAIGI_NASAL", "drop")
    assert T.to_poj("衫")["poj"] == "sa."
    monkeypatch.delenv("TAIGI_NASAL")
    assert T.to_poj("衫")["poj"] == ("sann." if T.DEFAULT_NASAL == "nn" else "sa.")
    assert T.to_mms("衫")["poj"] == "saⁿ"                                      # the readable form keeps ⁿ
    with pytest.raises(ValueError):
        T.to_mms("衫", nasal="tilde")


@needs_taibun
def test_segments_carry_pauses_for_piecewise_synthesis():
    r = T.to_mms("阿公，食藥仔的時間到矣。")
    assert r["segments"] == [{"text": "a-kong", "pause": 0.25}, {"text": "chia̍h-io̍h-á ê sî-kan kàu--ah", "pause": 0.5}]
    assert r["text"] == "a-kong chia̍h-io̍h-á ê sî-kan kàu--ah"


def test_the_file_loads_by_path_with_only_the_stdlib_and_taibun():
    src = FILE.read_text(encoding="utf-8")
    imported = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", src, re.M))
    assert imported <= {"__future__", "hashlib", "itertools", "os", "re", "unicodedata", "typing", "taibun", "taibun.taibun"}, imported
    spec = importlib.util.spec_from_file_location("taigi_converter", FILE)          # how Dev B's vits_cli loads it
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(mod.to_poj) and callable(mod.check)


def test_without_taibun_the_check_is_skipped_and_nothing_breaks():
    code = ("import sys, importlib.util; sys.modules['taibun'] = None\n"
            f"spec = importlib.util.spec_from_file_location('t', {str(FILE)!r}); m = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(m)\n"
            "assert m.AVAILABLE is False and m.check('你好') is None and m.mandarin_words('今天') == ['今天']\n"
            "try:\n    m.to_poj('你好')\nexcept m.TaigiUnavailable:\n    print('ok')\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "ok", out.stderr


@needs_taibun
def test_leftover_is_the_pre_record_gate_for_any_engine():
    for text in ["阿公，您今仔日身體較好無？", "你今天吃藥了嗎", "AI 助理共你講"] + [h for h, _ in TEN]:
        assert T.leftover(text) == T.to_poj(text)["leftover"]
    assert T.leftover("早起8點愛食藥仔。") == []                               # digits never block: every engine reads them
    assert T.leftover("阿公，您今仔日身體較好無？") == ["您"]


def test_cache_key_changes_with_text_engine_or_version_only():
    v = "c436620d4d06566b3d2cbef76ea152906dc3f34c:learned:seed1"
    k = T.cache_key("阿公，食藥仔的時間到矣。", "guahang", v)
    assert len(k) == 40 and k == T.cache_key("阿公，食藥仔的時間到矣。", "guahang", v)
    assert k == T.cache_key("  阿公，食藥仔的時間到矣。\n", "guahang", v)                         # spacing does not matter
    assert k == T.cache_key(unicodedata.normalize("NFD", "阿公，食藥仔的時間到矣。"), "guahang", v)  # nor Unicode form
    assert len({k, T.cache_key("阿公，食藥仔的時間到矣！", "guahang", v), T.cache_key("阿公，食藥仔的時間到矣。", "mms-nan", "nn"),
                T.cache_key("阿公，食藥仔的時間到矣。", "guahang", v.replace("learned", "rules"))}) == 4
    with pytest.raises(ValueError):
        T.cache_key("你好", "guahang", "")


@needs_taibun
def test_user_preferred_wording_is_suggested_but_never_blocks():
    """12/20 listening test: the user picked 「記得準時食藥仔喔」 over 「記得按時食藥」 (the final 藥 sounded cut off)."""
    assert T.suggest("按時") == "準時" and T.suggest("吃藥") == "食藥仔" and T.suggest("食藥") == "食藥仔"
    assert T.suggest("藥").startswith("藥仔")
    assert T.hints("記得按時食藥") == [("按時", "準時"), ("食藥", "食藥仔")]
    assert T.leftover("記得按時食藥") == [] and T.check("記得按時食藥") == ([], [])     # good Taigi: still pre-recorded
    assert T.hints("記得準時食藥仔喔") == [] and T.leftover("記得準時食藥仔喔") == []
    assert T.hints("藥賰無濟矣，愛閣去病院提藥。") == [("藥", "藥仔"), ("提藥", "提藥仔")]
    for fine in ["早起的血壓藥愛食一粒。", "感冒藥", "去藥局", "食藥仔的時間到矣"] + [h for h, _ in TEN]:
        assert T.hints(fine) == [], fine                                                # compounds and 藥仔 stay
    assert T.check("記得按時吃藥")[1] == ["吃藥"]                                      # Mandarin 吃: blocks, suggests 食藥仔
