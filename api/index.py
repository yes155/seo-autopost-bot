import base64
import hashlib
import hmac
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

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from app import pipeline
from app.ghostwriter import RateLimitedError
from app.remote_state import RedisRest, RemoteStateError, SourceLedger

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

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
IS_VERCEL = bool(os.getenv("VERCEL"))
REDIS = RedisRest.from_env()
_memory = {"drafts": {}}  # fallback when KV is not configured
app.secret_key = os.getenv("FLASK_SECRET_KEY") or hashlib.sha256(
    (ADMIN_TOKEN or "development-only").encode()
).hexdigest()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=IS_VERCEL,
)


def _require_admin():
    if not ADMIN_TOKEN:
        return False
    if session.get("admin") is True:
        return True
    supplied = request.headers.get("Authorization", "")
    return hmac.compare_digest(supplied, f"Bearer {ADMIN_TOKEN}")


def _require_admin_or_403():
    if not _require_admin():
        return {"error": "unauthorized"}, 403
    return None


def _kv_get(key):
    if REDIS.enabled:
        return REDIS.get_json(key)
    return _memory.get(key)


def _kv_set(key, value):
    if REDIS.enabled:
        REDIS.set_json(key, value)
    else:
        _memory[key] = value


@app.before_request
def _protect_dashboard():
    if request.endpoint in {"login"}:
        return None
    if not ADMIN_TOKEN:
        return jsonify({"error": "ADMIN_TOKEN is not configured"}), 503
    if _require_admin():
        return None
    if request.method == "GET":
        return redirect(url_for("login", next=request.path))
    return jsonify({"error": "unauthorized"}), 403


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if not ADMIN_TOKEN:
        error = "ADMIN_TOKEN is not configured on the server."
    elif request.method == "POST":
        supplied = (request.form.get("token") or "").strip()
        if hmac.compare_digest(supplied, ADMIN_TOKEN):
            session.clear()
            session["admin"] = True
            target = request.args.get("next") or url_for("index")
            if not target.startswith("/") or target.startswith("//"):
                target = url_for("index")
            return redirect(target)
        error = "Incorrect admin token."
    return render_template("login.html", error=error), 401 if error else 200


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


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
        if IS_VERCEL and not REDIS.enabled:
            return jsonify({"error": "KV_REST_API_URL and KV_REST_API_TOKEN are required"}), 503
        cfg = pipeline.load_config(CONFIG)
        n = request.args.get("count", "1")
        try:
            n = max(1, min(int(n), 3))
        except ValueError:
            n = 1
        seen_extra = _kv_get("seen_extra") or []
        practitioner_note = _kv_get("practitioner_note") or ""
        planned = pipeline.prepare(
            CONFIG,
            count=n,
            extra_seen=seen_extra,
            persist=False,
            practitioner_note=practitioner_note,
        )
        used = [p["item"].url for p in planned if p.get("item")]
        items = [_planned_to_item(p) for p in planned]
        drafts = {f"draft_{i}": it for i, it in enumerate(items)}
        _kv_set("drafts", drafts)
        if used:
            _kv_set("seen_extra", list(dict.fromkeys(list(seen_extra) + used)))
            ledger = SourceLedger(REDIS)
            for prepared in planned:
                ledger.finalize(
                    prepared["item"].url,
                    "drafted",
                    owner=prepared.get("reservation_owner"),
                )
        return jsonify(items)
    except RateLimitedError as exc:
        response = jsonify(
            {"error": "generation provider is rate limited", "retry_after": exc.retry_after}
        )
        if exc.retry_after:
            response.headers["Retry-After"] = str(max(1, int(exc.retry_after)))
        return response, 429
    except RemoteStateError as exc:
        return jsonify({"error": "shared state is temporarily unavailable", "detail": str(exc)}), 503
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
