import hashlib
import os
import re
import uuid
from datetime import datetime

import yaml

from app import content, ghostwriter, media, research, site
from app.posters import build_posters
from app.remote_state import RemoteStateError, SourceLedger
from app.state import State

URL_RE = re.compile(r"https?://\S+")

TOPIC_PACK = ["semantic_seo", "geo", "aiseo", "technical_seo", "local_seo", "general_seo"]

TAG_MAP = {
    "ai-seo": "aiseo",
    "technical-seo": "technical_seo",
    "local-seo": "local_seo",
    "ai-visibility": "geo",
    "geo": "geo",
    "semantic-seo": "semantic_seo",
}


def load_config(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _media_path(config, topic, item):
    digest = hashlib.sha1(item.url.encode("utf-8")).hexdigest()[:10]
    media_dir = config["outputs"]["media_dir"]
    return os.path.join(media_dir, f"{topic}-{digest}.png")


def _topic_for_tag(tag, topics):
    name = TAG_MAP.get(tag)
    for topic in topics:
        if topic["name"] == name:
            return topic
    return None


def _fit_thread_text(text, limit, link):
    if len(text) <= limit:
        return text
    return content._fit(text, link, limit)


def _strip_urls(text):
    """Remove raw URLs from body text (Global Rule 2) and clean leftover punctuation."""
    text = URL_RE.sub("", text or "")
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"\s+([.,!?;:])", r"\1", text)
    return text.strip()


def _practitioner_note(config_path):
    note_file = os.path.join(os.path.dirname(os.path.dirname(config_path)), "state", "practitioner_note.txt")
    if os.path.exists(note_file):
        with open(note_file, encoding="utf-8") as f:
            note = f.read().strip()
        if note:
            return note
    config = load_config(config_path)
    return config["outputs"].get("practitioner_note", "")


def _cta_for(topic_name, matching_page, brand):
    website = brand.get("website", "https://farrukh.top")
    return f"Want help with SEO, GEO or local search? \u2192 {website}"


def _validate_ghost(ghost, platforms=None):
    if not isinstance(ghost, dict):
        return False, "response is not an object"
    if ghost.get("status") == "insufficient_data":
        return False, "insufficient_data"
    if ghost.get("status") != "ready" or not isinstance(ghost.get("threads"), dict):
        return False, "missing ready threads"
    required = set(platforms or ("x", "bsky", "linkedin", "facebook", "instagram"))
    threads = ghost["threads"]
    if "x" in required:
        values = threads.get("x")
        if not isinstance(values, list) or not values or len(values) > 7:
            return False, "invalid x thread"
        if any(not isinstance(value, str) or not value.strip() or len(value) > 280 for value in values):
            return False, "invalid x post"
    if "bsky" in required:
        values = threads.get("bsky")
        if not isinstance(values, list) or not 2 <= len(values) <= 3:
            return False, "invalid bsky thread"
        if any(not isinstance(value, str) or len(value.strip()) < 200 or len(value) > 300 for value in values):
            return False, "invalid bsky post length"
        if any("farrukh.top" in value for value in values[:-1]):
            return False, "bsky CTA must appear only in the final post"
    for name in ("linkedin", "facebook", "instagram"):
        if name in required and (
            not isinstance(threads.get(name), str) or not threads.get(name).strip()
        ):
            return False, f"invalid {name} body"
    return True, ""


