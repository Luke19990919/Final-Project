"""PTT crawler: search posts on a board → fetch the body and comments."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import Document, cache_get, cache_put, http_get

BASE = "https://www.ptt.cc"
COOKIES = {"over18": "1"}


def search_board(board: str, query: str, limit: int = 8) -> list[dict]:
    key = f"ptt-search:{board}:{query}"
    if (hit := cache_get(key)) is not None:
        return hit[:limit]
    r = http_get(f"{BASE}/bbs/{board}/search", params={"q": query}, cookies=COOKIES)
    if r.status_code != 200:
        return []
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for ent in soup.select("div.r-ent"):
        a = ent.select_one("div.title a")
        if not a:
            continue
        out.append({"url": urljoin(BASE, a["href"]), "title": a.get_text(strip=True),
                    "date": (ent.select_one("div.date") or a).get_text(strip=True)})
    cache_put(key, out)
    return out[:limit]


def fetch_post(url: str) -> Document | None:
    key = f"ptt-post:{url}"
    if (hit := cache_get(key)) is not None:
        return Document(**hit) if hit else None
    try:
        r = http_get(url, cookies=COOKIES)
    except Exception:
        return None
    if r.status_code != 200:
        cache_put(key, {})
        return None
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.select_one("#main-content")
    if not main:
        return None
    title = ""
    for m in main.select("div.article-metaline"):
        if m.select_one(".article-meta-tag") and m.select_one(".article-meta-tag").get_text() == "標題":
            title = m.select_one(".article-meta-value").get_text(strip=True)
    pushes = [p.select_one(".push-content").get_text(strip=True).lstrip(": ") for p in main.select("div.push") if p.select_one(".push-content")]
    for sel in ("div.article-metaline", "div.article-metaline-right", "div.push", "span.f2"):
        for t in main.select(sel):
            t.decompose()
    body = main.get_text("\n", strip=True).split("\n--\n")[0]
    text = body + ("\n【推文】\n" + "\n".join(pushes) if pushes else "")
    doc = Document(url=url, title=title, text=text[:6000], platform="ptt", source_type="爬蟲")
    cache_put(key, doc.to_dict())
    return doc


def collect(boards: list[str], queries: list[str], per_query: int = 5, max_docs: int = 15) -> list[Document]:
    links: dict[str, dict] = {}
    for b in boards:
        for q in queries:
            try:
                for item in search_board(b, q, per_query):
                    links.setdefault(item["url"], item)
            except Exception:
                continue
    urls = list(links)[:max_docs]
    with ThreadPoolExecutor(max_workers=4) as ex:
        docs = list(ex.map(fetch_post, urls))
    return [d for d in docs if d and len(d.text) > 30]
