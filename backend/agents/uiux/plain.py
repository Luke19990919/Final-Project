"""spec.warnings 的白話句（PM 12/21：試用卡「設計時自動修補了 N 處」；架構師 DesignWarning{plain, detail, kind}）。

plain 是給使用者看的一句話：不寫內部編號（AC-1、C2、route、collection…），不寫元件鍵名。
- fixed（系統補的）：在補的那一刻就寫好（agent._ac_coverage_fix、_salvage），這裡只負責合併。
- unresolved（自我檢查沒過、照樣交出）、invariant（不變條件剩下的）：依問題類別寫成「可能看得出來的小問題」。
- internal（內部檢查出錯）：plain 一律空字串，不給使用者看。
"""
from __future__ import annotations

import re

KINDS = ("fixed", "unresolved", "invariant", "internal")
_Q = re.compile(r"「([^「」]{1,24})」")
_PAGE = re.compile(r"頁面「([^「」]{1,20})」")
_INV = re.compile(r"^（([A-Z]\d)）")
_ID = re.compile(r"\b(?:AC|SMOKE)-\d+\b|\b[A-G]\d\b|route|collection|data_model|maps_to_feature|[a-z]+_[a-z_]+", re.I)


def _page(msg: str) -> str:
    m = _PAGE.search(msg)
    return f"「{m.group(1)}」頁" if m else ""


def _quote(msg: str) -> str:
    """訊息裡第一個像畫面文字的引號字（跳過頁名、欄位名這類內部字）。"""
    for q in _Q.findall(msg):
        if f"頁面「{q}」" in msg or _ID.search(q):
            continue
        return q
    return ""


# 依序比對；第一個對到的用它的句子。{page}＝「X」頁（可能空），{q}＝訊息裡第一個畫面文字。
_PROBLEMS = [
    (r"沒有任何頁面對應", "功能「{q}」可能還沒有對應的頁面"),
    # 使用者在 POC 上看不出差別的（給驗收、開發看的對應關係）→ 不寫白話句
    (r"maps_to_feature|style_notes|recommended_style|user_flow", ""),
    (r"上一輪已通過", "上一輪通過的驗收這次改了設計，可能要再確認一次"),
    (r"^需求提到語音", "需求提到的語音輸入，設計裡可能還沒有"),
    (r"^需求提到拍照", "需求提到的拍照功能，設計裡可能還沒有"),
    (r"自己輸入的.*固定文", "驗收時要使用者自己輸入的內容，被先寫在畫面上了"),
    (r"^驗收條件.*要讓使用者填", "驗收要使用者填的欄位，表單上可能還沒有"),
    (r"^驗收條件.*要新增一筆", "驗收要新增的那筆資料，示範資料裡一開始就有了"),
    (r"^驗收條件.*(?:篩選|搜尋|只顯示|筆)", "驗收要的搜尋或篩選結果，用示範資料可能對不上"),
    (r"^驗收條件.*(?:麥克風|說出|語音)", "驗收要的語音功能可能還沒做好"),
    (r"^驗收條件.*(?:導覽列|返回)", "驗收要的導覽列返回鍵或標題可能還沒有"),
    (r"^驗收條件", "驗收要的「{q}」在畫面上可能找不到"),
    (r"承諾|做不到|卻只連到", "{page}有些說明或按鈕寫了這版做不到的功能"),
    (r"是這一頁自己", "{page}有按鈕點了會停在原頁"),
    (r"只能靠導覽列", "有些頁面只能從導覽列進去，首頁沒有按鈕可以到"),
    (r"建議，不是錯誤", ""),                                     # 台語用字的寫作建議：不擋設計，不列
    (r"華語用字|念不出來", "有些 AI 回覆的台語版還不夠道地，選台語時可能念成華語腔"),
    (r"text_nan|default_reply_nan", "有些 AI 回覆還沒有台語版，選台語時會念國語"),
    (r"台語", "有些 AI 回覆的台語版還不夠道地，選台語時可能念成華語腔"),
    (r"英文", "AI 回覆裡還有英文字，朗讀時會跳過"),
    (r"voice_input|麥克風|chat_home", "{page}的語音輸入有一處沒做好，可能用不了"),
    (r"photo_capture|拍照", "{page}的拍照功能有一處沒做好"),
    (r"cart|購物車", "購物車有一處沒做好"),
    (r"不存在的 route|連結", "有連結點了可能找不到頁面"),
    (r"外部網址", "有內容連到外部網站，示範版裡打不開"),
    (r"不存在的欄位|欄位", "{page}有些欄位對不上資料，可能顯示空白"),
    (r"寫死了某一筆|不能再寫 record_id", "{page}每張卡片都會打開同一筆內容"),
    (r"假資料|示範資料|data_model|\d+\s*筆", "示範資料有一處不完整"),
    (r"ai_result|AI", "{page}的 AI 回覆有一處沒做好"),
    (r"export_download|copy_button|tag_editor|action_button|row_actions|form", "{page}有一個按鈕或表單可能沒有反應"),
    (r"", "{page}有一處沒有完全照設計規則做好"),
]

