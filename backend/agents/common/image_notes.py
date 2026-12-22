"""Pictures the user pasted into the Q&A (PM 12/22: 「…不能貼上截圖讓 AI 去判讀」) → the key text on them, as extra material for
#0 PM and #1 research. A competitor's screen, a handwritten note, a table: what can really be read on it, nothing guessed.

Where they come from (architect, docs/API.md 「使用者貼上的截圖」): a user message in state["messages"] may carry
images=[{name, mime, bytes, url}] (references only); the bytes come from backend.app.images.load(project_id, name) → (mime, bytes),
or None (e.g. an imported bundle without attachments) = no image.

    read_new(state, agent) -> list[dict]   reads every pasted image not read yet: one vision-tier lite call per image (same quota
                                           as everything else), cached in state["image_notes"][name], so re-runs and replays do
                                           not read it again. Never raises: an image that cannot be read gets ok False and a reason.
    notes(state) -> list[dict]             the notes in message order: {name, ok, text, kind, evidence, why}
    notes_txt(state) -> str                the block a prompt gets ("" when there are none)
    notes_plain(state) -> str              the readable text only (for 「what the user gave us」 checks)

Honesty: the model copies only what it can read (text, numbers, obvious screen parts); unreadable → ok False, and the prompt
block says so (「這張圖讀不出來」). A picture is extra material, never a cited source of a report — unless the user's own message
says it is evidence (證據／佐證／出處…), and even then it is named as 「使用者提供的截圖」, never as a web source.
Image bytes are sent to the model only; state keeps the text read from them.
"""
from __future__ import annotations

import base64
import json
import re
from typing import Any, Optional

from .llm import LLMError, complete, extract_json

TAG = "image_read"
MAX_TEXT = 800
MAX_IMAGES = 6                    # per run: more than this waits for the next turn (each is one call)
_EVIDENCE = re.compile(r"證據|佐證|出處|來源|當作?依據|引用")
AI_DOWN = {"quota", "rate_limit", "unavailable", "budget", "billing"}   # billing: Claude credit used up

SYSTEM = """使用者在對話裡貼了一張圖（截圖或照片），當作補充資料。請讀出圖上的重點，只輸出 JSON。

規則（最重要的是誠實）：
1. 只寫圖上「看得清楚」的內容：文字照抄原字（可以只取重點），數字照抄；畫面元素只寫明顯看得到的（例：「首頁有搜尋框和三個分頁」）。
2. 看不清楚、被切掉、糊掉的字不要寫，不要猜、不要補完、不要用常識推測。
3. 不要評論、不要建議、不要加圖上沒有的資訊。
4. 整張都看不清楚，或圖上沒有可讀的內容：readable 給 false，text 給空字串，why 寫一句原因（例：「太模糊」「只有風景，沒有文字」）。
5. kind 是這張圖大概是什麼：畫面截圖、手寫筆記、表格、文件、照片、其他。

輸出：{"readable": true, "kind": "畫面截圖", "text": "圖上的重點（≤400 字）", "why": ""}"""

MOCK = json.dumps({"readable": False, "kind": "其他", "text": "", "why": "離線模式，沒有真的讀圖"}, ensure_ascii=False)


def _load(project_id: str, name: str) -> Optional[tuple[str, bytes]]:
    try:
        from backend.app import images                    # the architect's attachment store
        got = images.load(project_id, name)
    except Exception:  # noqa: BLE001 — no store / unreadable file: the same as no image
        return None
    if not got or not isinstance(got, (tuple, list)) or len(got) != 2 or not got[1]:
        return None
    return str(got[0] or "image/png"), bytes(got[1])


def _refs(state: dict) -> list[tuple[dict, str]]:
    """(image ref, the message's own text) for every image on a user message, in order."""
    out = []
    for m in state.get("messages") or []:
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        for ref in m.get("images") or []:
            if isinstance(ref, dict) and isinstance(ref.get("name"), str) and ref["name"]:
                out.append((ref, str(m.get("content") or "")))
    return out


