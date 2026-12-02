from __future__ import annotations

from ..config import Config
from .affiliate_feed import AffiliateFeedSource
from .amazon_paapi import AmazonPaapiSource
from .base import Source
from .eshop import EshopSource
from .game import GameSource
from .impactgame import ImpactGameSource
from .mediamarkt import MediaMarktSource
from .todoconsolas import TodoConsolasSource

SOURCE_CLASSES: dict[str, type[Source]] = {
    "game": GameSource,
    "todoconsolas": TodoConsolasSource,
    "impactgame": ImpactGameSource,
    "mediamarkt": MediaMarktSource,
    "eshop": EshopSource,
    "amazon_paapi": AmazonPaapiSource,
}


def build_sources(config: Config, mode: str = "all", only: list[str] | None = None) -> list[Source]:
    """Construye las fuentes activas (integradas + feeds de afiliados) filtradas por modo."""
    sources: list[Source] = []
    seen: set[str] = set()

    for key in config.sources:
        cls = SOURCE_CLASSES.get(key)
        if cls is None or key in seen:
            continue
        source = cls(config.source_options.get(key, {}))
        seen.add(key)
        sources.append(source)

    for feed in config.feeds:
        if feed.key in seen:
            continue
        seen.add(feed.key)
        sources.append(AffiliateFeedSource(feed))

    if only:
        wanted = {k.strip().lower() for k in only}
        sources = [s for s in sources if s.key in wanted]

    if mode in ("physical", "digital"):
        sources = [s for s in sources if s.format == mode]

    return sources
