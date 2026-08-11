import hashlib
import os
from datetime import datetime

import yaml

from app import content, media, research
from app.posters import build_posters
from app.state import State

TOPIC_PACK = ["semantic_seo", "geo", "aiseo", "technical_seo", "local_seo", "general_seo"]


def load_config(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _media_path(config, topic, item):
    digest = hashlib.sha1(item.url.encode("utf-8")).hexdigest()[:10]
    media_dir = config["outputs"]["media_dir"]
    return os.path.join(media_dir, f"{topic}-{digest}.png")


def run(config_path, dry_run=False, only=None, count=1):
    config = load_config(config_path)
    state = State(config["outputs"]["state_file"])
    posters = build_posters(config)
    topics = config["topics"]

    candidates = research.fetch_all(config, state, topics)
    results = []
    selected = 0
    notices = []
    for item in candidates:
        if selected >= count:
            break
        post, topic = content.build_post(item, config, index=selected)
        post = content.enhance(post, config)

        topic_name = topic["name"] if topic and topic.get("name") in TOPIC_PACK else "seo"
        media_path = _media_path(config, topic_name, item)
        post.media_path = media.render_card(
            item.title, config["brand"], topic.get("label", "SEO"), media_path
        )

        platform_hits = 0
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
            platform_hits += 1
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