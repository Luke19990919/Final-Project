"""#2 依點子挑版面原型（design_spec.layout，使用者回饋 12/20 第 2 點：POC 版面不要每個都一樣）。

規則判斷，不用模型（mock 也會依點子給不同版面；免費額度不多花呼叫）：
- 點子的文字（回饋、功能、點子／一句話、痛點、限制）各自比對每種版面的關鍵字，依出處加權計分；
  首頁就是 AI 對話（核心是聊天，或有語音輸入、要用 chat_home）→ 對話優先加重分。
- 理由引用點子原文（例：功能「每日記帳」「月報表」），分數接近的第二名也寫出來（「也考慮過…」）。
- 導覽方式依版面、頁數、使用者（長輩、店家／管理者）決定；元件變體依版面給預設值（長輩不用緊湊排列）。

值清單以 Dev B 模板實際支援的為準（Dev B 12/20 承諾值）；不認得的值 Dev B 會退回 catalog／top／忽略。
"""
from __future__ import annotations

import re

ARCHETYPES = ("catalog", "chat_first", "dashboard", "feed", "wizard", "map_list", "calendar")
NAVS = ("top", "bottom_tabs", "sidebar", "none")
VARIANTS = {"card_grid": ("grid", "list", "compact", "feed"), "list": ("plain", "timeline", "compact", "calendar"),
            "hero": ("banner", "split", "minimal"), "form": ("card", "stepped")}
DEFAULT = "catalog"            # 沒寫時 Dev B 的預設＝現在的樣子

NAME = {"catalog": "市集目錄", "chat_first": "對話優先", "dashboard": "儀表板", "feed": "動態牆",
        "wizard": "步驟精靈", "map_list": "地圖清單", "calendar": "行事曆"}
NAV_NAME = {"top": "上方導覽列", "bottom_tabs": "底部分頁", "sidebar": "左側選單", "none": "不放導覽列"}

# 這種版面適合什麼：放在理由的後半句
ROLE = {
    "catalog": "使用者是來找東西、比一比再決定，首頁放可搜尋的卡片目錄",
    "chat_first": "使用者主要用說的或打字跟 AI 對話完成事情，一打開就是對話框",
    "dashboard": "使用者回來主要是看數字和進度，首頁先放總覽",
    "feed": "內容一直有人發、有人看，首頁是由新到舊的動態",
    "wizard": "要一步一步填完一件事，一次只問一件事比較不會填錯",
    "map_list": "使用者在找附近的地點，地圖和清單一起看距離",
    "calendar": "事情跟日期時間綁在一起，用日曆看哪天要做什麼最直覺",
}
CORE = {"catalog": "找東西、比一比", "chat_first": "跟 AI 對話", "dashboard": "看數字和進度", "feed": "看大家發的內容",
        "wizard": "一步一步填完一件事", "map_list": "找附近的地點", "calendar": "照日期時間安排事情"}

KEYWORDS = {
    "chat_first": r"聊天|對話|陪伴|陪聊|聊聊|問答|諮詢|客服|助理|語音|用說的|說話|講話",
    "catalog": r"二手|交換|換書|以物易物|買賣|市集|商品|刊登|上架|拍賣|租借|出租|找書|書籍|課本|教科書|商城|商店|菜單|點餐|選購|比價|"
               r"目錄|型錄|購物|下單|團購",
    "feed": r"分享|動態|貼文|發文|社群|社團|留言|按讚|心得|討論|交流|揪團|公告|佈告|樹洞|話題|投稿|追蹤(?:好友|動態|作者)",
    "dashboard": r"記帳|花費|開銷|支出|收入|預算|統計|報表|圖表|趨勢|數據|總覽|進度|達成|目標|血壓|血糖|體重|步數|睡眠|營收|庫存|"
                 r"業績|成績|分數|排行|儀表|(?:記錄|紀錄).{0,4}(?:變化|趨勢)|每[日天週月].{0,4}(?:紀錄|記錄|量)",
    "wizard": r"申請|報名|填寫|問卷|步驟|一步一步|逐步|引導|評估|測驗|檢測|篩檢|開戶|履歷|填表|估價|試算|報價",
    "map_list": r"地圖|附近|周邊|鄰近|定位|地點|路線|導航|距離|店家|景點|據點|停車|充電站|站點|攤位|哪裡有|在哪|"
                r"找.{0,4}(?:店|餐廳|診所|藥局|廁所)",
    "calendar": r"行事曆|日曆|月曆|排程|排班|預約|行程|課表|提醒|吃藥時間|服藥|用藥|回診|鬧鐘|時段|倒數|每天幾點|準時|定時|約時間",
}
_KW = {k: re.compile(v, re.I) for k, v in KEYWORDS.items()}

