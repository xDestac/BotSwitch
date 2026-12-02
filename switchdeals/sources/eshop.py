from __future__ import annotations

import urllib.parse

from ..http import HttpClient
from ..models import CatalogOffer
from .base import Source

ESHOP_SOLR = "https://searching.nintendo-europe.com/es/select"
NINTENDO_BASE = "https://www.nintendo.com"


class EshopSource(Source):
    """Catalogo oficial de ofertas digitales de Nintendo eShop Espana (Switch y Switch 2)."""

    key = "eshop"
    label = "Nintendo eShop"
    base_url = NINTENDO_BASE
    format = "digital"

    def _query(self, client: HttpClient, fq: str, rows: int, sort: str) -> list[dict]:
        params = urllib.parse.urlencode({
            "q": "*",
            "fq": fq,
            "rows": str(rows),
            "sort": sort,
            "wt": "json",
            "fl": (
                "fs_id,title,url,system_names_txt,system_type,publisher,"
                "price_discounted_f,price_regular_f,price_discount_percentage_f,"
                "price_has_discount_b,image_url_h2x1_s,image_url_sq_s"
            ),
        })
        payload = client.get_json(f"{ESHOP_SOLR}?{params}", check_robots=False)
        if not isinstance(payload, dict):
            return []
        return list((payload.get("response") or {}).get("docs") or [])

    def _doc_to_offer(self, doc: dict, force_platform: str | None = None) -> CatalogOffer | None:
        title = str(doc.get("title") or "").strip()
        rel_url = str(doc.get("url") or "").strip()
        if not title or not rel_url:
            return None

        disc_price = doc.get("price_discounted_f")
        reg_price = doc.get("price_regular_f")
        pct = doc.get("price_discount_percentage_f")

        try:
            price = round(float(disc_price), 2) if disc_price is not None else 0.0
        except (TypeError, ValueError):
            return None
        if price <= 0:
            return None

        list_price: float | None = None
        try:
            if reg_price is not None and float(reg_price) > price:
                list_price = round(float(reg_price), 2)
        except (TypeError, ValueError):
            list_price = None

        pct_val: float | None = None
        try:
            if pct is not None and float(pct) > 0:
                pct_val = round(float(pct), 1)
        except (TypeError, ValueError):
            pct_val = None

        # En algunos juegos de Switch 2, Solr devuelve price_regular_f=0.0 pero si da el %.
        if list_price is None and pct_val and 0 < pct_val < 99:
            list_price = round(price / (1.0 - pct_val / 100.0), 2)

        sys_names = " ".join(str(s) for s in (doc.get("system_names_txt") or []))
        sys_types = " ".join(str(s) for s in (doc.get("system_type") or []))
        if force_platform:
            platform = force_platform
        elif "nintendoswitch2" in sys_types.lower() or "switch 2" in sys_names.lower():
            platform = "switch2"
        elif "switch" in sys_names.lower() or "nintendoswitch" in sys_types.lower():
            platform = "switch"
        else:
            return None

        # En las paginas /Nintendo-Switch-2-Edition/, el indice Solr suele exponer
        # el precio del "Paquete de mejora" (4,99-19,99 EUR) en lugar del juego completo.
        # Los descartamos para no confundir al usuario con un falso chollo de 6,99 EUR.
        if "/nintendo-switch-2-edition/" in rel_url.lower() and (list_price or price) <= 22.0:
            return None

        has_gamecard = "gamecard" in sys_types.lower()
        image = doc.get("image_url_h2x1_s") or doc.get("image_url_sq_s") or None
        publisher = str(doc.get("publisher") or "").strip() or None
        url = urllib.parse.urljoin(NINTENDO_BASE, rel_url)

        return self.make_offer(
            title=title,
            url=url,
            price=price,
            platform=platform,
            list_price=list_price,
            discount_pct=pct_val,
            in_stock=True,
            condition="new",
            image=image,
            publisher=publisher,
            has_gamecard=has_gamecard,
            product_id=doc.get("fs_id"),
        )

    def fetch_catalog(self, client: HttpClient) -> list[CatalogOffer]:
        sw2_rows = int(self.options.get("switch2_rows", 200))
        sw1_rows = int(self.options.get("switch1_rows", 400))

        seen_urls: set[str] = set()
        offers: list[CatalogOffer] = []

        # 1) TODAS las ofertas activas de Nintendo Switch 2 (prioridad maxima en digital)
        sw2_docs = self._query(
            client,
            fq="type:GAME AND price_has_discount_b:true AND system_type:nintendoswitch2",
            rows=sw2_rows,
            sort="price_discount_percentage_f desc",
        )
        for doc in sw2_docs:
            offer = self._doc_to_offer(doc, force_platform="switch2")
            if offer and offer.url not in seen_urls:
                seen_urls.add(offer.url)
                offers.append(offer)

        # 2) Ofertas de Switch 1 con edicion fisica (gamecard): juegos comerciales reales
        gc_docs = self._query(
            client,
            fq="type:GAME AND price_has_discount_b:true AND system_type:nintendoswitch_gamecard",
            rows=sw1_rows,
            sort="change_date desc",
        )
        for doc in gc_docs:
            offer = self._doc_to_offer(doc)
            if offer and offer.url not in seen_urls:
                seen_urls.add(offer.url)
                offers.append(offer)

        # 3) Resto de ofertas Switch 1 (ordenadas por cambio reciente y popularidad)
        sw1_docs = self._query(
            client,
            fq="type:GAME AND price_has_discount_b:true AND price_regular_f:[14.99 TO *]",
            rows=sw1_rows,
            sort="change_date desc",
        )
        for doc in sw1_docs:
            offer = self._doc_to_offer(doc)
            if offer and offer.url not in seen_urls:
                seen_urls.add(offer.url)
                offers.append(offer)

        return offers
