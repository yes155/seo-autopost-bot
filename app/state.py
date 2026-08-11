import json
import os
from datetime import datetime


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

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)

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