# 出處 → (權重, 顯示前綴)；回饋是使用者明講的，最重；第一項功能是主要任務
SOURCES = {"feedback": (5, "你說"), "main_feature": (4, "功能"), "feature": (3, "功能"), "idea": (2, "點子"),
           "pain": (1, "痛點"), "constraint": (1, "限制")}
_HOME_CHAT = 6                      # 首頁就是 AI 對話（核心是聊天、回饋指定、或要用 chat_home）→ 一定是對話優先
_ASKED = 20                         # 使用者明講要哪種版面（「改成地圖」「要像行事曆」）→ 照他說的
_ASK = re.compile(r"(?:改成|換成|改用|做成|變成|要像|像是|希望是|希望有|要有|加上|用)[^，。；,;]{0,6}?"
                  r"(地圖|行事曆|日曆|月曆|儀表板|總覽|圖表|動態牆|動態|社群|對話|聊天|步驟|精靈|一步一步|目錄|型錄|卡片)")
_ASK_TO = {"地圖": "map_list", "行事曆": "calendar", "日曆": "calendar", "月曆": "calendar", "儀表板": "dashboard",
           "總覽": "dashboard", "圖表": "dashboard", "動態牆": "feed", "動態": "feed", "社群": "feed", "對話": "chat_first",
           "聊天": "chat_first", "步驟": "wizard", "精靈": "wizard", "一步一步": "wizard", "目錄": "catalog", "型錄": "catalog",
           "卡片": "catalog"}
_ORDER = ("chat_first", "wizard", "calendar", "map_list", "dashboard", "feed", "catalog")   # 同分時的順序

_ADMIN = re.compile(r"店家|店長|老闆|管理者|管理員|後台|主管|老師|教師|人資|櫃台|員工|業者|商家")


def _clip(t: str, n: int = 18) -> str:
    t = re.sub(r"\s+", " ", t).strip().strip("。")
    return t if len(t) <= n else t[:n] + "…"


_NEG = re.compile(r"[不別沒莫免]")


def _hit(kw: re.Pattern, t: str) -> bool:
    """有命中、而且前面 3 個字內沒有否定（「不要用聊天的」「不用地圖」不算）。"""
    return any(not _NEG.search(t[max(0, m.start() - 3):m.start()]) for m in kw.finditer(t))


def score(parts: dict[str, list[str]], home_chat: str = "") -> dict[str, dict]:
    """{archetype: {"score": n, "evidence": [(權重, 出處, 原文)…]}}；同一段文字對同一種版面只算一次。
    回饋裡明講要哪種版面（_ASK）→ 那種版面加 _ASKED（壓過需求書的線索）。"""
    out = {a: {"score": 0, "evidence": []} for a in ARCHETYPES}

    def add(a: str, w: int, label: str, quote: str) -> None:
        out[a]["score"] += w
        if (label, quote) not in [e[1:] for e in out[a]["evidence"]]:
            out[a]["evidence"].append((w, label, quote))

    for src, texts in parts.items():
        w, label = SOURCES[src]
        for t in texts:
            t = str(t or "").strip()
            if not t:
                continue
            asked = {_ASK_TO[m.group(1)] for m in _ASK.finditer(t)
                     if not _NEG.search(t[max(0, m.start() - 3):m.start()])} if src == "feedback" else set()
            for a, kw in _KW.items():
                if a in asked:
                    add(a, _ASKED, label, _clip(t))
                elif _hit(kw, t):
                    add(a, w, label, _clip(t))
            for a in asked - set(_KW):
                add(a, _ASKED, label, _clip(t))
    if home_chat:
        add("chat_first", _HOME_CHAT, home_chat, "")
    for a in out:
        out[a]["evidence"].sort(key=lambda x: -x[0])                    # 穩定排序：同權重保留原順序
    return out


def _rank(sc: dict[str, dict]) -> list[str]:
    return sorted(ARCHETYPES, key=lambda a: (-sc[a]["score"], _ORDER.index(a)))


def _ev(sc: dict, a: str, n: int = 2) -> str:
    """前 n 條依據；同出處併在一起：功能「每日記帳」「月花費報表」、點子「…」。"""
    groups: list[list[str]] = []
    for _, label, quote in sc[a]["evidence"][:n]:
        if groups and quote and groups[-1][0] == label:
            groups[-1].append(quote)
        else:
            groups.append([label] + ([quote] if quote else []))
    return "、".join(g[0] + "".join(f"「{q}」" for q in g[1:]) for g in groups)