def prepare(
    config_path,
    count=1,
    extra_seen=(),
    persist=True,
    platforms=None,
    practitioner_note=None,
    reservation_owner=None,
):
    """Generate planned posts without posting anything. Returns list of dicts.

    extra_seen: iterable of URLs to treat as already generated (used by stateless
    hosts like Vercel where the state file is a read-only snapshot).
    persist: when False, do not write the state file (stateless hosts persist
    via their own store).
    platforms: subset of ("x","bsky","linkedin","facebook","instagram") to
    generate content for. None generates all. Reduces token usage.
    """
    config = load_config(config_path)
    state = State(config["outputs"]["state_file"])
    for url in extra_seen:
        state.mark_seen(url)
    topics = config["topics"]
    prompt_path = config["outputs"]["ghostwriter_prompt"]
    if platforms and set(platforms) == {"bsky"}:
        prompt_path = config["outputs"].get("ghostwriter_bsky_prompt", prompt_path)
    prompt = ghostwriter.load_prompt(prompt_path)
    user_template = ghostwriter.load_prompt(config["outputs"]["ghostwriter_user_prompt"])
    if practitioner_note is None:
        practitioner_note = _practitioner_note(config_path)
    ledger = SourceLedger()
    owner = reservation_owner or uuid.uuid4().hex

    candidates = research.fetch_all(config, state, topics)
    planned = []
    selected = 0
    persist_seen = []
    for item in candidates:
        if selected >= count:
            break

        if state.is_seen(item.url):
            continue
        if not ledger.reserve(item.url, owner):
            continue
        if not ghostwriter.has_substantive_source(item):
            state.mark_seen(item.url)
            persist_seen.append(item.url)
            ledger.finalize(item.url, "rejected", owner=owner)
            print(f"[pipeline] skipped source without substantive material | {item.url}")
            continue

        post, topic = content.build_post(item, config, index=selected)
        topic_category = topic.get("category", "") if topic else ""
        topic_name = topic["name"] if topic and topic.get("name") in TOPIC_PACK else "seo"
        matching_page = site.page_for_topic(topic_name)
        try:
            ghost = ghostwriter.generate(
                item, prompt, user_template,
                topic_category=topic_category, practitioner_note=practitioner_note,
                matching_page=matching_page, platforms=platforms,
                recent_hooks=state.recent_hooks(platforms[0] if platforms and len(platforms) == 1 else None),
            )
        except ghostwriter.RateLimitedError as exc:
            print(f"[pipeline] aborting preview: {exc}")
            ledger.release(item.url, owner)
            raise
        if ghost is None:
            ledger.release(item.url, owner)
            print("[pipeline] no usable content generated; aborting to protect the API budget")
            break
        if platforms is None:
            bsky_valid, bsky_reason = _validate_ghost(ghost, platforms=("bsky",))
            if not bsky_valid:
                threads = ghost.get("threads") if isinstance(ghost, dict) else None
                x_values = threads.get("x") if isinstance(threads, dict) else None
                repaired = ghostwriter.repair_bsky_thread(
                    x_values,
                    website=config["brand"].get("website", "https://farrukh.top"),
                )
                if repaired:
                    threads["bsky"] = repaired
                    print(f"[pipeline] repaired bsky thread after: {bsky_reason}")
        valid, reason = _validate_ghost(ghost, platforms=platforms)
        if not valid:
            state.mark_seen(item.url)
            persist_seen.append(item.url)
            ledger.finalize(item.url, "rejected", owner=owner)
            print(f"[pipeline] rejected source: {reason} | {item.url}")
            continue
        threads = ghost.get("threads") or {}
        x_thread = [t.strip() for t in threads.get("x", [])][:7]
        bsky_thread = [t.strip() for t in threads.get("bsky", [])][:3]
        if platforms and "x" not in platforms:
            if not bsky_thread:
                state.mark_seen(item.url)
                persist_seen.append(item.url)
                ledger.finalize(item.url, "rejected", owner=owner)
                continue
            x_thread = []
        elif not x_thread:
            state.mark_seen(item.url)
            persist_seen.append(item.url)
            ledger.finalize(item.url, "rejected", owner=owner)
            continue
        tag_topic = _topic_for_tag(ghost.get("topic_tag"), topics)
        if tag_topic:
            topic = tag_topic
        post.thread = x_thread
        post.bsky_thread = bsky_thread
        post.source_citation = ghost.get("source_citation")
        post.topic_tag = ghost.get("topic_tag")
        for platform, limit in (("x", 280), ("bsky", 300), ("linkedin", 1500)):
            pool = x_thread if platform == "x" else bsky_thread or x_thread[:1]
            if not pool:
                continue
            first = pool[0]
            link = item.url if any(item.url in t for t in pool) else None
            post.text[platform] = _fit_thread_text(first, limit, link)
        post.longform = {
            "linkedin": threads.get("linkedin", "").strip(),
            "facebook": threads.get("facebook", "").strip(),
            "instagram": threads.get("instagram", "").strip(),
        }
        # Global Rule 2: no raw external link in FB/LinkedIn body — link goes in first comment.
        post.longform["linkedin"] = _strip_urls(post.longform["linkedin"])
        post.longform["facebook"] = _strip_urls(post.longform["facebook"])
        post.text["facebook"] = post.longform["facebook"] or post.text.get("linkedin", "")
        post.text["instagram"] = post.longform["instagram"] or post.text.get("linkedin", "")
        comment_url = matching_page or config["brand"].get("website", "https://farrukh.top")
        post.comment = {"linkedin": comment_url, "facebook": comment_url}

        topic_name = topic["name"] if topic and topic.get("name") in TOPIC_PACK else "seo"
        media_path = _media_path(config, topic_name, item)
        cta = _cta_for(topic_name, matching_page, config["brand"])
        handle = config["brand"].get("bsky_handle", "")
        post.media_path = media.render_card(
            item.title, config["brand"], topic.get("label", "SEO"), media_path,
            cta=cta, handle=handle,
        )

        planned.append(
            {
                "post": post,
                "item": item,
                "topic": topic,
                "media_path": media_path,
                "matching_page": matching_page,
                "reservation_owner": owner,
            }
        )
        state.mark_seen(item.url)
        if persist:
            persist_seen.append(item.url)
            ledger.finalize(item.url, "drafted", owner=owner)
        selected += 1
    if persist and persist_seen:
        State(config["outputs"]["state_file"]).merge_seen(persist_seen)
    return planned


