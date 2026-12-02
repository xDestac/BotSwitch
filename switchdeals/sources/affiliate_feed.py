from __future__ import annotations

import csv
import gzip
import io
import json
import xml.etree.ElementTree as ET

from ..config import FeedConfig
from ..http import HttpClient
from ..models import CatalogOffer
from ..parsing import detect_platform, to_float
from .base import Source

# Nombres de columnas habituales en Awin, TradeTracker, Tradedoubler y Daisycon.
_DEFAULT_ALIASES = {
    "title": ("product_name", "title", "name", "product_title", "titulo"),
    "url": ("aw_deep_link", "merchant_deep_link", "product_url", "deep_link", "url", "link"),
    "price": ("search_price", "store_price", "price", "sale_price", "precio"),
    "list_price": ("rrp_price", "old_price", "price_old", "regular_price", "list_price", "pvp", "pvpr"),
    "image": ("merchant_image_url", "aw_image_url", "large_image", "image_url", "image", "imagen"),
    "stock": ("in_stock", "stock_status", "availability", "stock"),
    "category": ("merchant_category", "category_name", "category", "platform", "categoria"),
    "id": ("aw_product_id", "merchant_product_id", "product_id", "sku", "ean", "id"),
}


def _pick(row: dict[str, str], field: str, custom_map: dict[str, str]) -> str:
    if field in custom_map:
        val = row.get(custom_map[field])
        if val is not None and str(val).strip():
            return str(val).strip()
    lower_row = {k.lower().strip(): v for k, v in row.items() if k}
    for alias in _DEFAULT_ALIASES.get(field, ()):
        val = lower_row.get(alias)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _parse_stock(raw: str) -> bool:
    if not raw:
        return True
    low = raw.strip().lower()
    if low in ("0", "false", "no", "n", "out of stock", "outofstock", "agotado", "sin stock", "unavailable"):
        return False
    return True


class AffiliateFeedSource(Source):
    """Lector generico de feeds de afiliados (Awin / TradeTracker / XML / CSV / JSON).

    Permite integrar Fnac, El Corte Ingles, Carrefour, PcComponentes, etc.
    sin navegador ni bloqueos anti-bot, con todo su catalogo y enlaces afiliados.
    """

    def __init__(self, feed: FeedConfig) -> None:
        super().__init__({})
        self.feed = feed
        self.key = feed.key
        self.label = feed.label
        self.format = feed.format if feed.format in ("physical", "digital") else "physical"
        self.base_url = ""

    def _rows_from_bytes(self, raw: bytes) -> list[dict[str, str]]:
        # Descomprimir si es gzip (.gz o cabecera magica 1f 8b)
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        text = raw.decode("utf-8-sig", errors="replace")
        ftype = self.feed.file_type
        if ftype == "auto":
            head = text.lstrip()[:32]
            if head.startswith("<"):
                ftype = "xml"
            elif head.startswith(("[", "{")):
                ftype = "json"
            elif "\t" in head and "," not in head:
                ftype = "tsv"
            else:
                ftype = "csv"

        if ftype in ("csv", "tsv"):
            delim = "\t" if ftype == "tsv" else self.feed.delimiter
            reader = csv.DictReader(io.StringIO(text), delimiter=delim)
            return [dict(r) for r in reader if r]

        if ftype == "json":
            data = json.loads(text)
            if isinstance(data, dict):
                for key in ("products", "items", "offers", "data"):
                    if isinstance(data.get(key), list):
                        data = data[key]
                        break
            if isinstance(data, list):
                return [{str(k): str(v) for k, v in item.items() if v is not None}
                        for item in data if isinstance(item, dict)]
            return []

        if ftype == "xml":
            root = ET.fromstring(text)
            rows: list[dict[str, str]] = []
            for tag in ("product", "prod", "item", "offer"):
                nodes = root.findall(f".//{tag}")
                if nodes:
                    for node in nodes:
                        row = {child.tag.split("}")[-1]: (child.text or "").strip() for child in node}
                        for k, v in node.attrib.items():
                            row.setdefault(k, v)
                        rows.append(row)
                    break
            return rows
        return []

    def parse_rows(self, rows: list[dict[str, str]]) -> list[CatalogOffer]:
        offers: list[CatalogOffer] = []
        seen: set[str] = set()
        custom = self.feed.fields
        for row in rows:
            title = _pick(row, "title", custom)
            url = _pick(row, "url", custom)
            if not title or not url or url in seen:
                continue
            category = _pick(row, "category", custom)
            platform = detect_platform(title, category, url)
            if platform not in ("switch", "switch2"):
                continue
            price = to_float(_pick(row, "price", custom))
            if not price:
                continue
            list_price = to_float(_pick(row, "list_price", custom))
            if list_price is not None and list_price <= price:
                list_price = None
            in_stock = _parse_stock(_pick(row, "stock", custom))
            image = _pick(row, "image", custom) or None
            pid = _pick(row, "id", custom) or None

            offer = self.make_offer(
                title=title,
                url=url,
                price=price,
                platform=platform,
                list_price=list_price,
                in_stock=in_stock,
                image=image,
                product_id=pid,
            )
            if offer:
                seen.add(url)
                offers.append(offer)
        return offers

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        raw = client.get_bytes(self.feed.url)
        rows = self._rows_from_bytes(raw)
        return self.parse_rows(rows)
