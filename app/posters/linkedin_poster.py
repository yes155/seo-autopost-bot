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
        print(f"[linkedin] posted: {text[:60]}...")
        return True