def _nav(archetype: str, n: int, elder: str, users: list[str]) -> tuple[str, str]:
    admin = next((u for u in users if _ADMIN.search(u)), "")
    if archetype == "chat_first":
        if n <= 1:
            return "none", "只有對話這一頁，不需要導覽列"
        return "top", f"對話框佔滿畫面，其他 {n - 1} 頁收在上方導覽列"
    if archetype == "wizard":
        return "top", "填寫要一步一步走，上方只放標題和返回，底部不放分頁免得填到一半被點走"
    if admin and n >= 3:
        return "sidebar", f"使用者是「{_clip(admin, 12)}」，多半在電腦上用，{n} 個功能放左側一直看得到"
    if n >= 6:
        return "top", f"{n} 個頁面，分頁放不下，用上方導覽列"
    if elder and n >= 2:
        return "bottom_tabs", f"{n} 個主要頁面固定在底部、按鈕大，「{_clip(elder, 12)}」不用找選單"
    if archetype == "dashboard" and n >= 5:
        return "sidebar", f"{n} 個報表和功能放左側選單，總覽區留得比較寬"
    if archetype in ("feed", "calendar", "map_list", "dashboard") and n >= 2:
        why = {"feed": "像社群 App，在手機上滑動態，用拇指點底部分頁最順手",
               "calendar": "每天會打開好幾次看今天要做什麼，底部分頁一按就到",
               "map_list": "常在外面邊走邊用，單手點底部分頁最方便",
               "dashboard": f"{n} 個主要頁面，手機上用拇指點底部分頁最順手"}[archetype]
        return "bottom_tabs", why
    return "top", "像一般網站，上方導覽列大家最熟悉"


_BASE_VARIANTS = {
    "catalog": {"card_grid": "grid"},
    "feed": {"card_grid": "feed", "list": "plain"},
    "dashboard": {"card_grid": "compact", "list": "compact", "hero": "minimal"},
    "calendar": {"list": "timeline", "card_grid": "list"},
    "map_list": {"card_grid": "list", "list": "compact"},
    "wizard": {"form": "stepped", "hero": "minimal"},
    "chat_first": {"hero": "minimal"},
}
_ELDER_SWAP = {("card_grid", "compact"): "list", ("list", "compact"): "plain"}   # 長輩：字大，不用緊湊排列


def _variants(archetype: str, types: set[str], elder: str, has_date: bool = False) -> dict[str, str]:
    out = {}
    for t, v in _BASE_VARIANTS[archetype].items():
        if t in types:
            out[t] = _ELDER_SWAP.get((t, v), v) if elder else v
    if archetype == "calendar" and "list" in types and has_date:     # Dev B：資料有日期 → 月曆格；只有時間（每天 08:00）→ timeline
        out["list"] = "calendar"
    return out


def pick(parts: dict[str, list[str]], pages: list[dict], nav: list[dict], *, home_chat: str = "", elder: str = "",
         users: list[str] | None = None, has_date: bool = False) -> dict:
    """→ {"archetype", "nav", "variants", "why"}。parts 的 key 見 SOURCES；home_chat＝首頁是 AI 對話的依據（給理由用）。"""
    sc = score(parts, home_chat)
    ranked = _rank(sc)
    if home_chat:                     # 首頁就是 AI 對話：版面一定是對話優先，其他線索寫成「也考慮過」
        ranked = ["chat_first"] + [a for a in ranked if a != "chat_first"]
    top = ranked[0]
    if sc[top]["score"] <= 0:
        top = DEFAULT
        why = f"點子沒有特別指向哪種版面，用最通用的「{NAME[top]}」：{ROLE[top]}。"
    else:
        why = f"版面用「{NAME[top]}」：{_ev(sc, top)}，{ROLE[top]}。"
        second = next((a for a in ranked[1:] if sc[a]["score"] > 0), None)
        if second and home_chat and sc[second]["score"] > sc[top]["score"] - _HOME_CHAT:
            why += f"也考慮過「{NAME[second]}」（{_ev(sc, second, 1)}），但首頁就是跟 AI 對話，所以以{NAME[top]}為主。"
        elif second and any(e[0] == _ASKED for e in sc[top]["evidence"]):
            why += f"也考慮過「{NAME[second]}」（{_ev(sc, second, 1)}），但你說要改成這樣，所以以{NAME[top]}為主。"
        elif second and sc[second]["score"] * 2 >= sc[top]["score"]:
            why += f"也考慮過「{NAME[second]}」（{_ev(sc, second, 1)}），但這個點子主要是{CORE[top]}，所以以{NAME[top]}為主。"
    n = len([x for x in nav or [] if isinstance(x, dict)])
    nv, nav_why = _nav(top, n, elder, users or [])
    why += f"導覽用「{NAV_NAME[nv]}」：{nav_why}。"
    types = {c.get("type") for pg in pages for c in pg.get("components") or [] if isinstance(c, dict)}
    return {"archetype": top, "nav": nv, "variants": _variants(top, types, elder, has_date), "why": why}
