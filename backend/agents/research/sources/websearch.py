"""Web search: Tavily if TAVILY_API_KEY is set, Brave if BRAVE_API_KEY is set, otherwise the keyless ddgs (yahoo backend).

Each result becomes a Document with source_type=搜尋 and the search snippet as text (quotes can only come from the snippet).
If the page can be fetched (not blocked by Cloudflare etc.), it is upgraded to full text with source_type=爬蟲.
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .base import Document, cache_get, cache_put, http_get

import httpx


# ---- Taiwan localization: search params + filter out mainland-China domains / Simplified-Chinese content
COUNTRY = os.getenv("RESEARCH_COUNTRY", "taiwan")
CN_DOMAINS = ["zhihu.com", "baidu.com", "douban.com", "csdn.net", "sohu.com", "163.com", "qq.com", "bilibili.com",
              "xiaohongshu.com", "weibo.com", "jd.com", "taobao.com", "tmall.com", "toutiao.com", "woshipm.com",
              "cbndata.com", "tuzhi.ltd", "smzdm.com", "36kr.com", "jianshu.com"]
# common characters that only appear in Simplified Chinese (the Traditional forms differ); the share among Han characters decides it
_SIMP_ONLY = set("这们为书课买卖对没过还么样关发东车门说话时间问题应该当会经历见现场实际让给进动万与长开来网页软件账号点击获取订单优惠员乐"
                 "钱货单价环境专业务导图设计机构费产后从众页实惯观较质达处号阅读论坛写学习组织协议总统华")


def simplified_ratio(text: str) -> float:
    han = [c for c in text if "\u4e00" <= c <= "\u9fff"]
    return sum(c in _SIMP_ONLY for c in han) / max(len(han), 1)


def is_local(url: str, text: str) -> bool:
    """Keep only results that fit the Taiwan context: drop mainland-China domains (incl. .cn) and Simplified-Chinese content (ratio > 0.06)."""
    host = urlparse(url).netloc.lower()
    if host.endswith(".cn") or any(host == d or host.endswith("." + d) for d in CN_DOMAINS):
        return False
    return simplified_ratio(text) <= 0.06


def _platform(url: str) -> str:
    if "dcard.tw" in url:
        return "dcard"
    if "ptt.cc" in url:
        return "ptt"
    if "apps.apple.com" in url:
        return "appstore"
    return "web"


def search(query: str, max_results: int = 6) -> list[dict]:
    key = f"search:v2:{query}:{max_results}:{'tavily' if os.getenv('TAVILY_API_KEY') else 'brave' if os.getenv('BRAVE_API_KEY') else 'ddgs'}"
    if (hit := cache_get(key)) is not None:
        return hit
    results: list[dict] = []
    try:
        if os.getenv("TAVILY_API_KEY"):
            r = httpx.post("https://api.tavily.com/search", timeout=30, json={
                "api_key": os.environ["TAVILY_API_KEY"], "query": query, "max_results": max_results, "search_depth": "basic",
                "country": COUNTRY, "exclude_domains": CN_DOMAINS})
            results = [{"url": x["url"], "title": x.get("title", ""), "snippet": x.get("content", "")} for x in r.json().get("results", [])]
        elif os.getenv("BRAVE_API_KEY"):
            r = httpx.get("https://api.search.brave.com/res/v1/web/search", timeout=30, params={"q": query, "count": max_results, "country": "tw", "search_lang": "zh-hant"},
                          headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"], "Accept": "application/json"})
            results = [{"url": x["url"], "title": x.get("title", ""), "snippet": BeautifulSoup(x.get("description", ""), "html.parser").get_text()}
                       for x in r.json().get("web", {}).get("results", [])]
        else:
            from ddgs import DDGS
            raw = DDGS().text(query, region="tw-tzh", max_results=max_results, backend="yahoo")
            results = [{"url": x["href"], "title": x.get("title", ""), "snippet": x.get("body", "")} for x in raw]
    except Exception:
        results = []
    results = [x for x in results if x["url"].startswith("http")]
    dropped = [x["url"] for x in results if not is_local(x["url"], x.get("title", "") + x.get("snippet", ""))]
    results = [x for x in results if x["url"] not in dropped]
    for u in dropped:
        _DROPPED.append(u)
    if results:
        cache_put(key, results)
    return results


_DROPPED: list[str] = []   # non-local URLs filtered out in this process (for stats)


_META_DATE = ("article:published_time", "og:published_time", "datePublished", "pubdate", "publishdate", "publish-date",
              "date", "DC.date.issued", "dcterms.created")
_ISO = re.compile(r"((?:19|20)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})")


def published_of(soup) -> str:
    """The article's publication date (YYYY-MM-DD) from the page's meta tags or JSON-LD datePublished, else ""."""
    try:
        for name in _META_DATE:
            tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name}) \
                or soup.find("meta", attrs={"itemprop": name})
            m = _ISO.search(str(tag.get("content") or "")) if tag else None
            if m:
                return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        for sc in soup.find_all("script", attrs={"type": "application/ld+json"})[:5]:
            m = re.search(r'"datePublished"\s*:\s*"([^"]{8,40})"', sc.string or "")
            d = _ISO.search(m.group(1)) if m else None
            if d:
                return f"{d.group(1)}-{int(d.group(2)):02d}-{int(d.group(3)):02d}"
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _fetch_full(url: str, timeout: float = 12) -> str:
    key = f"page:{url}"
    if (hit := cache_get(key)) is not None:
        return hit
    text = ""
    try:
        r = http_get(url, timeout=timeout)
        if r.status_code == 200 and "text/html" in r.headers.get("content-type", ""):
            soup = BeautifulSoup(r.text, "html.parser")
            if (pub := published_of(soup)):                     # the article's own date (PM 12/23), before scripts go
                cache_put(f"pubdate:{url}", pub)
            for t in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
                t.decompose()
            text = soup.get_text("\n", strip=True)[:6000]
    except Exception:
        text = ""
    cache_put(key, text)
    return text


def collect(queries: list[str], per_query: int = 5, max_docs: int = 20, fetch_pages: bool = True) -> list[Document]:
    seen: dict[str, dict] = {}
    for q in queries:
        for x in search(q, per_query):
            seen.setdefault(x["url"], x)
    items = list(seen.values())[:max_docs]
    fulls = [""] * len(items)
    if fetch_pages:
        with ThreadPoolExecutor(max_workers=6) as ex:
            fulls = list(ex.map(lambda x: _fetch_full(x["url"]), items))
    docs = []
    for x, full in zip(items, fulls):
        if full and not is_local(x["url"], full[:1500]):      # snippet looked fine but the full page is Simplified Chinese
            _DROPPED.append(x["url"])
            continue
        if len(full) > 200:
            docs.append(Document(url=x["url"], title=x["title"], text=full, platform=_platform(x["url"]), source_type="爬蟲",
                                 meta={"snippet": x["snippet"]}))
        elif x["snippet"]:
            docs.append(Document(url=x["url"], title=x["title"], text=x["snippet"], platform=_platform(x["url"]), source_type="搜尋"))
    return docs
