import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from flask import Flask, jsonify, render_template, request, send_from_directory

from app import pipeline
from app.state import State

app = Flask(__name__)
CONFIG = ROOT / "config" / "config.yaml"

_JOBS = {}
_JOBS_LOCK = threading.Lock()
_DRAFTS = {}
_DRAFTS_FILE = ROOT / "state" / "drafts.json"


def _planned_to_item(p):
    post = p["post"]
    topic = p["topic"] or {}
    return {
        "id": str(uuid.uuid4())[:8],
        "title": p["item"].title,
        "source": p["item"].source,
        "url": p["item"].url,
        "topic": topic.get("label", "SEO"),
        "topic_tag": post.topic_tag,
        "citation": post.source_citation,
        "media": "/media/" + Path(p["media_path"]).name,
        "x_thread": post.thread,
        "bsky_thread": post.bsky_thread,
        "linkedin": post.longform.get("linkedin", ""),
        "facebook": post.longform.get("facebook", ""),
        "instagram": post.longform.get("instagram", ""),
        "comment": post.comment,
        "matching_page": p.get("matching_page"),
    }


def _load_drafts():
    if _DRAFTS:
        return
    try:
        if _DRAFTS_FILE.exists():
            import json

            with _DRAFTS_FILE.open("r", encoding="utf-8") as f:
                data = json.load(f)
            _DRAFTS.update(data or {})
    except Exception:
        pass


def _save_drafts():
    import json

    try:
        with _DRAFTS_FILE.open("w", encoding="utf-8") as f:
            json.dump(_DRAFTS, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[drafts] save failed: {exc}")


def _state():
    cfg = pipeline.load_config(CONFIG)
    return State(cfg["outputs"]["state_file"])


def _config():
    return pipeline.load_config(CONFIG)


def _start_job(kind):
    job_id = uuid.uuid4().hex[:12]
    with _JOBS_LOCK:
        _JOBS[job_id] = {"kind": kind, "status": "running", "result": None, "error": None}

    def _work():
        try:
            if kind == "preview":
                planned = pipeline.prepare(CONFIG, count=2)
                items = [_planned_to_item(p) for p in planned]
                with _JOBS_LOCK:
                    _DRAFTS.clear()
                    _DRAFTS.update({f"draft_{i}": it for i, it in enumerate(items)})
                _save_drafts()
                result = items
            elif kind == "post":
                summary, results, notices = pipeline.run(CONFIG, dry_run=False, count=2)
                result = {"summary": summary, "results": results, "notices": notices}
            else:
                result = None
            with _JOBS_LOCK:
                _JOBS[job_id]["status"] = "done"
                _JOBS[job_id]["result"] = result
        except Exception as exc:
            import traceback

            traceback.print_exc()
            with _JOBS_LOCK:
                _JOBS[job_id]["status"] = "error"
                _JOBS[job_id]["error"] = str(exc)

    threading.Thread(target=_work, daemon=True).start()
    return job_id


@app.after_request
def _no_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.route("/")
def index():
    cfg = _config()
    st = _state()
    _load_drafts()
    note_file = ROOT / "state" / "practitioner_note.txt"
    note = note_file.read_text(encoding="utf-8").strip() if note_file.exists() else ""
    budgets = []
    for platform in cfg["platforms"]:
        b = st.budget(platform["name"])
        budgets.append(
            {
                "name": platform["name"],
                "mode": platform.get("mode", "manual"),
                "enabled": platform.get("enabled", False),
                "month": f"{b['month_count']}/{platform['monthly_cap']}",
                "day": f"{b['day_count']}/{platform['daily_cap']}",
            }
        )
    return render_template(
        "index.html",
        brand=cfg["brand"],
        budgets=budgets,
        history=st.data["history"][:20],
        last_run=st.data["meta"].get("last_run"),
        ghostwriter=note,
        draft_count=len(_DRAFTS),
    )


@app.route("/platform/<name>")
def platform(name):
    cfg = _config()
    st = _state()
    _load_drafts()
    platform_cfg = next((p for p in cfg["platforms"] if p["name"] == name), None)
    if platform_cfg is None:
        return "Unknown platform", 404
    b = st.budget(name)
    posts = []
    for d in _DRAFTS.values():
        body = None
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
        budget=b,
        posts=posts,
    )


@app.route("/preview", methods=["POST"])
def preview():
    job_id = _start_job("preview")
    return jsonify({"job": job_id})


@app.route("/post-now", methods=["POST"])
def post_now():
    job_id = _start_job("post")
    return jsonify({"job": job_id})


@app.route("/job/<job_id>")
def job(job_id):
    with _JOBS_LOCK:
        entry = _JOBS.get(job_id)
    if entry is None:
        return jsonify({"status": "gone"})
    return jsonify(
        {
            "status": entry["status"],
            "result": entry["result"],
            "error": entry["error"],
        }
    )


@app.route("/save-note", methods=["POST"])
def save_note():
    note = (request.get_json(force=True) or {}).get("note", "").strip()
    (ROOT / "state" / "practitioner_note.txt").write_text(note, encoding="utf-8")
    return jsonify({"ok": True})


@app.route("/media/<name>")
def media(name):
    media_dir = ROOT / "out" / "media"
    return send_from_directory(media_dir, name)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False, threaded=True)
