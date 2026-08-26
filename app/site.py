import json
import os
import re
import time
from datetime import datetime, timedelta

import requests

CACHE_FILE = "state/site_cache.json"
CACHE_TTL = timedelta(hours=12)
SITEMAP_URL = "https://farrukh.top/sitemap.xml"
SITE = "https://farrukh.top"

_TOPIC_SLUG_KEYWORDS = {
    "semantic_seo": ["semantic", "entity", "topical-authority", "topical"],
    "geo": ["geo", "generative-engine", "ai-visibility", "ai-search-visibility", "llm", "entity-first", "co-citation", "measurement"],
    "aiseo": ["ai-seo", "ai-overview", "chatgpt-seo", "ai-crawler", "ai-mode", "answer-capsule", "content-freshness", "llms-txt", "faq-schema-ai", "schema-as-citation"],
    "technical_seo": ["technical", "core-web-vitals", "crawl", "schema", "structured-data", "log-file"],
    "local_seo": ["local", "locations", "us-cities", "dentists", "plumbers", "salons", "pest-control", "roofers", "hvac", "electricians", "contractors", "therapists", "real-estate", "landscapers", "orthodontists", "estate-agents", "dermatologists", "tradies", "fence-contractors", "windcave", "local-seo-systems", "azuno"],
    "general_seo": ["about", "services", "insights", "seo"],
}

_DEFAULT_PAGES = {
    "semantic_seo": "https://farrukh.top/services/semantic-seo",
    "geo": "https://farrukh.top/services/ai-seo-consulting",
    "aiseo": "https://farrukh.top/services/ai-seo-consulting",
    "technical_seo": "https://farrukh.top/services",
    "local_seo": "https://farrukh.top/services/local-seo",
    "general_seo": "https://farrukh.top/services",
}


def _slugify(path):
    return path.strip().lower().strip("/").replace(" ", "-")


def _load_cache(path=None):
    path = path or CACHE_FILE
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        fetched = data.get("fetched_at", "")
        if fetched:
            age = datetime.now() - datetime.fromisoformat(fetched)
            if age < CACHE_TTL:
                return data.get("pages", [])
    except Exception:
        pass
    return None


def _save_cache(pages, path=None):
    path = path or CACHE_FILE
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"fetched_at": datetime.now().isoformat(), "pages": pages}, f, indent=2)
    except Exception:
        pass


def _fetch_pages():
    try:
        resp = requests.get(SITEMAP_URL, timeout=15)
        resp.raise_for_status()
    except requests.RequestException:
        return None
    urls = re.findall(r"<loc>\s*(.*?)\s*</loc>", resp.text)
    pages = []
    for u in urls:
        u = u.strip()
        if not u.startswith("http"):
            continue
        path = u.split("//", 1)[-1]
        path = path.split("/", 1)[1] if "/" in path else ""
        pages.append({"url": u.rstrip("/"), "path": _slugify(path)})
    return pages or None


def page_for_topic(topic_name, refresh=False):
    """Return a matching farrukh.top page URL for a topic, or None."""
    pages = _load_cache() if not refresh else None
    if pages is None:
        pages = _fetch_pages()
        if pages:
            _save_cache(pages)
    if not pages:
        return _DEFAULT_PAGES.get(topic_name)

    keywords = _TOPIC_SLUG_KEYWORDS.get(topic_name, [])
    # Most specific match first: prefer insights posts, then service pages.
    scored = []
    for p in pages:
        path = p["path"]
        score = 0
        for kw in keywords:
            if kw in path:
                score += 1
        if score:
            scored.append((score, p["url"]))
    if not scored:
        return _DEFAULT_PAGES.get(topic_name)
    scored.sort(key=lambda x: x[0], reverse=True)
    # For insights-heavy topics prefer a real insight post; fall back otherwise.
    best_score, best_url = scored[0]
    insights = [u for s, u in scored if s == best_score and "/insights/" in u]
    if insights:
        return insights[0]
    return best_url


def page_exists_for_topic(topic_name, refresh=False):
    return bool(page_for_topic(topic_name, refresh=refresh))
