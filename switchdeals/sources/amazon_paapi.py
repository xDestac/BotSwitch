from __future__ import annotations

import os

from ..http import HttpClient, StoreBlocked
from ..models import CatalogOffer
from ..parsing import detect_platform
from .base import Source

DEFAULT_KEYWORDS = [
    ("Nintendo Switch 2 juego", "switch2"),
    ("Nintendo Switch 2", "switch2"),
    ("Nintendo Switch juego", "switch"),
]


class AmazonPaapiSource(Source):
    """Ofertas fisicas de Amazon Espana mediante la API oficial PA-API 5.0 (sin scraping)."""

    key = "amazon_paapi"
    label = "Amazon"
    base_url = "https://www.amazon.es"
    format = "physical"

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        access_key = os.environ.get("AMAZON_ACCESS_KEY") or self.options.get("access_key", "")
        secret_key = os.environ.get("AMAZON_SECRET_KEY") or self.options.get("secret_key", "")
        partner_tag = os.environ.get("AMAZON_PARTNER_TAG") or self.options.get("partner_tag", "")
        if not (access_key and secret_key and partner_tag):
            raise StoreBlocked(
                "Amazon PA-API sin credenciales (define AMAZON_ACCESS_KEY, AMAZON_SECRET_KEY y AMAZON_PARTNER_TAG)"
            )

        from ..paapi import search_items

        marketplace = self.options.get("marketplace", "www.amazon.es")
        region = self.options.get("region", "eu-west-1")
        seen: set[str] = set()
        offers: list[CatalogOffer] = []

        for keywords, default_plat in DEFAULT_KEYWORDS:
            try:
                items = search_items(
                    access_key=access_key,
                    secret_key=secret_key,
                    partner_tag=partner_tag,
                    keywords=keywords,
                    marketplace=marketplace,
                    region=region,
                    count=10,
                )
            except RuntimeError as exc:
                raise StoreBlocked(f"PA-API: {exc}") from exc

            for item in items:
                price = item.get("price")
                url = item.get("url")
                title = str(item.get("title") or "").strip()
                if not price or not url or not title or url in seen:
                    continue
                plat = detect_platform(title)
                if plat == "other":
                    continue
                offer = self.make_offer(
                    title=title,
                    url=url,
                    price=float(price),
                    platform=plat if plat in ("switch", "switch2") else default_plat,
                    image=item.get("image"),
                    product_id=item.get("asin"),
                )
                if offer:
                    seen.add(url)
                    offers.append(offer)
        return offers
