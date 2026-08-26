import os
import hashlib
import json
from pathlib import Path

from app.posters.base import Poster
from app.remote_state import RedisRest
from app.state import _atomic_write_json, _file_lock
from app.urls import url_key


ROOT = Path(__file__).resolve().parents[2]
LOCAL_PROGRESS = ROOT / "state" / "bsky_progress.json"


def _thread_hash(texts):
    return hashlib.sha256("\n\0\n".join(texts).encode("utf-8")).hexdigest()


def _progress_key(post):
    source_url = getattr(post.source_item, "url", "")
    return "seo-autopost:bsky-progress:" + url_key(source_url)


def _load_progress(redis, key):
    path = str(LOCAL_PROGRESS)
    LOCAL_PROGRESS.parent.mkdir(exist_ok=True)
    with _file_lock(path):
        if not LOCAL_PROGRESS.exists():
            local = {}
        else:
            try:
                local = json.loads(LOCAL_PROGRESS.read_text(encoding="utf-8")).get(key, {})
            except (OSError, json.JSONDecodeError):
                local = {}
    if local:
        return local
    if redis.enabled:
        try:
            return redis.get_json(key, default={}) or {}
        except Exception as exc:
            print(f"[bsky] remote progress read failed; using local recovery: {exc}")
    return {}


def _save_progress(redis, key, value):
    path = str(LOCAL_PROGRESS)
    LOCAL_PROGRESS.parent.mkdir(exist_ok=True)
    with _file_lock(path):
        try:
            data = json.loads(LOCAL_PROGRESS.read_text(encoding="utf-8")) if LOCAL_PROGRESS.exists() else {}
        except (OSError, json.JSONDecodeError):
            data = {}
        data[key] = value
        _atomic_write_json(path, data)
    if redis.enabled:
        try:
            redis.set_json(key, value)
        except Exception as exc:
            print(f"[bsky] remote progress save failed; local recovery is active: {exc}")


def _clear_progress(redis, key):
    path = str(LOCAL_PROGRESS)
    LOCAL_PROGRESS.parent.mkdir(exist_ok=True)
    with _file_lock(path):
        try:
            data = json.loads(LOCAL_PROGRESS.read_text(encoding="utf-8")) if LOCAL_PROGRESS.exists() else {}
        except (OSError, json.JSONDecodeError):
            data = {}
        if key in data:
            del data[key]
            _atomic_write_json(path, data)
    if redis.enabled:
        try:
            redis.delete(key)
        except Exception as exc:
            print(f"[bsky] remote progress cleanup failed: {exc}")


class BskyPoster(Poster):
    name = "bsky"

    def post(self, post, dry_run=False):
        texts = list(post.bsky_thread) if post.bsky_thread else [post.text.get("bsky", "")]
        texts = [t.strip() for t in texts if t and t.strip()]
        if not texts:
            return False
        for text in texts:
            if len(text) > 300 or len(text.encode("utf-8")) > 3000:
                raise ValueError("Bluesky post exceeds platform limits")
        if dry_run:
            return True
        from atproto import Client, models

        handle = os.getenv("BSKY_HANDLE")
        password = os.getenv("BSKY_APP_PASSWORD")
        if not handle or not password:
            print("[bsky] missing credentials")
            return False
        client = Client()
        client.login(handle, password)
        redis = RedisRest.from_env()
        progress_key = _progress_key(post)
        fingerprint = _thread_hash(texts)
        progress = _load_progress(redis, progress_key)
        if progress.get("thread_hash") != fingerprint:
            progress = {}
        start_index = min(int(progress.get("next_index", 0)), len(texts))
        parent_uri = progress.get("parent_uri")
        parent_cid = progress.get("parent_cid")
        root_uri = progress.get("root_uri")
        root_cid = progress.get("root_cid")
        for index in range(start_index, len(texts)):
            text = texts[index]
            embed = None
            if index == 0 and post.media_path and os.path.exists(post.media_path):
                with open(post.media_path, "rb") as f:
                    blob = client.upload_blob(f.read())
                embed = models.AppBskyEmbedImages.Main(
                    images=[models.AppBskyEmbedImages.Image(alt=text[:200], image=blob.blob)]
                )
            reply_to = None
            if parent_uri:
                reply_to = models.AppBskyFeedPost.ReplyRef(
                    parent=models.ComAtprotoRepoStrongRef.Main(uri=parent_uri, cid=parent_cid),
                    root=models.ComAtprotoRepoStrongRef.Main(
                        uri=root_uri or parent_uri, cid=root_cid or parent_cid
                    ),
                )
            resp = client.send_post(text=text, embed=embed, reply_to=reply_to)
            if root_uri is None:
                root_uri = resp.uri
                root_cid = resp.cid
            parent_uri = resp.uri
            parent_cid = resp.cid
            _save_progress(
                redis,
                progress_key,
                {
                    "thread_hash": fingerprint,
                    "next_index": index + 1,
                    "parent_uri": parent_uri,
                    "parent_cid": parent_cid,
                    "root_uri": root_uri,
                    "root_cid": root_cid,
                },
            )
        _clear_progress(redis, progress_key)
        print(f"[bsky] posted thread ({len(texts)} posts): {texts[0][:60]}...")
        return True
