from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class SourceItem:
    title: str
    url: str
    summary: str = ""
    published: Optional[datetime] = None
    source: str = ""
    tags: list = field(default_factory=list)
    rank: float = 0.0


@dataclass
class Post:
    text: dict
    media_path: Optional[str] = None
    source_item: Optional[SourceItem] = None