from app.posters.base import Poster
from app.posters.bsky_poster import BskyPoster
from app.posters.facebook_poster import FacebookPoster
from app.posters.instagram_poster import InstagramPoster
from app.posters.linkedin_poster import LinkedinPoster
from app.posters.pending import PendingPoster
from app.posters.x_poster import XPoster

BUILTIN = {
    "x": XPoster,
    "bsky": BskyPoster,
    "linkedin": LinkedinPoster,
    "facebook": FacebookPoster,
    "instagram": InstagramPoster,
}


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
