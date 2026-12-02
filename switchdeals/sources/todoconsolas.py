from __future__ import annotations

import urllib.parse

from ..http import HttpClient, StoreBlocked
from ..models import CatalogOffer
from ..parsing import detect_platform, parse_price, parse_prices
from .base import Source, parse_html, text_of

DEFAULT_URLS = [
    ("https://www.todoconsolas.com/392-juegos-switch-2", "switch2"),
    ("https://www.todoconsolas.com/43-juegos-switch", "switch"),
    ("https://www.todoconsolas.com/bajadas?q=Tipo+de+Cat%C3%A1logo-Producto+nuevo", None),
    ("https://www.todoconsolas.com/ofertas", None),
]


class TodoConsolasSource(Source):
    """Catalogo fisico y bajadas de precio de TodoConsolas (PrestaShop)."""

    key = "todoconsolas"
    label = "TodoConsolas"
    base_url = "https://www.todoconsolas.com"
    format = "physical"

    def parse_listing(self, html_text: str, default_platform: str | None = None) -> list[CatalogOffer]:
        doc = parse_html(html_text)
        if doc is None:
            return []
        offers: list[CatalogOffer] = []
        seen: set[str] = set()
        for card in doc.xpath("//article[contains(@class,'product-miniature')]"):
            links = card.xpath(
                ".//a[contains(@class,'product-thumbnail')]/@href"
                " | .//*[contains(@class,'product-title')]//a/@href"
                " | .//*[contains(@class,'product-title')]/ancestor::a[1]/@href"
            )
            if not links:
                continue
            url = urllib.parse.urljoin(self.base_url, links[0]).split("#")[0]
            if url in seen:
                continue

            title_nodes = card.xpath(".//*[contains(@class,'product-title')]")
            title = text_of(title_nodes[0]) if title_nodes else ""
            if not title:
                continue

            detected = detect_platform(title, url)
            if detected == "other":
                continue
            platform = detected if detected in ("switch", "switch2") else default_platform
            if platform not in ("switch", "switch2"):
                continue

            old_nodes = card.xpath(
                ".//*[contains(@class,'old-price') or contains(@class,'regular-price') "
                "or contains(@class,'secondary-price')]"
            )
            list_price = parse_price(text_of(old_nodes[0])) if old_nodes else None

            price_nodes = card.xpath(".//*[contains(@class,'product-price')]")
            price = None
            if price_nodes:
                # product-price a veces contiene el precio actual y el PVPR/Antes juntos
                found_prices = parse_prices(text_of(price_nodes[0]))
                if found_prices:
                    price = found_prices[0]
                    if list_price is None and len(found_prices) >= 2 and found_prices[1] > found_prices[0]:
                        list_price = found_prices[1]
            if not price:
                continue
            if list_price is not None and list_price <= price:
                list_price = None

            cond_nodes = card.xpath(".//*[contains(@class,'product-condition')]")
            cond_hint = text_of(cond_nodes[0]) if cond_nodes else ""

            card_low = text_of(card).lower()
            in_stock = not any(w in card_low for w in ("agotado", "sin stock", "no disponible"))

            imgs = card.xpath(".//img/@data-full-size-image-url | .//img/@data-src | .//img/@src")
            image = next((i for i in imgs if i and not i.startswith("data:")), None)

            seen.add(url)
            offer = self.make_offer(
                title=title,
                url=url,
                price=price,
                platform=platform,
                list_price=list_price,
                in_stock=in_stock,
                condition_hint=cond_hint,
                image=image,
            )
            if offer:
                offers.append(offer)
        return offers

    def _page_url(self, base_url: str, page: int) -> str:
        if page <= 1:
            return base_url
        sep = "&" if "?" in base_url else "?"
        return f"{base_url}{sep}page={page}"

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        import time

        max_pages = int(self.options.get("max_pages", 2))
        seen_urls: set[str] = set()
        offers: list[CatalogOffer] = []

        for base_url, default_plat in DEFAULT_URLS:
            for page in range(1, max_pages + 1):
                url = self._page_url(base_url, page)
                try:
                    resp = client.get(url)
                except StoreBlocked:
                    # Si TodoConsolas limita con 429 en paginas posteriores, devolvemos
                    # lo ya recopilado en lugar de perder todo el catalogo.
                    if offers:
                        return offers
                    raise
                if not resp.ok:
                    if page == 1 and not offers:
                        raise StoreBlocked(f"TodoConsolas HTTP {resp.status} en {url}")
                    break
                batch = self.parse_listing(resp.text, default_platform=default_plat)
                new_in_page = 0
                for offer in batch:
                    if offer.url not in seen_urls:
                        seen_urls.add(offer.url)
                        offers.append(offer)
                        new_in_page += 1
                if not batch or new_in_page == 0:
                    break
                time.sleep(0.9)
        return offers
