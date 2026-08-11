import os

from app.posters.base import Poster


class BskyPoster(Poster):
    name = "bsky"

    def post(self, post, dry_run=False):
        texts = list(post.bsky_thread) if post.bsky_thread else [post.text.get("bsky", "")]
        texts = [t.strip() for t in texts if t and t.strip()]
        if not texts:
            return False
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
        parent_uri = None
        parent_cid = None
        root_uri = None
        root_cid = None
        for index, text in enumerate(texts):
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
        print(f"[bsky] posted thread ({len(texts)} posts): {texts[0][:60]}...")
        return True