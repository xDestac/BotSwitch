from __future__ import annotations

import html as html_lib
import urllib.parse

from ..http import HttpClient
from ..models import CatalogOffer
from ..parsing import detect_platform
from .base import Source

API_URL = "https://www.impactgame.es/wp-json/wc/store/v1/products"

# Categorias verificadas en Impact Game (WooCommerce Store API):
# 3205 = Ofertas Switch 2, 3204 = Ofertas Switch,
# 1198 = Juegos Switch 2,  1233 = Juegos Switch.
DEFAULT_CATEGORIES = [
    (3205, "switch2", False),
    (1198, "switch2", True),
    (3204, "switch", False),
    (1233, "switch", True),
]


def _minor_to_eur(raw: str | int | None, minor_unit: int = 2) -> float | None:
    if raw is None or raw == "":
        return None
    try:
        value = int(raw) / (10 ** minor_unit)
    except (TypeError, ValueError):
        return None
    return round(value, 2) if value > 0 else None


class ImpactGameSource(Source):
    """Catalogo fisico de Impact Game mediante su API JSON oficial de WooCommerce."""

    key = "impactgame"
    label = "Impact Game"
    base_url = "https://www.impactgame.es"
    format = "physical"

    def parse_products(self, items: list[dict], default_platform: str) -> list[CatalogOffer]:
        offers: list[CatalogOffer] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            title = html_lib.unescape(str(item.get("name") or "").strip())
            url = str(item.get("permalink") or "").strip()
            if not title or not url:
                continue

            prices = item.get("prices") or {}
            minor = int(prices.get("currency_minor_unit") or 2)
            # En productos variables con rango de precio, evitar mezclar plataformas distintas.
            if prices.get("price_range") and item.get("type") == "variable":
                min_p = _minor_to_eur((prices["price_range"] or {}).get("min_amount"), minor)
                max_p = _minor_to_eur((prices["price_range"] or {}).get("max_amount"), minor)
                if min_p and max_p and abs(max_p - min_p) > 0.01:
                    continue

            price = _minor_to_eur(prices.get("sale_price") or prices.get("price"), minor)
            if not price:
                continue
            regular = _minor_to_eur(prices.get("regular_price"), minor)
            list_price = regular if (regular and regular > price) else None

            detected = detect_platform(title, url)
            if detected == "other":
                continue
            platform = detected if detected in ("switch", "switch2") else default_platform

            in_stock = bool(item.get("is_in_stock", True)) and bool(item.get("is_purchasable", True))
            images = item.get("images") or []
            image = images[0].get("src") if (images and isinstance(images[0], dict)) else None

            offer = self.make_offer(
                title=title,
                url=url,
                price=price,
                platform=platform,
                list_price=list_price,
                in_stock=in_stock,
                image=image,
                product_id=item.get("id"),
            )
            if offer:
                offers.append(offer)
        return offers

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        max_pages = int(self.options.get("max_pages", 4))
        per_page = int(self.options.get("per_page", 50))
        seen_urls: set[str] = set()
        offers: list[CatalogOffer] = []

        for cat_id, platform, only_on_sale in DEFAULT_CATEGORIES:
            for page in range(1, max_pages + 1):
                params: dict[str, str] = {
                    "category": str(cat_id),
                    "per_page": str(per_page),
                    "page": str(page),
                }
                if only_on_sale:
                    params["on_sale"] = "true"
                url = f"{API_URL}?{urllib.parse.urlencode(params)}"
                data = client.get_json(url, check_robots=False)
                if not isinstance(data, list) or not data:
                    break
                for offer in self.parse_products(data, platform):
                    if offer.url not in seen_urls:
                        seen_urls.add(offer.url)
                        offers.append(offer)
                if len(data) < per_page:
                    break
        return offers
