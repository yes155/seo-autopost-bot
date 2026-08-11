import os

from app.posters.base import Poster


class XPoster(Poster):
    name = "x"

    def post(self, post, dry_run=False):
        texts = list(post.thread) if post.thread else [post.text.get("x", "")]
        texts = [t.strip() for t in texts if t and t.strip()]
        if not texts:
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
        client = tweepy.Client(
            consumer_key=consumer_key,
            consumer_secret=consumer_secret,
            access_token=access_token,
            access_token_secret=access_secret,
            bearer_token=bearer,
        )
        reply_id = None
        for index, text in enumerate(texts):
            kwargs = {"text": text}
            if index == 0 and post.media_path and os.path.exists(post.media_path):
                auth = tweepy.OAuth1UserHandler(
                    consumer_key, consumer_secret, access_token, access_secret
                )
                v1 = tweepy.API(auth)
                media = v1.media_upload(post.media_path)
                kwargs["media_ids"] = [media.media_id_string]
            if reply_id:
                kwargs["in_reply_to_tweet_id"] = reply_id
            resp = client.create_tweet(**kwargs)
            if resp.data and resp.data.get("id"):
                reply_id = resp.data["id"]
        print(f"[x] posted thread ({len(texts)} posts): {texts[0][:60]}...")
        return True