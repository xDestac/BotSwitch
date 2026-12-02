from __future__ import annotations

import html as html_lib
import urllib.parse

from lxml import html as lxml_html

from ..http import HttpClient
from ..models import CatalogOffer
from ..parsing import (
    canonical_game_key,
    clean_display_title,
    detect_condition,
    detect_platform,
    is_valid_physical_game,
)


def parse_html(text: str):
    if not text or not text.strip():
        return None
    try:
        return lxml_html.fromstring(text)
    except Exception:  # noqa: BLE001
        return None


def text_of(node) -> str:
    if node is None:
        return ""
    if isinstance(node, str):
        return " ".join(node.split())
    return " ".join(node.text_content().split())


class Source:
    """Base de todas las fuentes de catalogo (100% HTTP/API, sin navegador)."""

    key: str = ""
    label: str = ""
    base_url: str = ""
    format: str = "physical"  # physical | digital

    def __init__(self, options: dict | None = None) -> None:
        self.options = options or {}

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        raise NotImplementedError

    def make_offer(
        self,
        *,
        title: str,
        url: str,
        price: float,
        platform: str | None = None,
        list_price: float | None = None,
        discount_pct: float | None = None,
        in_stock: bool = True,
        condition: str | None = None,
        condition_hint: str = "",
        image: str | None = None,
        publisher: str | None = None,
        has_gamecard: bool = False,
        marketplace: bool = False,
        product_id: str | None = None,
    ) -> CatalogOffer | None:
        raw_title = html_lib.unescape(" ".join((title or "").split()))
        if not raw_title or not url or price <= 0:
            return None
        if url.startswith("//"):
            url = "https:" + url
        elif url.startswith("/"):
            url = urllib.parse.urljoin(self.base_url, url)
        url = url.split("#")[0]

        plat = platform or detect_platform(raw_title, url)
        if plat not in ("switch", "switch2"):
            return None

        if self.format == "physical" and not is_valid_physical_game(raw_title, url):
            return None

        cond = condition or detect_condition(raw_title, condition_hint)
        display = clean_display_title(raw_title)
        if image and image.startswith("//"):
            image = "https:" + image
        elif image and image.startswith("/"):
            image = urllib.parse.urljoin(self.base_url, image)

        return CatalogOffer(
            store=self.key,
            store_label=self.label,
            title=display,
            url=url,
            price=round(float(price), 2),
            platform=plat,
            format=self.format,
            list_price=round(float(list_price), 2) if list_price and list_price > price else None,
            discount_pct=discount_pct,
            in_stock=in_stock,
            condition=cond,
            image=image,
            publisher=publisher,
            has_gamecard=has_gamecard,
            marketplace=marketplace,
            product_id=str(product_id) if product_id else None,
            canonical_key=canonical_game_key(display, plat, self.format),
        )
