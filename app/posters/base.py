from abc import ABC, abstractmethod


class Poster(ABC):
    name = ""

    def __init__(self, platform_config):
        self.config = platform_config

    def can_post(self, state):
        return state.can_post(
            self.name, self.config.get("monthly_cap", 0), self.config.get("daily_cap", 0)
        )

    @abstractmethod
    def post(self, post, dry_run=False):
        raise NotImplementedError