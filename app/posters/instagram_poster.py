import os

import requests

from app.posters.base import Poster


class InstagramPoster(Poster):
    name = "instagram"

    def post(self, post, dry_run=False):
        text = (post.text.get("instagram") or post.longform.get("instagram") or "").strip()
        if not text:
            return False
        if dry_run:
            return True
        token = os.getenv("INSTAGRAM_ACCESS_TOKEN")
        ig_id = os.getenv("INSTAGRAM_ACCOUNT_ID")
        if not token or not ig_id:
            print("[instagram] missing credentials (INSTAGRAM_ACCESS_TOKEN / INSTAGRAM_ACCOUNT_ID)")
            return False
        if not post.media_path or not os.path.exists(post.media_path):
            print("[instagram] no media image available - skipping (Instagram API requires an image)")
            return False
        graph = "https://graph.facebook.com/v21.0"
        with open(post.media_path, "rb") as f:
            up = requests.post(
                f"{graph}/{ig_id}/media",
                params={"image_url": None},
                files={"file": f},
                data={"caption": text[:2200], "access_token": token},
                timeout=90,
            )
        up.raise_for_status()
        creation_id = up.json().get("id")
        if not creation_id:
            print(f"[instagram] media upload failed: {up.text[:200]}")
            return False
        pub = requests.post(
            f"{graph}/{ig_id}/media_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=60,
        )
        if pub.status_code not in (200, 201):
            print(f"[instagram] error {pub.status_code}: {pub.text[:200]}")
            return False
        print(f"[instagram] posted: {text[:60]}...")
        return True
