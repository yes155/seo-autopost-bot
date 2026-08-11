import sys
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
STATE_FILE = "state/state.json"


def _state():
    cfg = pipeline.load_config(CONFIG)
    return State(cfg["outputs"]["state_file"])


def _config():
    return pipeline.load_config(CONFIG)


@app.route("/")
def index():
    cfg = _config()
    st = _state()
    note_file = ROOT / "state" / "practitioner_note.txt"
    note = note_file.read_text(encoding="utf-8").strip() if note_file.exists() else ""
    budgets = []
    for platform in cfg["platforms"]:
        b = st.budget(platform["name"])
        budgets.append(
            {
                "name": platform["name"],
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
    )


@app.route("/preview")
def preview():
    planned = pipeline.prepare(CONFIG, count=2)
    items = []
    for p in planned:
        post = p["post"]
        topic = p["topic"] or {}
        items.append(
            {
                "title": p["item"].title,
                "source": p["item"].source,
                "url": p["item"].url,
                "topic": topic.get("label", "SEO"),
                "topic_tag": post.topic_tag,
                "citation": post.source_citation,
                "media": "/media/" + Path(p["media_path"]).name,
                "thread": post.thread,
                "text": post.text.get("bsky", ""),
            }
        )
    return jsonify(items)


@app.route("/post-now", methods=["POST"])
def post_now():
    summary, results, notices = pipeline.run(CONFIG, dry_run=False, count=2)
    return jsonify(
        {
            "summary": summary,
            "results": results,
            "notices": notices,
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
    app.run(host="127.0.0.1", port=8000, debug=False)
