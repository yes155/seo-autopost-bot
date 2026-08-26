from calendar import timegm
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import feedparser
import requests

from app.models import SourceItem
from app.urls import canonical_url

USER_AGENT = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0"
}
_FETCH_TIMEOUT = 10


def _entries_to_items(feed, label, tags, max_items):
    items = []
    for entry in feed.get("entries", []):
        title = entry.get("title")
        link = entry.get("link")
        if not title or not link:
            continue
        published = None
        if entry.get("published_parsed"):
            published = datetime.fromtimestamp(
                timegm(entry["published_parsed"]), tz=timezone.utc
            )
        items.append(
            SourceItem(
                title=title,
                url=link,
                summary=entry.get("summary", ""),
                published=published,
                source=label,
                tags=list(tags),
            )
        )
    return items[:max_items]


def _fetch(url):
    try:
        resp = requests.get(url, headers=USER_AGENT, timeout=_FETCH_TIMEOUT)
        resp.raise_for_status()
        return feedparser.parse(resp.content)
    except requests.RequestException:
        return feedparser.FeedParserDict()


def _fetch_many(urls):
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(_fetch, urls))


def _topic_query(topic):
    quoted = [f'"{kw}"' for kw in topic["keywords"]]
    return " OR ".join(quoted)


def fetch_all(config, state, topics):
    cfg = config.get("research", {})
    items = []
    max_per = cfg.get("max_items_per_source", 25)

    feed_urls = []
    if cfg.get("google_news", {}).get("enabled", True):
        for topic in topics:
            url = (
                "https://news.google.com/rss/search?q="
                + quote(_topic_query(topic), safe="")
                + "&hl=en-US&gl=US&ceid=US:en"
            )
            feed_urls.append(("google_news", url, f"Google News: {_topic_query(topic)}"))
    for feed_cfg in cfg.get("feeds", []):
        feed_urls.append(("feed", feed_cfg["url"], feed_cfg.get("label", feed_cfg["url"])))
    for feed_cfg in cfg.get("x_feeds", []):
        feed_urls.append(("x_feed", feed_cfg["url"], feed_cfg.get("label", feed_cfg["url"])))

    feeds = _fetch_many([u for _, u, _ in feed_urls])
    for (kind, url, label), feed in zip(feed_urls, feeds):
        if kind == "x_feed":
            tags = ["x_source"]
        else:
            tags = []
        items.extend(_entries_to_items(feed, label, tags, max_per))

    if cfg.get("reddit", {}).get("enabled"):
        for sub in cfg.get("reddit", {}).get("subreddits", []):
            feed = _fetch(f"https://www.reddit.com/r/{sub}/.rss")
            items.extend(_entries_to_items(feed, f"r/{sub}", [], 20))
    if cfg.get("youtube", {}).get("enabled"):
        for yt in cfg.get("youtube", {}).get("feeds", []):
            if not yt.get("url") or "YOUR_" in yt["url"]:
                continue
            feed = _fetch(yt["url"])
            items.extend(_entries_to_items(feed, yt.get("label", "YouTube"), ["video"], 10))

    lookback = timedelta(days=cfg.get("lookback_days", 7))
    now = datetime.now(timezone.utc)
    ranked = []
    candidate_keys = set()
    for item in items:
        if item.published and (now - item.published) > lookback:
            continue
        if state.is_seen(item.url):
            continue
        key = canonical_url(item.url)
        if not key or key in candidate_keys:
            continue
        candidate_keys.add(key)
        rank = 0.0
        title = item.title.lower()
        for topic in topics:
            hits = sum(1 for word in topic["keywords"] if word in title)
            if hits:
                rank += hits * 2.0
                item.tags.append(topic["name"])
        if rank <= 0:
            rank = 0.2
        item.rank = rank
        ranked.append(item)
    ranked.sort(key=lambda it: it.rank, reverse=True)

    # Diversity pass: interleave so the top candidates span many sources instead
    # of letting one source dominate the ranking.
    by_source = {}
    for item in ranked:
        by_source.setdefault(item.source, []).append(item)
    diversified = []
    while by_source:
        for source in list(by_source):
            bucket = by_source[source]
            diversified.append(bucket.pop(0))
            if not bucket:
                del by_source[source]
    return diversified
