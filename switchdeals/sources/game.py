from __future__ import annotations

import re
import urllib.parse

from ..http import HttpClient, StoreBlocked
from ..models import CatalogOffer
from ..parsing import detect_platform, parse_price, parse_prices
from .base import Source, parse_html, text_of

DEFAULT_URLS = [
    ("https://www.game.es/consolas-y-videojuegos/nintendo/ofertas-nintendo-switch", None),
    ("https://www.game.es/consolas-y-videojuegos/nintendo/juegos-nintendo-switch-2", "switch2"),
    ("https://www.game.es/consolas-y-videojuegos/nintendo/juegos-nintendo-switch", "switch"),
]

_PRODUCT_HREF_RE = re.compile(r"/[a-z0-9][a-z0-9\-]*/(\d{5,8})/?$", re.I)
_RECOMMENDED_RE = re.compile(r"precio\s+recomendado\s*([0-9.,]+\s*€)", re.I)


def _extract_cover(node) -> str | None:
    """Saca la URL real de portada (desempaquetando /_next/image?url=...)."""
    candidates = node.xpath(".//img/@src | .//img/@srcset")
    for raw in candidates:
        if not raw:
            continue
        first = raw.split(",")[0].strip().split()[0]
        if "/_next/image" in first:
            parsed = urllib.parse.urlsplit(first)
            qs = urllib.parse.parse_qs(parsed.query)
            if qs.get("url"):
                return qs["url"][0]
        if first.startswith("http"):
            return first
    return None


class GameSource(Source):
    """Catalogo y ofertas fisicas de GAME Espana directamente desde sus listados."""

    key = "game"
    label = "GAME"
    base_url = "https://www.game.es"
    format = "physical"

    def parse_listing(self, html_text: str, default_platform: str | None = None) -> list[CatalogOffer]:
        doc = parse_html(html_text)
        if doc is None:
            return []
        offers: list[CatalogOffer] = []
        seen: set[str] = set()

        for card in doc.xpath("//article"):
            href = ""
            product_id = None
            for link in card.xpath(".//a[@href]/@href"):
                m = _PRODUCT_HREF_RE.search(link)
                if m:
                    href = urllib.parse.urljoin(self.base_url, link).split("?")[0].split("#")[0]
                    product_id = m.group(1)
                    break
            if not href or href in seen:
                continue

            # Titulo: alt de la imagen o texto de encabezado/enlace de producto
            title = ""
            alts = card.xpath(".//img[@alt]/@alt")
            if alts and len(alts[0].strip()) >= 3:
                title = alts[0].strip()
            if not title:
                headings = card.xpath(".//h2 | .//h3 | .//a[@title]")
                for h in headings:
                    cand = (h.get("title") or text_of(h)).strip()
                    if len(cand) >= 3:
                        title = cand
                        break
            if not title:
                continue

            card_text = text_of(card)
            # Detectar plataforma del titulo + texto de la tarjeta (GAME imprime "Nintendo Switch 2")
            detected = detect_platform(title, card_text)
            if detected == "other":
                continue
            platform = detected if detected in ("switch", "switch2") else default_platform
            if platform not in ("switch", "switch2"):
                continue

            # Precios: GAME muestra "Precio recomendado 59,95€" + precio actual "49,99€"
            # y opcionalmente "Min. ultimos 30 dias: 44,99€" (no confundir con precio actual).
            cleaned_for_prices = re.sub(r"m[ií]n\.?\s*[uú]ltimos\s*30\s*d[ií]as\s*:?\s*[0-9.,]+\s*€", " ", card_text, flags=re.I)
            rec_match = _RECOMMENDED_RE.search(cleaned_for_prices)
            list_price = parse_price(rec_match.group(1)) if rec_match else None
            if rec_match:
                rest = cleaned_for_prices[rec_match.end():]
                price = parse_price(rest)
            else:
                prices = parse_prices(cleaned_for_prices)
                price = prices[0] if prices else None
            if not price:
                continue
            if list_price is not None and list_price <= price:
                list_price = None

            low = card_text.lower()
            in_stock = not any(w in low for w in ("agotado", "sin stock", "no disponible", "avísame", "avisame"))
            # Si tiene boton "Añadir" o "Reservar" esta disponible
            if "añadir" in low or "reservar" in low:
                in_stock = True

            image = _extract_cover(card)
            seen.add(href)
            offer = self.make_offer(
                title=title,
                url=href,
                price=price,
                platform=platform,
                list_price=list_price,
                in_stock=in_stock,
                image=image,
                product_id=product_id,
            )
            if offer:
                offers.append(offer)
        return offers

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        max_pages = int(self.options.get("max_pages", 3))
        seen_urls: set[str] = set()
        offers: list[CatalogOffer] = []

        for base_url, default_plat in DEFAULT_URLS:
            for page in range(1, max_pages + 1):
                url = base_url if page == 1 else f"{base_url}?page={page}"
                resp = client.get(url)
                if not resp.ok:
                    if page == 1:
                        raise StoreBlocked(f"GAME HTTP {resp.status} en {url}")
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
        return offers
