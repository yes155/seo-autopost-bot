from app.posters.base import Poster
from app.posters.bsky_poster import BskyPoster
from app.posters.pending import PendingPoster
from app.posters.x_poster import XPoster

BUILTIN = {"x": XPoster, "bsky": BskyPoster}


def build_posters(config):
    posters = {}
    for platform in config["platforms"]:
        cls = BUILTIN.get(platform["name"])
        if cls is None:
            cls = PendingPoster
            posters[platform["name"]] = cls(platform["name"], platform)
        else:
            posters[platform["name"]] = cls(platform)
    return posters