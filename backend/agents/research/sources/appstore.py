"""App Store: search for apps (competitor candidates) + fetch user reviews (from the public iTunes API)."""
from __future__ import annotations

from .base import Document, cache_get, cache_put, http_get


def search_apps(term: str, country: str = "tw", limit: int = 5) -> list[dict]:
    key = f"itunes-search:{country}:{term}:{limit}"
    if (hit := cache_get(key)) is not None:
        return hit
    r = http_get("https://itunes.apple.com/search", params={"term": term, "country": country, "entity": "software", "limit": limit})
    if r.status_code != 200:
        return []
    apps = [{
        "id": a.get("trackId"), "name": a.get("trackName"), "url": a.get("trackViewUrl"),
        "seller": a.get("sellerName"), "price": a.get("formattedPrice") or "", "rating": a.get("averageUserRating"),
        "rating_count": a.get("userRatingCount"), "description": (a.get("description") or "")[:800],
        "genre": a.get("primaryGenreName"),
    } for a in r.json().get("results", [])]
    cache_put(key, apps)
    return apps


def fetch_reviews(app: dict, country: str = "tw", max_reviews: int = 30) -> Document | None:
    key = f"itunes-reviews:{country}:{app['id']}"
    hit = cache_get(key)
    if hit is None:
        url = f"https://itunes.apple.com/{country}/rss/customerreviews/page=1/id={app['id']}/sortby=mostrecent/json"
        try:
            r = http_get(url)
            entries = r.json().get("feed", {}).get("entry", []) if r.status_code == 200 else []
        except Exception:
            entries = []
        if isinstance(entries, dict):
            entries = [entries]
        hit = [{"rating": e.get("im:rating", {}).get("label"), "title": e.get("title", {}).get("label", ""),
                "content": e.get("content", {}).get("label", "")} for e in entries if "content" in e]
        cache_put(key, hit)
    reviews = hit[:max_reviews]
    if not reviews:
        return None
    # low-rated reviews first: that is where complaints are
    reviews.sort(key=lambda x: int(x.get("rating") or 5))
    text = "\n".join(f"[{x['rating']}★] {x['title']}：{x['content']}" for x in reviews)
    return Document(url=app["url"], title=f"{app['name']} App Store 評論", text=text[:8000], platform="appstore",
                    source_type="爬蟲", meta={"app": app["name"]})