def run(config_path, dry_run=False, only=None, count=1):
    config = load_config(config_path)
    state = State(config["outputs"]["state_file"])
    posters = build_posters(config)
    ledger = SourceLedger()
    if not dry_run and not ledger.enabled:
        raise RuntimeError(
            "Shared KV credentials are required for automatic posting; "
            "set KV_REST_API_URL and KV_REST_API_TOKEN"
        )

    planned = prepare(config_path, count=count, persist=False, platforms=only)
    results = []
    notices = []
    successful_items = 0
    for planned_post in planned:
        post = planned_post["post"]
        item = planned_post["item"]
        owner = planned_post.get("reservation_owner")
        any_ok = False
        for platform in config["platforms"]:
            name = platform["name"]
            if not platform.get("enabled") or platform.get("mode") != "auto":
                continue
            if only and name not in only:
                continue
            poster = posters.get(name)
            if poster is None:
                continue
            budget_state = State(config["outputs"]["state_file"])
            if not poster.can_post(budget_state):
                budget = budget_state.budget(name)
                notices.append(
                    f"{name}: budget reached (monthly {budget['month_count']}/{platform['monthly_cap']})"
                )
                continue
            try:
                ok = poster.post(post, dry_run=dry_run)
                status = "dry-run" if dry_run and ok else "posted" if ok else "failed"
            except Exception as exc:
                ok = False
                status = f"error: {exc}"
                print(f"[{name}] error: {exc}")
            if ok and not dry_run:
                with state.edit() as st:
                    st.record_post(name)
                    st.record_history(name, post.text.get(name, ""), item.source, item.url)
                    st.record_hook(name, post.text.get(name, ""))
                    st.mark_seen(item.url)
                any_ok = True
            results.append(f"{name}: {status}")
        if any_ok:
            successful_items += 1
            try:
                ledger.finalize(item.url, "posted", owner=owner)
            except RemoteStateError as exc:
                print(f"[pipeline] remote ledger update failed after posting: {exc}")
        else:
            ledger.release(item.url, owner)

    summary = {
        "date": datetime.now().isoformat(),
        "dry_run": dry_run,
        "items": len(planned),
        "posted": successful_items,
        "details": [],
    }
    return summary, results, notices
