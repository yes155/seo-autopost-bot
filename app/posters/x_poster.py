import os

from app.posters.base import Poster


class XPoster(Poster):
    name = "x"

    def post(self, post, dry_run=False):
        text = post.text.get("x", "")
        if not text:
            return False
        if dry_run:
            return True
        import tweepy

        bearer = os.getenv("X_BEARER_TOKEN")
        consumer_key = os.getenv("X_API_KEY")
        consumer_secret = os.getenv("X_API_SECRET")
        access_token = os.getenv("X_ACCESS_TOKEN")
        access_secret = os.getenv("X_ACCESS_SECRET")
        if not all([consumer_key, consumer_secret, access_token, access_secret]):
            print("[x] missing credentials")
            return False
        media_ids = []
        if post.media_path and os.path.exists(post.media_path):
            auth = tweepy.OAuth1UserHandler(
                consumer_key, consumer_secret, access_token, access_secret
            )
            v1 = tweepy.API(auth)
            media = v1.media_upload(post.media_path)
            media_ids.append(media.media_id_string)
        client = tweepy.Client(
            consumer_key=consumer_key,
            consumer_secret=consumer_secret,
            access_token=access_token,
            access_token_secret=access_secret,
            bearer_token=bearer,
        )
        kwargs = {"text": text}
        if media_ids:
            kwargs["media_ids"] = media_ids
        client.create_tweet(**kwargs)
        print(f"[x] posted: {text[:60]}...")
        return True