import os

import requests

from app.posters.base import Poster


class FacebookPoster(Poster):
    name = "facebook"

    def post(self, post, dry_run=False):
        text = (post.text.get("facebook") or post.longform.get("facebook") or "").strip()
        if not text:
            return False
        if dry_run:
            return True
        token = os.getenv("FACEBOOK_PAGE_ACCESS_TOKEN")
        page_id = os.getenv("FACEBOOK_PAGE_ID")
        if not token or not page_id:
            print("[facebook] missing credentials (FACEBOOK_PAGE_ACCESS_TOKEN / FACEBOOK_PAGE_ID)")
            return False
        url = f"https://graph.facebook.com/v21.0/{page_id}/feed"
        data = {"message": text, "access_token": token}
        if post.media_path and os.path.exists(post.media_path):
            with open(post.media_path, "rb") as f:
                files = {"source": f}
                resp = requests.post(url, data=data, files=files, timeout=60)
        else:
            resp = requests.post(url, data=data, timeout=30)
        if resp.status_code not in (200, 201):
            print(f"[facebook] error {resp.status_code}: {resp.text[:200]}")
            return False
        post_id = resp.json().get("id")
        print(f"[facebook] posted: {text[:60]}...")

        # Global Rule 2: link goes in the first comment (within ~60s).
        comment_url = (post.comment or {}).get("facebook") or ""
        if comment_url and post_id:
            c_resp = requests.post(
                f"https://graph.facebook.com/v21.0/{post_id}/comments",
                data={"message": comment_url, "access_token": token},
                timeout=30,
            )
            if c_resp.status_code not in (200, 201):
                print(f"[facebook] comment failed {c_resp.status_code}: {c_resp.text[:200]}")
            else:
                print(f"[facebook] comment posted: {comment_url}")
        return True