def _clip(t: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(t or "")).strip()[:n]


def read_one(state: dict, agent: str, mime: str, data: bytes, said: str = "") -> dict:
    """One image → {ok, kind, text, why}. Never raises."""
    url = f"data:{mime};base64," + base64.b64encode(data).decode()
    user = [{"type": "text", "text": "使用者這則訊息的文字：" + (_clip(said, 300) or "（沒有文字）")},
            {"type": "image_url", "image_url": {"url": url}}]
    try:
        reply = complete([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], tier="vision", agent=agent,
                         state=state, max_tokens=900, json_mode=True, tag=TAG, mock_response=MOCK)
        raw = extract_json(reply)
    except LLMError as e:
        kind = getattr(e, "error_kind", "")
        why = ("Claude 帳戶的預付額度用完了，這張圖還沒讀" if kind == "billing"
               else "AI 暫時不能用（額度、限速或過載），這張圖還沒讀" if kind in AI_DOWN else "讀圖失敗")
        return {"ok": False, "kind": "", "text": "", "why": why, "down": kind in AI_DOWN}
    except Exception:  # noqa: BLE001 — a reply that is not JSON: honest, not fatal
        return {"ok": False, "kind": "", "text": "", "why": "讀圖的回覆看不懂"}
    raw = raw if isinstance(raw, dict) else {}
    text = _clip(raw.get("text"), MAX_TEXT)
    ok = bool(raw.get("readable")) and bool(text)
    return {"ok": ok, "kind": _clip(raw.get("kind"), 12), "text": text if ok else "",
            "why": "" if ok else (_clip(raw.get("why"), 60) or "圖上看不清楚")}


def read_new(state: dict, agent: str) -> list[dict]:
    """Read the pasted images not read yet (cached by name); returns notes(state). An image whose bytes are gone is left out
    (not cached, so a later restore can still be read). One the AI could not get to (quota, overload, Claude credit used up:
    "down") is read again on the next run, and the "could not read" message is not repeated."""
    cache = state.setdefault("image_notes", {})
    pid = str(state.get("project_id") or "")
    n = 0
    for ref, said in _refs(state):
        name = ref["name"]
        before = cache.get(name)
        if (before and not before.get("down")) or n >= MAX_IMAGES:
            continue
        got = _load(pid, name)
        if got is None:
            continue
        n += 1
        note = read_one(state, agent, got[0], got[1], said)
        cache[name] = {"name": name, **note, "evidence": bool(_EVIDENCE.search(said))}
        if not note["ok"] and not (before and note.get("down")):
            state.setdefault("messages", []).append({"role": "assistant", "agent": agent,
                                                     "content": f"你貼的圖我讀不出來（{note['why']}），可以用文字補充重點嗎？"})
    return notes(state)


def notes(state: dict) -> list[dict]:
    cache = state.get("image_notes") or {}
    seen, out = set(), []
    for ref, _ in _refs(state):
        if ref["name"] in cache and ref["name"] not in seen:
            seen.add(ref["name"])
            out.append(cache[ref["name"]])
    return out


def notes_txt(state: dict) -> str:
    ns = notes(state)
    if not ns:
        return ""
    rows = []
    for i, n in enumerate(ns, 1):
        if n.get("ok"):
            how = ("使用者說這是證據：可以寫「出自使用者提供的截圖」，但不是網路來源，不能放進引用網址" if n.get("evidence")
                   else "補充資料：可以參考，但不能當成引用來源")
            rows.append(f"- 圖 {i}（{n.get('kind') or '圖'}；{how}）：{n['text']}")
        else:
            rows.append(f"- 圖 {i}：這張圖讀不出來（{n.get('why') or '看不清楚'}），不要假裝知道圖上有什麼")
    return "## 使用者貼的圖（AI 讀出的重點文字）\n" + "\n".join(rows)


def notes_plain(state: dict) -> str:
    return "\n".join(n["text"] for n in notes(state) if n.get("ok") and n.get("text"))
