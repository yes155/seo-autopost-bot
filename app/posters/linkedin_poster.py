import os

import requests

from app.posters.base import Poster


class LinkedinPoster(Poster):
    name = "linkedin"

    def post(self, post, dry_run=False):
        text = (post.text.get("linkedin") or post.longform.get("linkedin") or "").strip()
        if not text:
            return False
        if dry_run:
            return True
        token = os.getenv("LINKEDIN_ACCESS_TOKEN")
        actor = os.getenv("LINKEDIN_ACTOR_URN")  # urn:li:person:xxx or urn:li:organization:xxx
        if not token or not actor:
            print("[linkedin] missing credentials (LINKEDIN_ACCESS_TOKEN / LINKEDIN_ACTOR_URN)")
            return False
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }
        payload = {
            "author": actor,
            "commentary": text,
            "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        resp = requests.post("https://api.linkedin.com/rest/posts", headers=headers, json=payload, timeout=30)
        if resp.status_code not in (200, 201):
            print(f"[linkedin] error {resp.status_code}: {resp.text[:200]}")
            return False
        post_urn = resp.headers.get("X-RestLi-Id") or resp.json().get("id")
        print(f"[linkedin] posted: {text[:60]}...")

        # Global Rule 2: link goes in the first comment (within ~60s).
        comment_url = (post.comment or {}).get("linkedin") or ""
        if comment_url and post_urn:
            if not post_urn.startswith("urn:li:"):
                post_urn = f"urn:li:share:{post_urn}"
            c_resp = requests.post(
                f"https://api.linkedin.com/rest/socialActions/{post_urn}/comments",
                headers=headers,
                json={"object": actor, "message": comment_url},
                timeout=30,
            )
            if c_resp.status_code not in (200, 201):
                print(f"[linkedin] comment failed {c_resp.status_code}: {c_resp.text[:200]}")
            else:
                print(f"[linkedin] comment posted: {comment_url}")
        return True
