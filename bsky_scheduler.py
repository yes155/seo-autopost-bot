import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from app import pipeline
from app.ghostwriter import RateLimitedError
from app.remote_state import RedisRest
from app.state import _atomic_write_json, _file_lock

CONFIG = ROOT / "config" / "config.yaml"
STATE_DIR = ROOT / "state"
SCHED_STATE = STATE_DIR / "bsky_schedule.json"
LOG = ROOT / "bsky_scheduler.log"

SLOT_TIMES = ["08:00", "10:00", "12:00", "14:00", "16:00", "18:00"]


def log(msg):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def store():
    with _file_lock(str(SCHED_STATE)):
        if SCHED_STATE.exists():
            with SCHED_STATE.open("r", encoding="utf-8") as f:
                try:
                    return json.load(f)
                except json.JSONDecodeError:
                    return {}
        return {}


def save(data):
    STATE_DIR.mkdir(exist_ok=True)
    with _file_lock(str(SCHED_STATE)):
        _atomic_write_json(str(SCHED_STATE), data)


def due_slots(now=None):
    now = now or datetime.now()
    today = now.strftime("%Y-%m-%d")
    data = store()
    due = []
    for slot in SLOT_TIMES:
        hh, mm = slot.split(":")
        slot_dt = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        if now >= slot_dt:
            due.append(slot)
    if not due:
        return []
    # Never burst through every missed slot after downtime; only the latest slot matters.
    slot = due[-1]
    key = f"{today} {slot}"
    if key in data.get("posted", []):
        return []
    retry_at = (data.get("failures", {}).get(key) or {}).get("retry_at")
    if retry_at:
        try:
            if now < datetime.fromisoformat(retry_at):
                return []
        except ValueError:
            pass
    return [(key, slot)]


def record_failure(key, retry_after=None):
    delay = max(900, int(retry_after or 0))
    data = store()
    data.setdefault("failures", {})[key] = {
        "retry_at": (datetime.now() + timedelta(seconds=delay)).isoformat()
    }
    save(data)


def main():
    log("bsky scheduler started")
    if not RedisRest.from_env().enabled:
        log("scheduler stopped: shared KV credentials are required for safe deduplication")
        return
    while True:
        try:
            for key, slot in due_slots():
                log(f"posting bsky for slot {slot}")
                try:
                    summary, results, notices = pipeline.run(
                        CONFIG, dry_run=False, only=["bsky"], count=1
                    )
                except RateLimitedError as exc:
                    record_failure(key, exc.retry_after)
                    log(f"rate limited; slot {slot} deferred: {exc}")
                    continue
                except Exception as exc:
                    record_failure(key)
                    log(f"slot {slot} failed and was deferred: {exc}")
                    continue
                log(f"results: {results} notices: {notices}")
                if any("bsky: posted" in r for r in results):
                    data = store()
                    data.setdefault("posted", []).append(key)
                    data.get("failures", {}).pop(key, None)
                    save(data)
                else:
                    record_failure(key)
        except Exception as exc:
            import traceback

            log(f"error: {traceback.format_exc()}")
        time.sleep(45)


if __name__ == "__main__":
    main()
