import os

from app.posters.base import Poster


class BskyPoster(Poster):
    name = "bsky"

    def post(self, post, dry_run=False):
        text = post.text.get("bsky", "")
        if not text:
            return False
        if dry_run:
            return True
        from atproto import Client

        handle = os.getenv("BSKY_HANDLE")
        password = os.getenv("BSKY_APP_PASSWORD")
        if not handle or not password:
            print("[bsky] missing credentials")
            return False
        client = Client()
        client.login(handle, password)
        if post.media_path and os.path.exists(post.media_path):
            content_type = "image/png" if post.media_path.lower().endswith(".png") else "image/jpeg"
            with open(post.media_path, "rb") as f:
                blob = client.upload_blob(f.read(), content_type=content_type)
            client.send_post(text=text, image_blobs=[blob.blob])
        else:
            client.send_post(text=text)
        print(f"[bsky] posted: {text[:60]}...")
        return True