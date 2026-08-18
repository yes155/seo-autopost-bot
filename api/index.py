import base64
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from flask import Flask, jsonify, render_template, request

from app import pipeline

# Vercel functions have a read-only filesystem except /tmp — redirect media output there.
import tempfile

_MEDIA_TMP = tempfile.mkdtemp(prefix="dashmedia_")
_orig_media_path = pipeline._media_path


def _tmp_media_path(config, topic, item):
    name = os.path.basename(_orig_media_path(config, topic, item))
    return os.path.join(_MEDIA_TMP, name)


pipeline._media_path = _tmp_media_path

# Vercel read-only fs: also redirect the sitemap cache to /tmp.
import app.site as site_module  # noqa: E402

site_module.CACHE_FILE = os.path.join(_MEDIA_TMP, "site_cache.json")

app = Flask(__name__, template_folder="templates")
CONFIG = ROOT / "config" / "config.yaml"

KV_URL = os.getenv("KV_REST_API_URL", "")
KV_TOKEN = os.getenv("KV_REST_API_TOKEN", "")
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
_memory = {"drafts": {}}  # fallback when KV is not configured


def _require_admin():
    if not ADMIN_TOKEN:
        return True
    return request.headers.get("Authorization") == f"Bearer {ADMIN_TOKEN}"


def _require_admin_or_403():
    if not _require_admin():
        return {"error": "unauthorized"}, 403
    return None


def _kv_get(key):
    if KV_URL and KV_TOKEN:
        import requests

        r = requests.get(f"{KV_URL}/get/{key}", headers={"Authorization": f"Bearer {KV_TOKEN}"}, timeout=10)
        if r.ok and r.json().get("result"):
            return json.loads(r.json()["result"])
    return _memory.get(key)


def _kv_set(key, value):
    if KV_URL and KV_TOKEN:
        import requests

        requests.post(
            f"{KV_URL}/set/{key}",
            data=json.dumps(value),
            headers={"Authorization": f"Bearer {KV_TOKEN}", "Content-Type": "application/json"},
            timeout=10,
        )
    else:
        _memory[key] = value


def _planned_to_item(p):
    post = p["post"]
    topic = p["topic"] or {}
    media_b64 = None
    if post.media_path and os.path.exists(post.media_path):
        with open(post.media_path, "rb") as f:
            media_b64 = "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
    return {
        "id": str(uuid.uuid4())[:8],
        "title": p["item"].title,
        "source": p["item"].source,
        "url": p["item"].url,
        "topic": topic.get("label", "SEO"),
        "topic_tag": post.topic_tag,
        "citation": post.source_citation,
        "media": media_b64,
        "x_thread": post.thread,
        "bsky_thread": post.bsky_thread,
        "linkedin": post.longform.get("linkedin", ""),
        "facebook": post.longform.get("facebook", ""),
        "instagram": post.longform.get("instagram", ""),
        "comment": post.comment,
        "matching_page": p.get("matching_page"),
    }


@app.route("/")
def index():
    cfg = pipeline.load_config(CONFIG)
    drafts = _kv_get("drafts") or {}
    note = ""
    try:
        note = _kv_get("practitioner_note") or ""
    except Exception:
        pass
    return render_template(
        "index.html",
        brand=cfg["brand"],
        platforms=cfg["platforms"],
        draft_count=len(drafts),
        note=note,
    )


@app.route("/preview", methods=["POST"])
def preview():
    denied = _require_admin_or_403()
    if denied:
        return jsonify(denied[0]), denied[1]
    import traceback as _tb

    try:
        cfg = pipeline.load_config(CONFIG)
        n = request.args.get("count", "1")
        try:
            n = min(int(n), 3)
        except ValueError:
            n = 1
        seen_extra = _kv_get("seen_extra") or []
        planned = pipeline.prepare(CONFIG, count=n, extra_seen=seen_extra, persist=False, platforms=["bsky"])
        used = [p["item"].url for p in planned if p.get("item")]
        if used:
            _kv_set("seen_extra", list(dict.fromkeys(list(seen_extra) + used)))
        items = [_planned_to_item(p) for p in planned]
        drafts = {f"draft_{i}": it for i, it in enumerate(items)}
        merged = _kv_get("drafts") or {}
        merged.update(drafts)
        _kv_set("drafts", merged)
        return jsonify(items)
    except Exception:
        _tb.print_exc()
        return jsonify({"error": "generation failed"}), 500


@app.route("/platform/<name>")
def platform(name):
    cfg = pipeline.load_config(CONFIG)
    platform_cfg = next((p for p in cfg["platforms"] if p["name"] == name), None)
    if platform_cfg is None:
        return "Unknown platform", 404
    drafts = _kv_get("drafts") or {}
    posts = []
    for d in drafts.values():
        if name == "x":
            body = "\n\n".join(d.get("x_thread") or [])
        elif name == "bsky":
            body = "\n\n".join(d.get("bsky_thread") or [])
        else:
            body = (d.get(name) or "").strip()
        if not body:
            continue
        post = dict(d)
        post["body"] = body
        posts.append(post)
    return render_template(
        "platform.html",
        brand=cfg["brand"],
        platform=name,
        platform_cfg=platform_cfg,
        budget={"month_count": 0, "day_count": 0},
        posts=posts,
    )


@app.route("/save-note", methods=["POST"])
def save_note():
    denied = _require_admin_or_403()
    if denied:
        return jsonify(denied[0]), denied[1]
    note = (request.get_json(force=True) or {}).get("note", "").strip()
    _kv_set("practitioner_note", note)
    return jsonify({"ok": True})


@app.after_request
def _no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(Exception)
def _handle_error(exc):
    from werkzeug.exceptions import HTTPException

    if isinstance(exc, HTTPException):
        return exc
    import traceback

    traceback.print_exc()
    return jsonify({"error": "internal error"}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8001, debug=False, threaded=True)