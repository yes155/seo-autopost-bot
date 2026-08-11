from app.posters.base import Poster


class PendingPoster(Poster):
    def __init__(self, name, platform_config):
        super().__init__(platform_config)
        self.name = name

    def post(self, post, dry_run=False):
        if dry_run:
            print(f"[{self.name}] (pending implementation) would post: {post.text.get(self.name, post.text.get('x', ''))[:60]}")
            return True
        print(f"[{self.name}] not implemented yet - skipping")
        return False