import json
import os

import requests

from app.urls import canonical_url, url_key


class RemoteStateError(RuntimeError):
    pass


class RedisRest:
    """Small Upstash/Vercel KV REST client used by web and local runtimes."""

    def __init__(self, url="", token=""):
        self.url = (url or "").rstrip("/")
        self.token = token or ""

    @classmethod
    def from_env(cls):
        return cls(
            os.getenv("KV_REST_API_URL") or os.getenv("UPSTASH_REDIS_REST_URL", ""),
            os.getenv("KV_REST_API_TOKEN") or os.getenv("UPSTASH_REDIS_REST_TOKEN", ""),
        )

    @property
    def enabled(self):
        return bool(self.url and self.token)

    def command(self, *parts):
        if not self.enabled:
            raise RemoteStateError("Redis REST is not configured")
        response = requests.post(
            self.url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "User-Agent": "seo-autopost-bot/1.0",
            },
            json=[str(part) for part in parts],
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("error"):
            raise RemoteStateError(str(payload["error"]))
        return payload.get("result")

    def get_json(self, key, default=None):
        value = self.command("GET", key)
        if value is None:
            return default
        try:
            return json.loads(value)
        except (TypeError, json.JSONDecodeError) as exc:
            raise RemoteStateError(f"Invalid JSON stored at {key}") from exc

    def set_json(self, key, value):
        result = self.command("SET", key, json.dumps(value, ensure_ascii=False))
        if result != "OK":
            raise RemoteStateError(f"Redis SET failed for {key}")

    def delete(self, key):
        return self.command("DEL", key)


class SourceLedger:
    PREFIX = "seo-autopost:source:"

    def __init__(self, redis=None):
        self.redis = redis or RedisRest.from_env()

    @property
    def enabled(self):
        return self.redis.enabled

    def _key(self, url):
        return self.PREFIX + url_key(url)

    def status(self, url):
        if not self.enabled:
            return None
        return self.redis.get_json(self._key(url))

    def reserve(self, url, owner, ttl=900):
        """Atomically reserve a source. Returns False if another run owns it."""
        if not self.enabled:
            return True
        value = json.dumps(
            {"status": "reserved", "owner": owner, "url": canonical_url(url)},
            ensure_ascii=False,
        )
        result = self.redis.command("SET", self._key(url), value, "NX", "EX", ttl)
        return result == "OK"

    def finalize(self, url, status, owner=None):
        if not self.enabled:
            return
        value = json.dumps({"status": status, "url": canonical_url(url)}, ensure_ascii=False)
        if owner is None:
            result = self.redis.command("SET", self._key(url), value)
            if result != "OK":
                raise RemoteStateError(f"Could not finalize source as {status}")
            return
        script = (
            "local v=redis.call('GET',KEYS[1]); "
            "if not v then return 0 end; "
            "local ok,obj=pcall(cjson.decode,v); "
            "if ok and obj['status']=='reserved' and obj['owner']==ARGV[1] "
            "then redis.call('SET',KEYS[1],ARGV[2]); return 1 end; return 0"
        )
        result = self.redis.command("EVAL", script, 1, self._key(url), owner, value)
        if int(result or 0) != 1:
            raise RemoteStateError(f"Source reservation was lost before {status}")

    def release(self, url, owner):
        if not self.enabled:
            return
        script = (
            "local v=redis.call('GET',KEYS[1]); "
            "if not v then return 0 end; "
            "local ok,obj=pcall(cjson.decode,v); "
            "if ok and obj['status']=='reserved' and obj['owner']==ARGV[1] "
            "then return redis.call('DEL',KEYS[1]) end; return 0"
        )
        self.redis.command("EVAL", script, 1, self._key(url), owner)