_INVARIANTS = {
    "A0": "",                                                    # 結構型別：系統內部整理，使用者看不到
    "A1": "有頁面的標題沒寫好",
    "A2": "{page}有元件少了設定，可能不會出現",
    "A3": "有連結點了可能找不到頁面",
    "A4": "{page}有些欄位對不上資料，可能顯示空白",
    "A5": "示範資料有些格式不一致",
    "A6": "示範資料只有一兩筆，列表和統計看起來比較空",
    "B1": "導覽列的項目數量跟版面不太搭",
    "B2": "有些頁面從首頁點不到",
    "C1": "同一頁有不只一個麥克風",
    "C2": "有欄位要一次填好幾件事",
    "C3": "有些會隨操作改變的狀態被寫死了",
    "C4": "AI 對話首頁聽到的內容，有些填不進表單",
    "C5": "驗收要打字的表單被收進抽屜，要先打開才看得到",
    "C6": "有按鈕沒有文字，看不出按了會怎樣",
    "C7": "有些會念出來的句子還沒有台語版，選台語時會念國語",
    "C8": "用說的記錄時，有些欄位一句話講不完，可能要再補講",
    "C9": "用說的記錄時，AI 可能不知道某些話要填進哪一格",
    "C10": "有些驗收條件要按的鈕、要出現的提示，畫面上還做不到",
    "C11": "有些驗收要「操作後才出現」的字被先寫在畫面上了",
    "C12": "設定頁存的值可能不會生效",
    "C13": "問 AI 的框，講完的話可能一下就不見",
    "C14": "提醒只出一行字，沒有跳出來問你做了沒",
    "D1": "有頁面副標寫得像給開發者看的說明",
    "D2": "驗收用的測試文字出現在畫面上",
    "D3": "有些說明寫了這版做不到的功能",
    "D4": "AI 查資料的結果被先寫在示範資料裡",
    "D5": "統計數字沒有標示是示範資料",
    "D6": "說明裡提到的風格名稱跟提案對不上",
    "D7": "AI 算出的數字沒有標示是模擬的",
    "D8": "畫面上有數字看不出是什麼",
    "E1": "選定的風格設定不完整，會用預設樣式",
    "E2": "有些文字的顏色對比或字級不夠，可能不好讀",
    "E3": "三個風格提案看起來太像",
    "F1": "版面設定不在模板支援範圍，會用預設版面",
    "F2": "首頁的主角不只一個或沒有，版面可能不如預期",
    "G1": "AI 查資料的設定沒對好，查詢按鈕可能沒反應",
}
_A6_PII = "示範資料裡有像真實個資的內容"


def _clean(text: str) -> str:
    """去掉內部編號；格式化後的空洞（「」、頁名空）收掉。"""
    text = re.sub(r"^的", "", re.sub(r"「」", "", text))
    return re.sub(r"\s{2,}", " ", text).strip()


_AC_ITEM = re.compile(r"「([^「」]{1,24})」（(按鈕|帶入值|畫面文字)")


def _ac_missing(msg: str) -> str:
    """AC 覆蓋的訊息（「驗收條件 X 的 「q」（按鈕）、「r」（畫面文字） 在設計裡找不到」）→ 依每個字的種類寫。"""
    items = _AC_ITEM.findall(msg.split("具體改法", 1)[0])
    if not items:
        return ""
    qs = "".join(f"「{q}」" for q, _ in items[:3])
    kinds = {k for _, k in items}
    if kinds == {"按鈕"}:
        return f"驗收要的{qs}按鈕可能找不到"
    if kinds == {"帶入值"}:
        return f"驗收要自動填入的{qs}，這版可能填不進去"
    return f"驗收要的{qs}在畫面上可能找不到"


def for_problem(msg: str) -> str:
    """自我檢查沒過、照樣交出的一條問題 → 白話一句（空字串＝使用者看不出差別，不列）。"""
    msg = str(msg or "")
    m = _INV.match(msg)
    if m:
        return for_invariant(m.group(1), msg[m.end():])
    if "在設計裡找不到" in msg:
        said = _ac_missing(msg)
        if said:
            return said
    q, page = _quote(msg), _page(msg)
    bare = msg
    while True:                                                  # 分類只看系統自己寫的字：引號裡是使用者的內容（AC 原文、頁名）
        nxt = re.sub(r"「[^「」]*」", "「」", bare)
        if nxt == bare:
            break
        bare = nxt
    for pat, tpl in _PROBLEMS:
        if re.search(pat, bare):
            if "{q}" in tpl and not q:
                continue
            return _clean(tpl.format(q=q, page=page))
    return ""


def for_invariant(code: str, msg: str = "") -> str:
    if code == "A6" and "個資" in msg:
        return _A6_PII
    tpl = _INVARIANTS.get(code)
    if tpl is None:
        return ""
    return _clean(tpl.format(page=_page(msg)))


def item(detail: str, kind: str, plain: str = "") -> dict:
    kind = kind if kind in KINDS else ""
    plain = "" if kind == "internal" else str(plain or "")
    if _ID.search(plain):                                        # 保險：白話句不能帶內部編號（架構師 12/21）
        plain = ""
    return {"plain": plain, "detail": str(detail or ""), "kind": kind}


def merge(items: list) -> list[dict]:
    """去重（同一個 detail 只留一筆）；同一句白話出現好幾次只在第一筆留 plain（試用卡只列一次）。
    不寫「共 N 處」：同一個問題常被兩個檢查各抓一次（自我檢查＋不變條件），數字會灌水。
    舊資料的字串照架構師的規則轉：「（內部檢查）」開頭＝internal，其他 kind 空。"""
    out: list[dict] = []
    seen: set[str] = set()
    said: set[str] = set()
    for x in items or []:
        if isinstance(x, str):
            x = item(x, "internal" if x.startswith("（內部檢查）") else "")
        elif isinstance(x, dict):
            x = item(x.get("detail", ""), x.get("kind", ""), x.get("plain", ""))
        else:
            continue
        if x["detail"] in seen:
            continue
        seen.add(x["detail"])
        if x["plain"] in said:
            x["plain"] = ""
        elif x["plain"]:
            said.add(x["plain"])
        out.append(x)
    return out
