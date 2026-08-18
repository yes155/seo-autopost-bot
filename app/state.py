import contextlib
import json
import os
from datetime import datetime, timedelta

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None


@contextlib.contextmanager
def _file_lock(path):
    lock = open(path + ".lock", "w")
    try:
        if fcntl:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        elif msvcrt:
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        yield
    finally:
        if fcntl:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        elif msvcrt:
            try:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        lock.close()


class State:
    def __init__(self, path):
        self.path = path
        data = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        self.data = data
        self.data.setdefault("seen", [])
        self.data.setdefault("budgets", {})
        self.data.setdefault("meta", {})
        self.data.setdefault("history", [])
        self.data.setdefault("hooks", [])

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with _file_lock(self.path):
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)

    @contextlib.contextmanager
    def edit(self):
        """Atomic read-modify-write across processes.

        Reloads the file under lock, yields a fresh State bound to the same
        path, and persists on clean exit. Any mutation must go through the
        yielded instance so concurrent dashboard/scheduler runs cannot lose
        budget or history updates.
        """
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with _file_lock(self.path):
            fresh = State.__new__(State)
            fresh.path = self.path
            data = {}
            if os.path.exists(self.path):
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
            fresh.data = data
            fresh.data.setdefault("seen", [])
            fresh.data.setdefault("budgets", {})
            fresh.data.setdefault("meta", {})
            fresh.data.setdefault("history", [])
            fresh.data.setdefault("hooks", [])
            yield fresh
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(fresh.data, f, indent=2)

    def is_seen(self, url):
        return url in self.data["seen"]

    def mark_seen(self, url):
        if url not in self.data["seen"]:
            self.data["seen"].append(url)

    def budget(self, platform):
        today = datetime.now().strftime("%Y-%m-%d")
        month = datetime.now().strftime("%Y-%m")
        b = self.data["budgets"].setdefault(platform, {})
        if b.get("month") != month:
            b["month"] = month
            b["month_count"] = 0
        if b.get("day") != today:
            b["day"] = today
            b["day_count"] = 0
        return b

    def can_post(self, platform, monthly_cap, daily_cap):
        b = self.budget(platform)
        return b["month_count"] < monthly_cap and b["day_count"] < daily_cap

    def record_post(self, platform):
        b = self.budget(platform)
        b["month_count"] += 1
        b["day_count"] += 1
        self.data["meta"]["last_run"] = datetime.now().isoformat()

    def record_history(self, platform, text, source, url):
        self.data["history"].insert(
            0,
            {
                "platform": platform,
                "text": text[:400],
                "source": source,
                "url": url,
                "posted_at": datetime.now().isoformat(),
            },
        )
        self.data["history"] = self.data["history"][:100]

    def record_hook(self, platform, text):
        if not text:
            return
        hook = " ".join(text.strip().split())[:90]
        cutoff = (datetime.now() - timedelta(days=7)).isoformat()
        self.data["hooks"] = [h for h in self.data["hooks"] if h.get("at", "") >= cutoff]
        self.data["hooks"].append(
            {"platform": platform, "hook": hook.lower(), "at": datetime.now().isoformat()}
        )
        self.data["hooks"] = self.data["hooks"][-200:]

    def recent_hooks(self, platform=None):
        cutoff = (datetime.now() - timedelta(days=7)).isoformat()
        hooks = [h for h in self.data["hooks"] if h.get("at", "") >= cutoff]
        if platform:
            return [h["hook"] for h in hooks if h["platform"] == platform]
        return [h["hook"] for h in hooks]