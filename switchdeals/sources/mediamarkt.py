from __future__ import annotations

import json
import re
import urllib.parse

from ..http import HttpClient, StoreBlocked
from ..models import CatalogOffer
from ..parsing import detect_platform, to_float
from .base import Source

DEFAULT_QUERIES = [
    ("juego nintendo switch 2", "switch2"),
    ("juegos nintendo switch", "switch"),
]

_JSONLD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
_PROD_ID_RE = re.compile(r"-(\d{6,10})\.html(?:\?|$)")
_ONLINE_STATUS_RE = re.compile(
    r'"CofrOnlineStatusFeature:Media:es:(\d+)":\{[^}]*?"isAvailableAndBuyable":(true|false)',
    re.S,
)
_MARKETPLACE_RE = re.compile(
    r'"CofrDeliveryFeature:Media:es:(\d+)":\{[^}]*?"isProductOfTypeMarketplace":(true|false)',
    re.S,
)
_PRICE_FEATURE_START_RE = re.compile(
    r'\{"__typename":"CofrPriceFeature","id":"Media:es:(\d+)"'
)


def _extract_balanced_obj(text: str, open_brace_idx: int, max_len: int = 4000) -> str:
    depth = 0
    in_str = False
    esc = False
    end = min(len(text), open_brace_idx + max_len)
    for i in range(open_brace_idx, end):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx : i + 1]
    return ""


class MediaMarktSource(Source):
    """Catalogo fisico de MediaMarkt (JSON-LD + precios tachados y stock de Apollo)."""

    key = "mediamarkt"
    label = "MediaMarkt"
    base_url = "https://www.mediamarkt.es"
    format = "physical"

    def _apollo_meta(self, html_text: str) -> dict[str, dict]:
        meta: dict[str, dict] = {}
        for pid, buyable in _ONLINE_STATUS_RE.findall(html_text):
            meta.setdefault(pid, {})["in_stock"] = (buyable == "true")
        for pid, is_mp in _MARKETPLACE_RE.findall(html_text):
            meta.setdefault(pid, {})["marketplace"] = (is_mp == "true")
        for m in _PRICE_FEATURE_START_RE.finditer(html_text):
            pid = m.group(1)
            raw_obj = _extract_balanced_obj(html_text, m.start())
            if not raw_obj:
                continue
            try:
                obj = json.loads(raw_obj)
            except ValueError:
                continue
            if "isProductOfTypeMarketplace" in obj:
                meta.setdefault(pid, {})["marketplace"] = bool(obj["isProductOfTypeMarketplace"])
            strike = obj.get("strikePrice")
            if isinstance(strike, dict):
                val = to_float(strike.get("amount"))
                if val:
                    meta.setdefault(pid, {})["strike_price"] = val
        return meta

    def parse_listing(self, html_text: str, default_platform: str | None = None) -> list[CatalogOffer]:
        meta = self._apollo_meta(html_text)
        offers: list[CatalogOffer] = []
        seen: set[str] = set()

        for raw_json in _JSONLD_RE.findall(html_text):
            try:
                data = json.loads(raw_json)
            except ValueError:
                continue
            stack = [data]
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                    continue
                if not isinstance(node, dict):
                    continue
                if node.get("@type") == "Product":
                    title = str(node.get("name") or "").strip()
                    url = str(node.get("url") or "").strip()
                    off = node.get("offers")
                    if isinstance(off, list):
                        off = off[0] if off else {}
                    if not isinstance(off, dict):
                        off = {}
                    price = to_float(off.get("price"))
                    if not title or not url or not price:
                        continue
                    url = urllib.parse.urljoin(self.base_url, url).split("#")[0]
                    if url in seen:
                        continue

                    pid_m = _PROD_ID_RE.search(url)
                    pid = pid_m.group(1) if pid_m else None
                    pmeta = meta.get(pid or "", {})

                    detected = detect_platform(title, url)
                    if detected == "other":
                        continue
                    platform = detected if detected in ("switch", "switch2") else default_platform
                    if platform not in ("switch", "switch2"):
                        continue

                    avail_str = str(off.get("availability") or "").lower()
                    in_stock = pmeta.get("in_stock", True)
                    if "outofstock" in avail_str:
                        in_stock = False

                    list_price = pmeta.get("strike_price")
                    if list_price is not None and list_price <= price:
                        list_price = None

                    img = node.get("image")
                    if isinstance(img, list):
                        img = img[0] if img else None

                    seen.add(url)
                    offer = self.make_offer(
                        title=title,
                        url=url,
                        price=price,
                        platform=platform,
                        list_price=list_price,
                        in_stock=in_stock,
                        image=str(img) if img else None,
                        marketplace=bool(pmeta.get("marketplace", False)),
                        product_id=pid,
                    )
                    if offer:
                        offers.append(offer)
                else:
                    stack.extend(node.values())
        return offers

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        max_pages = int(self.options.get("max_pages", 2))
        seen_urls: set[str] = set()
        offers: list[CatalogOffer] = []

        for query, default_plat in DEFAULT_QUERIES:
            q = urllib.parse.quote_plus(query)
            for page in range(1, max_pages + 1):
                url = f"{self.base_url}/es/search.html?query={q}" + (f"&page={page}" if page > 1 else "")
                resp = client.get(url)
                if not resp.ok:
                    if page == 1:
                        raise StoreBlocked(f"MediaMarkt HTTP {resp.status} en {url}")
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
