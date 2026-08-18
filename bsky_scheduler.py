import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from app import pipeline

CONFIG = ROOT / "config" / "config.yaml"
STATE_DIR = ROOT / "state"
SCHED_STATE = STATE_DIR / "bsky_schedule.json"
LOG = ROOT / "bsky_scheduler.log"

SLOT_TIMES = ["08:00", "10:00", "12:00", "14:00", "16:00", "18:00"]


def log(msg):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def store():
    if SCHED_STATE.exists():
        with SCHED_STATE.open("r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return {}
    return {}


def save(data):
    STATE_DIR.mkdir(exist_ok=True)
    with SCHED_STATE.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def due_slots():
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    done = store().get("posted", [])
    out = []
    for slot in SLOT_TIMES:
        key = f"{today} {slot}"
        hh, mm = slot.split(":")
        slot_dt = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        if now >= slot_dt and key not in done:
            out.append((key, slot))
    return out


def main():
    log("bsky scheduler started")
    while True:
        try:
            for key, slot in due_slots():
                log(f"posting bsky for slot {slot}")
                summary, results, notices = pipeline.run(
                    CONFIG, dry_run=False, only=["bsky"], count=1
                )
                log(f"results: {results} notices: {notices}")
                if any("bsky: posted" in r for r in results):
                    data = store()
                    data.setdefault("posted", []).append(key)
                    save(data)
        except Exception as exc:
            import traceback

            log(f"error: {traceback.format_exc()}")
        time.sleep(45)


if __name__ == "__main__":
    main()