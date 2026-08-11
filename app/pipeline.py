import hashlib
import os
from datetime import datetime

import yaml

from app import content, ghostwriter, media, research
from app.posters import build_posters
from app.state import State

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


def run(config_path, dry_run=False, only=None, count=1):
    config = load_config(config_path)
    state = State(config["outputs"]["state_file"])
    posters = build_posters(config)
    topics = config["topics"]
    prompt = ghostwriter.load_prompt(config["outputs"]["ghostwriter_prompt"])
    user_template = ghostwriter.load_prompt(config["outputs"]["ghostwriter_user_prompt"])
    practitioner_note = config["outputs"].get("practitioner_note", "")

    candidates = research.fetch_all(config, state, topics)
    results = []
    selected = 0
    notices = []
    for item in candidates:
        if selected >= count:
            break

        post, topic = content.build_post(item, config, index=selected)
        topic_category = topic.get("category", "") if topic else ""
        ghost = ghostwriter.generate(
            item, prompt, user_template,
            topic_category=topic_category, practitioner_note=practitioner_note,
        )
        if ghost is None:
            pass
        elif ghost.get("status") != "ready" or not ghost.get("thread"):
            notices.append(f"skipped (insufficient data): {item.title[:70]}")
            state.mark_seen(item.url)
            continue
        else:
            thread = [t.strip() for t in ghost["thread"] if t and t.strip()][:5]
            if not thread:
                notices.append(f"skipped (empty thread): {item.title[:70]}")
                state.mark_seen(item.url)
                continue
            tag_topic = _topic_for_tag(ghost.get("topic_tag"), topics)
            if tag_topic:
                topic = tag_topic
            post.thread = thread
            post.source_citation = ghost.get("source_citation")
            post.topic_tag = ghost.get("topic_tag")
            link = item.url if any(item.url in t for t in thread) else None
            post.text["x"] = _fit_thread_text(thread[0], 280, link)
            post.text["bsky"] = _fit_thread_text(thread[0], 300, link)
            post.text["linkedin"] = _fit_thread_text(thread[0], 2800, link)

        topic_name = topic["name"] if topic and topic.get("name") in TOPIC_PACK else "seo"
        media_path = _media_path(config, topic_name, item)
        post.media_path = media.render_card(
            item.title, config["brand"], topic.get("label", "SEO"), media_path
        )

        for platform in config["platforms"]:
            name = platform["name"]
            if not platform.get("enabled"):
                continue
            if only and name not in only:
                continue
            poster = posters.get(name)
            if poster is None:
                continue
            if not poster.can_post(state):
                notices.append(f"{name}: budget reached (monthly {state.budget(name)['month_count']}/{platform['monthly_cap']})")
                continue
            try:
                ok = poster.post(post, dry_run=dry_run)
                status = "posted" if ok else "failed"
            except Exception as exc:
                ok = False
                status = f"error: {exc}"
                print(f"[{name}] error: {exc}")
            if ok and not dry_run:
                state.record_post(name)
            results.append(f"{name}: {status}")
        state.mark_seen(item.url)
        selected += 1

    if not dry_run:
        state.save()
    summary = {
        "date": datetime.now().isoformat(),
        "dry_run": dry_run,
        "items": len(candidates),
        "posted": selected,
        "details": [],
    }
    return summary, results, notices